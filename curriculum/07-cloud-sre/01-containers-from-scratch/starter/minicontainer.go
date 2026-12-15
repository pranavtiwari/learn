// Package minicontainer implements a portable mini container layer
// unpacker: OCI-style tar layer merging with whiteout semantics, plus
// pure namespace/cgroup planning and Dockerfile parsing. It performs
// no namespace or cgroup syscalls, so it builds and tests anywhere.
package minicontainer

import "errors"

// ErrNotImplemented is returned by unimplemented starter functions.
var ErrNotImplemented = errors.New("TODO: not implemented")

// ErrPathTraversal reports a tar entry, symlink, or hardlink whose
// target escapes the root filesystem.
var ErrPathTraversal = errors.New("path escapes rootfs")

// ErrInvalidSpec reports an invalid ContainerSpec or hardlink target.
var ErrInvalidSpec = errors.New("invalid container spec")

// ApplyLayerTar applies one OCI layer tarball onto rootfs.
// TODO: implement overlay/whiteout semantics (see README).
func ApplyLayerTar(layerTarPath string, rootfs string) error {
	return ErrNotImplemented
}

// MergeLayers applies layer tarballs onto rootfs in order.
// TODO: implement (see README).
func MergeLayers(layerTarPaths []string, rootfs string) error {
	return ErrNotImplemented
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

// Validate checks the spec.
// TODO: implement (see README).
func (s ContainerSpec) Validate() error {
	return ErrNotImplemented
}

// NamespaceFlags returns the sorted namespace names for the spec.
// TODO: implement (see README).
func NamespaceFlags(s ContainerSpec) []string {
	return nil
}

// CgroupContents returns cgroup v2 file contents for the spec.
// TODO: implement (see README).
func CgroupContents(s ContainerSpec) map[string]string {
	return nil
}

// Instruction is one Dockerfile instruction.
type Instruction struct {
	Kind string
	Args string
}

// Stage is one build stage of a Dockerfile.
type Stage struct {
	Base         string
	Name         string
	Instructions []Instruction
}

// ParseDockerfile parses Dockerfile text into stages.
// TODO: implement (see README).
func ParseDockerfile(text string) ([]Stage, error) {
	return nil, ErrNotImplemented
}

// CopyFromStages returns sorted unique defined stage names referenced
// by COPY --from=<name>.
// TODO: implement (see README).
func CopyFromStages(stages []Stage) []string {
	return nil
}
