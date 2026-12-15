package minicontainer

import (
	"archive/tar"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"reflect"
	"sort"
	"strings"
	"testing"
)

// --- tar fixture helpers -----------------------------------------------------

type tarEntry struct {
	Name     string
	Typeflag byte
	Body     string
	Linkname string
	Mode     int64
}

func writeTarTo(t testing.TB, dir string, entries []tarEntry) string {
	t.Helper()
	var path string
	// Ensure uniqueness even when called repeatedly in one temp dir.
	for i := 0; ; i++ {
		candidate := filepath.Join(dir, fmt.Sprintf("layer-%s-%d.tar", strings.ReplaceAll(t.Name(), "/", "_"), i))
		if _, err := os.Stat(candidate); os.IsNotExist(err) {
			path = candidate
			break
		}
	}
	f, err := os.Create(path)
	if err != nil {
		t.Fatal(err)
	}
	defer f.Close()
	tw := tar.NewWriter(f)
	for _, e := range entries {
		mode := e.Mode
		if mode == 0 {
			mode = 0o644
			if e.Typeflag == tar.TypeDir {
				mode = 0o755
			}
		}
		hdr := &tar.Header{Name: e.Name, Typeflag: e.Typeflag, Linkname: e.Linkname, Mode: mode}
		if e.Typeflag == tar.TypeReg {
			hdr.Size = int64(len(e.Body))
		}
		if err := tw.WriteHeader(hdr); err != nil {
			t.Fatal(err)
		}
		if e.Typeflag == tar.TypeReg && e.Body != "" {
			if _, err := tw.Write([]byte(e.Body)); err != nil {
				t.Fatal(err)
			}
		}
	}
	if err := tw.Close(); err != nil {
		t.Fatal(err)
	}
	return path
}

func writeLayer(t *testing.T, entries ...tarEntry) string {
	t.Helper()
	return writeTarTo(t, t.TempDir(), entries)
}

func readFile(t *testing.T, path string) string {
	t.Helper()
	b, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read %s: %v", path, err)
	}
	return string(b)
}

func assertNotExist(t *testing.T, path string) {
	t.Helper()
	if _, err := os.Lstat(path); !os.IsNotExist(err) {
		t.Fatalf("expected %s to not exist (err=%v)", path, err)
	}
}

func assertDir(t *testing.T, path string) {
	t.Helper()
	info, err := os.Stat(path)
	if err != nil || !info.IsDir() {
		t.Fatalf("expected dir %s (info=%v err=%v)", path, info, err)
	}
}

// --- ApplyLayerTar / MergeLayers ---------------------------------------------

func TestApplyLayerOverwriteAndMergeOrder(t *testing.T) {
	rootfs := filepath.Join(t.TempDir(), "rootfs")
	v1 := writeLayer(t,
		tarEntry{Name: "app/", Typeflag: tar.TypeDir},
		tarEntry{Name: "app/config.txt", Typeflag: tar.TypeReg, Body: "v1"},
		tarEntry{Name: "app/only-in-v1.txt", Typeflag: tar.TypeReg, Body: "keep"},
	)
	v2 := writeLayer(t,
		tarEntry{Name: "app/config.txt", Typeflag: tar.TypeReg, Body: "v2-longer-content"},
	)
	if err := MergeLayers([]string{v1, v2}, rootfs); err != nil {
		t.Fatal(err)
	}
	if got := readFile(t, filepath.Join(rootfs, "app/config.txt")); got != "v2-longer-content" {
		t.Fatalf("overwrite/truncate: got %q", got)
	}
	if got := readFile(t, filepath.Join(rootfs, "app/only-in-v1.txt")); got != "keep" {
		t.Fatalf("earlier layer file lost: %q", got)
	}
}

func TestMergeLayersAbortsOnFirstError(t *testing.T) {
	rootfs := filepath.Join(t.TempDir(), "rootfs")
	good := writeLayer(t, tarEntry{Name: "ok.txt", Typeflag: tar.TypeReg, Body: "ok"})
	bad := writeLayer(t, tarEntry{Name: "../evil.txt", Typeflag: tar.TypeReg, Body: "evil"})
	err := MergeLayers([]string{bad, good}, rootfs)
	if !errors.Is(err, ErrPathTraversal) {
		t.Fatalf("expected wrapped ErrPathTraversal, got %v", err)
	}
	assertNotExist(t, filepath.Join(rootfs, "ok.txt"))
}

