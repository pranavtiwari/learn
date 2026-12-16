package migrations

import (
	"errors"
	"fmt"
	"sync"
	"testing"
)

func TestFullExpandContractLifecycle(t *testing.T) {
	o := NewOrchestrator(nil, nil)

	for i := 0; i < 30; i++ {
		key := fmt.Sprintf("u-%02d", i)
		if _, err := o.WriteV1(key, fmt.Sprintf("First%02d Last%02d", i, i)); err != nil {
			t.Fatalf("WriteV1(%s) failed: %v", key, err)
		}
	}

	if err := o.Advance(PhaseExpand); err != nil {
		t.Fatalf("Advance(Expand): %v", err)
	}
	if err := o.Advance(PhaseDualWrite); err != nil {
		t.Fatalf("Advance(DualWrite): %v", err)
	}
	if _, err := o.WriteV2("u-30", "Grace", "Hopper"); err != nil {
		t.Fatalf("WriteV2 during DualWrite: %v", err)
	}
	if err := o.Advance(PhaseBackfill); err != nil {
		t.Fatalf("Advance(Backfill): %v", err)
	}

	for {
		prog, err := o.BackfillBatch(8)
		if err != nil {
			t.Fatalf("BackfillBatch: %v", err)
		}
		if prog.Done {
			break
		}
	}

	if err := o.Advance(PhaseShadowRead); err != nil {
		t.Fatalf("Advance(ShadowRead): %v", err)
	}
	for i := 0; i <= 30; i++ {
		key := fmt.Sprintf("u-%02d", i)
		u, ok, err := o.Read(key)
		if err != nil || !ok {
			t.Fatalf("Read(%s) during ShadowRead = (%+v, %v, %v)", key, u, ok, err)
		}
	}
	if stats := o.ShadowStats(); stats.Reads != 31 || stats.Mismatches != 0 {
		t.Fatalf("unexpected ShadowStats: %+v", stats)
	}

	if err := o.Advance(PhaseCutover); err != nil {
		t.Fatalf("Advance(Cutover): %v", err)
	}
	if err := o.Advance(PhaseContract); err != nil {
		t.Fatalf("Advance(Contract): %v", err)
	}

	if _, err := o.WriteV1("u-99", "Old Writer"); !errors.Is(err, ErrSchemaContracted) {
		t.Fatalf("expected ErrSchemaContracted on WriteV1 after Contract, got %v", err)
	}
	if _, err := o.WriteV2("u-31", "Alan", "Turing"); err != nil {
		t.Fatalf("WriteV2 after Contract failed: %v", err)
	}
	u, ok, err := o.Read("u-30")
	if err != nil || !ok || u.FirstName != "Grace" || u.LastName != "Hopper" {
		t.Fatalf("Read(u-30) after Contract = (%+v, %v, %v)", u, ok, err)
	}
}

