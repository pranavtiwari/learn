// Package minicontainer implements a portable mini container layer
// unpacker: OCI-style tar layer merging with whiteout semantics, plus
// pure namespace/cgroup planning and Dockerfile parsing. It performs
// no namespace or cgroup syscalls, so it builds and tests anywhere.
package minicontainer

import (
	"archive/tar"
	"errors"
	"fmt"
	"io"
	"os"
	"path"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
)

// ErrNotImplemented is returned by unimplemented starter functions.
var ErrNotImplemented = errors.New("TODO: not implemented")

// ErrPathTraversal reports a tar entry, symlink, or hardlink whose
// target escapes the root filesystem.
var ErrPathTraversal = errors.New("path escapes rootfs")

// ErrInvalidSpec reports an invalid ContainerSpec or hardlink target.
var ErrInvalidSpec = errors.New("invalid container spec")

// cleanEntryName validates a tar entry name and returns its cleaned
// slash-separated form relative to the rootfs root. Absolute names and
// names escaping the rootfs ("../") are rejected with ErrPathTraversal.
func cleanEntryName(name string) (string, error) {
	if name == "" {
		return "", fmt.Errorf("%w: empty entry name", ErrInvalidSpec)
	}
	if path.IsAbs(name) || filepath.IsAbs(name) {
		return "", fmt.Errorf("%w: absolute path %q", ErrPathTraversal, name)
	}
	cleaned := path.Clean(name)
	if cleaned == ".." || strings.HasPrefix(cleaned, "../") {
		return "", fmt.Errorf("%w: path %q escapes rootfs", ErrPathTraversal, name)
	}
	return cleaned, nil
}

// joinRootfs joins a cleaned slash path onto rootfs and verifies the
// result is lexically inside rootfs.
func joinRootfs(rootfs, cleaned string) (string, error) {
	absRoot, err := filepath.Abs(rootfs)
	if err != nil {
		return "", err
	}
	target := filepath.Join(absRoot, filepath.FromSlash(cleaned))
	rel, err := filepath.Rel(absRoot, target)
	if err != nil {
		return "", err
	}
	if rel == ".." || strings.HasPrefix(rel, ".."+string(filepath.Separator)) {
		return "", fmt.Errorf("%w: path %q escapes rootfs", ErrPathTraversal, cleaned)
	}
	return target, nil
}

// removeExisting removes path recursively if it exists (via Lstat, so
// symlinks themselves are removed rather than followed).
func removeExisting(p string) error {
	if _, err := os.Lstat(p); err != nil {
		if os.IsNotExist(err) {
			return nil
		}
		return err
	}
	return os.RemoveAll(p)
}

