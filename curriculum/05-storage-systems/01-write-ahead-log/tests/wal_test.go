package wal

import (
	"bytes"
	"os"
	"path/filepath"
	"testing"
)

func TestAppendAndRecoverAcrossReopen(t *testing.T) {
	path := filepath.Join(t.TempDir(), "test.wal")

	w, err := Open(path)
	if err != nil {
		t.Fatalf("Open failed: %v", err)
	}

	want := [][]byte{
		[]byte("SET user:1 alice"),
		[]byte("SET user:2 bob"),
		[]byte(""), // empty payload must be supported
		[]byte("DEL user:1"),
	}

	var prevOffset int64 = -1
	for i, rec := range want {
		off, err := w.Append(rec)
		if err != nil {
			t.Fatalf("Append(%d) failed: %v", i, err)
		}
		if off <= prevOffset {
			t.Fatalf("expected strictly increasing offsets, got %d after %d", off, prevOffset)
		}
		prevOffset = off
	}
	if err := w.Close(); err != nil {
		t.Fatalf("Close failed: %v", err)
	}

	// Reopen and recover
	w2, err := Open(path)
	if err != nil {
		t.Fatalf("Reopen failed: %v", err)
	}
	defer w2.Close()

	got, err := w2.Recover()
	if err != nil {
		t.Fatalf("Recover failed: %v", err)
	}
	if len(got) != len(want) {
		t.Fatalf("recovered %d records, want %d", len(got), len(want))
	}
	for i := range want {
		if !bytes.Equal(got[i], want[i]) {
			t.Fatalf("record %d = %q, want %q", i, got[i], want[i])
		}
	}
}

func TestRecoverTruncatesTornWriteTail(t *testing.T) {
	path := filepath.Join(t.TempDir(), "torn.wal")

	w, err := Open(path)
	if err != nil {
		t.Fatalf("Open failed: %v", err)
	}
	if _, err := w.Append([]byte("commit-1")); err != nil {
		t.Fatal(err)
	}
	if _, err := w.Append([]byte("commit-2")); err != nil {
		t.Fatal(err)
	}
	if err := w.Close(); err != nil {
		t.Fatal(err)
	}

	// Simulate a power failure halfway through writing a 3rd record
	f, err := os.OpenFile(path, os.O_WRONLY|os.O_APPEND, 0o644)
	if err != nil {
		t.Fatal(err)
	}
	// Fake header claiming 100 bytes + only 5 bytes of garbage payload
	if _, err := f.Write([]byte{0, 0, 0, 100, 0xde, 0xad, 0xbe, 0xef, 'h', 'e', 'l', 'l', 'o'}); err != nil {
		t.Fatal(err)
	}
	_ = f.Close()

	w2, err := Open(path)
	if err != nil {
		t.Fatal(err)
	}
	defer w2.Close()

	recs, err := w2.Recover()
	if err != nil {
		t.Fatalf("Recover failed: %v", err)
	}
	if len(recs) != 2 {
		t.Fatalf("expected 2 valid records after torn tail recovery, got %d", len(recs))
	}

	// Verify we can cleanly append new records after recovery
	if _, err := w2.Append([]byte("commit-3")); err != nil {
		t.Fatalf("Append after recovery failed: %v", err)
	}
	recs2, err := w2.Recover()
	if err != nil {
		t.Fatalf("Second Recover failed: %v", err)
	}
	if len(recs2) != 3 || string(recs2[2]) != "commit-3" {
		t.Fatalf("expected 3rd record 'commit-3', got %q", recs2)
	}
}

func TestRecoverDetectsCorruptCRC(t *testing.T) {
	path := filepath.Join(t.TempDir(), "corrupt.wal")

	w, err := Open(path)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := w.Append([]byte("good-record")); err != nil {
		t.Fatal(err)
	}
	if _, err := w.Append([]byte("will-be-corrupted")); err != nil {
		t.Fatal(err)
	}
	_ = w.Close()

	// Flip the last byte of the file (inside the 2nd record's payload)
	data, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	data[len(data)-1] ^= 0xFF
	if err := os.WriteFile(path, data, 0o644); err != nil {
		t.Fatal(err)
	}

	w2, err := Open(path)
	if err != nil {
		t.Fatal(err)
	}
	defer w2.Close()

	recs, err := w2.Recover()
	if err != nil {
		t.Fatal(err)
	}
	if len(recs) != 1 || string(recs[0]) != "good-record" {
		t.Fatalf("expected only 'good-record' to survive CRC check, got %q", recs)
	}
}