func TestPhaseTransitionGuards(t *testing.T) {
	o := NewOrchestrator(nil, nil)
	if _, err := o.WriteV1("u1", "Ada Lovelace"); err != nil {
		t.Fatalf("WriteV1: %v", err)
	}

	// Cannot write v2 before DualWrite.
	if _, err := o.WriteV2("u2", "Bob", "Builder"); !errors.Is(err, ErrInvalidTransition) {
		t.Fatalf("expected ErrInvalidTransition on early WriteV2, got %v", err)
	}
	// Cannot skip phases.
	if err := o.Advance(PhaseDualWrite); !errors.Is(err, ErrInvalidTransition) {
		t.Fatalf("expected ErrInvalidTransition skipping Expand, got %v", err)
	}

	if err := o.Advance(PhaseExpand); err != nil {
		t.Fatalf("Advance(Expand): %v", err)
	}
	if err := o.Advance(PhaseDualWrite); err != nil {
		t.Fatalf("Advance(DualWrite): %v", err)
	}
	if err := o.Advance(PhaseBackfill); err != nil {
		t.Fatalf("Advance(Backfill): %v", err)
	}

	// Cannot advance to ShadowRead before backfill is done.
	if err := o.Advance(PhaseShadowRead); !errors.Is(err, ErrBackfillIncomplete) {
		t.Fatalf("expected ErrBackfillIncomplete, got %v", err)
	}

	for {
		p, err := o.BackfillBatch(10)
		if err != nil {
			t.Fatalf("BackfillBatch: %v", err)
		}
		if p.Done {
			break
		}
	}
	if err := o.Advance(PhaseShadowRead); err != nil {
		t.Fatalf("Advance(ShadowRead): %v", err)
	}
	if err := o.Advance(PhaseCutover); err != nil {
		t.Fatalf("Advance(Cutover): %v", err)
	}
	// Rollback from Cutover back to ShadowRead succeeds.
	if err := o.Rollback(PhaseShadowRead); err != nil {
		t.Fatalf("Rollback(ShadowRead) failed: %v", err)
	}
	if o.Phase() != PhaseShadowRead {
		t.Fatalf("expected PhaseShadowRead after rollback, got %v", o.Phase())
	}

	if err := o.Advance(PhaseCutover); err != nil {
		t.Fatalf("Advance(Cutover): %v", err)
	}
	if err := o.Advance(PhaseContract); err != nil {
		t.Fatalf("Advance(Contract): %v", err)
	}
	if err := o.Rollback(PhaseCutover); !errors.Is(err, ErrSchemaContracted) {
		t.Fatalf("expected ErrSchemaContracted on Rollback after Contract, got %v", err)
	}
}

func TestBackfillResumableAndIdempotent(t *testing.T) {
	o := NewOrchestrator(nil, nil)
	for i := 0; i < 25; i++ {
		if _, err := o.WriteV1(fmt.Sprintf("k-%02d", i), fmt.Sprintf("First%d Last%d", i, i)); err != nil {
			t.Fatalf("WriteV1: %v", err)
		}
	}
	if err := o.Advance(PhaseExpand); err != nil {
		t.Fatalf("Advance(Expand): %v", err)
	}
	if err := o.Advance(PhaseDualWrite); err != nil {
		t.Fatalf("Advance(DualWrite): %v", err)
	}
	if err := o.Advance(PhaseBackfill); err != nil {
		t.Fatalf("Advance(Backfill): %v", err)
	}

	batches := 0
	for {
		p, err := o.BackfillBatch(7)
		if err != nil {
			t.Fatalf("BackfillBatch: %v", err)
		}
		batches++
		if p.Done {
			if p.Processed != 25 {
				t.Fatalf("expected Processed=25, got %d", p.Processed)
			}
			break
		}
	}
	if batches != 4 {
		t.Fatalf("expected 4 batches for 25 rows with batchSize=7, got %d", batches)
	}

	// Idempotent extra call once done.
	p2, err := o.BackfillBatch(7)
	if err != nil || !p2.Done || p2.Processed != 25 {
		t.Fatalf("idempotent BackfillBatch failed: (%+v, %v)", p2, err)
	}

	diffs, err := o.VerifyParity()
	if err != nil || len(diffs) != 0 {
		t.Fatalf("expected zero diffs, got %v (err=%v)", diffs, err)
	}
}

