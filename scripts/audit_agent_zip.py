"""Audit a packaged agent zip for task-specific leakage.

Scans both the archive member names and their decoded contents for a blacklist of
task names and task-specific vocabulary. Any hit makes the script exit non-zero so
it can gate a release or CI step. The blacklist is intentionally neutral: it lists
only terms that must never appear in the generic agent, with no reference to why.

Usage:
    python scripts/audit_agent_zip.py agent.zip
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
import zipfile

# Terms that must not appear in the packaged agent, whether in a file name or in the
# decoded text of any member. Matched case-insensitively as substrings. Each term is a
# full task-specific phrase (not a bare word) so unrelated tasks that legitimately use a
# shared dictionary word are not flagged.
BLACKLIST = [
    "pull request",
    "workbook",
    "worksheet",
    "#REF!",
    "arc-bench-web--github",
    "arc-bench-web--sheet",
]

# Directory names that must not exist under blueprint/tasks in the archive. These are
# matched as full path components, so a field named "github" elsewhere is not a hit.
EXCLUDED_TASK_DIRS = ("github", "sheet")

# Members whose contents are binary and should be skipped when scanning contents.
BINARY_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".woff", ".woff2", ".ttf"}


def audit(archive_path: Path) -> list[str]:
    """Return a list of hit descriptions; empty means clean."""
    hits: list[str] = []
    with zipfile.ZipFile(archive_path) as archive:
        for info in archive.infolist():
            name = info.filename
            lowered = name.lower()
            # Directory-name check: a full path component under blueprint/tasks.
            components = [c.lower() for c in name.split("/")]
            for i, comp in enumerate(components[:-1]):
                if comp == "tasks" and i + 1 < len(components) and components[i + 1] in EXCLUDED_TASK_DIRS:
                    hits.append(f"path {name!r} is under excluded task directory {components[i + 1]!r}")
            for term in BLACKLIST:
                if term.lower() in lowered:
                    hits.append(f"filename {name!r} contains {term!r}")
            if info.is_dir() or Path(name).suffix.lower() in BINARY_SUFFIXES:
                continue
            try:
                content = archive.read(info).decode("utf-8", errors="ignore")
            except Exception:  # noqa: BLE001 - a single unreadable member must not hide others
                continue
            lowered_content = content.lower()
            for term in BLACKLIST:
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
