"""Re-run stage 12 for one requirement against real artifacts to verify the assertion guard.

The 2026-11-09 platform run exhausted REQ-2.5 because its generated suite required a
retained control row to stay visible while asserting that a substring of that row's text
was absent. Playwright matches `hasText` as a substring, so no application edit could
satisfy both claims, and the implementation agent spent every round before the
requirement was marked failed.

This script exercises the same code path with the real model: it regenerates REQ-2.5's
suite, runs the acceptance gate, and reports whether the guard rejected a
self-contradicting suite and whether the model then produced a satisfiable one.

Usage: uv run python experiments/verify_stage12_assertion_guard.py [--rid REQ-2.5]
"""

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from infrastructure.shared.models.text import TextModel
from infrastructure.stages.frontend.triggers import implementation
from infrastructure.stages.frontend.triggers.context import load_e2e_context
from infrastructure.stages.frontend.triggers.testing import unsatisfiable_assertions, test_path
from infrastructure.utils.presentation.console import DemoConsole


class RecordingConsole:
    """Keep the panels for the log and report which repair feedback the model received."""

    def __init__(self):
        self.entries = []
        self.feedback = []

    def show(self, title, body=""):
        self.entries.append((title, body))
        if "Repair feedback" in title:
            self.feedback.append(body)
        print(f"[{title}]", flush=True)


class SingleRequirementTree:
    """Present one leaf so the pass regenerates only that requirement's suite."""

    def __init__(self, tree, rid):
        self._tree = tree
        self.leaves = [rid]
        self.requirements = tree.requirements
        self.children = tree.children
        self.own_steps = tree.own_steps


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parents[1] / "outputs/verify-20261109-req25")
    parser.add_argument("--input", type=Path, default=Path(__file__).resolve().parents[1].parent / "materials/bookstack/arc-bench-lite--bookstack")
    parser.add_argument("--rid", default="REQ-2.5")
    parser.add_argument("--max-turns", type=int, default=4)
    args = parser.parse_args()

    output = args.output.resolve()
    arc_dir = output / ".arc"
    tree, schema, backend, ui, interactions, images, contexts = load_e2e_context(arc_dir, args.input)
    suite = output / test_path(args.rid, output)
    if suite.is_file():
        suite.unlink()
    paths = json.loads((arc_dir / "implementation_paths.json").read_text(encoding="utf-8-sig"))
    paths.get("e2e_test", {}).pop(args.rid, None)
    (arc_dir / "implementation_paths.json").write_text(json.dumps(paths, indent=2, ensure_ascii=False) + "\n")

    console = RecordingConsole()
    model = TextModel(json_mode=False, implementation=True)
    report = {"status": "PREPARING", "requirements": {rid: {"status": "NO_DIRECT_TRIGGERS", "triggers": []}
        for rid in tree.requirements if tree.children[rid]}}
    result = implementation.run_trigger_tdd(arc_dir, SingleRequirementTree(tree, args.rid), schema, backend,
        ui, interactions, images, contexts, model, console, report,
        max_turns=args.max_turns, max_tests=2, reuse_tests=False)

    print("\n=== RESULT ===")
    print("status:", result["status"], "summary:", result.get("summary"))
    print("requirement:", json.dumps(result["requirements"].get(args.rid), ensure_ascii=False, indent=2))
    rejects = [item for item in console.feedback if "unsatisfiable" in item]
    print(f"guard rejections: {len(rejects)}")
    for item in rejects:
        print("  -", item.splitlines()[0][:160])
    if suite.is_file():
        remaining = unsatisfiable_assertions(suite.read_text(encoding="utf-8-sig"))
        print("final suite contradictions:", remaining)
    return 0 if result["requirements"].get(args.rid, {}).get("status") == "GREEN" else 1


if __name__ == "__main__":
    raise SystemExit(main())