func TestBackfillNeverClobbersNewerDualWrite(t *testing.T) {
	o := NewOrchestrator(nil, nil)
	if _, err := o.WriteV1("u1", "Ada Old"); err != nil {
		t.Fatalf("WriteV1: %v", err)
	}
	if err := o.Advance(PhaseExpand); err != nil {
		t.Fatalf("Advance(Expand): %v", err)
	}
	if err := o.Advance(PhaseDualWrite); err != nil {
		t.Fatalf("Advance(DualWrite): %v", err)
	}

	// Dual-write updates u1 with a higher version.
	if _, err := o.WriteV2("u1", "Ada", "Lovelace"); err != nil {
		t.Fatalf("WriteV2: %v", err)
	}
	if err := o.Advance(PhaseBackfill); err != nil {
		t.Fatalf("Advance(Backfill): %v", err)
	}

	p, err := o.BackfillBatch(10)
	if err != nil {
		t.Fatalf("BackfillBatch: %v", err)
	}
	if p.SkippedNewer != 1 {
		t.Fatalf("expected SkippedNewer=1, got %+v", p)
	}

	if err := o.Advance(PhaseShadowRead); err != nil {
		t.Fatalf("Advance(ShadowRead): %v", err)
	}
	if err := o.Advance(PhaseCutover); err != nil {
		t.Fatalf("Advance(Cutover): %v", err)
	}
	u, ok, err := o.Read("u1")
	if err != nil || !ok || u.FirstName != "Ada" || u.LastName != "Lovelace" {
		t.Fatalf("backfill clobbered newer dual-write: got (%+v, %v, %v)", u, ok, err)
	}
}

func TestDeletesDuringDualWriteAndBackfill(t *testing.T) {
	o := NewOrchestrator(nil, nil)
	if _, err := o.WriteV1("d1", "Delete BeforeBackfill"); err != nil {
		t.Fatalf("WriteV1: %v", err)
	}
	if _, err := o.WriteV1("d2", "Delete DuringDualWrite"); err != nil {
		t.Fatalf("WriteV1: %v", err)
	}
	if _, err := o.WriteV1("keep", "Barbara Liskov"); err != nil {
		t.Fatalf("WriteV1: %v", err)
	}

	// Delete d1 before DualWrite starts.
	if _, err := o.DeleteV1("d1"); err != nil {
		t.Fatalf("DeleteV1: %v", err)
	}

	if err := o.Advance(PhaseExpand); err != nil {
		t.Fatalf("Advance(Expand): %v", err)
	}
	if err := o.Advance(PhaseDualWrite); err != nil {
		t.Fatalf("Advance(DualWrite): %v", err)
	}

	// Delete d2 via v2 during DualWrite.
	if _, err := o.DeleteV2("d2"); err != nil {
		t.Fatalf("DeleteV2: %v", err)
	}

	if err := o.Advance(PhaseBackfill); err != nil {
		t.Fatalf("Advance(Backfill): %v", err)
	}
	p, err := o.BackfillBatch(20)
	if err != nil || !p.Done {
		t.Fatalf("BackfillBatch failed: (%+v, %v)", p, err)
	}
	if p.Tombstoned < 1 {
		t.Fatalf("expected at least 1 tombstoned row in backfill, got %+v", p)
	}

	if err := o.Advance(PhaseShadowRead); err != nil {
		t.Fatalf("Advance(ShadowRead): %v", err)
	}
	if err := o.Advance(PhaseCutover); err != nil {
		t.Fatalf("Advance(Cutover): %v", err)
	}

	for _, deletedKey := range []string{"d1", "d2"} {
		if _, ok, err := o.Read(deletedKey); err != nil || ok {
			t.Fatalf("deleted key %s resurrected after cutover (ok=%v, err=%v)", deletedKey, ok, err)
		}
	}
	u, ok, err := o.Read("keep")
	if err != nil || !ok || u.FirstName != "Barbara" || u.LastName != "Liskov" {
		t.Fatalf("expected keep row intact, got (%+v, %v, %v)", u, ok, err)
	}
}