// ApplyLayerTar applies one OCI layer tarball onto rootfs.
//
// Entries are processed in archive order. Regular whiteouts
// (".wh.<name>") delete rootfs/<dir>/<name> recursively; the opaque
// whiteout (".wh..wh..opq") deletes every existing entry in its
// directory but keeps the directory itself. Names that are absolute
// or escape rootfs fail with ErrPathTraversal. Unknown entry types
// (char/block devices, fifos, ...) are skipped silently.
func ApplyLayerTar(layerTarPath string, rootfs string) error {
	f, err := os.Open(layerTarPath)
	if err != nil {
		return err
	}
	defer f.Close()

	if err := os.MkdirAll(rootfs, 0o755); err != nil {
		return err
	}

	tr := tar.NewReader(f)
	for {
		hdr, err := tr.Next()
		if errors.Is(err, io.EOF) {
			return nil
		}
		if err != nil {
			return err
		}

		cleaned, err := cleanEntryName(hdr.Name)
		if err != nil {
			return err
		}
		if cleaned == "." {
			continue
		}

		dir, base := path.Split(cleaned)
		dir = strings.TrimSuffix(dir, "/")

		// Whiteouts are handled before any type dispatch and never
		// create a file of their own.
		if base == ".wh..wh..opq" {
			dirPath, err := joinRootfs(rootfs, firstNonEmpty(dir, "."))
			if err != nil {
				return err
			}
			if err := os.MkdirAll(dirPath, 0o755); err != nil {
				return err
			}
			entries, err := os.ReadDir(dirPath)
			if err != nil {
				return err
			}
			for _, e := range entries {
				if err := os.RemoveAll(filepath.Join(dirPath, e.Name())); err != nil {
					return err
				}
			}
			continue
		}
		if strings.HasPrefix(base, ".wh.") {
			victimName := strings.TrimPrefix(base, ".wh.")
			if victimName == "" || victimName == "." || victimName == ".." || strings.Contains(victimName, "/") {
				return fmt.Errorf("%w: invalid whiteout %q", ErrPathTraversal, hdr.Name)
			}
			victimClean := path.Join(dir, victimName)
			victim, err := joinRootfs(rootfs, victimClean)
			if err != nil {
				return err
			}
			if err := removeExisting(victim); err != nil {
				return err
			}
			continue
		}

		target, err := joinRootfs(rootfs, cleaned)
		if err != nil {
			return err
		}

		switch hdr.Typeflag {
		case tar.TypeDir:
			if info, err := os.Lstat(target); err == nil && !info.IsDir() {
				if err := removeExisting(target); err != nil {
					return err
				}
			}
			if err := os.MkdirAll(target, 0o755); err != nil {
				return err
			}

		case tar.TypeReg, tar.TypeRegA:
			if err := os.MkdirAll(filepath.Dir(target), 0o755); err != nil {
				return err
			}
			// Never write through an existing symlink or over a
			// directory: replace it with a fresh regular file.
			if info, err := os.Lstat(target); err == nil && (info.Mode()&os.ModeSymlink != 0 || info.IsDir()) {
				if err := removeExisting(target); err != nil {
					return err
				}
			}
			mode := os.FileMode(hdr.Mode).Perm()
			if hdr.Mode == 0 || mode == 0 {
				mode = 0o644
			}
			out, err := os.OpenFile(target, os.O_CREATE|os.O_WRONLY|os.O_TRUNC, mode)
			if err != nil {
				return err
			}
			if _, err := io.Copy(out, tr); err != nil {
				_ = out.Close()
				return err
			}
			if err := out.Close(); err != nil {
				return err
			}
			if err := os.Chmod(target, mode); err != nil {
				return err
			}

		case tar.TypeSymlink:
			if hdr.Linkname == "" {
				return fmt.Errorf("%w: symlink %q has empty target", ErrInvalidSpec, hdr.Name)
			}
			if path.IsAbs(hdr.Linkname) || filepath.IsAbs(hdr.Linkname) {
				return fmt.Errorf("%w: absolute symlink target %q for %q", ErrPathTraversal, hdr.Linkname, hdr.Name)
			}
			// Resolve the target relative to the link's directory
			// and require it to stay inside the rootfs.
			resolved := path.Clean(path.Join(dir, hdr.Linkname))
			if resolved == ".." || strings.HasPrefix(resolved, "../") {
				return fmt.Errorf("%w: symlink %q -> %q escapes rootfs", ErrPathTraversal, hdr.Name, hdr.Linkname)
			}
			if err := os.MkdirAll(filepath.Dir(target), 0o755); err != nil {
				return err
			}
			if err := removeExisting(target); err != nil {
				return err
			}
			if err := os.Symlink(hdr.Linkname, target); err != nil {
				return err
			}

		case tar.TypeLink:
			if hdr.Linkname == "" {
				return fmt.Errorf("%w: hardlink %q has empty target", ErrInvalidSpec, hdr.Name)
			}
			srcCleaned, err := cleanEntryName(hdr.Linkname)
			if err != nil {
				return err
			}
			src, err := joinRootfs(rootfs, srcCleaned)
			if err != nil {
				return err
			}
			info, err := os.Stat(src)
			if err != nil {
				if os.IsNotExist(err) {
					return fmt.Errorf("%w: hardlink target %q does not exist", ErrInvalidSpec, hdr.Linkname)
				}
				return err
			}
			if info.IsDir() {
				return fmt.Errorf("%w: hardlink target %q is a directory", ErrInvalidSpec, hdr.Linkname)
			}
			if err := os.MkdirAll(filepath.Dir(target), 0o755); err != nil {
				return err
			}
			if err := removeExisting(target); err != nil {
				return err
			}
			if err := os.Link(src, target); err != nil {
				return err
			}

		default:
			// Character/block devices, fifos, and other exotic
			// types are skipped silently.
			continue
		}
	}
}

