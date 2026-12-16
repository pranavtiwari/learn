package bplustree

import (
	"bytes"
	"errors"
	"fmt"
	"math/rand"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"sync"
	"testing"
)

func TestMultiLevelSplitsSmallPoolAndPersistence(t *testing.T) {
	path := filepath.Join(t.TempDir(), "index.bpt")

	// Small poolSize=8 forces frequent LRU eviction + dirty page write-backs
	tree, err := Open(path, 8)
	if err != nil {
		t.Fatalf("Open failed: %v", err)
	}

	const total = 1000
	for i := 0; i < total; i++ {
		k := fmt.Sprintf("k-%05d", i)
		v := []byte(fmt.Sprintf("payload-value-%05d", i))
		if err := tree.Put(k, v); err != nil {
			t.Fatalf("Put(%s) failed: %v", k, err)
		}
	}

	// Update & delete across multiple leaf pages
	if err := tree.Put("k-00500", []byte("updated-500")); err != nil {
		t.Fatal(err)
	}
	if err := tree.Delete("k-00501"); err != nil {
		t.Fatal(err)
	}
	if err := tree.Delete("does-not-exist"); err != nil {
		t.Fatalf("Delete on absent key should be no-op: %v", err)
	}
	if err := tree.Close(); err != nil {
		t.Fatalf("Close failed: %v", err)
	}

	// Reopen from disk and verify everything persisted
	tree2, err := Open(path, 8)
	if err != nil {
		t.Fatalf("Reopen failed: %v", err)
	}
	defer tree2.Close()

	v500, err := tree2.Get("k-00500")
	if err != nil || string(v500) != "updated-500" {
		t.Fatalf("Get(k-00500) = %q, %v; want 'updated-500'", v500, err)
	}
	if _, err := tree2.Get("k-00501"); !errors.Is(err, ErrKeyNotFound) {
		t.Fatalf("expected ErrKeyNotFound for deleted k-00501, got %v", err)
	}

	// Sibling leaf range scan spanning multiple leaves
	entries, err := tree2.Scan("k-00495", "k-00505")
	if err != nil {
		t.Fatalf("Scan failed: %v", err)
	}
	var gotKeys []string
	for _, e := range entries {
		gotKeys = append(gotKeys, e.Key)
	}
	wantKeys := []string{
		"k-00495", "k-00496", "k-00497", "k-00498", "k-00499",
		"k-00500", "k-00502", "k-00503", "k-00504",
	}
	if !slices.Equal(gotKeys, wantKeys) {
		t.Fatalf("Scan keys = %v, want %v", gotKeys, wantKeys)
	}
}

