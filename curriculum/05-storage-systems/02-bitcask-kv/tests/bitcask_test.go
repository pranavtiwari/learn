package bitcask

import (
	"bytes"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"slices"
	"testing"
)

func TestPutGetDeleteAndKeys(t *testing.T) {
	dir := t.TempDir()
	db, err := Open(dir)
	if err != nil {
		t.Fatalf("Open failed: %v", err)
	}
	defer db.Close()

	if _, err := db.Get("missing"); !errors.Is(err, ErrKeyNotFound) {
		t.Fatalf("expected ErrKeyNotFound, got %v", err)
	}

	if err := db.Put("alpha", []byte("one")); err != nil {
		t.Fatal(err)
	}
	if err := db.Put("beta", []byte("two")); err != nil {
		t.Fatal(err)
	}
	if err := db.Put("alpha", []byte("updated-one")); err != nil {
		t.Fatal(err)
	}

	got, err := db.Get("alpha")
	if err != nil || string(got) != "updated-one" {
		t.Fatalf("Get(alpha) = %q, %v; want 'updated-one'", got, err)
	}

	if err := db.Delete("beta"); err != nil {
		t.Fatal(err)
	}
	if err := db.Delete("never-existed"); err != nil {
		t.Fatalf("Delete on absent key should be no-op, got %v", err)
	}
	if _, err := db.Get("beta"); !errors.Is(err, ErrKeyNotFound) {
		t.Fatalf("expected ErrKeyNotFound after delete, got %v", err)
	}

	if keys := db.Keys(); !slices.Equal(keys, []string{"alpha"}) {
		t.Fatalf("Keys() = %v, want [alpha]", keys)
	}
}

func TestPersistenceAndTornTailRecovery(t *testing.T) {
	dir := t.TempDir()
	db, err := Open(dir)
	if err != nil {
		t.Fatal(err)
	}
	_ = db.Put("k1", []byte("v1"))
	_ = db.Put("k2", []byte("v2"))
	_ = db.Put("k1", []byte("v1-new"))
	_ = db.Delete("k2")
	_ = db.Close()

	// Append partial garbage bytes to simulate a crash mid-write
	logPath := filepath.Join(dir, "data.log")
	f, err := os.OpenFile(logPath, os.O_WRONLY|os.O_APPEND, 0o644)
	if err != nil {
		t.Fatal(err)
	}
	_, _ = f.Write([]byte{0x12, 0x34, 0x56, 0x78, 0x00, 0x00, 0x00, 0x50})
	_ = f.Close()

	db2, err := Open(dir)
	if err != nil {
		t.Fatalf("Reopen failed: %v", err)
	}
	defer db2.Close()

	v1, err := db2.Get("k1")
	if err != nil || string(v1) != "v1-new" {
		t.Fatalf("Get(k1) after reopen = %q, %v", v1, err)
	}
	if _, err := db2.Get("k2"); !errors.Is(err, ErrKeyNotFound) {
		t.Fatalf("deleted k2 resurrected after reopen! err=%v", err)
	}
	// New writes after recovery must succeed cleanly
	if err := db2.Put("k3", []byte("v3")); err != nil {
		t.Fatalf("Put after recovery failed: %v", err)
	}
	v3, err := db2.Get("k3")
	if err != nil || string(v3) != "v3" {
		t.Fatalf("Get(k3) = %q, %v", v3, err)
	}
}

func TestCompactionReclaimsSpaceAndPreservesLiveData(t *testing.T) {
	dir := t.TempDir()
	db, err := Open(dir)
	if err != nil {
		t.Fatal(err)
	}

	payload := bytes.Repeat([]byte("x"), 128)
	for round := 0; round < 500; round++ {
		key := fmt.Sprintf("hot-%d", round%5)
		if err := db.Put(key, payload); err != nil {
			t.Fatal(err)
		}
	}
	if err := db.Delete("hot-0"); err != nil {
		t.Fatal(err)
	}
	if err := db.Put("cold", []byte("stay-alive")); err != nil {
		t.Fatal(err)
	}

	logPath := filepath.Join(dir, "data.log")
	beforeInfo, err := os.Stat(logPath)
	if err != nil {
		t.Fatal(err)
	}

	if err := db.Compact(); err != nil {
		t.Fatalf("Compact failed: %v", err)
	}

	afterInfo, err := os.Stat(logPath)
	if err != nil {
		t.Fatal(err)
	}

	// 500 overwrites vs 5 live keys -> file should shrink by > 90%
	if afterInfo.Size() >= beforeInfo.Size()/5 {
		t.Fatalf("compaction did not shrink log enough: before=%d, after=%d", beforeInfo.Size(), afterInfo.Size())
	}

	// Verify live reads and appends still work after compaction
	if err := db.Put("post-compact", []byte("ok")); err != nil {
		t.Fatal(err)
	}
	_ = db.Close()

	db2, err := Open(dir)
	if err != nil {
		t.Fatal(err)
	}
	defer db2.Close()

	wantKeys := []string{"cold", "hot-1", "hot-2", "hot-3", "hot-4", "post-compact"}
	if got := db2.Keys(); !slices.Equal(got, wantKeys) {
		t.Fatalf("Keys after compact+reopen = %v, want %v", got, wantKeys)
	}
	for _, k := range []string{"hot-1", "hot-2", "hot-3", "hot-4"} {
		v, err := db2.Get(k)
		if err != nil || !bytes.Equal(v, payload) {
			t.Fatalf("Get(%s) mismatch after compaction: err=%v len=%d", k, err, len(v))
		}
	}
	if v, err := db2.Get("cold"); err != nil || string(v) != "stay-alive" {
		t.Fatalf("Get(cold) = %q, %v", v, err)
	}
	if _, err := db2.Get("hot-0"); !errors.Is(err, ErrKeyNotFound) {
		t.Fatalf("deleted hot-0 reappeared after compaction")
	}
}