func firstNonEmpty(a, b string) string {
	if a != "" {
		return a
	}
	return b
}

// MergeLayers creates rootfs, then applies each layer tarball in order.
// The first error aborts the merge and is returned wrapped with the
// offending layer path.
func MergeLayers(layerTarPaths []string, rootfs string) error {
	if err := os.MkdirAll(rootfs, 0o755); err != nil {
		return err
	}
	for _, layer := range layerTarPaths {
		if err := ApplyLayerTar(layer, rootfs); err != nil {
			return fmt.Errorf("apply layer %q: %w", layer, err)
		}
	}
	return nil
}

// ContainerSpec describes the isolation and resource limits for a container.
type ContainerSpec struct {
	Image          string
	Cmd            []string
	User           string
	MemoryLimitMB  int
	CPUShares      int
	PidsLimit      int
	NetworkMode    string
	ReadOnlyRootfs bool
}

// Validate checks the spec: Image and Cmd are required; User must not
// be "root" or "0" (empty means the runtime default and is allowed);
// limits must not be negative (0 means unset); NetworkMode must be
// "", "bridge", or "none" ("host" is rejected).
func (s ContainerSpec) Validate() error {
	if strings.TrimSpace(s.Image) == "" {
		return fmt.Errorf("%w: image is required", ErrInvalidSpec)
	}
	if len(s.Cmd) == 0 {
		return fmt.Errorf("%w: cmd is required", ErrInvalidSpec)
	}
	if s.User == "root" || s.User == "0" {
		return fmt.Errorf("%w: user must not be root", ErrInvalidSpec)
	}
	if s.MemoryLimitMB < 0 || s.CPUShares < 0 || s.PidsLimit < 0 {
		return fmt.Errorf("%w: resource limits must not be negative", ErrInvalidSpec)
	}
	switch s.NetworkMode {
	case "", "bridge", "none":
	default:
		return fmt.Errorf("%w: network mode %q is not allowed", ErrInvalidSpec, s.NetworkMode)
	}
	return nil
}

// NamespaceFlags returns the sorted namespace names for the spec.
// PID, mount, IPC, UTS, and cgroup namespaces are always created. A
// network namespace is always created too: "none" still gets an
// isolated loopback-only namespace, and "host" is rejected by
// Validate. A user namespace is included only for a non-empty,
// non-root User.
func NamespaceFlags(s ContainerSpec) []string {
	flags := []string{"cgroup", "ipc", "mount", "net", "pid", "uts"}
	if s.User != "" && s.User != "root" {
		flags = append(flags, "user")
	}
	sort.Strings(flags)
	return flags
}

// CgroupContents returns cgroup v2 file contents for the spec. Zero
// limits are omitted (unset). Memory is expressed in bytes.
func CgroupContents(s ContainerSpec) map[string]string {
	out := make(map[string]string)
	if s.MemoryLimitMB > 0 {
		out["memory.max"] = strconv.FormatInt(int64(s.MemoryLimitMB)*1024*1024, 10)
	}
	if s.CPUShares > 0 {
		out["cpu.weight"] = strconv.Itoa(s.CPUShares)
	}
	if s.PidsLimit > 0 {
		out["pids.max"] = strconv.Itoa(s.PidsLimit)
	}
	return out
}

// Instruction is one Dockerfile instruction. Kind is uppercased and
// Args is the trimmed remainder of the (joined) logical line.
type Instruction struct {
	Kind string
	Args string
}

// Stage is one build stage of a Dockerfile. Instructions contains
// every instruction of the stage, including its leading FROM.
type Stage struct {
	Base         string
	Name         string
	Instructions []Instruction
}