func TestWhiteoutDeletesFileAndDirRecursively(t *testing.T) {
	rootfs := filepath.Join(t.TempDir(), "rootfs")
	layer1 := writeLayer(t,
		tarEntry{Name: "etc/", Typeflag: tar.TypeDir},
		tarEntry{Name: "etc/hosts", Typeflag: tar.TypeReg, Body: "hosts"},
		tarEntry{Name: "etc/resolv.conf", Typeflag: tar.TypeReg, Body: "dns"},
		tarEntry{Name: "srv/data/", Typeflag: tar.TypeDir},
		tarEntry{Name: "srv/data/a.txt", Typeflag: tar.TypeReg, Body: "a"},
		tarEntry{Name: "srv/data/sub/", Typeflag: tar.TypeDir},
		tarEntry{Name: "srv/data/sub/b.txt", Typeflag: tar.TypeReg, Body: "b"},
		tarEntry{Name: "keep.txt", Typeflag: tar.TypeReg, Body: "keep"},
	)
	layer2 := writeLayer(t,
		tarEntry{Name: "etc/.wh.resolv.conf", Typeflag: tar.TypeReg},
		tarEntry{Name: ".wh.srv", Typeflag: tar.TypeReg},
	)
	if err := MergeLayers([]string{layer1, layer2}, rootfs); err != nil {
		t.Fatal(err)
	}
	assertNotExist(t, filepath.Join(rootfs, "etc/resolv.conf"))
	assertNotExist(t, filepath.Join(rootfs, "srv"))
	if got := readFile(t, filepath.Join(rootfs, "etc/hosts")); got != "hosts" {
		t.Fatalf("unrelated file damaged: %q", got)
	}
	if got := readFile(t, filepath.Join(rootfs, "keep.txt")); got != "keep" {
		t.Fatalf("unrelated file damaged: %q", got)
	}
	// Whiteout markers themselves must never be created.
	assertNotExist(t, filepath.Join(rootfs, "etc/.wh.resolv.conf"))
	assertNotExist(t, filepath.Join(rootfs, ".wh.srv"))
}

func TestOpaqueWhiteoutClearsDirButKeepsIt(t *testing.T) {
	rootfs := filepath.Join(t.TempDir(), "rootfs")
	layer1 := writeLayer(t,
		tarEntry{Name: "data/", Typeflag: tar.TypeDir},
		tarEntry{Name: "data/old1.txt", Typeflag: tar.TypeReg, Body: "old1"},
		tarEntry{Name: "data/old2/", Typeflag: tar.TypeDir},
		tarEntry{Name: "data/old2/nested.txt", Typeflag: tar.TypeReg, Body: "nested"},
		tarEntry{Name: "elsewhere.txt", Typeflag: tar.TypeReg, Body: "safe"},
	)
	layer2 := writeLayer(t,
		tarEntry{Name: "data/.wh..wh..opq", Typeflag: tar.TypeReg},
	)
	layer3 := writeLayer(t,
		tarEntry{Name: "data/new.txt", Typeflag: tar.TypeReg, Body: "new"},
	)
	if err := MergeLayers([]string{layer1, layer2, layer3}, rootfs); err != nil {
		t.Fatal(err)
	}
	assertDir(t, filepath.Join(rootfs, "data"))
	assertNotExist(t, filepath.Join(rootfs, "data/old1.txt"))
	assertNotExist(t, filepath.Join(rootfs, "data/old2"))
	if got := readFile(t, filepath.Join(rootfs, "data/new.txt")); got != "new" {
		t.Fatalf("later layer after opaque whiteout: %q", got)
	}
	if got := readFile(t, filepath.Join(rootfs, "elsewhere.txt")); got != "safe" {
		t.Fatalf("outside opaque dir damaged: %q", got)
	}
}

func TestTraversalAndAbsoluteRejected(t *testing.T) {
	for _, name := range []string{"../evil.txt", "a/../../evil.txt", "/abs/evil.txt"} {
		rootParent := t.TempDir()
		rootfs := filepath.Join(rootParent, "rootfs")
		_ = os.MkdirAll(rootfs, 0o755)
		layer := writeLayer(t, tarEntry{Name: name, Typeflag: tar.TypeReg, Body: "evil"})
		err := ApplyLayerTar(layer, rootfs)
		if !errors.Is(err, ErrPathTraversal) {
			t.Fatalf("name %q: expected ErrPathTraversal, got %v", name, err)
		}
		assertNotExist(t, filepath.Join(rootParent, "evil.txt"))
		entries, _ := os.ReadDir(rootfs)
		if len(entries) != 0 {
			t.Fatalf("name %q: rootfs polluted with %v", name, entries)
		}
	}
}

