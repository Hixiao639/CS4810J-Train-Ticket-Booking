"""Re-run stage 12 only, against the accepted stage-11 design.

Verifies that the per-requirement trigger implementation converges without burning
rounds on output-budget truncation. Stage 11's design is reused unchanged: it is
accepted, and re-running it would consume the run's budget without testing this change.
"""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from infrastructure.compiler import Compiler
from infrastructure.utils.files import save_json
from infrastructure.stages.frontend.triggers.runtime import sync_triggers

root = Path(__file__).resolve().parents[1]
requirement = root.parent / "materials/bookstack/arc-bench-lite--bookstack"
output = root / "outputs/verify-20261108-rerun"

compiler = Compiler(requirement, output, model_log=True, port=33000)
compiler.report = json.loads((compiler.arc_dir / "compilation.json").read_text())
compiler.report["stages"].pop("12_implement_frontend_tdd", None)
compiler.report["status"] = "RUNNING"
compiler.report["continuation"] = "2026-11-08: re-run stage 12 only to verify budget-aware file requests."
save_json(compiler.arc_dir / "compilation.json", compiler.report)

compiler._run("12_implement_frontend_tdd", "implement_frontend_triggers",
    compiler.input_dir, compiler.arc_dir)

stages = compiler.report["stages"]
compiler.report["status"] = "GREEN" if stages["12_implement_frontend_tdd"]["status"] == "GREEN" \
    else "COMPLETED_WITH_FAILURES"
save_json(compiler.arc_dir / "compilation.json", compiler.report)
print("12:", stages["12_implement_frontend_tdd"]["status"])
raise SystemExit(compiler.report["status"] != "GREEN")
