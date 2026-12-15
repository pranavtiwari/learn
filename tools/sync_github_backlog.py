#!/usr/bin/env python3
"""
Validate curriculum/lesson_plan.json, regenerate ROADMAP.md, and sync
planned learning units as idempotent GitHub labels, milestones, and issues.

Zero third-party dependencies (Python 3.9+ stdlib only).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
PLAN_PATH = REPO_ROOT / "curriculum" / "lesson_plan.json"
TRACKS_YAML_PATH = REPO_ROOT / "curriculum" / "tracks.yaml"
ROADMAP_PATH = REPO_ROOT / "ROADMAP.md"

sys.path.insert(0, str(REPO_ROOT / "tools"))
from learn import load_lessons  # noqa: E402

LEVEL_COLORS = {
    "L1": "0e8a16",
    "L2": "0075ca",
    "L3": "d93f0b",
    "L4": "5319e7",
}

LANGUAGE_COLORS = {
    "python": "3572a5",
    "go": "00add8",
    "rust": "dea584",
}

TRACK_COLOR_PALETTE = [
    "1d76db",
    "0e8a16",
    "5319e7",
    "fbca04",
    "d93f0b",
    "006b75",
    "b60205",
    "c2e0c6",
    "bfdadc",
    "d4c5f9",
    "fef2c0",
    "f9d0c4",
    "c5def5",
    "e99695",
    "0052cc",
    "006b75",
    "5319e7",
    "1d76db",
]


def load_tracks_yaml(path: Path = TRACKS_YAML_PATH) -> list[dict[str, str]]:
    """Parse curriculum/tracks.yaml using PyYAML if available, else stdlib fallback."""
    text = path.read_text(encoding="utf-8")
    try:
        import yaml  # type: ignore

        loaded = yaml.safe_load(text)
        if isinstance(loaded, dict) and isinstance(loaded.get("tracks"), list):
            return [
                {k: str(v) for k, v in item.items()}
                for item in loaded["tracks"]
                if isinstance(item, dict)
            ]
    except ImportError:
        pass

    tracks: list[dict[str, str]] = []
    current: dict[str, str] | None = None
    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#") or stripped == "tracks:":
            continue
        if stripped.startswith("- "):
            if current is not None:
                tracks.append(current)
            current = {}
            stripped = stripped[2:].strip()
        if ":" in stripped and current is not None:
            key, _, val = stripped.partition(":")
            key = key.strip()
            val = val.strip()
            if (val.startswith('"') and val.endswith('"')) or (
                val.startswith("'") and val.endswith("'")
            ):
                val = val[1:-1]
            current[key] = val
    if current is not None:
        tracks.append(current)
    return tracks


def load_plan(path: Path = PLAN_PATH) -> dict[str, Any]:
    """Load the master lesson plan JSON."""
    return json.loads(path.read_text(encoding="utf-8"))


def validate_plan(plan: dict[str, Any]) -> list[str]:
    """Validate structural integrity, published lesson parity, and DAG acyclicity."""
    errors: list[str] = []
    expected_tracks = load_tracks_yaml()
    expected_by_id = {t["id"]: t for t in expected_tracks}

    tracks = plan.get("tracks")
    if not isinstance(tracks, list):
        return ["Plan must contain a 'tracks' list."]

    plan_track_ids = [t.get("id") for t in tracks]
    if plan_track_ids != [t["id"] for t in expected_tracks]:
        errors.append(
            f"Track list mismatch against tracks.yaml: expected {[t['id'] for t in expected_tracks]}, got {plan_track_ids}"
        )

    unit_by_id: dict[str, dict[str, Any]] = {}
    seen_track_slugs: set[tuple[str, str]] = set()

    for track in tracks:
        tid = track.get("id", "")
        expected_meta = expected_by_id.get(tid)
        if expected_meta:
            if track.get("language") != expected_meta.get("language"):
                errors.append(
                    f"Track {tid} language mismatch: {track.get('language')} != {expected_meta.get('language')}"
                )
            if track.get("name") != expected_meta.get("name"):
                errors.append(
                    f"Track {tid} name mismatch: {track.get('name')} != {expected_meta.get('name')}"
                )

        units = track.get("units", [])
        if not (5 <= len(units) <= 8):
            errors.append(f"Track {tid} has {len(units)} units; expected 5-8.")

        for unit in units:
            uid = unit.get("id", "")
            slug = unit.get("slug", "")
            if not uid or not slug:
                errors.append(f"Unit in track {tid} missing id or slug: {unit}")
                continue
            if uid in unit_by_id:
                errors.append(f"Duplicate unit ID: {uid}")
            unit_by_id[uid] = unit

            if (tid, slug) in seen_track_slugs:
                errors.append(f"Duplicate (track, slug): ({tid}, {slug})")
            seen_track_slugs.add((tid, slug))

            if unit.get("track") != tid:
                errors.append(f"Unit {uid} track field {unit.get('track')} != {tid}")
            if unit.get("level") not in LEVEL_COLORS:
                errors.append(f"Unit {uid} invalid level: {unit.get('level')}")
            if unit.get("language") not in LANGUAGE_COLORS:
                errors.append(f"Unit {uid} invalid language: {unit.get('language')}")
            if unit.get("status") not in {"published", "planned"}:
                errors.append(f"Unit {uid} invalid status: {unit.get('status')}")
            if not isinstance(unit.get("estimated_minutes"), int) or unit["estimated_minutes"] <= 0:
                errors.append(f"Unit {uid} invalid estimated_minutes: {unit.get('estimated_minutes')}")
            if not unit.get("summary"):
                errors.append(f"Unit {uid} missing summary")
            if not unit.get("learning_objectives"):
                errors.append(f"Unit {uid} missing learning_objectives")
            if not unit.get("deliverable"):
                errors.append(f"Unit {uid} missing deliverable")

    # Cross-check against published lessons on disk
    disk_lessons = {lesson.id: lesson for lesson in load_lessons()}
    plan_published = {uid: u for uid, u in unit_by_id.items() if u.get("status") == "published"}

    if set(disk_lessons.keys()) != set(plan_published.keys()):
        missing = sorted(set(disk_lessons.keys()) - set(plan_published.keys()))
        extra = sorted(set(plan_published.keys()) - set(disk_lessons.keys()))
        errors.append(f"Published lesson set mismatch. Missing in plan: {missing}; extra in plan: {extra}")

    for uid, lesson in disk_lessons.items():
        u = unit_by_id.get(uid)
        if not u:
            continue
        for field_name, disk_val in [
            ("slug", lesson.slug),
            ("title", lesson.title),
            ("track", lesson.track),
            ("level", lesson.level),
            ("language", lesson.language),
            ("estimated_minutes", lesson.estimated_minutes),
            ("summary", lesson.summary),
            ("prerequisites", lesson.prerequisites),
        ]:
            if u.get(field_name) != disk_val:
                errors.append(
                    f"Published unit {uid} field '{field_name}' mismatch: plan={u.get(field_name)!r} vs disk={disk_val!r}"
                )
        readme_rel = u.get("readme_path")
        if not readme_rel or not (REPO_ROOT / readme_rel).is_file():
            errors.append(f"Published unit {uid} readme_path missing or not found: {readme_rel!r}")

    # Validate prerequisites exist and form a DAG (Kahn's algorithm)
    in_degree: dict[str, int] = {uid: 0 for uid in unit_by_id}
    dependents: dict[str, list[str]] = {uid: [] for uid in unit_by_id}
    for uid, unit in unit_by_id.items():
        for prereq in unit.get("prerequisites", []):
            if prereq not in unit_by_id:
                errors.append(f"Unit {uid} references unknown prerequisite {prereq!r}")
                continue
            if prereq == uid:
                errors.append(f"Unit {uid} lists itself as prerequisite")
                continue
            in_degree[uid] += 1
            dependents[prereq].append(uid)

    queue = deque(uid for uid, deg in in_degree.items() if deg == 0)
    visited = 0
    while queue:
        cur = queue.popleft()
        visited += 1
        for dep in dependents[cur]:
            in_degree[dep] -= 1
            if in_degree[dep] == 0:
                queue.append(dep)
    if visited != len(unit_by_id):
        cyclic = sorted(uid for uid, deg in in_degree.items() if deg > 0)
        errors.append(f"Prerequisite cycle detected involving units: {cyclic}")

    return errors


def render_roadmap(plan: dict[str, Any]) -> str:
    """Render ROADMAP.md cleanly from curriculum/lesson_plan.json."""
    all_units = [u for t in plan["tracks"] for u in t["units"]]
    published_count = sum(1 for u in all_units if u["status"] == "published")
    planned_count = len(all_units) - published_count

    lines = [
        "# Master Curriculum Roadmap",
        "",
        f"Status legend: `[x]` Published & tested ({published_count}) | `[ ]` Planned ({planned_count}) | **Total:** {len(all_units)} units across {len(plan['tracks'])} tracks",
        "",
    ]
    for track in plan["tracks"]:
        lines.append(f"## Track {track['number']}: {track['name']} (`{track['language']}`)")
        for unit in track["units"]:
            if unit["status"] == "published":
                lines.append(
                    f"- [x] `{unit['id']}` [{unit['title']}]({unit['readme_path']}) ({unit['level']})"
                )
            else:
                lines.append(f"- [ ] `{unit['id']}` {unit['title']} ({unit['level']})")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def unit_directory_hint(unit: dict[str, Any]) -> str:
    """Return the planned lesson directory path matching CONTRIBUTING.md convention."""
    unit_num = unit["id"].split("-", 1)[1]
    return f"curriculum/{unit['track']}/{unit_num}-{unit['slug']}/"


def render_issue_title(unit: dict[str, Any]) -> str:
    return f"[{unit['id']}] {unit['title']}"


def render_issue_body(unit: dict[str, Any], track: dict[str, Any]) -> str:
    prereqs = ", ".join(f"`{p}`" for p in unit["prerequisites"]) if unit["prerequisites"] else "None"
    objectives = "\n".join(f"- {obj}" for obj in unit["learning_objectives"])
    lesson_dir = unit_directory_hint(unit)
    return "\n".join(
        [
            "| Field | Value |",
            "|---|---|",
            f"| **Unit ID** | `{unit['id']}` |",
            f"| **Track** | `{track['id']}` — {track['name']} |",
            f"| **Difficulty** | `{unit['level']}` |",
            f"| **Language** | `{unit['language']}` |",
            f"| **Estimated Time** | {unit['estimated_minutes']} min |",
            f"| **Prerequisites** | {prereqs} |",
            f"| **Planned Path** | `{lesson_dir}` |",
            "",
            "## Summary",
            unit["summary"],
            "",
            "## Learning Objectives",
            objectives,
            "",
            "## Hands-On Deliverable",
            unit["deliverable"],
            "",
            "## Authoring Checklist",
            f"- [ ] Create `{lesson_dir}lesson.yaml` with unit metadata",
            f"- [ ] Write first-principles reading material and exercise spec in `{lesson_dir}README.md`",
            f"- [ ] Write progressive hints (`Level 1`, `Level 2`, `Level 3`) in `{lesson_dir}hints.md`",
            f"- [ ] Add clean starter stubs in `{lesson_dir}starter/`",
            f"- [ ] Add automated grading tests in `{lesson_dir}tests/`",
            f"- [ ] Add idiomatic reference implementation in `{lesson_dir}solution/`",
            "- [ ] Run `./learn sync-indexes`",
            f"- [ ] Verify reference solution passes: `./learn test {unit['id']} --solution`",
            f"- [ ] Verify starter fails cleanly: `./learn start {unit['id']} --force && ./learn test {unit['id']}`",
            "- [ ] Mark unit as `published` in `curriculum/lesson_plan.json` and regenerate `ROADMAP.md`",
            "",
        ]
    )


def build_required_labels(plan: dict[str, Any]) -> list[dict[str, str]]:
    """Build the full set of 26 labels (1 base + 4 levels + 3 languages + 18 tracks)."""
    labels: list[dict[str, str]] = [
        {
            "name": "curriculum-unit",
            "color": "1d76db",
            "description": "Planned learning unit from the master curriculum backlog",
        }
    ]
    for lvl, color in LEVEL_COLORS.items():
        labels.append(
            {
                "name": f"level:{lvl}",
                "color": color,
                "description": f"Difficulty tier {lvl}",
            }
        )
    for lang, color in LANGUAGE_COLORS.items():
        labels.append(
            {
                "name": f"lang:{lang}",
                "color": color,
                "description": f"Primary implementation language: {lang}",
            }
        )
    for idx, track in enumerate(plan["tracks"]):
        desc = f"Track {track['number']}: {track['name']}"
        if len(desc) > 100:
            desc = desc[:97] + "..."
        labels.append(
            {
                "name": f"track:{track['id']}",
                "color": TRACK_COLOR_PALETTE[idx % len(TRACK_COLOR_PALETTE)],
                "description": desc,
            }
        )
    return labels


def build_required_milestones(plan: dict[str, Any]) -> list[dict[str, str]]:
    """Build the 18 per-track milestone definitions."""
    milestones: list[dict[str, str]] = []
    for track in plan["tracks"]:
        milestones.append(
            {
                "track_id": track["id"],
                "title": f"Track {track['number']}: {track['name']}",
                "description": f"{track['description']} (Primary language: {track['language']})",
            }
        )
    return milestones


def resolve_github_token() -> str | None:
    """Resolve GitHub token from environment or `gh auth token` without logging it."""
    for env_var in ("GH_TOKEN", "GITHUB_TOKEN"):
        val = os.environ.get(env_var, "").strip()
        if val:
            return val
    try:
        proc = subprocess.run(
            ["gh", "auth", "token"],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return None


class GitHubClient:
    """Minimal stdlib-only GitHub REST API v3 client with pagination & rate-limit retry."""

    def __init__(self, repo: str, token: str, delay_seconds: float = 0.4) -> None:
        self.repo = repo
        self.base_url = f"https://api.github.com/repos/{repo}"
        self.token = token
        self.delay_seconds = delay_seconds
        self.ssl_context = self._build_ssl_context()

    @staticmethod
    def _build_ssl_context() -> ssl.SSLContext:
        ctx = ssl.create_default_context()
        paths = ssl.get_default_verify_paths()
        if paths.cafile is None and paths.capath is None:
            for candidate in (
                os.environ.get("SSL_CERT_FILE"),
                "/etc/ssl/cert.pem",
                "/etc/ssl/certs/ca-certificates.crt",
            ):
                if candidate and os.path.isfile(candidate):
                    ctx.load_verify_locations(cafile=candidate)
                    return ctx
            try:
                import certifi  # type: ignore

                ctx.load_verify_locations(cafile=certifi.where())
            except ImportError:
                pass
        return ctx

    def request(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
    ) -> Any:
        url = path if path.startswith("https://") else f"{self.base_url}{path}"
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "learn-backlog-sync",
        }
        if data is not None:
            headers["Content-Type"] = "application/json"

        for attempt in range(4):
            req = urllib.request.Request(url, data=data, headers=headers, method=method)
            try:
                with urllib.request.urlopen(req, timeout=20, context=self.ssl_context) as resp:
                    body = resp.read().decode("utf-8")
                    if method == "POST" and self.delay_seconds > 0:
                        time.sleep(self.delay_seconds)
                    return json.loads(body) if body else None
            except urllib.error.HTTPError as exc:
                raw_err = exc.read().decode("utf-8", errors="replace")
                if exc.code in (403, 429) and attempt < 3:
                    retry_after = exc.headers.get("Retry-After")
                    if retry_after and retry_after.isdigit():
                        wait_s = int(retry_after)
                    elif "secondary rate limit" in raw_err.lower():
                        wait_s = 60
                    else:
                        wait_s = 2 ** (attempt + 1)
                    print(
                        f"Rate-limited (HTTP {exc.code}); sleeping {wait_s}s before retry...",
                        file=sys.stderr,
                    )
                    time.sleep(wait_s)
                    continue
                raise RuntimeError(f"GitHub API {method} {url} failed ({exc.code}): {raw_err}") from exc

    def paginate(self, path: str) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        sep = "&" if "?" in path else "?"
        page = 1
        while True:
            items = self.request("GET", f"{path}{sep}per_page=100&page={page}")
            if not items:
                break
            results.extend(items)
            if len(items) < 100:
                break
            page += 1
        return results


def sync_github_backlog(
    plan: dict[str, Any],
    repo: str,
    dry_run: bool,
    track_filter: str | None,
    limit: int | None,
    delay: float,
) -> int:
    """Create missing labels, track milestones, and open issues for planned units."""
    tracks = plan["tracks"]
    if track_filter:
        tracks = [t for t in tracks if t["id"] == track_filter]
        if not tracks:
            print(f"Error: unknown track '{track_filter}'.", file=sys.stderr)
            return 1

    required_labels = build_required_labels(plan)
    required_milestones = build_required_milestones(plan)
    planned_pairs = [
        (track, unit)
        for track in tracks
        for unit in track["units"]
        if unit["status"] == "planned"
    ]
    if limit is not None:
        planned_pairs = planned_pairs[:limit]

    token = resolve_github_token()
    if token is None:
        if dry_run:
            print("DRY-RUN (offline mode — no GitHub token detected in env or gh CLI)")
            print(f"Target repository: {repo}")
            print(f"Labels planned: {len(required_labels)} (1 base + 4 levels + 3 languages + 18 tracks)")
            print(f"Milestones planned: {len(required_milestones)} (one per track)")
            print(f"Open backlog issues planned: {len(planned_pairs)}")
            if planned_pairs:
                sample_track, sample_unit = planned_pairs[0]
                print("\n--- Sample Issue Preview ---")
                print(f"Title: {render_issue_title(sample_unit)}")
                print(
                    "Labels: "
                    + ", ".join(
                        [
                            "curriculum-unit",
                            f"track:{sample_unit['track']}",
                            f"level:{sample_unit['level']}",
                            f"lang:{sample_unit['language']}",
                        ]
                    )
                )
                print(f"Milestone: Track {sample_track['number']}: {sample_track['name']}")
                print(render_issue_body(sample_unit, sample_track))
            return 0

        print(
            "Error: No GitHub authentication found.\n"
            "Run this script in a shell where `gh auth login` is active, or export GH_TOKEN / GITHUB_TOKEN and re-run:\n"
            "  python3 tools/sync_github_backlog.py",
            file=sys.stderr,
        )
        return 1

    client = GitHubClient(repo=repo, token=token, delay_seconds=delay)

    # 1. Labels
    existing_labels = {lbl["name"].lower(): lbl for lbl in client.paginate("/labels")}
    labels_created = 0
    for lbl in required_labels:
        if lbl["name"].lower() in existing_labels:
            continue
        if dry_run:
            print(f"[DRY-RUN] Would create label: {lbl['name']}")
        else:
            client.request("POST", "/labels", lbl)
            print(f"Created label: {lbl['name']}")
        labels_created += 1

    # 2. Milestones
    existing_milestones = {
        ms["title"]: ms["number"] for ms in client.paginate("/milestones?state=all")
    }
    milestones_created = 0
    for ms in required_milestones:
        if ms["title"] in existing_milestones:
            continue
        if dry_run:
            print(f"[DRY-RUN] Would create milestone: {ms['title']}")
            existing_milestones[ms["title"]] = -1
        else:
            created = client.request(
                "POST",
                "/milestones",
                {"title": ms["title"], "description": ms["description"]},
            )
            existing_milestones[ms["title"]] = created["number"]
            print(f"Created milestone #{created['number']}: {ms['title']}")
        milestones_created += 1

    # 3. Issues (skip PRs and any existing issue starting with `[<unit-id>] `)
    existing_unit_ids: set[str] = set()
    id_prefix_re = re.compile(r"^\[(\d{2}-\d{2})\]\s+")
    for item in client.paginate("/issues?state=all"):
        if "pull_request" in item:
            continue
        m = id_prefix_re.match(item.get("title", ""))
        if m:
            existing_unit_ids.add(m.group(1))

    issues_created = 0
    issues_skipped = 0
    for track, unit in planned_pairs:
        if unit["id"] in existing_unit_ids:
            issues_skipped += 1
            continue
        title = render_issue_title(unit)
        labels = [
            "curriculum-unit",
            f"track:{unit['track']}",
            f"level:{unit['level']}",
            f"lang:{unit['language']}",
        ]
        milestone_title = f"Track {track['number']}: {track['name']}"
        milestone_number = existing_milestones[milestone_title]
        if dry_run:
            print(f"[DRY-RUN] Would create issue: {title} (milestone: {milestone_title})")
        else:
            created = client.request(
                "POST",
                "/issues",
                {
                    "title": title,
                    "body": render_issue_body(unit, track),
                    "labels": labels,
                    "milestone": milestone_number,
                },
            )
            print(f"Created issue #{created['number']}: {title}")
        issues_created += 1

    print(
        f"Done ({'dry-run' if dry_run else 'live'}): "
        f"labels_to_create/created={labels_created}, "
        f"milestones_to_create/created={milestones_created}, "
        f"issues_to_create/created={issues_created}, "
        f"issues_skipped_existing={issues_skipped}."
    )
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate curriculum/lesson_plan.json, sync ROADMAP.md, and create GitHub backlog issues."
    )
    parser.add_argument(
        "--repo",
        default=None,
        help="Target GitHub repository owner/name (defaults to repo in lesson_plan.json).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate plan and preview labels, milestones, and issues without writing to GitHub.",
    )
    parser.add_argument(
        "--track",
        default=None,
        help="Optional track ID filter (e.g. 01-algorithms).",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Optional maximum number of issues to create in this run.",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=0.4,
        help="Seconds to pause between GitHub POST requests (default: 0.4).",
    )
    parser.add_argument(
        "--sync-roadmap",
        action="store_true",
        help="Regenerate ROADMAP.md from curriculum/lesson_plan.json and exit.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    plan = load_plan()
    errors = validate_plan(plan)
    if errors:
        print("Validation failed:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    all_units = [u for t in plan["tracks"] for u in t["units"]]
    published = sum(1 for u in all_units if u["status"] == "published")
    planned = len(all_units) - published
    print(
        f"Plan validated: {len(plan['tracks'])} tracks, {len(all_units)} units "
        f"({published} published, {planned} planned)."
    )

    if args.sync_roadmap:
        ROADMAP_PATH.write_text(render_roadmap(plan), encoding="utf-8")
        print(f"Updated {ROADMAP_PATH.relative_to(REPO_ROOT)}.")
        return 0

    repo = args.repo or plan.get("repo", "pranavtiwari/learn")
    return sync_github_backlog(
        plan=plan,
        repo=repo,
        dry_run=args.dry_run,
        track_filter=args.track,
        limit=args.limit,
        delay=args.delay,
    )


if __name__ == "__main__":
    raise SystemExit(main())