func TestSymlinkInsideOK(t *testing.T) {
	rootfs := filepath.Join(t.TempDir(), "rootfs")
	layer := writeLayer(t,
		tarEntry{Name: "bin/", Typeflag: tar.TypeDir},
		tarEntry{Name: "bin/dash", Typeflag: tar.TypeReg, Body: "shell"},
		tarEntry{Name: "bin/sh", Typeflag: tar.TypeSymlink, Linkname: "dash"},
		tarEntry{Name: "etc/", Typeflag: tar.TypeDir},
		tarEntry{Name: "etc/hosts", Typeflag: tar.TypeReg, Body: "hosts"},
		tarEntry{Name: "etc/local-link", Typeflag: tar.TypeSymlink, Linkname: "../bin/dash"},
	)
	if err := ApplyLayerTar(layer, rootfs); err != nil {
		t.Fatal(err)
	}
	got, err := os.Readlink(filepath.Join(rootfs, "bin/sh"))
	if err != nil || got != "dash" {
		t.Fatalf("bin/sh -> %q err=%v", got, err)
	}
	got2, err := os.Readlink(filepath.Join(rootfs, "etc/local-link"))
	if err != nil || got2 != "../bin/dash" {
		t.Fatalf("etc/local-link -> %q err=%v", got2, err)
	}
	if body := readFile(t, filepath.Join(rootfs, "bin/sh")); body != "shell" {
		t.Fatalf("symlink resolves to %q", body)
	}
}

func TestSymlinkEscapeRejected(t *testing.T) {
	cases := []tarEntry{
		{Name: "sub/link", Typeflag: tar.TypeSymlink, Linkname: "../../evil"},
		{Name: "link", Typeflag: tar.TypeSymlink, Linkname: "../evil"},
		{Name: "abs-link", Typeflag: tar.TypeSymlink, Linkname: "/etc/passwd"},
	}
	for _, entry := range cases {
		rootfs := filepath.Join(t.TempDir(), "rootfs")
		layer := writeLayer(t, entry)
		err := ApplyLayerTar(layer, rootfs)
		if !errors.Is(err, ErrPathTraversal) {
			t.Fatalf("%+v: expected ErrPathTraversal, got %v", entry, err)
		}
		assertNotExist(t, filepath.Join(rootfs, entry.Name))
	}
}

func TestHardlinkInsideOKAndEscapeRejected(t *testing.T) {
	rootfs := filepath.Join(t.TempDir(), "rootfs")
	layer := writeLayer(t,
		tarEntry{Name: "orig.txt", Typeflag: tar.TypeReg, Body: "shared"},
		tarEntry{Name: "hard.txt", Typeflag: tar.TypeLink, Linkname: "orig.txt"},
	)
	if err := ApplyLayerTar(layer, rootfs); err != nil {
		t.Fatal(err)
	}
	oi, err1 := os.Stat(filepath.Join(rootfs, "orig.txt"))
	hi, err2 := os.Stat(filepath.Join(rootfs, "hard.txt"))
	if err1 != nil || err2 != nil {
		t.Fatalf("stat hardlink: %v %v", err1, err2)
	}
	if !os.SameFile(oi, hi) {
		t.Fatal("expected hard.txt to be a hard link to orig.txt")
	}

	rootfs2 := filepath.Join(t.TempDir(), "rootfs")
	bad := writeLayer(t, tarEntry{Name: "h.txt", Typeflag: tar.TypeLink, Linkname: "../outside.txt"})
	if err := ApplyLayerTar(bad, rootfs2); !errors.Is(err, ErrPathTraversal) {
		t.Fatalf("escaping hardlink: expected ErrPathTraversal, got %v", err)
	}
	missing := writeLayer(t, tarEntry{Name: "h2.txt", Typeflag: tar.TypeLink, Linkname: "nope.txt"})
	if err := ApplyLayerTar(missing, rootfs2); err == nil {
		t.Fatal("missing hardlink target: expected error")
	}
}

func TestUnknownTypesSkippedAndFileMode(t *testing.T) {
	rootfs := filepath.Join(t.TempDir(), "rootfs")
	layer := writeLayer(t,
		tarEntry{Name: "fifo1", Typeflag: tar.TypeFifo},
		tarEntry{Name: "script.sh", Typeflag: tar.TypeReg, Body: "#!/bin/sh\n", Mode: 0o640},
		tarEntry{Name: "default-mode.txt", Typeflag: tar.TypeReg, Body: "x", Mode: 0},
	)
	if err := ApplyLayerTar(layer, rootfs); err != nil {
		t.Fatal(err)
	}
	assertNotExist(t, filepath.Join(rootfs, "fifo1"))
	info, err := os.Stat(filepath.Join(rootfs, "script.sh"))
	if err != nil {
		t.Fatal(err)
	}
	if info.Mode().Perm() != 0o640 {
		t.Fatalf("script.sh mode = %o, want 640", info.Mode().Perm())
	}
}

