"""Audit a packaged agent zip for prohibited content.

Two independent gates:

* path policy — the archive may contain only `main.py`, install metadata and files
  under `appgen/`; anything else (hand-written task material, staged pipeline,
  evaluator tooling, secrets) is a hit;
* content blacklist — terms that must never appear in the agent source, matched
  case-insensitively on the decoded text of every member.

Any hit makes the script exit non-zero so it can gate a release or CI step.

Usage:
    python scripts/audit_agent_zip.py agent.zip
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
import zipfile

ROOT_FILES = {"main.py", "requirements.txt", "pyproject.toml", "uv.lock"}
RUNTIME_ROOT = "appgen/"

# Terms that must not appear in the packaged agent, in a file name or in the decoded
# text of any member. Matched case-insensitively as substrings.
BLACKLIST = [
    "blueprint",
    "input/official",
    "run_official_tests",
    "tests.json",
    "playwright.official",
    "arc-bench",
    "visual_",
    "api.openai.com",
    "pull request",
    "workbook",
    "worksheet",
    "#REF!",
]

# Task names that must not appear as a path component (a field or a sentence may
# legitimately use the same word, so contents are not scanned for these).
TASK_NAMES = {"12306", "bookstack", "ctrip", "keep", "prestashop", "stackoverflow", "github", "sheet"}

# Members whose contents are binary and should be skipped when scanning contents.
BINARY_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".woff", ".woff2", ".ttf"}


def _path_hits(name: str) -> list[str]:
    hits: list[str] = []
    parts = name.split("/")
    if not (name in ROOT_FILES or name.startswith(RUNTIME_ROOT)):
        hits.append(f"path {name!r} is outside the runtime allowlist")
    for part in parts[:-1]:
        if part.lower() in TASK_NAMES:
            hits.append(f"path {name!r} contains task-name component {part!r}")
    return hits


def audit(archive_path: Path) -> list[str]:
    """Return a list of hit descriptions; empty means clean."""
    hits: list[str] = []
    with zipfile.ZipFile(archive_path) as archive:
        for info in archive.infolist():
            name = info.filename
            hits.extend(_path_hits(name))
            lowered_content = ""
            if not info.is_dir() and Path(name).suffix.lower() not in BINARY_SUFFIXES:
                try:
                    lowered_content = archive.read(info).decode("utf-8", errors="ignore").lower()
                except Exception:  # noqa: BLE001 - a single unreadable member must not hide others
                    lowered_content = ""
            lowered = name.lower()
            for term in BLACKLIST:
                if term.lower() in lowered:
                    hits.append(f"filename {name!r} contains {term!r}")
                if term.lower() in lowered_content:
                    hits.append(f"content of {name!r} contains {term!r}")
    return hits


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="The agent zip to audit")
    args = parser.parse_args()
    if not args.archive.is_file():
        print(f"not found: {args.archive}", file=sys.stderr)
        return 2
    hits = audit(args.archive)
    if hits:
        for hit in hits:
            print(f"HIT  {hit}")
        print(f"{len(hits)} blacklist hit(s) in {args.archive}", file=sys.stderr)
        return 1
    print(f"clean: no blacklist hits in {args.archive}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