func TestShadowReadDetectsDriftAndBlocksCutover(t *testing.T) {
	o := NewOrchestrator(nil, nil)
	if _, err := o.WriteV1("u1", "Donald Knuth"); err != nil {
		t.Fatalf("WriteV1: %v", err)
	}
	if _, err := o.WriteV1("u2", "Leslie Lamport"); err != nil {
		t.Fatalf("WriteV1: %v", err)
	}

	if err := o.Advance(PhaseExpand); err != nil {
		t.Fatalf("Advance(Expand): %v", err)
	}
	if err := o.Advance(PhaseDualWrite); err != nil {
		t.Fatalf("Advance(DualWrite): %v", err)
	}
	if err := o.Advance(PhaseBackfill); err != nil {
		t.Fatalf("Advance(Backfill): %v", err)
	}
	if _, err := o.BackfillBatch(10); err != nil {
		t.Fatalf("BackfillBatch: %v", err)
	}
	if err := o.Advance(PhaseShadowRead); err != nil {
		t.Fatalf("Advance(ShadowRead): %v", err)
	}

	// Simulate silent drift on u2.
	o.InjectDriftForTest("u2", NewUser{Key: "u2", FirstName: "Corrupted", LastName: "User", Version: 1})

	_, ok, diff, err := o.ShadowRead("u2")
	if err != nil || !ok || diff == nil {
		t.Fatalf("expected ShadowRead to return non-nil diff for drifted key, got ok=%v diff=%+v err=%v", ok, diff, err)
	}
	if stats := o.ShadowStats(); stats.Mismatches != 1 {
		t.Fatalf("expected Mismatches=1, got %+v", stats)
	}

	if err := o.Advance(PhaseCutover); !errors.Is(err, ErrParityMismatch) {
		t.Fatalf("expected ErrParityMismatch blocking Cutover, got %v", err)
	}

	// Repair u2 with a fresh write, confirm parity passes and cutover succeeds.
	if _, err := o.WriteV1("u2", "Leslie Lamport"); err != nil {
		t.Fatalf("repair WriteV1 failed: %v", err)
	}
	if err := o.Advance(PhaseCutover); err != nil {
		t.Fatalf("expected Cutover to succeed after repair, got %v", err)
	}
}

func TestConcurrentMixedVersionWritersDuringBackfill(t *testing.T) {
	o := NewOrchestrator(nil, nil)
	for i := 0; i < 40; i++ {
		if _, err := o.WriteV1(fmt.Sprintf("user-%03d", i), fmt.Sprintf("Init%d Name%d", i, i)); err != nil {
			t.Fatalf("WriteV1: %v", err)
		}
	}
	if err := o.Advance(PhaseExpand); err != nil {
		t.Fatalf("Advance(Expand): %v", err)
	}
	if err := o.Advance(PhaseDualWrite); err != nil {
		t.Fatalf("Advance(DualWrite): %v", err)
	}
	if err := o.Advance(PhaseBackfill); err != nil {
		t.Fatalf("Advance(Backfill): %v", err)
	}

	var wg sync.WaitGroup
	errCh := make(chan error, 8)

	// V1 writers (contend with V2 writers on overlapping keys user-000..user-029)
	wg.Add(1)
	go func() {
		defer wg.Done()
		for i := 0; i < 30; i++ {
			if _, err := o.WriteV1(fmt.Sprintf("user-%03d", i), fmt.Sprintf("V1F%d V1L%d", i, i)); err != nil {
				errCh <- err
				return
			}
		}
	}()

	// V2 writers (contend with V1 writers on overlapping keys user-010..user-039)
	wg.Add(1)
	go func() {
		defer wg.Done()
		for i := 10; i < 40; i++ {
			if _, err := o.WriteV2(fmt.Sprintf("user-%03d", i), fmt.Sprintf("V2F%d", i), fmt.Sprintf("V2L%d", i)); err != nil {
				errCh <- err
				return
			}
		}
	}()

	// Backfill worker
	wg.Add(1)
	go func() {
		defer wg.Done()
		for i := 0; i < 100; i++ {
			p, err := o.BackfillBatch(5)
			if err != nil {
				errCh <- err
				return
			}
			if p.Done {
				return
			}
		}
	}()

	// Concurrent readers
	wg.Add(1)
	go func() {
		defer wg.Done()
		for i := 0; i < 40; i++ {
			if _, _, err := o.Read(fmt.Sprintf("user-%03d", i)); err != nil {
				errCh <- err
				return
			}
		}
	}()

	wg.Wait()
	close(errCh)
	for err := range errCh {
		if err != nil {
			t.Fatalf("concurrent worker failed: %v", err)
		}
	}

	// Finish any remaining backfill batches if needed.
	for i := 0; i < 20; i++ {
		p, err := o.BackfillBatch(10)
		if err != nil {
			t.Fatalf("final BackfillBatch: %v", err)
		}
		if p.Done {
			break
		}
	}

	diffs, err := o.VerifyParity()
	if err != nil || len(diffs) != 0 {
		t.Fatalf("expected 0 parity diffs after concurrent writers+backfill, got %v (err=%v)", diffs, err)
	}
	if err := o.Advance(PhaseShadowRead); err != nil {
		t.Fatalf("Advance(ShadowRead): %v", err)
	}
	if err := o.Advance(PhaseCutover); err != nil {
		t.Fatalf("Advance(Cutover): %v", err)
	}
}

