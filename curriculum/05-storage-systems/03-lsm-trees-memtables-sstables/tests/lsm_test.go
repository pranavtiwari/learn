package lsm

import (
	"bytes"
	"encoding/binary"
	"errors"
	"fmt"
	"math/rand"
	"os"
	"path/filepath"
	"slices"
	"testing"
)

func TestPutGetDeleteScanAndFlush(t *testing.T) {
	dir := t.TempDir()
	db, err := Open(dir, Options{MemtableLimit: 6, Level0Trigger: 5})
	if err != nil {
		t.Fatalf("Open failed: %v", err)
	}
	defer db.Close()

	for i := 0; i < 15; i++ {
		k := fmt.Sprintf("key-%03d", i)
		v := []byte(fmt.Sprintf("val-%03d", i))
		if err := db.Put(k, v); err != nil {
			t.Fatal(err)
		}
	}
	if db.SSTableCount() < 2 {
		t.Fatalf("expected >= 2 SSTables after flushing 25 keys (limit=10), got %d", db.SSTableCount())
	}

	// Overwrite and delete keys across memtable + SSTables
	if err := db.Put("key-002", []byte("updated-002")); err != nil {
		t.Fatal(err)
	}
	if err := db.Delete("key-005"); err != nil {
		t.Fatal(err)
	}
	if err := db.Delete("key-015"); err != nil {
		t.Fatal(err)
	}

	v2, err := db.Get("key-002")
	if err != nil || string(v2) != "updated-002" {
		t.Fatalf("Get(key-002) = %q, %v; want 'updated-002'", v2, err)
	}
	if _, err := db.Get("key-005"); !errors.Is(err, ErrKeyNotFound) {
		t.Fatalf("expected ErrKeyNotFound for deleted key-005, got %v", err)
	}
	if _, err := db.Get("missing"); !errors.Is(err, ErrKeyNotFound) {
		t.Fatalf("expected ErrKeyNotFound for missing, got %v", err)
	}

	// Sorted range scan [key-001, key-007)
	entries, err := db.Scan("key-001", "key-007")
	if err != nil {
		t.Fatal(err)
	}
	var gotKeys []string
	for _, e := range entries {
		gotKeys = append(gotKeys, e.Key)
	}
	wantKeys := []string{"key-001", "key-002", "key-003", "key-004", "key-006"}
	if !slices.Equal(gotKeys, wantKeys) {
		t.Fatalf("Scan keys = %v, want %v", gotKeys, wantKeys)
	}
}

func TestCompactionAndReopenDurability(t *testing.T) {
	dir := t.TempDir()
	db, err := Open(dir, Options{MemtableLimit: 8, Level0Trigger: 3})
	if err != nil {
		t.Fatal(err)
	}

	for round := 0; round < 3; round++ {
		for i := 0; i < 8; i++ {
			k := fmt.Sprintf("k-%02d", i)
			v := []byte(fmt.Sprintf("v-%d-%d", round, i))
			if err := db.Put(k, v); err != nil {
				t.Fatal(err)
			}
		}
	}
	if err := db.Delete("k-00"); err != nil {
		t.Fatal(err)
	}
	if err := db.Compact(); err != nil {
		t.Fatalf("Compact failed: %v", err)
	}
	if cnt := db.SSTableCount(); cnt != 1 {
		t.Fatalf("expected 1 compacted L1 SSTable, got %d", cnt)
	}

	// Write both a live key and a tombstone AFTER Compact() so WAL replay is genuinely exercised on reopen.
	if err := db.Put("wal-only", []byte("survives-reopen")); err != nil {
		t.Fatal(err)
	}
	if err := db.Delete("k-01"); err != nil {
		t.Fatal(err)
	}
	if err := db.Close(); err != nil {
		t.Fatal(err)
	}

	// Reopen from disk
	db2, err := Open(dir, Options{MemtableLimit: 8, Level0Trigger: 3})
	if err != nil {
		t.Fatalf("Reopen failed: %v", err)
	}
	defer db2.Close()

	if _, err := db2.Get("k-00"); !errors.Is(err, ErrKeyNotFound) {
		t.Fatalf("tombstone k-00 resurrected after reopen: err=%v", err)
	}
	if _, err := db2.Get("k-01"); !errors.Is(err, ErrKeyNotFound) {
		t.Fatalf("WAL-only tombstone k-01 not applied on reopen: err=%v", err)
	}
	v7, err := db2.Get("k-07")
	if err != nil || string(v7) != "v-2-7" {
		t.Fatalf("Get(k-07) = %q, %v", v7, err)
	}
	vw, err := db2.Get("wal-only")
	if err != nil || string(vw) != "survives-reopen" {
		t.Fatalf("Get(wal-only) = %q, %v", vw, err)
	}
}