// ParseDockerfile parses Dockerfile text into stages. Full-line
// comments and blank lines are skipped, trailing "\" continuations
// join physical lines into one logical line, and instruction kinds
// are uppercased. Unknown instruction kinds are kept as-is. The
// first non-comment instruction must be FROM.
func ParseDockerfile(text string) ([]Stage, error) {
	stages := []Stage{}

	var pending strings.Builder
	hasPending := false
	emit := func(line string) error {
		trimmed := strings.TrimSpace(line)
		if trimmed == "" {
			return nil
		}
		kind, args := splitInstruction(trimmed)
		if kind == "FROM" {
			base, name, err := parseFromArgs(args)
			if err != nil {
				return err
			}
			stages = append(stages, Stage{
				Base:         base,
				Name:         name,
				Instructions: []Instruction{{Kind: kind, Args: args}},
			})
			return nil
		}
		if len(stages) == 0 {
			return fmt.Errorf("%w: instruction %q before first FROM", ErrInvalidSpec, kind)
		}
		stages[len(stages)-1].Instructions = append(stages[len(stages)-1].Instructions, Instruction{Kind: kind, Args: args})
		return nil
	}

	for _, raw := range strings.Split(text, "\n") {
		line := strings.TrimRight(raw, " \t\r")
		trimmed := strings.TrimSpace(line)
		if trimmed == "" || strings.HasPrefix(trimmed, "#") {
			continue
		}
		if strings.HasSuffix(line, "\\") {
			pending.WriteString(strings.TrimSuffix(line, "\\"))
			pending.WriteString(" ")
			hasPending = true
			continue
		}
		pending.WriteString(line)
		logical := pending.String()
		pending.Reset()
		hasPending = false
		if err := emit(logical); err != nil {
			return nil, err
		}
	}
	if hasPending {
		if err := emit(pending.String()); err != nil {
			return nil, err
		}
	}
	return stages, nil
}

func splitInstruction(line string) (kind, args string) {
	idx := strings.IndexAny(line, " \t")
	if idx < 0 {
		return strings.ToUpper(line), ""
	}
	return strings.ToUpper(line[:idx]), strings.TrimSpace(line[idx+1:])
}

// parseFromArgs extracts the base image (first non-flag token) and
// the optional alias from an "AS <name>" clause (case-insensitive).
func parseFromArgs(args string) (base, name string, err error) {
	tokens := strings.Fields(args)
	base, _, baseIdx := scanFromTokens(tokens)
	if base == "" {
		return "", "", fmt.Errorf("%w: FROM requires an image argument", ErrInvalidSpec)
	}
	for i := baseIdx + 1; i+1 < len(tokens); i++ {
		if strings.EqualFold(tokens[i], "AS") {
			name = tokens[i+1]
			break
		}
	}
	return base, name, nil
}

func scanFromTokens(tokens []string) (base string, name string, idx int) {
	for i := 0; i < len(tokens); i++ {
		tok := tokens[i]
		if strings.HasPrefix(tok, "--") {
			if !strings.Contains(tok, "=") {
				i++ // skip flag value
			}
			continue
		}
		return tok, "", i
	}
	return "", "", -1
}

// CopyFromStages returns the sorted unique names of defined stages
// referenced by COPY --from=<name>. Numeric stage indexes and
// external image references do not match a defined stage name and
// are excluded. Stage-name matching is case-insensitive, but the
// returned names use the spelling from the stage definition.
func CopyFromStages(stages []Stage) []string {
	defined := make(map[string]string)
	for _, st := range stages {
		if st.Name != "" {
			defined[strings.ToLower(st.Name)] = st.Name
		}
	}
	found := make(map[string]bool)
	for _, st := range stages {
		for _, instr := range st.Instructions {
			if instr.Kind != "COPY" {
				continue
			}
			fields := strings.Fields(instr.Args)
			for i, tok := range fields {
				var val string
				lower := strings.ToLower(tok)
				switch {
				case strings.HasPrefix(lower, "--from="):
					val = tok[len("--from="):]
				case lower == "--from" && i+1 < len(fields):
					val = fields[i+1]
				default:
					continue
				}
				val = strings.Trim(val, `"'`)
				if canonical, ok := defined[strings.ToLower(val)]; ok {
					found[canonical] = true
				}
			}
		}
	}
	out := make([]string, 0, len(found))
	for name := range found {
		out = append(out, name)
	}
	sort.Strings(out)
	return out
}
