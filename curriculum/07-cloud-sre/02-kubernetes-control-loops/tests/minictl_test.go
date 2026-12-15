package minictl

import (
	"fmt"
	"testing"
	"time"
)

func mustErr(t *testing.T, err error, what string) {
	t.Helper()
	if err == nil {
		t.Fatalf("%s: expected error, got nil", what)
	}
}

func podNames(pods []Pod) []string {
	out := make([]string, len(pods))
	for i, p := range pods {
		out[i] = p.Name
	}
	return out
}

func TestStoreCRUD(t *testing.T) {
	s := NewStore()
	if err := s.CreatePod(Pod{Namespace: "prod", Name: "b", Labels: map[string]string{"app": "web"}}); err != nil {
		t.Fatal(err)
	}
	if err := s.CreatePod(Pod{Namespace: "prod", Name: "a", Labels: map[string]string{"app": "web"}}); err != nil {
		t.Fatal(err)
	}
	// Duplicate create errors.
	mustErr(t, s.CreatePod(Pod{Namespace: "prod", Name: "a"}), "duplicate pod")
	if _, ok := s.GetPod("prod", "missing"); ok {
		t.Fatal("missing pod reported found")
	}
	p, ok := s.GetPod("prod", "a")
	if !ok || p.Labels["app"] != "web" {
		t.Fatalf("GetPod a = %+v ok=%v", p, ok)
	}
	// Sorted by name.
	if got := podNames(s.ListPods("prod")); len(got) != 2 || got[0] != "a" || got[1] != "b" {
		t.Fatalf("ListPods sorted = %v, want [a b]", got)
	}
	if !s.UpdatePodReady("prod", "a", true) {
		t.Fatal("UpdatePodReady existing = false")
	}
	if s.UpdatePodReady("prod", "nope", true) {
		t.Fatal("UpdatePodReady missing = true")
	}
	if p, _ = s.GetPod("prod", "a"); !p.Ready {
		t.Fatal("pod not marked ready")
	}
	if !s.DeletePod("prod", "a") || s.DeletePod("prod", "a") {
		t.Fatal("DeletePod semantics wrong")
	}
	// ReplicaSets / Deployments / PDBs round-trip.
	s.PutReplicaSet(ReplicaSet{Namespace: "prod", Name: "web-r1", Replicas: 2})
	s.PutReplicaSet(ReplicaSet{Namespace: "prod", Name: "web-r2", Replicas: 1})
	rss := s.ListReplicaSets("prod")
	if len(rss) != 2 || rss[0].Name != "web-r1" {
		t.Fatalf("ListReplicaSets = %+v", rss)
	}
	if rs, ok := s.GetReplicaSet("prod", "web-r2"); !ok || rs.Replicas != 1 {
		t.Fatalf("GetReplicaSet = %+v %v", rs, ok)
	}
	s.PutDeployment(Deployment{Namespace: "prod", Name: "web", Replicas: 3, Revision: 2})
	if d, ok := s.GetDeployment("prod", "web"); !ok || d.Replicas != 3 {
		t.Fatalf("GetDeployment = %+v %v", d, ok)
	}
	s.PutPDB(PodDisruptionBudget{Namespace: "prod", Name: "web-pdb", MinAvailable: 2})
	if pdbs := s.ListPDBs("prod"); len(pdbs) != 1 || pdbs[0].Name != "web-pdb" {
		t.Fatalf("ListPDBs = %+v", pdbs)
	}
	if len(s.ListPods("other")) != 0 {
		t.Fatal("ListPods leaked across namespaces")
	}
}

func setupRS(t *testing.T, replicas int) *Store {
	t.Helper()
	s := NewStore()
	s.PutReplicaSet(ReplicaSet{
		Namespace: "prod", Name: "web-r1", Replicas: replicas,
		TemplateLabels: map[string]string{"app": "web"}, Revision: 1,
	})
	return s
}

func TestReplicaSetScaleUpIdempotent(t *testing.T) {
	s := setupRS(t, 3)
	if err := ReconcileReplicaSet(s, "prod", "web-r1"); err != nil {
		t.Fatal(err)
	}
	pods := s.ListPods("prod")
	want := []string{"web-r1-1", "web-r1-2", "web-r1-3"}
	got := podNames(pods)
	if fmt.Sprint(got) != fmt.Sprint(want) {
		t.Fatalf("pods = %v, want %v", got, want)
	}
	for _, p := range pods {
		if p.OwnerName != "web-r1" || p.Labels["app"] != "web" || p.Revision != 1 || p.Ready {
			t.Fatalf("bad created pod %+v", p)
		}
		// Mutating a returned label map must not corrupt the store copy
		// is not required; just ensure labels were copied from template.
	}
	// Idempotent: second reconcile changes nothing.
	if err := ReconcileReplicaSet(s, "prod", "web-r1"); err != nil {
		t.Fatal(err)
	}
	if got := podNames(s.ListPods("prod")); fmt.Sprint(got) != fmt.Sprint(want) {
		t.Fatalf("after 2nd reconcile pods = %v, want %v", got, want)
	}
}

