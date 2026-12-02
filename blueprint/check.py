"""Offline blueprint checks (no model calls): structure, task matching, test-name coverage, and reference contract zero-FP check."""
import json, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from blueprint.compiler import TASKS, TEMPLATE_OWNED, match_task, parse_blueprint
from blueprint.harness import extract_section_contracts, verify_blueprint_contracts

REPO_ROOT = Path(__file__).resolve().parents[1]
OFFICIAL = REPO_ROOT / "input" / "official"
LOCAL_INPUT = REPO_ROOT / "input"
REFERENCE = REPO_ROOT / "reference"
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

def check_reference_contracts(bp, ref_dir: Path) -> list[str]:
    if not ref_dir.is_dir():
        return []
    is_blueprint_layout = (ref_dir / "frontend" / "src" / "router.tsx").is_file()
    if is_blueprint_layout:
        sources = {
            s.path: (ref_dir / s.path).read_text(encoding="utf-8")
            for s in bp.sections
            if (ref_dir / s.path).is_file()
        }
        diags = verify_blueprint_contracts(bp, sources)
        return [msg for items in diags.values() for msg in items]
    # 13-stage compiler reference layout: verify all ARIA labels, placeholders, and static routes across reference source tree.
    corpus = "\n".join(
        p.read_text(encoding="utf-8")
        for p in sorted(ref_dir.rglob("*"))
        if p.is_file()
        and p.suffix in {".ts", ".tsx", ".sql", ".css"}
        and "node_modules" not in p.parts
        and "dist" not in p.parts
    )
    misses = []
    for s in bp.sections:
        spec = extract_section_contracts(s.path, s.body)
        for label in spec["aria_labels"]:
            if label not in corpus:
                misses.append(f"{s.path}: missing aria-label={label!r} in reference/{bp.task}")
        for ph in spec["placeholders"]:
            if ph not in corpus:
                misses.append(f"{s.path}: missing placeholder={ph!r} in reference/{bp.task}")
        for route in spec["routes"]:
            if route not in corpus:
                misses.append(f"{s.path}: missing route {route!r} in reference/{bp.task}")
    return misses

def find_requirement_dir(task_name: str) -> Path | None:
    candidates = [
        BENCH / f"arc-bench-web--{task_name}",
        UPSTREAM / task_name / "requirements",
        LOCAL_INPUT / task_name / "requirements",
    ]
    return next((c for c in candidates if (c / "requirements.yaml").is_file()), None)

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
        text = (task_dir / "blueprint.md").read_text(encoding="utf-8")
        if not re.search(r"^match:\s*\S+", text, flags=re.M):
            issues.append("missing match: rule")
        req = find_requirement_dir(task_dir.name)
        if req is not None:
            matched = match_task(req)
            if matched is None or matched.name != task_dir.name:
                issues.append(f"requirement matches {matched}")
        contract_misses = check_reference_contracts(bp, REFERENCE / task_dir.name)
        issues.extend(f"reference contract false-positive: {m}" for m in contract_misses)
        names = names_in_tests(task_dir.name)
        uncovered = sorted(n for n in names if n not in text)
        print(
            f"{task_dir.name}: files={len(paths)} shared={len(bp.shared)} chars, "
            f"test names={len(names)}, not in blueprint={len(uncovered)}, "
            f"ref_contract_fp={len(contract_misses)}"
        )
        for n in uncovered: print(f"    name? {n!r}")
        for i in issues: print(f"    ISSUE {i}")
        problems += len(issues)
    sys.exit(1 if problems else 0)

if __name__ == "__main__":
    main()
