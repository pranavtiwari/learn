package chaos

import (
	"math/rand"
	"reflect"
	"testing"
)

func topo() Topology {
	return Topology{Services: []Service{
		{Name: "db", Capacity: 200, Instances: 1},
		{Name: "api", Capacity: 200, Instances: 1, Dependencies: []string{"db"}},
		{Name: "web", Capacity: 200, Instances: 1, Dependencies: []string{"api"}},
		{Name: "batch", Capacity: 200, Instances: 1},
	}}
}

func planFor(t *testing.T, cfg ExperimentConfig) ExperimentPlan {
	t.Helper()
	p, err := PlanExperiment(topo(), cfg)
	if err != nil {
		t.Fatalf("PlanExperiment: %v", err)
	}
	return p
}

func TestValidateAndBlastRadius(t *testing.T) {
	if err := topo().Validate(); err != nil {
		t.Fatalf("valid topo rejected: %v", err)
	}
	affected, frac, err := BlastRadius(topo(), "db")
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(affected, []string{"api", "db", "web"}) {
		t.Fatalf("blast radius of db = %v, want [api db web]", affected)
	}
	if frac != 0.75 {
		t.Fatalf("fraction = %v, want 0.75", frac)
	}
	affected, frac, _ = BlastRadius(topo(), "batch")
	if !reflect.DeepEqual(affected, []string{"batch"}) || frac != 0.25 {
		t.Fatalf("leaf blast = %v %v", affected, frac)
	}
	if _, _, err := BlastRadius(topo(), "nope"); err == nil {
		t.Fatal("unknown target must error")
	}
	bad := Topology{Services: []Service{
		{Name: "a", Capacity: 1, Instances: 1, Dependencies: []string{"b"}},
		{Name: "b", Capacity: 1, Instances: 1, Dependencies: []string{"a"}},
	}}
	if err := bad.Validate(); err == nil {
		t.Fatal("cycle must be rejected")
	}
	dup := Topology{Services: []Service{
		{Name: "a", Capacity: 1, Instances: 1},
		{Name: "a", Capacity: 1, Instances: 1},
	}}
	if err := dup.Validate(); err == nil {
		t.Fatal("duplicate must be rejected")
	}
	unknown := Topology{Services: []Service{{Name: "a", Capacity: 1, Instances: 1, Dependencies: []string{"ghost"}}}}
	if err := unknown.Validate(); err == nil {
		t.Fatal("unknown dependency must be rejected")
	}
}

func TestPlanExperimentBounds(t *testing.T) {
	base := ExperimentConfig{Target: "batch", Fraction: 1, DurationTicks: 5, Fault: FaultBlackout, MaxAffectedPercent: 0.25}
	if _, err := PlanExperiment(topo(), base); err != nil {
		t.Fatalf("valid plan rejected: %v", err)
	}
	cases := []ExperimentConfig{
		{Target: "batch", Fraction: 0, DurationTicks: 5, Fault: FaultBlackout, MaxAffectedPercent: 0.25},
		{Target: "batch", Fraction: 1.5, DurationTicks: 5, Fault: FaultBlackout, MaxAffectedPercent: 0.25},
		{Target: "batch", Fraction: 1, DurationTicks: 0, Fault: FaultBlackout, MaxAffectedPercent: 0.25},
		{Target: "batch", Fraction: 1, DurationTicks: 5, Fault: FaultBlackout, MaxAffectedPercent: 0},
		{Target: "db", Fraction: 1, DurationTicks: 5, Fault: FaultBlackout, MaxAffectedPercent: 0.5}, // blast 0.75 > 0.5
		{Target: "batch", Fraction: 1, DurationTicks: 5, Fault: FaultKind(99), MaxAffectedPercent: 0.25},
		{Target: "batch", Fraction: 1, DurationTicks: 5, Fault: FaultLatency, MaxAffectedPercent: 0.25}, // LatencyMs missing
		{Target: "batch", Fraction: 1, DurationTicks: 5, Fault: FaultLoss, LossRate: 1, MaxAffectedPercent: 0.25},
		{Target: "ghost", Fraction: 1, DurationTicks: 5, Fault: FaultBlackout, MaxAffectedPercent: 0.25},
	}
	for i, cfg := range cases {
		if _, err := PlanExperiment(topo(), cfg); err == nil {
			t.Fatalf("case %d (%+v) must error", i, cfg)
		}
	}
}

