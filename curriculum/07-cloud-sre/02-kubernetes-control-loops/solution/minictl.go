package minictl

import (
	"errors"
	"fmt"
	"sort"
	"strings"
	"sync"
	"time"
)

// ErrNotImplemented is returned by unimplemented starter methods.
var ErrNotImplemented = errors.New("TODO: not implemented")

// Pod is one workload instance. OwnerName is the ReplicaSet name that owns
// it ("" = unowned). Ready is the aggregate readiness the controllers use;
// see AllContainersReady for deriving it from per-container statuses.
type Pod struct {
	Namespace string
	Name      string
	Labels    map[string]string
	OwnerName string
	Ready     bool
	Revision  int
}

// ReplicaSet owns pods matching TemplateLabels and keeps Replicas of them.
type ReplicaSet struct {
	Namespace      string
	Name           string
	Replicas       int
	Labels         map[string]string
	TemplateLabels map[string]string
	Revision       int
}

// Deployment is a rolling-update controller over ReplicaSets named
// "<name>-r<revision>".
type Deployment struct {
	Namespace      string
	Name           string
	Replicas       int
	MaxSurge       int
	MaxUnavailable int
	Revision       int
	SelectorLabels map[string]string
}

// PodDisruptionBudget limits voluntary evictions of selected ready pods.
type PodDisruptionBudget struct {
	Namespace      string
	Name           string
	MinAvailable   int
	SelectorLabels map[string]string
}

// ContainerStatus is one container's probe result.
type ContainerStatus struct {
	Name         string
	Ready        bool
	RestartCount int
}

// AllContainersReady reports whether statuses is non-empty and every
// container is Ready. An empty list is never ready.
func AllContainersReady(statuses []ContainerStatus) bool {
	if len(statuses) == 0 {
		return false
	}
	for _, s := range statuses {
		if !s.Ready {
			return false
		}
	}
	return true
}

func copyLabels(in map[string]string) map[string]string {
	if in == nil {
		return nil
	}
	out := make(map[string]string, len(in))
	for k, v := range in {
		out[k] = v
	}
	return out
}

func podKey(ns, name string) string { return ns + "/" + name }

func clampNonNeg(v int) int {
	if v < 0 {
		return 0
	}
	return v
}

// matchesSelector reports whether labels is a superset of selector.
// An empty selector matches everything.
func matchesSelector(labels, selector map[string]string) bool {
	for k, v := range selector {
		if labels[k] != v {
			return false
		}
	}
	return true
}

// Store is a mutex-guarded in-memory API store keyed "namespace/name".
type Store struct {
	mu          sync.Mutex
	pods        map[string]Pod
	replicaSets map[string]ReplicaSet
	deployments map[string]Deployment
	pdbs        map[string]PodDisruptionBudget
	nextPodSeq  map[string]int
}

// NewStore returns an empty store.
func NewStore() *Store {
	return &Store{
		pods:        make(map[string]Pod),
		replicaSets: make(map[string]ReplicaSet),
		deployments: make(map[string]Deployment),
		pdbs:        make(map[string]PodDisruptionBudget),
		nextPodSeq:  make(map[string]int),
	}
}