func TestBackfillHandlesEmptyKey(t *testing.T) {
	o := NewOrchestrator(nil, nil)
	if _, err := o.WriteV1("", "Empty KeyUser"); err != nil {
		t.Fatalf("WriteV1 empty key: %v", err)
	}
	if _, err := o.WriteV1("a", "Alpha User"); err != nil {
		t.Fatalf("WriteV1 key a: %v", err)
	}

	if err := o.Advance(PhaseExpand); err != nil {
		t.Fatalf("Advance(Expand): %v", err)
	}
	if err := o.Advance(PhaseDualWrite); err != nil {
		t.Fatalf("Advance(DualWrite): %v", err)
	}
	if err := o.Advance(PhaseBackfill); err != nil {
		t.Fatalf("Advance(Backfill): %v", err)
	}

	// First batch of size 1 must process "" and leave Done=false.
	p1, err := o.BackfillBatch(1)
	if err != nil {
		t.Fatalf("BackfillBatch(1) #1: %v", err)
	}
	if p1.Done || p1.Processed != 1 || p1.Cursor != "" {
		t.Fatalf("expected first batch to process empty key and pause, got %+v", p1)
	}

	// Second batch must process "a" (not re-process "") and finish.
	p2, err := o.BackfillBatch(1)
	if err != nil {
		t.Fatalf("BackfillBatch(1) #2: %v", err)
	}
	if !p2.Done || p2.Processed != 2 || p2.Cursor != "a" {
		t.Fatalf("expected second batch to finish on 'a', got %+v", p2)
	}

	if err := o.Advance(PhaseShadowRead); err != nil {
		t.Fatalf("Advance(ShadowRead): %v", err)
	}
	if err := o.Advance(PhaseCutover); err != nil {
		t.Fatalf("Advance(Cutover): %v", err)
	}
	u, ok, err := o.Read("")
	if err != nil || !ok || u.FirstName != "Empty" || u.LastName != "KeyUser" {
		t.Fatalf("expected empty key readable after cutover, got (%+v, %v, %v)", u, ok, err)
	}
}

func TestBackfillSkipsStrictlyHigherNewVersion(t *testing.T) {
	o := NewOrchestrator(nil, nil)
	legVer, err := o.WriteV1("u1", "Stale Legacy")
	if err != nil {
		t.Fatalf("WriteV1: %v", err)
	}
	if err := o.Advance(PhaseExpand); err != nil {
		t.Fatalf("Advance(Expand): %v", err)
	}
	if err := o.Advance(PhaseDualWrite); err != nil {
		t.Fatalf("Advance(DualWrite): %v", err)
	}
	if err := o.Advance(PhaseBackfill); err != nil {
		t.Fatalf("Advance(Backfill): %v", err)
	}

	// Simulate newStore already having a strictly higher version (new.Version > legacy.Version).
	o.InjectDriftForTest("u1", NewUser{
		Key:       "u1",
		FirstName: "Newer",
		LastName:  "Snapshot",
		Version:   legVer + 10,
	})

	p, err := o.BackfillBatch(10)
	if err != nil {
		t.Fatalf("BackfillBatch: %v", err)
	}
	if p.SkippedNewer != 1 {
		t.Fatalf("expected SkippedNewer=1 for new.Version > legacy.Version, got %+v", p)
	}
	// Verify newStore was not clobbered by stale legacy snapshot.
	o.InjectDriftForTest("u2", NewUser{Key: "u2", FirstName: "Check", LastName: "Only", Version: 1})
	diffs, err := o.VerifyParity()
	if err != nil {
		t.Fatalf("VerifyParity: %v", err)
	}
	foundU1 := false
	for _, d := range diffs {
		if d.Key == "u1" && d.Actual != nil && d.Actual.FirstName == "Newer" {
			foundU1 = true
		}
	}
	if !foundU1 {
		t.Fatalf("expected u1 in newStore to retain Newer Snapshot without clobbering, diffs=%+v", diffs)
	}
}