func TestAutoCompactionLevel0Trigger(t *testing.T) {
	dir := t.TempDir()
	db, err := Open(dir, Options{MemtableLimit: 4, Level0Trigger: 3})
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()

	// 12 inserts -> 3 L0 flushes -> triggers automatic compaction on 3rd flush.
	for i := 0; i < 12; i++ {
		if err := db.Put(fmt.Sprintf("auto-%02d", i), []byte(fmt.Sprintf("val-%02d", i))); err != nil {
			t.Fatal(err)
		}
	}
	if got := db.SSTableCount(); got != 1 {
		t.Fatalf("expected auto-compaction to merge L0 tables into 1 L1 table, got %d", got)
	}
	for i := 0; i < 12; i++ {
		v, err := db.Get(fmt.Sprintf("auto-%02d", i))
		if err != nil || string(v) != fmt.Sprintf("val-%02d", i) {
			t.Fatalf("Get(auto-%02d) = %q, %v", i, v, err)
		}
	}
}

func TestTruncatedAndCorruptWALRecovery(t *testing.T) {
	dir := t.TempDir()
	db, err := Open(dir, Options{MemtableLimit: 16, Level0Trigger: 4})
	if err != nil {
		t.Fatal(err)
	}
	if err := db.Put("keep-1", []byte("one")); err != nil {
		t.Fatal(err)
	}
	if err := db.Put("keep-2", []byte("two")); err != nil {
		t.Fatal(err)
	}
	if err := db.Close(); err != nil {
		t.Fatal(err)
	}

	// Append a fake WAL record header with huge lengths (0xffffffff) to ensure no OOM/panic on reopen.
	walPath := filepath.Join(dir, "wal.log")
	f, err := os.OpenFile(walPath, os.O_WRONLY|os.O_APPEND, 0o644)
	if err != nil {
		t.Fatal(err)
	}
	var corruptHdr [13]byte
	binary.BigEndian.PutUint32(corruptHdr[0:4], 0xDEADBEEF)
	corruptHdr[4] = 0
	binary.BigEndian.PutUint32(corruptHdr[5:9], 0xFFFFFFFF)
	binary.BigEndian.PutUint32(corruptHdr[9:13], 0xFFFFFFFF)
	if _, err := f.Write(corruptHdr[:]); err != nil {
		_ = f.Close()
		t.Fatal(err)
	}
	if _, err := f.Write([]byte("partial-tail")); err != nil {
		_ = f.Close()
		t.Fatal(err)
	}
	_ = f.Close()

	db2, err := Open(dir, Options{MemtableLimit: 16, Level0Trigger: 4})
	if err != nil {
		t.Fatalf("Open with corrupt WAL tail failed: %v", err)
	}
	defer db2.Close()

	for _, k := range []string{"keep-1", "keep-2"} {
		if _, err := db2.Get(k); err != nil {
			t.Fatalf("expected %s to survive corrupt WAL tail: %v", k, err)
		}
	}
	if err := db2.Put("after-recovery", []byte("ok")); err != nil {
		t.Fatalf("Put after WAL recovery failed: %v", err)
	}
}

