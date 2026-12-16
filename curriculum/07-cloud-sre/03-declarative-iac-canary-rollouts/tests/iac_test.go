package iac

import (
	"errors"
	"maps"
	"slices"
	"sync"
	"testing"
)

type fakeProvider struct {
	mu      sync.Mutex
	res     map[string]map[string]string
	ops     []string
	failOn  map[string]error
	blockCh chan struct{}
	readyCh chan struct{}
}

func newFakeProvider() *fakeProvider {
	return &fakeProvider{
		res:    make(map[string]map[string]string),
		failOn: make(map[string]error),
	}
}

func (p *fakeProvider) Create(spec ResourceSpec) error {
	if p.readyCh != nil && p.blockCh != nil {
		select {
		case p.readyCh <- struct{}{}:
		default:
		}
		<-p.blockCh
	}
	p.mu.Lock()
	defer p.mu.Unlock()
	if err := p.failOn["CREATE:"+spec.ID]; err != nil {
		return err
	}
	p.res[spec.ID] = maps.Clone(spec.Attrs)
	p.ops = append(p.ops, "CREATE:"+spec.ID)
	return nil
}

func (p *fakeProvider) Update(spec ResourceSpec) error {
	p.mu.Lock()
	defer p.mu.Unlock()
	if err := p.failOn["UPDATE:"+spec.ID]; err != nil {
		return err
	}
	p.res[spec.ID] = maps.Clone(spec.Attrs)
	p.ops = append(p.ops, "UPDATE:"+spec.ID)
	return nil
}

func (p *fakeProvider) Delete(id string) error {
	p.mu.Lock()
	defer p.mu.Unlock()
	if err := p.failOn["DELETE:"+id]; err != nil {
		return err
	}
	delete(p.res, id)
	p.ops = append(p.ops, "DELETE:"+id)
	return nil
}

func (p *fakeProvider) Read(id string) (map[string]string, bool, error) {
	p.mu.Lock()
	defer p.mu.Unlock()
	attrs, ok := p.res[id]
	if !ok {
		return nil, false, nil
	}
	return maps.Clone(attrs), true, nil
}