func TestReplicaSetScaleDownDeletesNewestNames(t *testing.T) {
	s := setupRS(t, 3)
	if err := ReconcileReplicaSet(s, "prod", "web-r1"); err != nil {
		t.Fatal(err)
	}
	rs, _ := s.GetReplicaSet("prod", "web-r1")
	rs.Replicas = 1
	s.PutReplicaSet(rs)
	if err := ReconcileReplicaSet(s, "prod", "web-r1"); err != nil {
		t.Fatal(err)
	}
	if got := podNames(s.ListPods("prod")); fmt.Sprint(got) != "[web-r1-1]" {
		t.Fatalf("scale-down left %v, want [web-r1-1]", got)
	}
	// Scaling back up must not reuse names of deleted pods (seq moves on)
	// and must be idempotent thereafter.
	rs.Replicas = 2
	s.PutReplicaSet(rs)
	if err := ReconcileReplicaSet(s, "prod", "web-r1"); err != nil {
		t.Fatal(err)
	}
	if got := podNames(s.ListPods("prod")); fmt.Sprint(got) != "[web-r1-1 web-r1-4]" {
		t.Fatalf("scale-up again = %v, want [web-r1-1 web-r1-4]", got)
	}
}

func TestReplicaSetMissingError(t *testing.T) {
	mustErr(t, ReconcileReplicaSet(NewStore(), "prod", "nope"), "missing RS")
}

func TestQueueDedupAndFIFO(t *testing.T) {
	q := NewQueue()
	q.Add("a")
	q.Add("a") // dedup
	q.Add("b")
	if q.Len() != 2 {
		t.Fatalf("Len = %d, want 2 (dedup)", q.Len())
	}
	item, ok := q.Get()
	if !ok || item != "a" {
		t.Fatalf("first Get = %q,%v want a,true (FIFO)", item, ok)
	}
	if q.Len() != 1 {
		t.Fatalf("Len after Get = %d, want 1 (processing excluded)", q.Len())
	}
	// Dedup across processing: re-Add while processing is a no-op.
	q.Add("a")
	if q.Len() != 1 {
		t.Fatalf("Len after re-Add processing = %d, want 1", q.Len())
	}
	q.Done("a")
	q.Add("a") // now re-addable, goes behind b
	if q.Len() != 2 {
		t.Fatalf("Len after Done+Add = %d, want 2", q.Len())
	}
	for _, want := range []string{"b", "a"} {
		item, ok = q.Get()
		if !ok || item != want {
			t.Fatalf("Get = %q,%v want %s,true", item, ok, want)
		}
		q.Done(item)
	}
	if _, ok := q.Get(); ok {
		t.Fatal("Get on empty queue succeeded")
	}
}

func TestQueueRateLimitedWithFakeClock(t *testing.T) {
	cur := time.Unix(1_700_000_000, 0)
	q := NewQueue()
	q.NowFunc = func() time.Time { return cur }

	q.AddRateLimited("x") // 5ms * 2^0
	if q.NumFailures("x") != 1 {
		t.Fatalf("NumFailures = %d, want 1", q.NumFailures("x"))
	}
	if _, ok := q.Get(); ok {
		t.Fatal("rate-limited item Get-able before delay")
	}
	cur = cur.Add(4 * time.Millisecond)
	if _, ok := q.Get(); ok {
		t.Fatal("rate-limited item Get-able at +4ms")
	}
	cur = cur.Add(1 * time.Millisecond) // +5ms total
	item, ok := q.Get()
	if !ok || item != "x" {
		t.Fatalf("Get at +5ms = %q,%v want x,true", item, ok)
	}
	q.Done("x")

	q.AddRateLimited("x") // 5ms * 2^1 = 10ms
	if q.NumFailures("x") != 2 {
		t.Fatalf("NumFailures = %d, want 2", q.NumFailures("x"))
	}
	cur = cur.Add(9 * time.Millisecond)
	if _, ok := q.Get(); ok {
		t.Fatal("second backoff Get-able at +9ms")
	}
	cur = cur.Add(1 * time.Millisecond)
	if item, ok = q.Get(); !ok || item != "x" {
		t.Fatalf("Get at +10ms = %q,%v", item, ok)
	}
	q.Done("x")
	q.Forget("x")
	if q.NumFailures("x") != 0 {
		t.Fatalf("After Forget NumFailures = %d, want 0", q.NumFailures("x"))
	}
	q.Forget("absent") // no-op, must not panic
}