func TestResetBackfillCursorAndInvalidRollbacks(t *testing.T) {
	o := NewOrchestrator(nil, nil)
	if _, err := o.WriteV1("k1", "Ada Lovelace"); err != nil {
		t.Fatalf("WriteV1: %v", err)
	}
	if err := o.Advance(PhaseExpand); err != nil {
		t.Fatalf("Advance(Expand): %v", err)
	}
	if err := o.Advance(PhaseDualWrite); err != nil {
		t.Fatalf("Advance(DualWrite): %v", err)
	}

	// Invalid rollback targets before Backfill.
	if err := o.Rollback(PhaseExpand); !errors.Is(err, ErrInvalidTransition) {
		t.Fatalf("expected ErrInvalidTransition rolling back to PhaseExpand, got %v", err)
	}
	if err := o.Rollback(PhaseIdle); !errors.Is(err, ErrInvalidTransition) {
		t.Fatalf("expected ErrInvalidTransition rolling back to PhaseIdle, got %v", err)
	}
	if err := o.Rollback(PhaseDualWrite); !errors.Is(err, ErrInvalidTransition) {
		t.Fatalf("expected ErrInvalidTransition rolling back to current phase, got %v", err)
	}

	if err := o.Advance(PhaseBackfill); err != nil {
		t.Fatalf("Advance(Backfill): %v", err)
	}
	if _, err := o.BackfillBatch(10); err != nil {
		t.Fatalf("BackfillBatch: %v", err)
	}
	if err := o.Advance(PhaseShadowRead); err != nil {
		t.Fatalf("Advance(ShadowRead): %v", err)
	}

	// Inject drift with lower version (Version: 0) and repair via ResetBackfillCursor + BackfillBatch in ShadowRead.
	o.InjectDriftForTest("k1", NewUser{Key: "k1", FirstName: "Broken", LastName: "Row", Version: 0})
	o.ResetBackfillCursor()
	p, err := o.BackfillBatch(10)
	if err != nil || !p.Done {
		t.Fatalf("repair BackfillBatch in ShadowRead failed: (%+v, %v)", p, err)
	}
	if diffs, err := o.VerifyParity(); err != nil || len(diffs) != 0 {
		t.Fatalf("expected 0 parity diffs after repair backfill, got %+v (err=%v)", diffs, err)
	}

	// Rollback from ShadowRead to Backfill must reset Done = false.
	if err := o.Rollback(PhaseBackfill); err != nil {
		t.Fatalf("Rollback(PhaseBackfill): %v", err)
	}
	if err := o.Advance(PhaseShadowRead); !errors.Is(err, ErrBackfillIncomplete) {
		t.Fatalf("expected ErrBackfillIncomplete after rollback to PhaseBackfill, got %v", err)
	}
	if _, err := o.BackfillBatch(10); err != nil {
		t.Fatalf("BackfillBatch after rollback: %v", err)
	}
	if err := o.Advance(PhaseShadowRead); err != nil {
		t.Fatalf("Advance(ShadowRead) after completing backfill: %v", err)
	}
}