// --- Validate / NamespaceFlags / CgroupContents ------------------------------

func TestValidateMatrix(t *testing.T) {
	valid := ContainerSpec{Image: "alpine:3.19", Cmd: []string{"/bin/sh"}, User: "1000", MemoryLimitMB: 512, CPUShares: 512, PidsLimit: 128, NetworkMode: "bridge"}
	cases := []struct {
		name    string
		mutate  func(*ContainerSpec)
		wantErr bool
	}{
		{"valid", func(s *ContainerSpec) {}, false},
		{"empty user allowed", func(s *ContainerSpec) { s.User = "" }, false},
		{"none network allowed", func(s *ContainerSpec) { s.NetworkMode = "none" }, false},
		{"empty network allowed", func(s *ContainerSpec) { s.NetworkMode = "" }, false},
		{"zero limits allowed", func(s *ContainerSpec) { s.MemoryLimitMB, s.CPUShares, s.PidsLimit = 0, 0, 0 }, false},
		{"empty image", func(s *ContainerSpec) { s.Image = "" }, true},
		{"empty cmd nil", func(s *ContainerSpec) { s.Cmd = nil }, true},
		{"empty cmd slice", func(s *ContainerSpec) { s.Cmd = []string{} }, true},
		{"root user", func(s *ContainerSpec) { s.User = "root" }, true},
		{"uid 0 user", func(s *ContainerSpec) { s.User = "0" }, true},
		{"host network", func(s *ContainerSpec) { s.NetworkMode = "host" }, true},
		{"unknown network", func(s *ContainerSpec) { s.NetworkMode = "banana" }, true},
		{"negative memory", func(s *ContainerSpec) { s.MemoryLimitMB = -1 }, true},
		{"negative cpu", func(s *ContainerSpec) { s.CPUShares = -100 }, true},
		{"negative pids", func(s *ContainerSpec) { s.PidsLimit = -1 }, true},
	}
	for _, tc := range cases {
		spec := valid
		tc.mutate(&spec)
		err := spec.Validate()
		if tc.wantErr {
			if !errors.Is(err, ErrInvalidSpec) {
				t.Fatalf("%s: expected ErrInvalidSpec, got %v", tc.name, err)
			}
		} else if err != nil {
			t.Fatalf("%s: unexpected error %v", tc.name, err)
		}
	}
}

func TestNamespaceFlags(t *testing.T) {
	base := []string{"cgroup", "ipc", "mount", "net", "pid", "uts"}
	cases := []struct {
		name string
		spec ContainerSpec
		want []string
	}{
		{"default bridge empty user", ContainerSpec{NetworkMode: "bridge"}, base},
		{"none still gets net ns", ContainerSpec{NetworkMode: "none"}, base},
		{"empty network mode", ContainerSpec{}, base},
		{"non-root user adds user ns", ContainerSpec{User: "appuser"}, append(append([]string{}, base...), "user")},
		{"root user no user ns", ContainerSpec{User: "root"}, base},
	}
	for _, tc := range cases {
		got := NamespaceFlags(tc.spec)
		want := append([]string{}, tc.want...)
		sort.Strings(want)
		if !reflect.DeepEqual(got, want) {
			t.Fatalf("%s: got %v want %v", tc.name, got, want)
		}
		if !sort.StringsAreSorted(got) {
			t.Fatalf("%s: not sorted: %v", tc.name, got)
		}
	}
}

func TestCgroupContents(t *testing.T) {
	got := CgroupContents(ContainerSpec{MemoryLimitMB: 512, CPUShares: 1024, PidsLimit: 64})
	want := map[string]string{
		"memory.max": "536870912",
		"cpu.weight": "1024",
		"pids.max":   "64",
	}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("got %v want %v", got, want)
	}
	if got := CgroupContents(ContainerSpec{}); len(got) != 0 {
		t.Fatalf("zero spec: expected empty map, got %v", got)
	}
	if got := CgroupContents(ContainerSpec{MemoryLimitMB: 1}); !reflect.DeepEqual(got, map[string]string{"memory.max": "1048576"}) {
		t.Fatalf("1MB: got %v", got)
	}
}

// --- Dockerfile parsing -------------------------------------------------------

