# Hints for 07-01: Containers from Scratch & Multi-Stage Dockerfiles

## Level 1 — Clean First, Then Decide Where the Entry Lives

Tar entry names use `/` separators. Run `path.Clean(name)`: absolute names (`path.IsAbs`) and cleaned results equal to `..` or starting `../` escape the rootfs — reject with `ErrPathTraversal` before touching the filesystem. Only against a cleaned, rootfs-relative name should you split directory vs basename (for whiteouts) and join onto rootfs with `filepath.Join(rootfs, filepath.FromSlash(cleaned))`.

## Level 2 — Whiteouts, Symlinks, and Layer Order

Check whiteouts before the type switch: basename `.wh..wh..opq` means "keep this directory, delete every existing entry in it" (read the dir, `RemoveAll` each child); basename `.wh.<name>` means recursively delete `<dir>/<name>` and create nothing. For a symlink, resolve `hdr.Linkname` against the link's directory with `path.Clean(path.Join(dir, linkname))` and reject if that escapes; store the *original* `Linkname` string in the symlink. For hardlinks, clean `Linkname` as rootfs-relative and require the target to exist. `MergeLayers` is just `MkdirAll(rootfs)` plus sequential `ApplyLayerTar`, aborting on the first error wrapped with the layer path so `errors.Is(err, ErrPathTraversal)` still holds.

## Level 3 — Planning Functions and Dockerfile Edge Cases

`NamespaceFlags` always includes `net` (`none` still creates a net namespace; `host` is `Validate`'s problem, not the planner's) and adds `user` only for a non-empty, non-root `User` — then sort. `CgroupContents` omits zero limits entirely and formats memory as `int64(MB)*1024*1024` in decimal. `Validate` wraps every failure in `ErrInvalidSpec` so tests can match with `errors.Is`. For `ParseDockerfile`, first join physical lines ending in `\` (skipping full-line comments and blanks), uppercase the first token as `Kind`, start a new `Stage` at each `FROM` (skip `--flag` tokens when picking `Base`; match `AS` case-insensitively), and error if any instruction precedes the first `FROM`. `CopyFromStages` only counts `--from` values that match a defined stage name, which is what excludes numeric indexes and external images.