// CreatePod inserts p, or returns an error if namespace/name exists
// (or the name is empty).
func (s *Store) CreatePod(p Pod) error {
	if p.Name == "" {
		return errors.New("pod name is empty")
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	key := podKey(p.Namespace, p.Name)
	if _, ok := s.pods[key]; ok {
		return fmt.Errorf("pod %s already exists", key)
	}
	p.Labels = copyLabels(p.Labels)
	s.pods[key] = p
	return nil
}

// GetPod returns a copy of the pod, if present.
func (s *Store) GetPod(ns, name string) (Pod, bool) {
	s.mu.Lock()
	defer s.mu.Unlock()
	p, ok := s.pods[podKey(ns, name)]
	if !ok {
		return Pod{}, false
	}
	p.Labels = copyLabels(p.Labels)
	return p, true
}

// DeletePod removes the pod, reporting whether it existed.
func (s *Store) DeletePod(ns, name string) bool {
	s.mu.Lock()
	defer s.mu.Unlock()
	key := podKey(ns, name)
	if _, ok := s.pods[key]; !ok {
		return false
	}
	delete(s.pods, key)
	return true
}

// ListPods returns pods in ns (all namespaces if ns=="") sorted by name.
func (s *Store) ListPods(ns string) []Pod {
	s.mu.Lock()
	defer s.mu.Unlock()
	out := []Pod{}
	for _, p := range s.pods {
		if ns != "" && p.Namespace != ns {
			continue
		}
		p.Labels = copyLabels(p.Labels)
		out = append(out, p)
	}
	sort.Slice(out, func(i, j int) bool {
		if out[i].Name != out[j].Name {
			return out[i].Name < out[j].Name
		}
		return out[i].Namespace < out[j].Namespace
	})
	return out
}

// PutReplicaSet inserts or replaces a ReplicaSet.
func (s *Store) PutReplicaSet(rs ReplicaSet) {
	s.mu.Lock()
	defer s.mu.Unlock()
	rs.Labels = copyLabels(rs.Labels)
	rs.TemplateLabels = copyLabels(rs.TemplateLabels)
	s.replicaSets[podKey(rs.Namespace, rs.Name)] = rs
}

// GetReplicaSet returns a copy of the ReplicaSet, if present.
func (s *Store) GetReplicaSet(ns, name string) (ReplicaSet, bool) {
	s.mu.Lock()
	defer s.mu.Unlock()
	rs, ok := s.replicaSets[podKey(ns, name)]
	if !ok {
		return ReplicaSet{}, false
	}
	rs.Labels = copyLabels(rs.Labels)
	rs.TemplateLabels = copyLabels(rs.TemplateLabels)
	return rs, true
}

// ListReplicaSets returns ReplicaSets in ns (all if ns=="") sorted by name.
func (s *Store) ListReplicaSets(ns string) []ReplicaSet {
	s.mu.Lock()
	defer s.mu.Unlock()
	out := []ReplicaSet{}
	for _, rs := range s.replicaSets {
		if ns != "" && rs.Namespace != ns {
			continue
		}
		rs.Labels = copyLabels(rs.Labels)
		rs.TemplateLabels = copyLabels(rs.TemplateLabels)
		out = append(out, rs)
	}
	sort.Slice(out, func(i, j int) bool {
		if out[i].Name != out[j].Name {
			return out[i].Name < out[j].Name
		}
		return out[i].Namespace < out[j].Namespace
	})
	return out
}

// PutDeployment inserts or replaces a Deployment.
func (s *Store) PutDeployment(d Deployment) {
	s.mu.Lock()
	defer s.mu.Unlock()
	d.SelectorLabels = copyLabels(d.SelectorLabels)
	s.deployments[podKey(d.Namespace, d.Name)] = d
}

// GetDeployment returns a copy of the Deployment, if present.
func (s *Store) GetDeployment(ns, name string) (Deployment, bool) {
	s.mu.Lock()
	defer s.mu.Unlock()
	d, ok := s.deployments[podKey(ns, name)]
	if !ok {
		return Deployment{}, false
	}
	d.SelectorLabels = copyLabels(d.SelectorLabels)
	return d, true
}

// PutPDB inserts or replaces a PodDisruptionBudget.
func (s *Store) PutPDB(p PodDisruptionBudget) {
	s.mu.Lock()
	defer s.mu.Unlock()
	p.SelectorLabels = copyLabels(p.SelectorLabels)
	s.pdbs[podKey(p.Namespace, p.Name)] = p
}

// ListPDBs returns PDBs in ns (all if ns=="") sorted by name.
func (s *Store) ListPDBs(ns string) []PodDisruptionBudget {
	s.mu.Lock()
	defer s.mu.Unlock()
	out := []PodDisruptionBudget{}
	for _, p := range s.pdbs {
		if ns != "" && p.Namespace != ns {
			continue
		}
		p.SelectorLabels = copyLabels(p.SelectorLabels)
		out = append(out, p)
	}
	sort.Slice(out, func(i, j int) bool {
		if out[i].Name != out[j].Name {
			return out[i].Name < out[j].Name
		}
		return out[i].Namespace < out[j].Namespace
	})
	return out
}

// UpdatePodReady sets a pod's Ready flag, reporting whether it exists.
func (s *Store) UpdatePodReady(ns, name string, ready bool) bool {
	s.mu.Lock()
	defer s.mu.Unlock()
	key := podKey(ns, name)
	p, ok := s.pods[key]
	if !ok {
		return false
	}
	p.Ready = ready
	s.pods[key] = p
	return true
}

// Queue is a deduplicating, rate-limited workqueue.
//
// Items are strings ("namespace/name"). An item lives in at most one
// place: queued (waiting for readyAt, or ready) or processing. Add is a
// no-op (dedup) while the item is queued or processing; after Done the
// item may be added again. Get is non-blocking: it pops the earliest
// enqueued item whose readyAt <= NowFunc, or returns ("", false).
type Queue struct {
	mu         sync.Mutex
	NowFunc    func() time.Time
	readyAt    map[string]time.Time
	seq        map[string]int64
	counter    int64
	processing map[string]bool
	failures   map[string]int
	pending    map[string]time.Time // rate-limited requeue scheduled while processing
}

// NewQueue returns an empty Queue whose clock is time.Now.
func NewQueue() *Queue {
	return &Queue{
		NowFunc:    time.Now,
		readyAt:    make(map[string]time.Time),
		seq:        make(map[string]int64),
		processing: make(map[string]bool),
		failures:   make(map[string]int),
		pending:    make(map[string]time.Time),
	}
}

func (q *Queue) nowLocked() time.Time {
	if q.NowFunc != nil {
		return q.NowFunc()
	}
	return time.Now()
}

func (q *Queue) enqueueLocked(item string, at time.Time) {
	if _, ok := q.readyAt[item]; !ok {
		q.counter++
		q.seq[item] = q.counter
	}
	q.readyAt[item] = at
}

// Add queues item for immediate processing, unless it is already queued
// or processing (dedup across both sets).
func (q *Queue) Add(item string) {
	q.mu.Lock()
	defer q.mu.Unlock()
	if q.processing[item] {
		return
	}
	if _, ok := q.readyAt[item]; ok {
		return
	}
	if _, ok := q.pending[item]; ok {
		return
	}
	q.enqueueLocked(item, q.nowLocked())
}

// AddRateLimited queues item after an exponential backoff
// 5ms * 2^failures (failures is the count before this call; the exponent
// is capped at 10) and increments the failure count. If the item is
// already queued its readyAt is rescheduled to the new (later) time; if
// it is processing, the requeue is scheduled and takes effect on Done.
func (q *Queue) AddRateLimited(item string) {
	q.mu.Lock()
	defer q.mu.Unlock()
	f := q.failures[item]
	exp := f
	if exp > 10 {
		exp = 10
	}
	delay := 5 * time.Millisecond << uint(exp)
	q.failures[item] = f + 1
	at := q.nowLocked().Add(delay)
	if q.processing[item] {
		q.pending[item] = at
		return
	}
	q.enqueueLocked(item, at)
}

// Get pops the earliest-enqueued item whose readyAt has passed and marks
// it processing. It is non-blocking: ("", false) if nothing is ready,
// even if items are still waiting out a backoff.
func (q *Queue) Get() (string, bool) {
	q.mu.Lock()
	defer q.mu.Unlock()
	now := q.nowLocked()
	best := ""
	var bestSeq int64
	found := false
	for item, at := range q.readyAt {
		if at.After(now) {
			continue
		}
		if !found || q.seq[item] < bestSeq {
			best, bestSeq, found = item, q.seq[item], true
		}
	}
	if !found {
		return "", false
	}
	delete(q.readyAt, best)
	delete(q.seq, best)
	q.processing[best] = true
	return best, true
}

// Done moves item out of the processing set so it can be added again.
// If a rate-limited requeue was scheduled while processing, the item
// becomes queued for that readyAt time.
func (q *Queue) Done(item string) {
	q.mu.Lock()
	defer q.mu.Unlock()
	delete(q.processing, item)
	if at, ok := q.pending[item]; ok {
		delete(q.pending, item)
		q.enqueueLocked(item, at)
	}
}

// Forget resets item's failure count to 0 and clears any backoff wait
// (a queued item becomes ready immediately). It does NOT remove the
// item from the processing set — call Done for that. Forgetting an
// absent item is a no-op.
func (q *Queue) Forget(item string) {
	q.mu.Lock()
	defer q.mu.Unlock()
	delete(q.failures, item)
	if at, ok := q.readyAt[item]; ok && at.After(q.nowLocked()) {
		q.readyAt[item] = q.nowLocked()
	}
	delete(q.pending, item)
}

// Len returns the number of queued items (ready or waiting), excluding
// processing items.
func (q *Queue) Len() int {
	q.mu.Lock()
	defer q.mu.Unlock()
	return len(q.readyAt)
}

// NumFailures returns how many times AddRateLimited has been called for
// item since the last Forget.
func (q *Queue) NumFailures(item string) int {
	q.mu.Lock()
	defer q.mu.Unlock()
	return q.failures[item]
}

// ReconcileReplicaSet drives actual pods toward rs.Replicas: it creates
// missing pods (named "<rs>-<seq>", seq from a per-ReplicaSet counter
// starting at 1 and skipping existing names, Labels = TemplateLabels,
// Revision = rs.Revision, Ready = false) and deletes extras, highest
// pod names first. It is idempotent. A missing ReplicaSet is an error.
func ReconcileReplicaSet(store *Store, namespace, name string) error {
	if store == nil {
		return errors.New("nil store")
	}
	store.mu.Lock()
	defer store.mu.Unlock()
	key := podKey(namespace, name)
	rs, ok := store.replicaSets[key]
	if !ok {
		return fmt.Errorf("replicaset %s/%s not found", namespace, name)
	}
	desired := clampNonNeg(rs.Replicas)

	owned := []Pod{}
	for _, p := range store.pods {
		if p.Namespace == namespace && p.OwnerName == name {
			owned = append(owned, p)
		}
	}
	sort.Slice(owned, func(i, j int) bool { return owned[i].Name < owned[j].Name })

	if len(owned) < desired {
		seq := store.nextPodSeq[key]
		for len(owned) < desired {
			seq++
			podName := fmt.Sprintf("%s-%d", name, seq)
			pk := podKey(namespace, podName)
			if _, exists := store.pods[pk]; exists {
				continue
			}
			store.pods[pk] = Pod{
				Namespace: namespace,
				Name:      podName,
				Labels:    copyLabels(rs.TemplateLabels),
				OwnerName: name,
				Ready:     false,
				Revision:  rs.Revision,
			}
			owned = append(owned, store.pods[pk])
		}
		store.nextPodSeq[key] = seq
	} else if len(owned) > desired {
		excess := len(owned) - desired
		for i := 0; i < excess; i++ {
			victim := owned[len(owned)-1-i]
			delete(store.pods, podKey(namespace, victim.Name))
		}
	}
	return nil
}

func deploymentRSName(dep Deployment) string {
	return fmt.Sprintf("%s-r%d", dep.Name, dep.Revision)
}

func isDeploymentRS(dep Deployment, rsName string) bool {
	return strings.HasPrefix(rsName, dep.Name+"-r")
}

// DeploymentPods returns every pod owned by any of the Deployment's
// ReplicaSets ("<dep>-r*" in the Deployment's namespace), sorted by name.
func DeploymentPods(store *Store, dep Deployment) []Pod {
	if store == nil {
		return nil
	}
	owners := map[string]bool{}
	for _, rs := range store.ListReplicaSets(dep.Namespace) {
		if isDeploymentRS(dep, rs.Name) {
			owners[rs.Name] = true
		}
	}
	out := []Pod{}
	for _, p := range store.ListPods(dep.Namespace) {
		if owners[p.OwnerName] {
			out = append(out, p)
		}
	}
	return out
}

// IsRolloutComplete reports whether the new ReplicaSet equals the
// desired replica count and every old ReplicaSet is at 0.
func IsRolloutComplete(store *Store, dep Deployment) bool {
	if store == nil {
		return false
	}
	newName := deploymentRSName(dep)
	rs, ok := store.GetReplicaSet(dep.Namespace, newName)
	if !ok {
		return false
	}
	if rs.Replicas != clampNonNeg(dep.Replicas) {
		return false
	}
	for _, other := range store.ListReplicaSets(dep.Namespace) {
		if other.Name == newName || !isDeploymentRS(dep, other.Name) {
			continue
		}
		if other.Replicas != 0 {
			return false
		}
	}
	return true
}

// RolloutDeployment performs ONE reconcile step of a rolling update.
//
// The new ReplicaSet "<dep>-r<revision>" is created at 0 replicas if
// missing (TemplateLabels = SelectorLabels). MaxSurge/MaxUnavailable of
// 0/0 default to surge=1, unavailable=0 so progress is always possible;
// negatives clamp to 0. The surge ceiling is dep.Replicas+MaxSurge total
// pods across all of the Deployment's ReplicaSets; the availability
// floor is dep.Replicas-MaxUnavailable ready pods. The step first scales
// the new ReplicaSet up into the surge headroom, then scales old
// ReplicaSets down one pod at a time only while the ready count after
// removing that pod (the highest-named pod of that ReplicaSet, per
// ReconcileReplicaSet) stays >= floor. Scaling is done by adjusting the
// ReplicaSet's Replicas field and reconciling that ReplicaSet. Missing
// Deployment is an error. Repeat (marking new pods Ready between steps)
// until IsRolloutComplete.
func RolloutDeployment(store *Store, namespace, name string) error {
	if store == nil {
		return errors.New("nil store")
	}
	dep, ok := store.GetDeployment(namespace, name)
	if !ok {
		return fmt.Errorf("deployment %s/%s not found", namespace, name)
	}
	desired := clampNonNeg(dep.Replicas)
	surge := clampNonNeg(dep.MaxSurge)
	unavailable := clampNonNeg(dep.MaxUnavailable)
	if surge == 0 && unavailable == 0 {
		surge = 1
		unavailable = 0
	}
	ceiling := desired + surge
	floor := desired - unavailable
	if floor < 0 {
		floor = 0
	}

	newName := deploymentRSName(dep)
	if _, ok := store.GetReplicaSet(namespace, newName); !ok {
		store.PutReplicaSet(ReplicaSet{
			Namespace:      namespace,
			Name:           newName,
			Replicas:       0,
			Labels:         copyLabels(dep.SelectorLabels),
			TemplateLabels: copyLabels(dep.SelectorLabels),
			Revision:       dep.Revision,
		})
	}

	// Scale the new ReplicaSet up into the surge headroom (or down to
	// desired if it somehow overshot).
	if newRS, ok := store.GetReplicaSet(namespace, newName); ok {
		target := newRS.Replicas
		if target < desired {
			headroom := ceiling - len(DeploymentPods(store, dep))
			if headroom < 0 {
				headroom = 0
			}
			target = newRS.Replicas + headroom
			if target > desired {
				target = desired
			}
		} else if target > desired {
			target = desired
		}
		if target != newRS.Replicas {
			newRS.Replicas = target
			store.PutReplicaSet(newRS)
			if err := ReconcileReplicaSet(store, namespace, newName); err != nil {
				return err
			}
		}
	}

	// Scale old ReplicaSets down while the availability floor holds.
	for {
		changed := false
		for _, old := range store.ListReplicaSets(namespace) {
			if old.Name == newName || !isDeploymentRS(dep, old.Name) {
				continue
			}
			cur, ok := store.GetReplicaSet(namespace, old.Name)
			if !ok {
				continue
			}
			for cur.Replicas > 0 {
				pods := DeploymentPods(store, dep)
				ready := 0
				victimReady := false
				victimFound := false
				for _, p := range pods {
					if p.Ready {
						ready++
					}
				}
				// Highest-named pod of this ReplicaSet is the victim.
				victimName := ""
				for _, p := range pods {
					if p.OwnerName == cur.Name && p.Name > victimName {
						victimName = p.Name
						victimReady = p.Ready
						victimFound = true
					}
				}
				readyAfter := ready
				if victimFound && victimReady {
					readyAfter--
				}
				if readyAfter < floor {
					break
				}
				cur.Replicas--
				store.PutReplicaSet(cur)
				if err := ReconcileReplicaSet(store, namespace, cur.Name); err != nil {
					return err
				}
				changed = true
			}
		}
		if !changed {
			break
		}
	}
	return nil
}

// CanEvictPod reports whether voluntarily evicting pod respects pdb.
// A pod in another namespace, or not matching pdb's selector, is not
// governed and may be evicted (true). Otherwise, with healthy = ready
// pods in pdb.Namespace matching the selector, eviction is allowed iff
// healthy-1 >= pdb.MinAvailable.
func CanEvictPod(store *Store, pdb PodDisruptionBudget, pod Pod) bool {
	if store == nil {
		return false
	}
	if pod.Namespace != pdb.Namespace {
		return true
	}
	if !matchesSelector(pod.Labels, pdb.SelectorLabels) {
		return true
	}
	healthy := 0
	for _, p := range store.ListPods(pdb.Namespace) {
		if p.Ready && matchesSelector(p.Labels, pdb.SelectorLabels) {
			healthy++
		}
	}
	return healthy-1 >= pdb.MinAvailable
}

// EvictPod deletes the named pod iff CanEvictPod allows it. A missing
// pod or a PDB-blocked eviction is an error.
func EvictPod(store *Store, pdb PodDisruptionBudget, namespace, name string) error {
	if store == nil {
		return errors.New("nil store")
	}
	pod, ok := store.GetPod(namespace, name)
	if !ok {
		return fmt.Errorf("pod %s/%s not found", namespace, name)
	}
	if !CanEvictPod(store, pdb, pod) {
		return fmt.Errorf("evicting pod %s/%s would violate PodDisruptionBudget %s/%s (minAvailable=%d)", namespace, name, pdb.Namespace, pdb.Name, pdb.MinAvailable)
	}
	store.DeletePod(namespace, name)
	return nil
}
