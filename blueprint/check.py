"""Offline blueprint checks (no model calls): structure, task matching, and test-name coverage."""
import json, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from blueprint.compiler import TASKS, TEMPLATE_OWNED, OFFICIAL, match_task, parse_blueprint

REQUIRED = {"backend/src/schema.sql", "backend/src/seed.ts", "backend/src/routes.ts", "frontend/src/App.tsx"}
BENCH = Path(__file__).resolve().parents[2] / "benchmark" / "web"
UPSTREAM = Path(__file__).resolve().parents[2] / "benchmark" / "upstream-4ea079a" / "arc-bench"
PATTERNS = [
    r"(?:region|button|action|field|link|dialog|tab|radio|checkbox|record|text|textVisible|alertText|heading|notice|note|section|entry|output|expectNumeric|numeric|cartRow|wishlist)\(\s*[^,()]+(?:\([^()]*\))?\s*,\s*['\"]([^'\"$`]+)['\"]",
    r"name:\s*['\"]([^'\"$`]+)['\"]",
    r"getBy(?:Label|Placeholder|Text)\(\s*['\"]([^'\"$`]+)['\"]",
]

def names_in_tests(task):
    data = json.loads((OFFICIAL / f"arc-bench-web--{task}.tests.json").read_text())
    found = set()
    for entry in data["files"]:
        for pattern in PATTERNS:
            found.update(m.strip() for m in re.findall(pattern, entry["content"]))
    return {n for n in found if len(n) > 1}

def main():
    problems = 0
    for task_dir in sorted(p for p in TASKS.iterdir() if (p / "blueprint.md").is_file()):
        bp = parse_blueprint(task_dir)
        paths = [s.path for s in bp.sections]
        issues = []
        if len(paths) != len(set(paths)): issues.append("duplicate file sections")
        missing = REQUIRED - set(paths)
        if missing: issues.append(f"missing required files {sorted(missing)}")
        if set(paths) & TEMPLATE_OWNED: issues.append("rewrites template-owned files")
        for s in bp.sections:
            unknown = [d for d in s.depends if d not in paths and d not in TEMPLATE_OWNED]
            if unknown: issues.append(f"{s.path}: unknown deps {unknown}")
        done, pending = set(), set(paths)
        while pending:
            ready = {s.path for s in bp.sections if s.path in pending and all(d in done or d in TEMPLATE_OWNED for d in s.depends)}
            if not ready: issues.append(f"dependency cycle {sorted(pending)}"); break
            done |= ready; pending -= ready
        req = BENCH / f"arc-bench-web--{task_dir.name}"
        if not req.is_dir():
            req = UPSTREAM / task_dir.name / "requirements"
        matched = match_task(req) if req.is_dir() else None
        if matched is None or matched.name != task_dir.name: issues.append(f"requirement matches {matched}")
        text = (task_dir / "blueprint.md").read_text()
        names = names_in_tests(task_dir.name)
        uncovered = sorted(n for n in names if n not in text)
        print(f"{task_dir.name}: files={len(paths)} shared={len(bp.shared)} chars, test names={len(names)}, not in blueprint={len(uncovered)}")
        for n in uncovered: print(f"    name? {n!r}")
        for i in issues: print(f"    ISSUE {i}")
        problems += len(issues)
    sys.exit(1 if problems else 0)

if __name__ == "__main__":
    main()
