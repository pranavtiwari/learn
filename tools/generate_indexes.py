#!/usr/bin/env python3
"""
Generate navigation indexes from curriculum lesson manifests:
  - PATH_SEQUENTIAL.md
  - PATH_BY_LEVEL.md
  - tracks/<track-id>.md
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "tools"))

from learn import LEVEL_LABELS, Lesson, load_lessons  # noqa: E402


TRACK_TITLES = {
    "00-foundations": ("Software Craftsmanship & Engineering Foundations", "python"),
    "01-algorithms": ("Algorithms & Practical Data Structures", "python"),
    "02-version-control": ("Version Control & Engineering Workflow", "python"),
    "03-systems-os": ("Computer Systems, OS & Performance Engineering", "rust"),
    "04-networking": ("Networking & Web Internals", "go"),
    "05-storage-systems": ("Storage Systems & Databases", "go"),
    "06-distributed-systems": ("Distributed Systems", "go"),
    "07-cloud-sre": ("Cloud Deployments, Containers & SRE", "go"),
    "08-cryptography-security": ("Cryptography & Security", "python"),
    "09-ai-systems": ("AI & ML Systems from First Principles", "python"),
    "10-compilers": ("Compilers, Interpreters & Developer Tooling", "rust"),
    "11-data-streaming": ("Data Engineering, Columnar Storage & Streaming", "go"),
    "12-hardware-gpu": ("Hardware Sympathy, Lock-Free Concurrency & GPUs", "rust"),
    "13-simulation-verification": ("Deterministic Simulation, Verification & Reliability", "go"),
    "14-numerical-quant": ("Numerical Computing, Probability & Quantitative Engineering", "python"),
    "15-frontend-crdts": ("Browser Internals, Reactive UI & Local-First CRDTs", "python"),
    "16-system-design-capstones": ("Large-Scale System Design, APIs & Capstones", "go"),
    "17-compression-info-theory": ("Compression & Information Theory", "python"),
    "18-production-observability": ("Production Observability, APM & Ops Tooling", "python"),
    "19-ux-hci": ("User Experience, HCI & Developer Experience", "python"),
    "20-agentic-coding": ("Coding with AI Agents & Agentic Workflows", "python"),
}


def rel_readme(lesson: Lesson, from_root: bool = True) -> str:
    rel = lesson.readme_path.relative_to(REPO_ROOT).as_posix()
    return rel if from_root else f"../{rel}"


def generate_sequential(lessons: list[Lesson]) -> None:
    lines = [
        "# Sequential Learning Path",
        "",
        "Follow these lessons in order for a curated, end-to-end journey from core foundations to distributed systems and AI from scratch.",
        "",
        "> Tip: Run `./learn next` at any time to see the next unlocked lesson based on your progress.",
        "",
        "| # | ID | Lesson | Track | Level | Language | Est. Time | Prerequisites |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for idx, l in enumerate(lessons, start=1):
        prereqs = ", ".join(f"`{p}`" for p in l.prerequisites) if l.prerequisites else "—"
        lines.append(
            f"| {idx} | `{l.id}` | [{l.title}]({rel_readme(l)}) | `{l.track}` | "
            f"**{l.level}** | `{l.language}` | {l.estimated_minutes}m | {prereqs} |"
        )
    lines.append("")
    (REPO_ROOT / "PATH_SEQUENTIAL.md").write_text("\n".join(lines), encoding="utf-8")


def generate_by_level(lessons: list[Lesson]) -> None:
    lines = [
        "# Learning Path by Difficulty Level",
        "",
        "Jump directly to the tier that matches your current experience.",
        "",
    ]
    for lvl in ["L1", "L2", "L3", "L4"]:
        lvl_lessons = [l for l in lessons if l.level == lvl]
        lines.append(f"## {LEVEL_LABELS[lvl]}")
        lines.append("")
        if not lvl_lessons:
            lines.append("_Coming soon — check [ROADMAP.md](ROADMAP.md) for upcoming lessons in this tier._")
            lines.append("")
            continue
        lines.append("| ID | Lesson | Track | Language | Est. Time | Summary |")
        lines.append("|---|---|---|---|---|---|")
        for l in lvl_lessons:
            lines.append(
                f"| `{l.id}` | [{l.title}]({rel_readme(l)}) | `{l.track}` | "
                f"`{l.language}` | {l.estimated_minutes}m | {l.summary} |"
            )
        lines.append("")
    (REPO_ROOT / "PATH_BY_LEVEL.md").write_text("\n".join(lines), encoding="utf-8")


def generate_tracks(lessons: list[Lesson]) -> None:
    tracks_dir = REPO_ROOT / "tracks"
    tracks_dir.mkdir(exist_ok=True)
    by_track: dict[str, list[Lesson]] = {}
    for l in lessons:
        by_track.setdefault(l.track, []).append(l)

    for track_id, (track_name, default_lang) in TRACK_TITLES.items():
        t_lessons = by_track.get(track_id, [])
        lines = [
            f"# Track {track_id[:2]}: {track_name}",
            "",
            f"**Primary Language:** `{default_lang}`",
            "",
        ]
        if not t_lessons:
            lines.append(
                "_No lessons published in this track yet. See [ROADMAP.md](../ROADMAP.md) for the planned syllabus and [CONTRIBUTING.md](../CONTRIBUTING.md) to add a lesson._"
            )
            lines.append("")
        else:
            lines.append("| ID | Lesson | Level | Language | Est. Time | Prerequisites |")
            lines.append("|---|---|---|---|---|---|")
            for l in t_lessons:
                prereqs = ", ".join(f"`{p}`" for p in l.prerequisites) if l.prerequisites else "—"
                lines.append(
                    f"| `{l.id}` | [{l.title}]({rel_readme(l, from_root=False)}) | **{l.level}** | "
                    f"`{l.language}` | {l.estimated_minutes}m | {prereqs} |"
                )
            lines.append("")
        (tracks_dir / f"{track_id}.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    lessons = load_lessons()
    generate_sequential(lessons)
    generate_by_level(lessons)
    generate_tracks(lessons)
    print(f"Synced indexes for {len(lessons)} lesson(s).")


if __name__ == "__main__":
    main()