func TestRandomizedDifferentialAgainstMap(t *testing.T) {
	path := filepath.Join(t.TempDir(), "diff.bpt")
	tree, err := Open(path, 8)
	if err != nil {
		t.Fatal(err)
	}
	defer tree.Close()

	rng := rand.New(rand.NewSource(42))
	ref := make(map[string][]byte)

	for step := 0; step < 800; step++ {
		k := fmt.Sprintf("key-%04d", rng.Intn(350))
		switch rng.Intn(10) {
		case 0, 1, 2, 3, 4, 5:
			val := []byte(fmt.Sprintf("v-%04d-%d", step, rng.Intn(1000)))
			if err := tree.Put(k, val); err != nil {
				t.Fatal(err)
			}
			ref[k] = val
		case 6, 7:
			if err := tree.Delete(k); err != nil {
				t.Fatal(err)
			}
			delete(ref, k)
		default:
			got, err := tree.Get(k)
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

	entries, err := tree.Scan("key-0000", "key-9999")
	if err != nil {
		t.Fatal(err)
	}
	if len(entries) != len(ref) {
		t.Fatalf("Scan returned %d entries, want %d", len(entries), len(ref))
	}
	for _, e := range entries {
		if !bytes.Equal(e.Value, ref[e.Key]) {
			t.Fatalf("Scan mismatch for %s", e.Key)
		}
	}
}

func TestHeight3InternalSplitsAndFilePageAlignment(t *testing.T) {
	path := filepath.Join(t.TempDir(), "tall.bpt")
	tree, err := Open(path, 6)
	if err != nil {
		t.Fatal(err)
	}

	// ~600 entries with ~120-byte keys and ~300-byte values (~426B/entry -> ~67 leaves).
	// ~120B keys fit ~32 per internal page, forcing internal-node splits (height >= 3).
	const count = 600
	padKey := strings.Repeat("k", 110)
	padVal := bytes.Repeat([]byte("v"), 300)
	for i := 0; i < count; i++ {
		k := fmt.Sprintf("%s-%05d", padKey, i)
		v := append([]byte(fmt.Sprintf("%05d-", i)), padVal...)
		if err := tree.Put(k, v); err != nil {
			t.Fatalf("Put(%d) failed: %v", i, err)
		}
	}
	if err := tree.Flush(); err != nil {
		t.Fatalf("Flush failed: %v", err)
	}

	info, err := os.Stat(path)
	if err != nil {
		t.Fatal(err)
	}
	if info.Size()%PageSize != 0 || info.Size() < 3*PageSize {
		t.Fatalf("unexpected file size %d (must be multiple of %d and >= %d)", info.Size(), PageSize, 3*PageSize)
	}

	// Verify Flush() without Close() persisted everything to disk by opening another handle.
	reader, err := Open(path, 4)
	if err != nil {
		t.Fatalf("Open after Flush failed: %v", err)
	}
	for _, idx := range []int{0, 123, 350, 599} {
		k := fmt.Sprintf("%s-%05d", padKey, idx)
		got, err := reader.Get(k)
		if err != nil {
			t.Fatalf("reader.Get(%d) failed: %v", idx, err)
		}
		if !bytes.HasPrefix(got, []byte(fmt.Sprintf("%05d-", idx))) {
			t.Fatalf("unexpected value prefix for %d: %q", idx, got[:10])
		}
	}
	_ = reader.Close()
	if err := tree.Close(); err != nil {
		t.Fatal(err)
	}
}

func TestVariableSizeEntriesAndSplits(t *testing.T) {
	path := filepath.Join(t.TempDir(), "varsize.bpt")
	tree, err := Open(path, 4)
	if err != nil {
		t.Fatal(err)
	}
	defer tree.Close()

	// Insert many small entries followed by huge 1900-byte entries so entry-count midpoints would overflow.
	expected := make(map[string][]byte)
	for i := 0; i < 40; i++ {
		k := fmt.Sprintf("a-%03d", i)
		v := []byte(fmt.Sprintf("small-%d", i))
		if err := tree.Put(k, v); err != nil {
			t.Fatalf("Put(%s): %v", k, err)
		}
		expected[k] = v
	}
	for i := 0; i < 12; i++ {
		k := fmt.Sprintf("z-%03d-%s", i, strings.Repeat("x", 100))
		v := bytes.Repeat([]byte{byte('A' + i)}, 1750)
		if err := tree.Put(k, v); err != nil {
			t.Fatalf("Put(large %s): %v", k, err)
		}
		expected[k] = v
	}
	// Update a small entry into a 1900-byte entry to trigger a byte-budget split.
	bigUpdate := bytes.Repeat([]byte("U"), 1900)
	if err := tree.Put("a-010", bigUpdate); err != nil {
		t.Fatalf("Put(big update): %v", err)
	}
	expected["a-010"] = bigUpdate

	// Oversized entry must be rejected cleanly without corrupting tree.
	if err := tree.Put("too-big", make([]byte, PageSize)); err == nil {
		t.Fatal("expected error for oversized entry")
	}

	entries, err := tree.Scan("a-", "zz")
	if err != nil {
		t.Fatalf("Scan failed: %v", err)
	}
	if len(entries) != len(expected) {
		t.Fatalf("Scan got %d entries, want %d", len(entries), len(expected))
	}
	for _, e := range entries {
		if !bytes.Equal(e.Value, expected[e.Key]) {
			t.Fatalf("mismatch for %s", e.Key)
		}
	}
}

func TestConcurrentReadsEmptyAndDeletedLeafScanAndErrors(t *testing.T) {
	path := filepath.Join(t.TempDir(), "edge.bpt")
	tree, err := Open(path, 4)
	if err != nil {
		t.Fatal(err)
	}

	// Empty-tree Scan
	emptyRes, err := tree.Scan("a", "z")
	if err != nil || len(emptyRes) != 0 {
		t.Fatalf("empty tree Scan = %v, %v; want empty", emptyRes, err)
	}

	// Insert enough entries with 400B values to create several leaves, then delete an entire middle leaf.
	val := bytes.Repeat([]byte("p"), 400)
	for i := 0; i < 60; i++ {
		if err := tree.Put(fmt.Sprintf("k-%03d", i), val); err != nil {
			t.Fatal(err)
		}
	}
	for i := 15; i < 35; i++ {
		if err := tree.Delete(fmt.Sprintf("k-%03d", i)); err != nil {
			t.Fatal(err)
		}
	}
	scanned, err := tree.Scan("k-000", "k-999")
	if err != nil {
		t.Fatalf("Scan across deleted leaf failed: %v", err)
	}
	if len(scanned) != 40 {
		t.Fatalf("expected 40 remaining entries, got %d", len(scanned))
	}

	// Concurrent Get and Scan with small pool (forces LRU eviction under -race)
	var wg sync.WaitGroup
	errs := make(chan error, 16)
	for g := 0; g < 8; g++ {
		wg.Add(1)
		go func(id int) {
			defer wg.Done()
			for j := 0; j < 25; j++ {
				k := fmt.Sprintf("k-%03d", (id*7+j)%15)
				if _, err := tree.Get(k); err != nil {
					errs <- err
					return
				}
				if _, err := tree.Scan("k-010", "k-045"); err != nil {
					errs <- err
					return
				}
			}
		}(g)
	}
	wg.Wait()
	close(errs)
	for err := range errs {
		t.Fatalf("concurrent Get/Scan failed: %v", err)
	}

	if err := tree.Close(); err != nil {
		t.Fatal(err)
	}
	if err := tree.Put("x", []byte("1")); err == nil {
		t.Fatal("expected error on Put after Close")
	}
	if _, err := tree.Get("k-000"); err == nil {
		t.Fatal("expected error on Get after Close")
	}
	if err := tree.Delete("k-000"); err == nil {
		t.Fatal("expected error on Delete after Close")
	}
	if _, err := tree.Scan("a", "z"); err == nil {
		t.Fatal("expected error on Scan after Close")
	}
	if err := tree.Flush(); err == nil {
		t.Fatal("expected error on Flush after Close")
	}

	// Corrupt header rejection
	badPath := filepath.Join(t.TempDir(), "bad.bpt")
	badPage := make([]byte, PageSize)
	copy(badPage, "BAD!")
	if err := os.WriteFile(badPath, badPage, 0o644); err != nil {
		t.Fatal(err)
	}
	if _, err := Open(badPath, 4); err == nil {
		t.Fatal("expected Open to reject corrupt header magic")
	}
}
