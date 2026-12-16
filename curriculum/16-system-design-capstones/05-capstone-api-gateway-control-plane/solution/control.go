package gateway

import (
	"crypto/hmac"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"fmt"
	"net/url"
	"strconv"
	"strings"
	"sync/atomic"
	"time"
)

var (
	ErrNotImplemented = errors.New("TODO: not implemented")
	ErrInvalidConfig  = errors.New("invalid gateway config")
	ErrStaleConfig    = errors.New("stale config version")
	ErrUnauthorized   = errors.New("unauthorized")
)

// Route is one prefix-matched proxy rule.
type Route struct {
	ID          string   `json:"id"`
	PathPrefix  string   `json:"path_prefix"`
	Upstream    string   `json:"upstream"`
	StripPrefix bool     `json:"strip_prefix"`
	Methods     []string `json:"methods,omitempty"`
}

// Tenant is one API customer with quota and bulkhead settings.
type Tenant struct {
	ID            string  `json:"id"`
	APIKey        string  `json:"api_key"`
	RatePerSec    float64 `json:"rate_per_sec"`
	Burst         float64 `json:"burst"`
	MaxConcurrent int     `json:"max_concurrent"`
	Priority      int     `json:"priority"`
}

// Config is a full routing+tenancy configuration revision.
type Config struct {
	Version uint64   `json:"version"`
	Routes  []Route  `json:"routes"`
	Tenants []Tenant `json:"tenants"`
}

// Snapshot is an immutable published config revision.
type Snapshot struct {
	Version uint64
	Config  Config
}

func deepCopyConfig(cfg Config) Config {
	out := Config{Version: cfg.Version}
	out.Routes = make([]Route, len(cfg.Routes))
	for i, r := range cfg.Routes {
		out.Routes[i] = r
		out.Routes[i].Methods = append([]string(nil), r.Methods...)
	}
	out.Tenants = append([]Tenant(nil), cfg.Tenants...)
	return out
}

// ValidateConfig checks route/tenant shape and uniqueness.
func ValidateConfig(cfg Config) error {
	routeIDs := map[string]bool{}
	prefixes := map[string]bool{}
	for _, r := range cfg.Routes {
		if r.ID == "" {
			return fmt.Errorf("%w: route with empty id", ErrInvalidConfig)
		}
		if routeIDs[r.ID] {
			return fmt.Errorf("%w: duplicate route id %q", ErrInvalidConfig, r.ID)
		}
		routeIDs[r.ID] = true
		if !strings.HasPrefix(r.PathPrefix, "/") {
			return fmt.Errorf("%w: route %q prefix must start with /", ErrInvalidConfig, r.ID)
		}
		if prefixes[r.PathPrefix] {
			return fmt.Errorf("%w: duplicate path prefix %q", ErrInvalidConfig, r.PathPrefix)
		}
		prefixes[r.PathPrefix] = true
		u, err := url.Parse(r.Upstream)
		if err != nil || (u.Scheme != "http" && u.Scheme != "https") || u.Host == "" {
			return fmt.Errorf("%w: route %q upstream %q is not an http(s) URL", ErrInvalidConfig, r.ID, r.Upstream)
		}
	}
	tenantIDs := map[string]bool{}
	keys := map[string]bool{}
	for _, t := range cfg.Tenants {
		if t.ID == "" {
			return fmt.Errorf("%w: tenant with empty id", ErrInvalidConfig)
		}
		if tenantIDs[t.ID] {
			return fmt.Errorf("%w: duplicate tenant id %q", ErrInvalidConfig, t.ID)
		}
		tenantIDs[t.ID] = true
		if t.APIKey == "" {
			return fmt.Errorf("%w: tenant %q has empty api key", ErrInvalidConfig, t.ID)
		}
		if keys[t.APIKey] {
			return fmt.Errorf("%w: duplicate api key for tenant %q", ErrInvalidConfig, t.ID)
		}
		keys[t.APIKey] = true
		if t.RatePerSec <= 0 || t.Burst <= 0 {
			return fmt.Errorf("%w: tenant %q rate/burst must be positive", ErrInvalidConfig, t.ID)
		}
		if t.MaxConcurrent < 0 || t.Priority < 0 {
			return fmt.Errorf("%w: tenant %q max_concurrent/priority must be >= 0", ErrInvalidConfig, t.ID)
		}
	}
	return nil
}