func TestQueueRateLimitedTwiceGrowsFailures(t *testing.T) {
	cur := time.Unix(1_700_000_000, 0)
	q := NewQueue()
	q.NowFunc = func() time.Time { return cur }
	q.AddRateLimited("y")
	q.AddRateLimited("y")
	if q.NumFailures("y") != 2 {
		t.Fatalf("NumFailures = %d, want 2", q.NumFailures("y"))
	}
	if q.Len() != 1 {
		t.Fatalf("Len = %d, want 1 (still deduped)", q.Len())
	}
	// Second call reschedules: ready at +10ms, not +5ms.
	cur = cur.Add(5 * time.Millisecond)
	if _, ok := q.Get(); ok {
		t.Fatal("Get-able at +5ms after second AddRateLimited")
	}
	cur = cur.Add(5 * time.Millisecond)
	if _, ok := q.Get(); !ok {
		t.Fatal("not Get-able at +10ms")
	}
}

func markAllReady(t *testing.T, s *Store, pods []Pod) {
	t.Helper()
	for _, p := range pods {
		s.UpdatePodReady(p.Namespace, p.Name, true)
	}
}

// runRollout drives RolloutDeployment to completion, asserting the
// surge ceiling and availability floor at every step. Pods are marked
// Ready after each step, mimicking readiness probes passing.
func runRollout(t *testing.T, s *Store, dep Deployment, maxSurge, maxUnavailable int) {
	t.Helper()
	for i := 0; i < 50; i++ {
		if err := RolloutDeployment(s, dep.Namespace, dep.Name); err != nil {
			t.Fatal(err)
		}
		pods := DeploymentPods(s, dep)
		if len(pods) > dep.Replicas+maxSurge {
			t.Fatalf("step %d: total pods %d exceeds ceiling %d", i, len(pods), dep.Replicas+maxSurge)
		}
		ready := 0
		for _, p := range pods {
			if p.Ready {
				ready++
			}
		}
		floor := dep.Replicas - maxUnavailable
		if floor < 0 {
			floor = 0
		}
		if ready < floor {
			t.Fatalf("step %d: ready %d below floor %d (pods=%v)", i, ready, floor, podNames(pods))
		}
		markAllReady(t, s, pods)
		if IsRolloutComplete(s, dep) {
			return
		}
	}
	t.Fatal("rollout did not complete in 50 steps")
}

func setupRollout(t *testing.T, surge, unavailable int) (*Store, Deployment) {
	t.Helper()
	s := NewStore()
	s.PutReplicaSet(ReplicaSet{
		Namespace: "prod", Name: "web-r1", Replicas: 3,
		TemplateLabels: map[string]string{"app": "web", "rev": "1"}, Revision: 1,
	})
	if err := ReconcileReplicaSet(s, "prod", "web-r1"); err != nil {
		t.Fatal(err)
	}
	markAllReady(t, s, s.ListPods("prod"))
	dep := Deployment{
		Namespace: "prod", Name: "web", Replicas: 3,
		MaxSurge: surge, MaxUnavailable: unavailable, Revision: 2,
		SelectorLabels: map[string]string{"app": "web", "rev": "2"},
	}
	s.PutDeployment(dep)
	return s, dep
}

func TestRolloutInvariantsAndCompletion(t *testing.T) {
	s, dep := setupRollout(t, 1, 1)
	runRollout(t, s, dep, 1, 1)
	if !IsRolloutComplete(s, dep) {
		t.Fatal("IsRolloutComplete = false after runRollout")
	}
	old, _ := s.GetReplicaSet("prod", "web-r1")
	nw, ok := s.GetReplicaSet("prod", "web-r2")
	if !ok || old.Replicas != 0 || nw.Replicas != 3 {
		t.Fatalf("old=%+v new=%+v ok=%v", old, nw, ok)
	}
	pods := DeploymentPods(s, dep)
	if len(pods) != 3 {
		t.Fatalf("final pods = %v, want 3 new pods", podNames(pods))
	}
	for _, p := range pods {
		if p.OwnerName != "web-r2" || p.Revision != 2 || !p.Ready || p.Labels["rev"] != "2" {
			t.Fatalf("final pod %+v not a ready r2 pod", p)
		}
	}
	// Extra rollout step on a complete deployment is a no-op.
	before := podNames(DeploymentPods(s, dep))
	if err := RolloutDeployment(s, "prod", "web"); err != nil {
		t.Fatal(err)
	}
	if after := podNames(DeploymentPods(s, dep)); fmt.Sprint(after) != fmt.Sprint(before) {
		t.Fatalf("complete rollout changed pods %v -> %v", before, after)
	}
}