func TestIaCOrderingReplaceDriftUpdateAndDestroy(t *testing.T) {
	prov := newFakeProvider()
	eng := NewEngine(prov)

	// 1. Cycle, duplicate ID, and unknown DependsOn detection
	cyclic := []ResourceSpec{
		{ID: "a", DependsOn: []string{"b"}},
		{ID: "b", DependsOn: []string{"a"}},
	}
	if _, err := eng.Plan(cyclic); !errors.Is(err, ErrCycleDetected) {
		t.Fatalf("expected ErrCycleDetected, got %v", err)
	}
	if _, err := eng.Plan([]ResourceSpec{{ID: "dup"}, {ID: "dup"}}); err == nil {
		t.Fatal("expected error on duplicate resource ID")
	}
	if _, err := eng.Plan([]ResourceSpec{{ID: "a", DependsOn: []string{"missing"}}}); err == nil {
		t.Fatal("expected error on unknown DependsOn target")
	}

	// 2. Topological Create: vpc -> subnet -> app
	desired := []ResourceSpec{
		{ID: "app", DependsOn: []string{"subnet"}, Attrs: map[string]string{"replicas": "2"}},
		{ID: "subnet", DependsOn: []string{"vpc"}, Attrs: map[string]string{"cidr": "10.0.1.0/24"}, ImmutableKeys: []string{"cidr"}},
		{ID: "vpc", Attrs: map[string]string{"cidr": "10.0.0.0/16"}, ImmutableKeys: []string{"cidr"}},
	}
	steps, err := eng.Apply(desired)
	if err != nil {
		t.Fatalf("Apply failed: %v", err)
	}
	var order []string
	for _, s := range steps {
		order = append(order, s.ID)
	}
	if !slices.Equal(order, []string{"vpc", "subnet", "app"}) {
		t.Fatalf("expected topological create [vpc subnet app], got %v", order)
	}

	// 3. External drift detection & ActionNoop drift acceptance
	prov.mu.Lock()
	prov.res["app"]["replicas"] = "99"
	prov.mu.Unlock()
	drifted, err := eng.DetectDrift()
	if err != nil || !slices.Equal(drifted, []string{"app"}) {
		t.Fatalf("expected drift [app], got %v (%v)", drifted, err)
	}
	// Accept drifted live state via desired matching live ("99") -> ActionNoop refreshes persisted state.
	acceptedDesired := []ResourceSpec{
		{ID: "app", DependsOn: []string{"subnet"}, Attrs: map[string]string{"replicas": "99"}},
		{ID: "subnet", DependsOn: []string{"vpc"}, Attrs: map[string]string{"cidr": "10.0.1.0/24"}, ImmutableKeys: []string{"cidr"}},
		{ID: "vpc", Attrs: map[string]string{"cidr": "10.0.0.0/16"}, ImmutableKeys: []string{"cidr"}},
	}
	if _, err := eng.Apply(acceptedDesired); err != nil {
		t.Fatal(err)
	}
	if drifted2, err := eng.DetectDrift(); err != nil || len(drifted2) != 0 {
		t.Fatalf("expected zero phantom drift after ActionNoop refresh, got %v (%v)", drifted2, err)
	}

	// 4. Plan differentiates Noop, Update, Replace, Destroy, and orders Destroy of removed dependent BEFORE Replace of dependency.
	desired2 := []ResourceSpec{
		{ID: "vpc", Attrs: map[string]string{"cidr": "10.0.0.0/16", "tag": "prod"}, ImmutableKeys: []string{"cidr"}},               // Mutable attr changed -> Update!
		{ID: "subnet", DependsOn: []string{"vpc"}, Attrs: map[string]string{"cidr": "10.0.2.0/24"}, ImmutableKeys: []string{"cidr"}}, // Immutable changed -> Replace!
		// app removed -> Destroy BEFORE subnet Replace!
	}
	plan2, err := eng.Plan(desired2)
	if err != nil {
		t.Fatal(err)
	}
	gotActions := map[string]Action{}
	destroyIdx, replaceIdx := -1, -1
	for i, st := range plan2 {
		gotActions[st.ID] = st.Action
		if st.ID == "app" && st.Action == ActionDestroy {
			destroyIdx = i
		}
		if st.ID == "subnet" && st.Action == ActionReplace {
			replaceIdx = i
		}
	}
	if gotActions["vpc"] != ActionUpdate || gotActions["subnet"] != ActionReplace || gotActions["app"] != ActionDestroy {
		t.Fatalf("unexpected plan actions: %+v", gotActions)
	}
	if destroyIdx == -1 || replaceIdx == -1 || destroyIdx > replaceIdx {
		t.Fatalf("expected DESTROY(app) before REPLACE(subnet), got plan=%+v", plan2)
	}

	prov.ops = nil
	if _, err := eng.Apply(desired2); err != nil {
		t.Fatal(err)
	}
	if !slices.Equal(prov.ops, []string{"DELETE:app", "UPDATE:vpc", "DELETE:subnet", "CREATE:subnet"}) {
		t.Fatalf("unexpected apply op sequence: %v", prov.ops)
	}

	// 5. Out-of-band deletion drift + recreate
	prov.mu.Lock()
	delete(prov.res, "subnet")
	prov.mu.Unlock()
	if drifted, err := eng.DetectDrift(); err != nil || !slices.Equal(drifted, []string{"subnet"}) {
		t.Fatalf("expected out-of-band deletion drift [subnet], got %v (%v)", drifted, err)
	}
	planRecreate, err := eng.Plan(desired2)
	if err != nil {
		t.Fatal(err)
	}
	for _, st := range planRecreate {
		if st.ID == "subnet" && st.Action != ActionCreate {
			t.Fatalf("expected ActionCreate for deleted resource, got %s", st.Action)
		}
	}
	if _, err := eng.Apply(desired2); err != nil {
		t.Fatal(err)
	}

	// 6. Destroy all remaining -> subnet must be destroyed BEFORE vpc!
	prov.ops = nil
	if _, err := eng.Apply(nil); err != nil {
		t.Fatal(err)
	}
	if !slices.Equal(prov.ops, []string{"DELETE:subnet", "DELETE:vpc"}) {
		t.Fatalf("expected reverse-topo destroy [DELETE:subnet DELETE:vpc], got %v", prov.ops)
	}
}

