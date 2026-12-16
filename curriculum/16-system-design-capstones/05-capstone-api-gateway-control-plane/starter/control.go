package gateway

import (
	"errors"
	"sync"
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

// ControlPlane publishes config snapshots atomically (RCU-style).
type ControlPlane struct {
	cur          atomic.Pointer[Snapshot]
	activeLeases atomic.Int64
}

func NewControlPlane(cfg Config) (*ControlPlane, error) {
	return nil, ErrNotImplemented
}

func ValidateConfig(cfg Config) error {
	return ErrNotImplemented
}

// Update validates cfg and publishes it if cfg.Version is newer.
func (cp *ControlPlane) Update(cfg Config) (Snapshot, error) {
	return Snapshot{}, ErrNotImplemented
}

func (cp *ControlPlane) Snapshot() Snapshot {
	return Snapshot{}
}

// ConfigLease pins a snapshot for the duration of one request.
type ConfigLease struct {
	cp       *ControlPlane
	snap     *Snapshot
	released atomic.Bool
}

func (cp *ControlPlane) Acquire() *ConfigLease {
	return &ConfigLease{cp: cp}
}

func (cp *ControlPlane) ActiveLeases() int64 {
	return cp.activeLeases.Load()
}

func (l *ConfigLease) Snapshot() Snapshot {
	if l.snap == nil {
		return Snapshot{}
	}
	return *l.snap
}

func (l *ConfigLease) Release() {}

// IssueToken builds "<tenant>.<expUnix>.<hexHMAC-SHA256(secret, tenant.exp)>".
func IssueToken(secret, tenantID string, expiresAt time.Time) string {
	return ""
}

// VerifyToken validates an IssueToken token at time now.
func VerifyToken(secret, token string, now time.Time) (string, error) {
	return "", ErrNotImplemented
}

var _ = sync.Mutex{}