const twoStageDockerfile = `# builder stage
FROM golang:1.22 AS builder
WORKDIR /src
COPY . .
RUN go build -o /out/app \
    ./cmd/app && \
    strip /out/app

# runtime stage
FROM alpine:3.19
COPY --from=builder /out/app /usr/local/bin/app
USER 1000
CMD ["/usr/local/bin/app"]
`

func TestParseDockerfileTwoStage(t *testing.T) {
	stages, err := ParseDockerfile(twoStageDockerfile)
	if err != nil {
		t.Fatal(err)
	}
	if len(stages) != 2 {
		t.Fatalf("expected 2 stages, got %d: %+v", len(stages), stages)
	}
	if stages[0].Base != "golang:1.22" || stages[0].Name != "builder" {
		t.Fatalf("stage0 base/name: %+v", stages[0])
	}
	if stages[1].Base != "alpine:3.19" || stages[1].Name != "" {
		t.Fatalf("stage1 base/name: %+v", stages[1])
	}
	// FROM is included as the first instruction of each stage.
	if got := stages[0].Instructions[0]; got.Kind != "FROM" || !strings.Contains(got.Args, "golang:1.22") {
		t.Fatalf("stage0 first instruction: %+v", got)
	}
	kinds := []string{}
	runArgs := ""
	for _, in := range stages[0].Instructions {
		kinds = append(kinds, in.Kind)
		if in.Kind == "RUN" {
			runArgs = in.Args
		}
	}
	if !reflect.DeepEqual(kinds, []string{"FROM", "WORKDIR", "COPY", "RUN"}) {
		t.Fatalf("stage0 kinds: %v", kinds)
	}
	if !strings.Contains(runArgs, "go build") || !strings.Contains(runArgs, "strip /out/app") {
		t.Fatalf("continuation not joined into one RUN: %q", runArgs)
	}
	if got := CopyFromStages(stages); !reflect.DeepEqual(got, []string{"builder"}) {
		t.Fatalf("CopyFromStages: got %v", got)
	}
}

func TestParseDockerfileLowercaseAndPlatform(t *testing.T) {
	stages, err := ParseDockerfile("from --platform=linux/amd64 golang:1.22 As Build\nrun echo hi\n")
	if err != nil {
		t.Fatal(err)
	}
	if len(stages) != 1 || stages[0].Base != "golang:1.22" || stages[0].Name != "Build" {
		t.Fatalf("stages: %+v", stages)
	}
	if stages[0].Instructions[1].Kind != "RUN" {
		t.Fatalf("kind not uppercased: %+v", stages[0].Instructions[1])
	}
}

func TestParseDockerfileEmptyAndBeforeFrom(t *testing.T) {
	stages, err := ParseDockerfile("\n# only a comment\n\n")
	if err != nil || len(stages) != 0 {
		t.Fatalf("empty: stages=%v err=%v", stages, err)
	}
	if _, err := ParseDockerfile("RUN echo too-early\nFROM alpine\n"); err == nil {
		t.Fatal("instruction before first FROM: expected error")
	}
}

func TestCopyFromStagesExcludesNumericAndExternal(t *testing.T) {
	text := `FROM golang:1.22 AS builder
RUN go build ./...
FROM alpine:3.19 AS runtime
COPY --from=builder /out/app /app
COPY --from=0 /out/app /app2
COPY --from=docker.io/library/alpine:3.19 /etc/hosts /hosts
COPY --from=BUILDER /out/extra /extra-file
COPY --from=runtime /app /self-copy
`
	stages, err := ParseDockerfile(text)
	if err != nil {
		t.Fatal(err)
	}
	got := CopyFromStages(stages)
	want := []string{"builder", "runtime"}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("got %v want %v", got, want)
	}
}

// --- Benchmarks ---------------------------------------------------------------

func BenchmarkApplyLayerTar(b *testing.B) {
	dir := b.TempDir()
	layer := writeTarTo(b, dir, []tarEntry{
		{Name: "app/", Typeflag: tar.TypeDir},
		{Name: "app/main.txt", Typeflag: tar.TypeReg, Body: strings.Repeat("x", 1024)},
		{Name: "app/lib.txt", Typeflag: tar.TypeReg, Body: "library"},
		{Name: "bin/sh", Typeflag: tar.TypeSymlink, Linkname: "../app/main.txt"},
	})
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		rootfs := filepath.Join(dir, fmt.Sprintf("rootfs-%d", i))
		if err := ApplyLayerTar(layer, rootfs); err != nil {
			b.Fatal(err)
		}
	}
}

func BenchmarkParseDockerfile(b *testing.B) {
	for i := 0; i < b.N; i++ {
		if _, err := ParseDockerfile(twoStageDockerfile); err != nil {
			b.Fatal(err)
		}
	}
}