func TestImmutableEmptyStringVsAbsentAndMidApplyFailure(t *testing.T) {
	prov := newFakeProvider()
	eng := NewEngine(prov)

	// Empty string vs absent on ImmutableKeys must trigger ActionReplace.
	if _, err := eng.Apply([]ResourceSpec{
		{ID: "r1", Attrs: map[string]string{"zone": ""}, ImmutableKeys: []string{"zone"}},
	}); err != nil {
		t.Fatal(err)
	}
	plan, err := eng.Plan([]ResourceSpec{
		{ID: "r1", Attrs: map[string]string{}, ImmutableKeys: []string{"zone"}},
	})
	if err != nil || len(plan) != 1 || plan[0].Action != ActionReplace {
		t.Fatalf("expected ActionReplace when immutable key goes from empty string to absent, got %+v (%v)", plan, err)
	}

	// Reset and test mid-apply failure: partial state persisted & lock released.
	prov2 := newFakeProvider()
	prov2.failOn["CREATE:b"] = errors.New("quota exceeded")
	eng2 := NewEngine(prov2)
	specs := []ResourceSpec{
		{ID: "a", Attrs: map[string]string{"v": "1"}},
		{ID: "b", DependsOn: []string{"a"}, Attrs: map[string]string{"v": "2"}},
	}
	applied, err := eng2.Apply(specs)
	if err == nil {
		t.Fatal("expected mid-apply error on resource b")
	}
	if len(applied) != 1 || applied[0].ID != "a" || applied[0].Action != ActionCreate {
		t.Fatalf("expected partial applied [CREATE a], got %+v", applied)
	}

	// Lock must be released and "a" must be in persisted state (NOOP on retry).
	delete(prov2.failOn, "CREATE:b")
	retrySteps, err := eng2.Apply(specs)
	if err != nil {
		t.Fatalf("expected retry Apply to succeed after lock release, got %v", err)
	}
	if len(retrySteps) != 2 || retrySteps[0].Action != ActionNoop || retrySteps[1].Action != ActionCreate {
		t.Fatalf("expected [NOOP a, CREATE b] on retry, got %+v", retrySteps)
	}
}

func TestStateLockingAndCanaryRollout(t *testing.T) {
	prov := newFakeProvider()
	prov.readyCh = make(chan struct{}, 1)
	prov.blockCh = make(chan struct{})
	eng := NewEngine(prov)

	done := make(chan error, 1)
	go func() {
		_, err := eng.Apply([]ResourceSpec{{ID: "db", Attrs: map[string]string{"size": "lg"}}})
		done <- err
	}()
	select {
	case <-prov.readyCh:
	case err := <-done:
		t.Fatalf("first Apply returned early before invoking provider: %v", err)
	}

	// Concurrent Apply while first holds lock -> ErrStateLocked
	if _, err := eng.Apply([]ResourceSpec{{ID: "cache"}}); !errors.Is(err, ErrStateLocked) {
		close(prov.blockCh)
		t.Fatalf("expected ErrStateLocked on concurrent Apply, got %v", err)
	}
	close(prov.blockCh)
	if err := <-done; err != nil {
		t.Fatalf("first Apply failed: %v", err)
	}

	// Canary progressive promotion & sticky PROMOTED terminal state
	c1 := NewCanaryController([]int{5, 25, 100}, SLOThreshold{MaxErrorRate: 0.02, MaxP99Ms: 250})
	pct, st := c1.Evaluate(CanaryMetrics{ErrorRate: 0.005, P99LatencyMs: 120})
	if pct != 25 || st != CanaryActive {
		t.Fatalf("expected 25%% ACTIVE, got %d%% %s", pct, st)
	}
	pct, st = c1.Evaluate(CanaryMetrics{ErrorRate: 0.01, P99LatencyMs: 140})
	if pct != 100 || st != CanaryPromoted {
		t.Fatalf("expected 100%% PROMOTED, got %d%% %s", pct, st)
	}
	pct, st = c1.Evaluate(CanaryMetrics{ErrorRate: 0.99, P99LatencyMs: 9999})
	if pct != 100 || st != CanaryPromoted {
		t.Fatalf("expected PROMOTED to remain sticky, got %d%% %s", pct, st)
	}

	// Canary P99 latency breach -> immediate rollback to 0% & sticky ROLLED_BACK terminal state
	c2 := NewCanaryController([]int{5, 25, 100}, SLOThreshold{MaxErrorRate: 0.02, MaxP99Ms: 250})
	pct, st = c2.Evaluate(CanaryMetrics{ErrorRate: 0.001, P99LatencyMs: 300})
	if pct != 0 || st != CanaryRolledBack {
		t.Fatalf("expected 0%% ROLLED_BACK on P99 spike, got %d%% %s", pct, st)
	}
	pct, st = c2.Evaluate(CanaryMetrics{ErrorRate: 0.0, P99LatencyMs: 10})
	if pct != 0 || st != CanaryRolledBack {
		t.Fatalf("expected ROLLED_BACK to remain sticky, got %d%% %s", pct, st)
	}
}