func runSim(t *testing.T, defense DefenseConfig) []TickStats {
	t.Helper()
	p := planFor(t, ExperimentConfig{Target: "api", Fraction: 1, DurationTicks: 10, Fault: FaultBlackout, MaxAffectedPercent: 1})
	stats, err := Simulate(topo(), p, SimConfig{BaseLoad: 180, Ticks: 40, FaultStart: 5, Defense: defense})
	if err != nil {
		t.Fatal(err)
	}
	if len(stats) != 40 {
		t.Fatalf("ticks = %d, want 40", len(stats))
	}
	return stats
}

func TestMetastableRetryStormWithoutDefense(t *testing.T) {
	undefended := runSim(t, DefenseConfig{MaxRetries: 3})
	defended := runSim(t, DefenseConfig{MaxRetries: 3, RetryBudgetPercent: 20, LoadShedThreshold: 1.0})

	// Fault window is ticks 5..14; both dip.
	if undefended[10].SuccessRate >= 0.9 {
		t.Fatalf("expected collapse during blackout, got %v", undefended[10].SuccessRate)
	}
	// Metastable: well after the fault ends, undefended is still degraded
	// because retry backlog alone exceeds capacity.
	if undefended[20].SuccessRate >= 0.9 {
		t.Fatalf("expected metastable persistence at tick 20, got %v (stats %+v)", undefended[20].SuccessRate, undefended[20])
	}
	if undefended[20].Retried == 0 {
		t.Fatal("expected retry backlog to persist after fault")
	}
	recU := FirstRecoveryTick(undefended, 0.9)
	recD := FirstRecoveryTick(defended, 0.9)
	// Truly metastable: the backlog recurrence has a stable fixed point far
	// above capacity, so the undefended system never recovers on its own
	// within the run (intervention — shedding/budget — is required).
	if recU != -1 {
		t.Fatalf("undefended recovery tick = %d, want -1 (metastable: never recovers unaided)", recU)
	}
	if recD < 15 || recD > 16 {
		t.Fatalf("defended (budget+shed) should recover right at fault end (~15), got %d", recD)
	}
	// No-retry defense also recovers promptly: retries are the loop.
	noRetry := runSim(t, DefenseConfig{MaxRetries: 0})
	if r := FirstRecoveryTick(noRetry, 0.9); r < 15 || r > 16 {
		t.Fatalf("no-retry recovery = %d, want 15", r)
	}
	// Steady-state hypothesis: defended holds outside fault, undefended does not.
	tail := undefended[15:]
	if VerifySteadyState(tail, SteadyState{MinSuccessRate: 0.99, MaxP95Ms: 1000}) {
		t.Fatal("undefended post-fault ticks must violate steady state")
	}
	if !VerifySteadyState(defended[15:], SteadyState{MinSuccessRate: 0.99, MaxP95Ms: 1000}) {
		t.Fatal("defended post-fault ticks must satisfy steady state")
	}
}

func TestBulkheadAndSheddingAccounting(t *testing.T) {
	bulk := runSim(t, DefenseConfig{MaxRetries: 0, BulkheadLimit: 50})
	for _, s := range bulk {
		if s.Attempted > 50 {
			t.Fatalf("bulkhead exceeded at tick %d: attempted %d", s.Tick, s.Attempted)
		}
		if s.Attempted+s.Shed != s.Offered {
			t.Fatalf("tick %d: attempted+shed != offered (%+v)", s.Tick, s)
		}
		if s.Succeeded+s.Failed != s.Attempted {
			t.Fatalf("tick %d: succeeded+failed != attempted (%+v)", s.Tick, s)
		}
	}
	shed := runSim(t, DefenseConfig{MaxRetries: 0, LoadShedThreshold: 1.0})
	sawShed := false
	for _, s := range shed {
		if s.Shed > 0 {
			sawShed = true
		}
	}
	if !sawShed {
		t.Fatal("load shedding must shed during overload")
	}
}

