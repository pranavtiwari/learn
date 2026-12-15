#!/usr/bin/env python3
"""
learn — Self-paced Software Engineering Mastery CLI.

Zero external dependencies (Python 3.9+ stdlib only).
Supports polyglot tracks: Python, Go, Rust, and C.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
CURRICULUM_DIR = REPO_ROOT / "curriculum"
INCIDENTS_DIR = REPO_ROOT / "incidents"
WORK_DIR = REPO_ROOT / "work"
WORK_INCIDENTS_DIR = WORK_DIR / "incidents"
PROGRESS_FILE = REPO_ROOT / ".learn-progress.json"

LEVEL_ORDER = {"L1": 1, "L2": 2, "L3": 3, "L4": 4}
LEVEL_LABELS = {
    "L1": "L1 (Foundations)",
    "L2": "L2 (Builder)",
    "L3": "L3 (Systems Engineer)",
    "L4": "L4 (Staff / Principal)",
}


# ---------------------------------------------------------------------------
# Minimal YAML parser (stdlib-only fallback so ./learn has zero pip deps)
# ---------------------------------------------------------------------------
def parse_simple_yaml(text: str) -> dict[str, Any]:
    """Parse flat key/value YAML with scalar values and simple lists."""
    try:
        import yaml  # type: ignore

        loaded = yaml.safe_load(text)
        return loaded if isinstance(loaded, dict) else {}
    except ImportError:
        pass

    data: dict[str, Any] = {}
    current_key: str | None = None

    def _parse_scalar(val: str) -> Any:
        val = val.strip()
        if not val:
            return ""
        if (val.startswith('"') and val.endswith('"')) or (
            val.startswith("'") and val.endswith("'")
        ):
            return val[1:-1]
        if val.startswith("[") and val.endswith("]"):
            inner = val[1:-1].strip()
            if not inner:
                return []
            return [_parse_scalar(part) for part in inner.split(",")]
        if val.lower() == "true":
            return True
        if val.lower() == "false":
            return False
        if re.fullmatch(r"-?\d+", val):
            return int(val)
        return val

    def _strip_comment(raw: str) -> str:
        """Cut a trailing `#` comment that sits outside quotes (YAML semantics)."""
        in_single = in_double = False
        for idx, ch in enumerate(raw):
            if ch == "'" and not in_double:
                in_single = not in_single
            elif ch == '"' and not in_single:
                in_double = not in_double
            elif ch == "#" and not in_single and not in_double:
                if idx == 0 or raw[idx - 1] in " \t":
                    return raw[:idx]
        return raw

    for raw_line in text.splitlines():
        line = _strip_comment(raw_line).rstrip()
        if not line.strip():
            continue
        if line.lstrip().startswith("- ") and current_key is not None:
            item = _parse_scalar(line.lstrip()[2:])
            if not isinstance(data.get(current_key), list):
                data[current_key] = []
            data[current_key].append(item)
            continue
        if ":" in line:
            key, _, rest = line.partition(":")
            key = key.strip()
            rest = rest.strip()
            if rest == "":
                data[key] = []
                current_key = key
            else:
                data[key] = _parse_scalar(rest)
                current_key = None
    return data


# ---------------------------------------------------------------------------
# Data models
# ---------------------------------------------------------------------------
@dataclass
class Lesson:
    id: str
    slug: str
    title: str
    track: str
    level: str
    order: int
    language: str
    estimated_minutes: int
    summary: str
    prerequisites: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    path: Path = field(default_factory=Path)

    @property
    def work_dir(self) -> Path:
        return WORK_DIR / self.id

    @property
    def starter_dir(self) -> Path:
        return self.path / "starter"

    @property
    def tests_dir(self) -> Path:
        return self.path / "tests"

    @property
    def solution_dir(self) -> Path:
        return self.path / "solution"

    @property
    def readme_path(self) -> Path:
        return self.path / "README.md"

    @property
    def hints_path(self) -> Path:
        return self.path / "hints.md"

    @property
    def bench_dir(self) -> Path:
        return self.path / "bench"


@dataclass
class Incident:
    id: str
    slug: str
    title: str
    level: str
    language: str
    estimated_minutes: int
    summary: str
    tags: list[str] = field(default_factory=list)
    path: Path = field(default_factory=Path)

    @property
    def work_dir(self) -> Path:
        return WORK_INCIDENTS_DIR / self.id

    @property
    def starter_dir(self) -> Path:
        return self.path / "starter"

    @property
    def tests_dir(self) -> Path:
        return self.path / "tests"

    @property
    def solution_dir(self) -> Path:
        return self.path / "solution"

    @property
    def readme_path(self) -> Path:
        return self.path / "README.md"


def load_lessons() -> list[Lesson]:
    lessons: list[Lesson] = []
    if not CURRICULUM_DIR.exists():
        return lessons

    for manifest in sorted(CURRICULUM_DIR.glob("*/*/lesson.yaml")):
        raw = parse_simple_yaml(manifest.read_text(encoding="utf-8"))
        lessons.append(
            Lesson(
                id=str(raw["id"]),
                slug=str(raw["slug"]),
                title=str(raw["title"]),
                track=str(raw["track"]),
                level=str(raw["level"]),
                order=int(raw.get("order", 999)),
                language=str(raw.get("language", "python")).lower(),
                estimated_minutes=int(raw.get("estimated_minutes", 45)),
                summary=str(raw.get("summary", "")),
                prerequisites=[str(p) for p in raw.get("prerequisites", [])],
                tags=[str(t) for t in raw.get("tags", [])],
                path=manifest.parent,
            )
        )
    lessons.sort(key=lambda l: (l.order, l.id))
    return lessons


def load_incidents() -> list[Incident]:
    incidents: list[Incident] = []
    if not INCIDENTS_DIR.exists():
        return incidents
    for manifest in sorted(INCIDENTS_DIR.glob("*/incident.yaml")):
        raw = parse_simple_yaml(manifest.read_text(encoding="utf-8"))
        incidents.append(
            Incident(
                id=str(raw["id"]),
                slug=str(raw["slug"]),
                title=str(raw["title"]),
                level=str(raw["level"]),
                language=str(raw.get("language", "python")).lower(),
                estimated_minutes=int(raw.get("estimated_minutes", 45)),
                summary=str(raw.get("summary", "")),
                tags=[str(t) for t in raw.get("tags", [])],
                path=manifest.parent,
            )
        )
    incidents.sort(key=lambda inc: inc.id)
    return incidents


def find_incident(incident_id: str, incidents: list[Incident]) -> Incident:
    for inc in incidents:
        if inc.id == incident_id or inc.slug == incident_id:
            return inc
    print(f"Error: incident '{incident_id}' not found. Run `./learn incident list` to see available labs.", file=sys.stderr)
    sys.exit(1)


def find_lesson(lesson_id: str, lessons: list[Lesson]) -> Lesson:
    for lesson in lessons:
        if lesson.id == lesson_id or lesson.slug == lesson_id:
            return lesson
    print(f"Error: lesson '{lesson_id}' not found. Run `./learn list` to see available lessons.", file=sys.stderr)
    sys.exit(1)


def load_progress() -> dict[str, Any]:
    if not PROGRESS_FILE.exists():
        return {"completed": {}, "started": {}}
    try:
        return json.loads(PROGRESS_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {"completed": {}, "started": {}}


def save_progress(progress: dict[str, Any]) -> None:
    PROGRESS_FILE.write_text(json.dumps(progress, indent=2, sort_keys=True) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# Polyglot Test Runners
# ---------------------------------------------------------------------------
def _require_tool(binary: str, install_hint: str) -> None:
    if shutil.which(binary) is None:
        print(f"Error: required toolchain '{binary}' was not found on PATH.", file=sys.stderr)
        print(f"Install hint: {install_hint}", file=sys.stderr)
        sys.exit(2)


def run_python_tests(item: Lesson | Incident, target_dir: Path) -> int:
    env = os.environ.copy()
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = str(target_dir) + (os.pathsep + existing_pp if existing_pp else "")
    cmd = [sys.executable, "-m", "unittest", "discover", "-s", str(item.tests_dir), "-v"]
    proc = subprocess.run(cmd, env=env, cwd=str(target_dir))
    return proc.returncode


def run_go_tests(item: Lesson | Incident, target_dir: Path, go_args: list[str] | None = None) -> int:
    _require_tool("go", "https://go.dev/dl/ or `brew install go`")
    with tempfile.TemporaryDirectory(prefix=f"learn-go-{item.id}-") as tmp:
        stage = Path(tmp)
        # Copy go.mod from starter (or target_dir if present)
        for mod_src in [target_dir / "go.mod", item.starter_dir / "go.mod", item.path / "go.mod"]:
            if mod_src.exists():
                shutil.copy2(mod_src, stage / "go.mod")
                break
        # Copy learner/solution source files
        for src in target_dir.glob("*.go"):
            shutil.copy2(src, stage / src.name)
        # Copy official tests (overwriting any accidental test edits)
        for tst in item.tests_dir.glob("*_test.go"):
            shutil.copy2(tst, stage / tst.name)

        env = os.environ.copy()
        if "GOCACHE" not in env:
            env["GOCACHE"] = str(Path(tempfile.gettempdir()) / "learn-go-cache")
        cmd = ["go", "test", *(go_args if go_args is not None else ["-v", "./..."])]
        proc = subprocess.run(cmd, env=env, cwd=str(stage))
        return proc.returncode


def run_rust_tests(item: Lesson | Incident, target_dir: Path) -> int:
    _require_tool("cargo", "https://rustup.rs/")
    with tempfile.TemporaryDirectory(prefix=f"learn-rs-{item.id}-") as tmp:
        stage = Path(tmp)
        shutil.copytree(target_dir, stage, dirs_exist_ok=True)
        if item.tests_dir.exists():
            shutil.copytree(item.tests_dir, stage / "tests", dirs_exist_ok=True)
        proc = subprocess.run(["cargo", "test", "--", "--nocapture"], cwd=str(stage))
        return proc.returncode


def run_c_tests(item: Lesson | Incident, target_dir: Path) -> int:
    _require_tool("cc", "Install Xcode Command Line Tools (`xcode-select --install`) or gcc/clang")
    with tempfile.TemporaryDirectory(prefix=f"learn-c-{item.id}-") as tmp:
        stage = Path(tmp)
        sources = list(target_dir.glob("*.c")) + list(item.tests_dir.glob("*.c"))
        out_bin = stage / "test_runner"
        compile_cmd = [
            "cc",
            "-Wall",
            "-Wextra",
            "-Werror",
            f"-I{target_dir}",
            *[str(s) for s in sources],
            "-o",
            str(out_bin),
        ]
        comp = subprocess.run(compile_cmd)
        if comp.returncode != 0:
            return comp.returncode
        return subprocess.run([str(out_bin)]).returncode


def execute_lesson_tests(item: Lesson | Incident, target_dir: Path) -> int:
    if item.language == "python":
        return run_python_tests(item, target_dir)
    if item.language == "go":
        return run_go_tests(item, target_dir)
    if item.language == "rust":
        return run_rust_tests(item, target_dir)
    if item.language == "c":
        return run_c_tests(item, target_dir)
    print(f"Error: unsupported language '{item.language}'", file=sys.stderr)
    return 1


# ---------------------------------------------------------------------------
# Subcommands
# ---------------------------------------------------------------------------
def cmd_doctor(_args: argparse.Namespace) -> None:
    print("Toolchain Check\n" + "=" * 50)
    checks = [
        (
            "python3",
            ["python3", "--version"],
            "Core / Algos / Git / AI / Security",
            "Install Python 3.9+ from https://www.python.org/downloads/ or run `brew install python` (macOS) / `sudo apt install python3` (Debian/Ubuntu).",
            None,
        ),
        (
            "go",
            ["go", "version"],
            "Networking / Storage / Distributed / Cloud",
            "Install Go from https://go.dev/dl/ or run `brew install go` (macOS) / `sudo apt install golang-go` (Debian/Ubuntu).",
            None,
        ),
        (
            "cargo",
            ["cargo", "--version"],
            "OS / Systems / Compilers (optional until Track 03/10)",
            "Install Rust via rustup: `curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh`, then restart your shell or run `source \"$HOME/.cargo/env\"`.",
            "Optional for now, but required starting with Track 03 (Systems) and Track 10 (Compilers).",
        ),
        (
            "git",
            ["git", "--version"],
            "Version Control & Repo Workflow",
            "Install Git from https://git-scm.com/downloads or run `brew install git` (macOS) / `sudo apt install git` (Debian/Ubuntu).",
            None,
        ),
    ]
    gaps: list[tuple[str, str, str, str, str | None]] = []
    for name, cmd, tracks, install_hint, note in checks:
        path = shutil.which(name)
        if path:
            try:
                out = subprocess.check_output(cmd, stderr=subprocess.STDOUT, text=True).strip().splitlines()[0]
                status = f"OK   ({out})"
            except Exception:
                status = "WARN (found on PATH, version check failed)"
                gaps.append((name, "warn", tracks, install_hint, note))
        else:
            status = "MISS (not installed)"
            gaps.append((name, "missing", tracks, install_hint, note))
        print(f"  {name:<8} {status:<42} | {tracks}")

    if not gaps:
        print("\nAll required toolchains are ready. Run `./learn next` to pick your first lesson.")
        return

    print("\nWhat to do next:")
    for name, kind, tracks, install_hint, note in gaps:
        if kind == "missing":
            print(f"  {name} is not installed (needed for: {tracks}).")
        else:
            print(f"  {name} was found on PATH but its version check failed (needed for: {tracks}).")
        if note:
            print(f"    Note: {note}")
        print(f"    Fix:  {install_hint}")
        if kind == "warn":
            print("          If it stays broken, reinstall the toolchain using the command above.")
    print("  After installing, open a new terminal (or reload your shell) and re-run `./learn doctor`.")


def cmd_list(args: argparse.Namespace) -> None:
    lessons = load_lessons()
    progress = load_progress()
    completed = progress.get("completed", {})

    filtered = []
    for l in lessons:
        if args.track and args.track not in l.track:
            continue
        if args.level and l.level.upper() != args.level.upper():
            continue
        if args.lang and l.language.lower() != args.lang.lower():
            continue
        is_done = l.id in completed
        if args.status == "done" and not is_done:
            continue
        if args.status == "todo" and is_done:
            continue
        filtered.append(l)

    if not filtered:
        print("No lessons matched your filters.")
        return

    print(f"{'Done':<5} {'ID':<7} {'Lvl':<4} {'Lang':<7} {'Time':<6} {'Title':<42} {'Track'}")
    print("-" * 100)
    for l in filtered:
        mark = "[x]" if l.id in completed else "[ ]"
        print(
            f"{mark:<5} {l.id:<7} {l.level:<4} {l.language:<7} "
            f"{str(l.estimated_minutes) + 'm':<6} {l.title:<42} {l.track}"
        )


def cmd_info(args: argparse.Namespace) -> None:
    lessons = load_lessons()
    lesson = find_lesson(args.lesson, lessons)
    progress = load_progress()
    done = lesson.id in progress.get("completed", {})

    print(f"{lesson.id} — {lesson.title}")
    print("=" * 60)
    print(f"Track:         {lesson.track}")
    print(f"Difficulty:    {LEVEL_LABELS.get(lesson.level, lesson.level)}")
    print(f"Language:      {lesson.language}")
    print(f"Est. Time:     {lesson.estimated_minutes} min")
    print(f"Prerequisites: {', '.join(lesson.prerequisites) if lesson.prerequisites else 'None'}")
    print(f"Tags:          {', '.join(lesson.tags)}")
    print(f"Status:        {'Completed' if done else 'Not completed'}")
    print(f"Reading:       {lesson.readme_path.relative_to(REPO_ROOT)}")
    if lesson.summary:
        print(f"\nSummary:\n  {lesson.summary}")
    print(f"\nNext step: run `./learn start {lesson.id}` to create your workspace.")


def cmd_start(args: argparse.Namespace) -> None:
    lessons = load_lessons()
    lesson = find_lesson(args.lesson, lessons)

    if lesson.work_dir.exists():
        if not args.force:
            print(f"Workspace already exists at {lesson.work_dir.relative_to(REPO_ROOT)}")
            print(f"Edit the files there, or run `./learn start {lesson.id} --force` to reset.")
            return
        shutil.rmtree(lesson.work_dir)

    lesson.work_dir.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(lesson.starter_dir, lesson.work_dir)

    progress = load_progress()
    progress.setdefault("started", {})[lesson.id] = datetime.now(timezone.utc).isoformat()
    save_progress(progress)

    print(f"Started lesson {lesson.id}: {lesson.title}")
    print(f"  1. Read:  {lesson.readme_path.relative_to(REPO_ROOT)}")
    print(f"  2. Code:  {lesson.work_dir.relative_to(REPO_ROOT)}/")
    print(f"  3. Test:  ./learn test {lesson.id}")
    print(f"  4. Stuck? ./learn hint {lesson.id}")


def cmd_test(args: argparse.Namespace) -> None:
    lessons = load_lessons()

    if args.all:
        failed: list[str] = []
        for lesson in lessons:
            target = lesson.solution_dir if args.solution else lesson.work_dir
            if not target.exists():
                print(f"[SKIP] {lesson.id} ({lesson.title}) — not started")
                continue
            print(f"\n>>> Testing {lesson.id}: {lesson.title} ({lesson.language})")
            rc = execute_lesson_tests(lesson, target)
            if rc != 0:
                failed.append(lesson.id)
        if failed:
            print(f"\nFAILED lessons: {', '.join(failed)}", file=sys.stderr)
            sys.exit(1)
        print("\nAll tested lessons PASSED!")
        return

    if not args.lesson:
        print("Error: specify a lesson ID (e.g. `./learn test 01-02`) or `--all`.", file=sys.stderr)
        sys.exit(1)

    lesson = find_lesson(args.lesson, lessons)
    target = lesson.solution_dir if args.solution else lesson.work_dir

    if not target.exists():
        print(f"Workspace not found for {lesson.id}. Run `./learn start {lesson.id}` first.", file=sys.stderr)
        sys.exit(1)

    mode = "REFERENCE SOLUTION" if args.solution else "YOUR WORKSPACE"
    print(f"Evaluating {lesson.id} — {lesson.title} [{lesson.language}] ({mode})\n")
    rc = execute_lesson_tests(lesson, target)

    if rc == 0:
        print(f"\nPASS: {lesson.id} ({lesson.title}) passed all tests!")
        if not args.solution:
            progress = load_progress()
            progress.setdefault("completed", {})[lesson.id] = datetime.now(timezone.utc).isoformat()
            save_progress(progress)
            print("Progress saved! Run `./learn next` to see your next recommended lesson.")
    else:
        print(f"\nFAIL: Some tests failed for {lesson.id}. Need a nudge? Run `./learn hint {lesson.id}`.")
        sys.exit(rc)


def cmd_hint(args: argparse.Namespace) -> None:
    lessons = load_lessons()
    lesson = find_lesson(args.lesson, lessons)
    if not lesson.hints_path.exists():
        print(f"No hints file found for {lesson.id}.")
        return

    text = lesson.hints_path.read_text(encoding="utf-8")
    sections = re.split(r"(?m)^##\s+", text)
    hints = [s.strip() for s in sections[1:] if s.strip()]
    if not hints:
        print(text)
        return

    level = args.level
    if level < 1 or level > len(hints):
        print(f"Hint level must be between 1 and {len(hints)}.", file=sys.stderr)
        sys.exit(1)

    print(f"Hint {level}/{len(hints)} for {lesson.id} — {lesson.title}\n" + "-" * 60)
    print(hints[level - 1])
    if level < len(hints):
        print(f"\n(Need more help? Run `./learn hint {lesson.id} --level {level + 1}`)")


def cmd_solution(args: argparse.Namespace) -> None:
    lessons = load_lessons()
    lesson = find_lesson(args.lesson, lessons)
    print(f"Reference solution for {lesson.id}: {lesson.solution_dir.relative_to(REPO_ROOT)}/")
    for f in sorted(lesson.solution_dir.iterdir()):
        print(f"  - {f.relative_to(REPO_ROOT)}")

    if args.diff and lesson.work_dir.exists():
        print("\nDiff (your work vs. reference solution):")
        subprocess.run(["diff", "-ru", str(lesson.work_dir), str(lesson.solution_dir)])


def cmd_status(_args: argparse.Namespace) -> None:
    lessons = load_lessons()
    progress = load_progress()
    completed = set(progress.get("completed", {}).keys())

    total = len(lessons)
    done = sum(1 for l in lessons if l.id in completed)
    pct = int((done / total) * 100) if total else 0
    bar_len = 24
    filled = int((done / total) * bar_len) if total else 0
    bar = "#" * filled + "-" * (bar_len - filled)

    print(f"Overall Progress: [{bar}] {done}/{total} ({pct}%)\n")

    print("By Difficulty:")
    for lvl in ["L1", "L2", "L3", "L4"]:
        lvl_lessons = [l for l in lessons if l.level == lvl]
        if not lvl_lessons:
            continue
        lvl_done = sum(1 for l in lvl_lessons if l.id in completed)
        print(f"  {LEVEL_LABELS[lvl]:<26} {lvl_done}/{len(lvl_lessons)}")

    print("\nBy Track:")
    tracks: dict[str, list[Lesson]] = {}
    for l in lessons:
        tracks.setdefault(l.track, []).append(l)
    for track, t_lessons in sorted(tracks.items()):
        t_done = sum(1 for l in t_lessons if l.id in completed)
        print(f"  {track:<26} {t_done}/{len(t_lessons)}")


def cmd_next(_args: argparse.Namespace) -> None:
    lessons = load_lessons()
    progress = load_progress()
    completed = set(progress.get("completed", {}).keys())

    for l in lessons:
        if l.id in completed:
            continue
        missing = [p for p in l.prerequisites if p not in completed]
        if not missing:
            print(f"Next Recommended Lesson: {l.id} — {l.title}")
            print(f"  Track:    {l.track}")
            print(f"  Level:    {LEVEL_LABELS.get(l.level, l.level)}")
            print(f"  Language: {l.language}")
            print(f"  Reading:  {l.readme_path.relative_to(REPO_ROOT)}")
            print(f"\nRun `./learn start {l.id}` to begin!")
            return

    if len(completed) >= len(lessons) and lessons:
        print("Congratulations! You've completed all currently available lessons.")
    else:
        print("No unlocked lessons found (check prerequisite IDs).")


def cmd_sync_indexes(_args: argparse.Namespace) -> None:
    script = REPO_ROOT / "tools" / "generate_indexes.py"
    rc = subprocess.run([sys.executable, str(script)]).returncode
    sys.exit(rc)


def cmd_bench(args: argparse.Namespace) -> None:
    lessons = load_lessons()
    lesson = find_lesson(args.lesson, lessons)
    target = lesson.solution_dir if args.solution else lesson.work_dir

    if not target.exists():
        print(f"Workspace not found for {lesson.id}. Run `./learn start {lesson.id}` first.", file=sys.stderr)
        sys.exit(1)

    mode = "REFERENCE SOLUTION" if args.solution else "YOUR WORKSPACE"
    print(f"Benchmarking {lesson.id} — {lesson.title} [{lesson.language}] ({mode})\n")

    if lesson.language == "python":
        bench_scripts = sorted(lesson.bench_dir.glob("bench_*.py")) if lesson.bench_dir.exists() else []
        if not bench_scripts:
            print(f"No Python benchmarks found for {lesson.id}.", file=sys.stderr)
            sys.exit(1)
        env = os.environ.copy()
        existing_pp = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = str(target) + (os.pathsep + existing_pp if existing_pp else "")
        for script in bench_scripts:
            rc = subprocess.run([sys.executable, str(script)], env=env, cwd=str(target)).returncode
            if rc != 0:
                sys.exit(rc)
        return

    if lesson.language == "go":
        rc = run_go_tests(lesson, target, go_args=["-bench=.", "-benchmem", "-run=^$", "./..."])
        if rc != 0:
            sys.exit(rc)
        return

    print(f"Benchmarks are not yet supported for language '{lesson.language}'.", file=sys.stderr)
    sys.exit(1)


def cmd_incident(args: argparse.Namespace) -> None:
    incidents = load_incidents()
    progress = load_progress()

    if args.incident_action == "list":
        if not incidents:
            print("No incident labs found.")
            return
        completed = progress.get("incidents_completed", {})
        print(f"{'Done':<5} {'ID':<8} {'Lvl':<4} {'Lang':<7} {'Time':<6} {'Title'}")
        print("-" * 78)
        for inc in incidents:
            mark = "[x]" if inc.id in completed else "[ ]"
            print(
                f"{mark:<5} {inc.id:<8} {inc.level:<4} {inc.language:<7} "
                f"{str(inc.estimated_minutes) + 'm':<6} {inc.title}"
            )
        return

    if args.incident_action == "start":
        inc = find_incident(args.incident, incidents)
        if inc.work_dir.exists():
            if not args.force:
                print(f"Incident workspace already exists at {inc.work_dir.relative_to(REPO_ROOT)}")
                print(f"Edit files there, or run `./learn incident start {inc.id} --force` to reset.")
                return
            shutil.rmtree(inc.work_dir)
        inc.work_dir.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(inc.starter_dir, inc.work_dir)
        print(f"Started incident lab {inc.id}: {inc.title}")
        print(f"  1. Alert & Brief: {inc.readme_path.relative_to(REPO_ROOT)}")
        print(f"  2. Patch Code:    {inc.work_dir.relative_to(REPO_ROOT)}/")
        print(f"  3. Verify Fix:    ./learn incident test {inc.id}")
        return

    if args.incident_action == "test":
        if args.all:
            failed: list[str] = []
            for inc in incidents:
                target = inc.solution_dir if args.solution else inc.work_dir
                if not target.exists():
                    print(f"[SKIP] {inc.id} ({inc.title}) — not started")
                    continue
                print(f"\n>>> Testing Incident {inc.id}: {inc.title} ({inc.language})")
                rc = execute_lesson_tests(inc, target)
                if rc != 0:
                    failed.append(inc.id)
            if failed:
                print(f"\nFAILED incidents: {', '.join(failed)}", file=sys.stderr)
                sys.exit(1)
            print("\nAll tested incidents PASSED!")
            return

        if not args.incident:
            print("Error: specify an incident ID (e.g. `./learn incident test inc-01`) or `--all`.", file=sys.stderr)
            sys.exit(1)
        inc = find_incident(args.incident, incidents)
        target = inc.solution_dir if args.solution else inc.work_dir
        if not target.exists():
            print(f"Workspace not found for {inc.id}. Run `./learn incident start {inc.id}` first.", file=sys.stderr)
            sys.exit(1)
        mode = "REFERENCE FIX" if args.solution else "YOUR WORKSPACE"
        print(f"Evaluating Incident {inc.id} — {inc.title} [{inc.language}] ({mode})\n")
        rc = execute_lesson_tests(inc, target)
        if rc == 0:
            print(f"\nPASS: Incident {inc.id} resolved!")
            if not args.solution:
                progress.setdefault("incidents_completed", {})[inc.id] = datetime.now(timezone.utc).isoformat()
                save_progress(progress)
        else:
            print(f"\nFAIL: Incident {inc.id} still reproduces failures.")
            sys.exit(rc)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="./learn",
        description="Self-paced Software Engineering Mastery CLI",
    )
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("doctor", help="Check installed language toolchains")

    p_list = sub.add_parser("list", help="List available lessons")
    p_list.add_argument("--track", help="Filter by track substring (e.g. distributed)")
    p_list.add_argument("--level", choices=["L1", "L2", "L3", "L4"], help="Filter by difficulty level")
    p_list.add_argument("--lang", choices=["python", "go", "rust", "c"], help="Filter by language")
    p_list.add_argument("--status", choices=["todo", "done"], help="Filter by completion status")

    p_info = sub.add_parser("info", help="Show details for a lesson")
    p_info.add_argument("lesson", help="Lesson ID or slug (e.g. 01-02)")

    p_start = sub.add_parser("start", help="Copy starter code into work/<lesson-id>/")
    p_start.add_argument("lesson", help="Lesson ID or slug")
    p_start.add_argument("--force", action="store_true", help="Reset existing workspace")

    p_test = sub.add_parser("test", help="Run automated tests & evaluation for a lesson")
    p_test.add_argument("lesson", nargs="?", help="Lesson ID or slug")
    p_test.add_argument("--solution", action="store_true", help="Test reference solution instead of work/")
    p_test.add_argument("--all", action="store_true", help="Test all available lessons")

    p_hint = sub.add_parser("hint", help="Reveal progressive hints for a lesson")
    p_hint.add_argument("lesson", help="Lesson ID or slug")
    p_hint.add_argument("--level", type=int, default=1, help="Hint level (1, 2, or 3)")

    p_sol = sub.add_parser("solution", help="Show reference solution path (and optional diff)")
    p_sol.add_argument("lesson", help="Lesson ID or slug")
    p_sol.add_argument("--diff", action="store_true", help="Diff your work against reference solution")

    sub.add_parser("status", help="Show your learning progress")
    sub.add_parser("next", help="Recommend the next lesson to tackle")
    sub.add_parser("sync-indexes", help="Regenerate PATH_SEQUENTIAL.md, PATH_BY_LEVEL.md, and tracks/*.md")

    p_bench = sub.add_parser("bench", help="Run performance benchmarks for a lesson")
    p_bench.add_argument("lesson", help="Lesson ID or slug (e.g. 01-02)")
    p_bench.add_argument("--solution", action="store_true", help="Benchmark reference solution instead of work/")

    p_inc = sub.add_parser("incident", help="Practice production incident debugging labs")
    inc_sub = p_inc.add_subparsers(dest="incident_action", required=True)
    inc_sub.add_parser("list", help="List available production incident labs")

    inc_start = inc_sub.add_parser("start", help="Start an incident lab in work/incidents/<id>/")
    inc_start.add_argument("incident", help="Incident ID or slug (e.g. inc-01)")
    inc_start.add_argument("--force", action="store_true", help="Reset existing incident workspace")

    inc_test = inc_sub.add_parser("test", help="Verify your fix against the incident simulation suite")
    inc_test.add_argument("incident", nargs="?", help="Incident ID or slug")
    inc_test.add_argument("--solution", action="store_true", help="Test reference fix instead of work/")
    inc_test.add_argument("--all", action="store_true", help="Test all available incident labs")

    return p


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    dispatch = {
        "doctor": cmd_doctor,
        "list": cmd_list,
        "info": cmd_info,
        "start": cmd_start,
        "test": cmd_test,
        "hint": cmd_hint,
        "solution": cmd_solution,
        "status": cmd_status,
        "next": cmd_next,
        "sync-indexes": cmd_sync_indexes,
        "bench": cmd_bench,
        "incident": cmd_incident,
    }
    dispatch[args.command](args)


if __name__ == "__main__":
    main()