func TestRolloutZeroSurgeZeroUnavailableDefaults(t *testing.T) {
	s, dep := setupRollout(t, 0, 0) // defaults: surge=1, unavailable=0
	runRollout(t, s, dep, 1, 0)
	if !IsRolloutComplete(s, dep) {
		t.Fatal("defaulted rollout did not complete")
	}
}

func TestRolloutMissingDeploymentError(t *testing.T) {
	mustErr(t, RolloutDeployment(NewStore(), "prod", "nope"), "missing deployment")
}

func TestPDBEviction(t *testing.T) {
	s := NewStore()
	sel := map[string]string{"app": "web"}
	for _, n := range []string{"p1", "p2", "p3"} {
		if err := s.CreatePod(Pod{Namespace: "prod", Name: n, Labels: sel, Ready: true}); err != nil {
			t.Fatal(err)
		}
	}
	if err := s.CreatePod(Pod{Namespace: "prod", Name: "other", Labels: map[string]string{"app": "db"}, Ready: true}); err != nil {
		t.Fatal(err)
	}
	pdb := PodDisruptionBudget{Namespace: "prod", Name: "web-pdb", MinAvailable: 2, SelectorLabels: sel}
	s.PutPDB(pdb)

	// 3 healthy, minAvailable 2: evict one -> 2 remain, allowed.
	if err := EvictPod(s, pdb, "prod", "p1"); err != nil {
		t.Fatalf("evict p1 blocked: %v", err)
	}
	// Now 2 healthy: evicting another would drop below 2, blocked.
	p2, _ := s.GetPod("prod", "p2")
	if CanEvictPod(s, pdb, p2) {
		t.Fatal("CanEvictPod(p2) = true with 2 healthy/minAvailable 2")
	}
	mustErr(t, EvictPod(s, pdb, "prod", "p2"), "evict below minAvailable")
	if _, ok := s.GetPod("prod", "p2"); !ok {
		t.Fatal("blocked eviction deleted p2")
	}
	// Non-matching pod is not governed by this PDB.
	other, _ := s.GetPod("prod", "other")
	if !CanEvictPod(s, pdb, other) {
		t.Fatal("CanEvictPod(non-matching) = false")
	}
	if err := EvictPod(s, pdb, "prod", "other"); err != nil {
		t.Fatalf("evict non-matching blocked: %v", err)
	}
	// Missing pod errors.
	mustErr(t, EvictPod(s, pdb, "prod", "ghost"), "evict missing pod")
}

func TestAllContainersReady(t *testing.T) {
	if AllContainersReady(nil) {
		t.Fatal("empty statuses ready")
	}
	if !AllContainersReady([]ContainerStatus{{Name: "a", Ready: true}, {Name: "b", Ready: true}}) {
		t.Fatal("all ready reported not ready")
	}
	if AllContainersReady([]ContainerStatus{{Name: "a", Ready: true}, {Name: "b", Ready: false}}) {
		t.Fatal("one unready reported ready")
	}
}

func BenchmarkReconcileReplicaSet(b *testing.B) {
	s := NewStore()
	s.PutReplicaSet(ReplicaSet{
		Namespace: "prod", Name: "web-r1", Replicas: 3,
		TemplateLabels: map[string]string{"app": "web"}, Revision: 1,
	})
	if err := ReconcileReplicaSet(s, "prod", "web-r1"); err != nil {
		b.Fatal(err)
	}
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		if err := ReconcileReplicaSet(s, "prod", "web-r1"); err != nil {
			b.Fatal(err)
		}
	}
}

func BenchmarkQueueAddGet(b *testing.B) {
	q := NewQueue()
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		q.Add("prod/web")
		item, ok := q.Get()
		if !ok {
			b.Fatal("Get not ready")
		}
		q.Done(item)
		q.Forget(item)
	}
}