func TestEmptyValueDefensiveCopyAndClosedDB(t *testing.T) {
	dir := t.TempDir()
	db, err := Open(dir, Options{MemtableLimit: 2, Level0Trigger: 4})
	if err != nil {
		t.Fatal(err)
	}

	if err := db.Put("empty", []byte{}); err != nil {
		t.Fatal(err)
	}
	if err := db.Put("mut", []byte("original")); err != nil {
		t.Fatal(err)
	}
	if err := db.Put("mem-mut", []byte("mem-orig")); err != nil {
		t.Fatal(err)
	}

	emptyVal, err := db.Get("empty")
	if err != nil || len(emptyVal) != 0 {
		t.Fatalf("Get(empty) = %q, %v; want empty slice", emptyVal, err)
	}

	// Mutating returned slice must not corrupt SSTable or memtable values.
	for _, k := range []string{"mut", "mem-mut"} {
		got, err := db.Get(k)
		if err != nil {
			t.Fatal(err)
		}
		got[0] = 'X'
	}
	v1, _ := db.Get("mut")
	v2, _ := db.Get("mem-mut")
	if string(v1) != "original" || string(v2) != "mem-orig" {
		t.Fatalf("defensive copy broken: mut=%q mem-mut=%q", v1, v2)
	}

	if err := db.Close(); err != nil {
		t.Fatal(err)
	}
	// Idempotent second Close is allowed, operations on closed DB must return errors.
	if err := db.Close(); err != nil {
		t.Fatalf("second Close failed: %v", err)
	}
	if err := db.Put("x", []byte("1")); err == nil {
		t.Fatal("expected error on Put after Close")
	}
	if err := db.Delete("x"); err == nil {
		t.Fatal("expected error on Delete after Close")
	}
	if _, err := db.Get("mut"); err == nil {
		t.Fatal("expected error on Get after Close")
	}
	if _, err := db.Scan("a", "z"); err == nil {
		t.Fatal("expected error on Scan after Close")
	}
	if err := db.Compact(); err == nil {
		t.Fatal("expected error on Compact after Close")
	}
}

func TestRandomizedDifferentialAgainstMap(t *testing.T) {
	dir := t.TempDir()
	db, err := Open(dir, Options{MemtableLimit: 8, Level0Trigger: 3})
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()

	rng := rand.New(rand.NewSource(42))
	ref := make(map[string][]byte)

	for step := 0; step < 80; step++ {
		k := fmt.Sprintf("item-%03d", rng.Intn(25))
		switch rng.Intn(10) {
		case 0, 1, 2, 3, 4:
			val := []byte(fmt.Sprintf("val-%d", step))
			if err := db.Put(k, val); err != nil {
				t.Fatal(err)
			}
			ref[k] = val
		case 5, 6:
			if err := db.Delete(k); err != nil {
				t.Fatal(err)
			}
			delete(ref, k)
		default:
			got, err := db.Get(k)
			want, ok := ref[k]
			if ok {
				if err != nil || !bytes.Equal(got, want) {
					t.Fatalf("step %d Get(%s) = %q, %v; want %q", step, k, got, err, want)
				}
			} else if !errors.Is(err, ErrKeyNotFound) {
				t.Fatalf("step %d Get(%s) expected ErrKeyNotFound, got %q, %v", step, k, got, err)
			}
		}
	}

	entries, err := db.Scan("item-000", "item-999")
	if err != nil {
		t.Fatal(err)
	}
	if len(entries) != len(ref) {
		t.Fatalf("Scan count = %d, want %d", len(entries), len(ref))
	}
	for _, e := range entries {
		if !bytes.Equal(e.Value, ref[e.Key]) {
			t.Fatalf("Scan mismatch for %s: got %q, want %q", e.Key, e.Value, ref[e.Key])
		}
	}
}