// ControlPlane publishes config snapshots atomically (RCU-style).
type ControlPlane struct {
	cur          atomic.Pointer[Snapshot]
	activeLeases atomic.Int64
}

func NewControlPlane(cfg Config) (*ControlPlane, error) {
	if err := ValidateConfig(cfg); err != nil {
		return nil, err
	}
	cp := &ControlPlane{}
	cp.cur.Store(&Snapshot{Version: cfg.Version, Config: deepCopyConfig(cfg)})
	return cp, nil
}

// Update validates cfg and publishes it only if cfg.Version is newer
// than the current version. Returns the published snapshot.
func (cp *ControlPlane) Update(cfg Config) (Snapshot, error) {
	if err := ValidateConfig(cfg); err != nil {
		return Snapshot{}, err
	}
	for {
		cur := cp.cur.Load()
		var curVer uint64
		if cur != nil {
			curVer = cur.Version
		}
		if cfg.Version <= curVer {
			return Snapshot{}, fmt.Errorf("%w: version %d <= current %d", ErrStaleConfig, cfg.Version, curVer)
		}
		snap := &Snapshot{Version: cfg.Version, Config: deepCopyConfig(cfg)}
		if cp.cur.CompareAndSwap(cur, snap) {
			return cp.copyOf(snap), nil
		}
	}
}

func (cp *ControlPlane) copyOf(s *Snapshot) Snapshot {
	return Snapshot{Version: s.Version, Config: deepCopyConfig(s.Config)}
}

// Snapshot returns a deep copy of the current published config.
func (cp *ControlPlane) Snapshot() Snapshot {
	cur := cp.cur.Load()
	if cur == nil {
		return Snapshot{}
	}
	return cp.copyOf(cur)
}

// ConfigLease pins an immutable published snapshot pointer for one request (zero-copy RCU).
type ConfigLease struct {
	cp       *ControlPlane
	snap     *Snapshot
	released atomic.Bool
}

func (cp *ControlPlane) Acquire() *ConfigLease {
	cp.activeLeases.Add(1)
	return &ConfigLease{cp: cp, snap: cp.cur.Load()}
}

// ActiveLeases returns the number of currently un-released config leases.
func (cp *ControlPlane) ActiveLeases() int64 {
	return cp.activeLeases.Load()
}

func (l *ConfigLease) raw() *Snapshot {
	return l.snap
}

func (l *ConfigLease) Snapshot() Snapshot {
	if l.snap == nil {
		return Snapshot{}
	}
	return l.cp.copyOf(l.snap)
}

func (l *ConfigLease) Release() {
	if l.released.CompareAndSwap(false, true) && l.cp != nil {
		l.cp.activeLeases.Add(-1)
	}
}

func tokenMAC(secret, tenantID string, exp int64) []byte {
	mac := hmac.New(sha256.New, []byte(secret))
	_, _ = mac.Write([]byte(tenantID + "." + strconv.FormatInt(exp, 10)))
	return mac.Sum(nil)
}

// IssueToken builds "<tenant>.<expUnix>.<hexHMAC-SHA256(secret, tenant.exp)>".
func IssueToken(secret, tenantID string, expiresAt time.Time) string {
	exp := expiresAt.Unix()
	return tenantID + "." + strconv.FormatInt(exp, 10) + "." + hex.EncodeToString(tokenMAC(secret, tenantID, exp))
}

// VerifyToken validates an IssueToken token at time now, returning the tenant ID.
func VerifyToken(secret, token string, now time.Time) (string, error) {
	parts := strings.Split(token, ".")
	if len(parts) != 3 || parts[0] == "" {
		return "", fmt.Errorf("%w: malformed token", ErrUnauthorized)
	}
	exp, err := strconv.ParseInt(parts[1], 10, 64)
	if err != nil {
		return "", fmt.Errorf("%w: malformed expiry", ErrUnauthorized)
	}
	if now.Unix() > exp {
		return "", fmt.Errorf("%w: token expired", ErrUnauthorized)
	}
	got, err := hex.DecodeString(parts[2])
	if err != nil || !hmac.Equal(got, tokenMAC(secret, parts[0], exp)) {
		return "", fmt.Errorf("%w: bad signature", ErrUnauthorized)
	}
	return parts[0], nil
}