func TestGrayAndLatencyFaults(t *testing.T) {
	grayPlan := planFor(t, ExperimentConfig{Target: "api", Fraction: 1, DurationTicks: 10, Fault: FaultGray, MaxAffectedPercent: 1})
	stats, err := Simulate(topo(), grayPlan, SimConfig{BaseLoad: 100, Ticks: 20, FaultStart: 2})
	if err != nil {
		t.Fatal(err)
	}
	// Gray: clients see failures even though server "responds".
	if stats[5].SuccessRate >= 0.8 {
		t.Fatalf("gray fault should depress success, got %v tick %+v", stats[5].SuccessRate, stats[5])
	}
	if stats[19].SuccessRate < 0.99 {
		t.Fatalf("gray fault must end after duration, got %v", stats[19].SuccessRate)
	}
	latPlan := planFor(t, ExperimentConfig{Target: "api", Fraction: 1, DurationTicks: 5, Fault: FaultLatency, LatencyMs: 400, MaxAffectedPercent: 1})
	stats, err = Simulate(topo(), latPlan, SimConfig{BaseLoad: 100, Ticks: 10, FaultStart: 2})
	if err != nil {
		t.Fatal(err)
	}
	if stats[3].P95Ms <= stats[0].P95Ms {
		t.Fatalf("latency fault must raise p95: fault %v vs baseline %v", stats[3].P95Ms, stats[0].P95Ms)
	}
	// Determinism: identical rerun.
	again, _ := Simulate(topo(), latPlan, SimConfig{BaseLoad: 100, Ticks: 10, FaultStart: 2})
	if !reflect.DeepEqual(stats, again) {
		t.Fatal("simulation must be deterministic")
	}
}

func TestSimulateValidation(t *testing.T) {
	p := planFor(t, ExperimentConfig{Target: "api", Fraction: 1, DurationTicks: 5, Fault: FaultBlackout, MaxAffectedPercent: 1})
	bad := []SimConfig{
		{BaseLoad: 0, Ticks: 10, FaultStart: 0},
		{BaseLoad: 10, Ticks: 0, FaultStart: 0},
		{BaseLoad: 10, Ticks: 10, FaultStart: -1},
		{BaseLoad: 10, Ticks: 10, FaultStart: 10},
		{BaseLoad: 10, Ticks: 10, FaultStart: 0, Defense: DefenseConfig{MaxRetries: -1}},
		{BaseLoad: 10, Ticks: 10, FaultStart: 0, Defense: DefenseConfig{RetryBudgetPercent: 101}},
		{BaseLoad: 10, Ticks: 10, FaultStart: 0, Defense: DefenseConfig{LoadShedThreshold: -1}},
	}
	for i, cfg := range bad {
		if _, err := Simulate(topo(), p, cfg); err == nil {
			t.Fatalf("case %d (%+v) must error", i, cfg)
		}
	}
	if !VerifySteadyState([]TickStats{{SuccessRate: 1, P95Ms: 10}}, SteadyState{MinSuccessRate: 0.99, MaxP95Ms: 100}) {
		t.Fatal("trivially steady state must pass")
	}
	if VerifySteadyState(nil, SteadyState{MinSuccessRate: 0.9, MaxP95Ms: 100}) {
		t.Fatal("empty stats must not verify")
	}
	if FirstRecoveryTick(nil, 0.9) != -1 {
		t.Fatal("empty recovery must be -1")
	}
}

func TestAdaptiveLimiterAIMD(t *testing.T) {
	lim, err := NewAdaptiveLimiter(10, 2, 100)
	if err != nil {
		t.Fatal(err)
	}
	if !lim.Allow() || lim.Limit() != 10 {
		t.Fatalf("initial limit = %v allow=%v", lim.Limit(), lim.Allow())
	}
	rng := rand.New(rand.NewSource(42))
	for i := 0; i < 200; i++ {
		lim.OnSuccess(10 + rng.Float64()*10)
	}
	if lim.Limit() <= 10 || lim.Limit() > 100 {
		t.Fatalf("limit should grow bounded by max, got %v", lim.Limit())
	}
	for i := 0; i < 20; i++ {
		lim.OnFailure()
	}
	if lim.Limit() != 2 {
		t.Fatalf("limit should floor at min 2, got %v", lim.Limit())
	}
	lim.OnSuccess(0) // invalid RTT ignored
	if lim.Limit() != 2 {
		t.Fatalf("invalid RTT must not change limit, got %v", lim.Limit())
	}
	if _, err := NewAdaptiveLimiter(1, 10, 100); err == nil {
		t.Fatal("initial < min must error")
	}
	if _, err := NewAdaptiveLimiter(10, 0, 100); err == nil {
		t.Fatal("min must be > 0")
	}
	if _, err := NewAdaptiveLimiter(10, 2, 1); err == nil {
		t.Fatal("max < min must error")
	}
}

func BenchmarkSimulate(b *testing.B) {
	p, err := PlanExperiment(topo(), ExperimentConfig{Target: "api", Fraction: 1, DurationTicks: 10, Fault: FaultBlackout, MaxAffectedPercent: 1})
	if err != nil {
		b.Fatal(err)
	}
	for i := 0; i < b.N; i++ {
		_, _ = Simulate(topo(), p, SimConfig{BaseLoad: 180, Ticks: 100, FaultStart: 5, Defense: DefenseConfig{MaxRetries: 3}})
	}
}
