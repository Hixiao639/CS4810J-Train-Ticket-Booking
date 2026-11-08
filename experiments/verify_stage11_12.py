"""Re-run only stages 11 and 12 against an already-built application.

The earlier passes (00-10) produced the schema, backend, UI and their tests, and those
artifacts are unchanged by the trigger-registration and retry-limit fixes. Re-running
them would spend most of a run's tokens on work that cannot exercise the change.

Stage 11 is re-run rather than reused because the previous design is one of the inputs
under test: `trigger_reload_diagnosis.json` must be produced beside the fresh design.
Stage 12 then implements against that design with the real model.
"""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from infrastructure.compiler import Compiler
from infrastructure.utils.files import save_json

root = Path(__file__).resolve().parents[1]
requirement = root.parent / "materials/bookstack/arc-bench-lite--bookstack"
output = root / "outputs/verify-20261108-rerun"

compiler = Compiler(requirement, output, model_log=True, port=33000)
compiler.report = json.loads((compiler.arc_dir / "compilation.json").read_text())
for stage in ("12_implement_frontend_tdd",):
    compiler.report["stages"].pop(stage, None)
compiler.report["status"] = "RUNNING"
compiler.report["continuation"] = (
    "2026-11-08: re-run stages 11-12 only to verify trigger registration and retry limits.")
save_json(compiler.arc_dir / "compilation.json", compiler.report)

compiler._run("11_design_frontend_triggers", "design_frontend_triggers",
    compiler.input_dir, compiler.arc_dir)
compiler._run("12_implement_frontend_tdd", "implement_frontend_triggers",
    compiler.input_dir, compiler.arc_dir)

stages = compiler.report["stages"]
compiler.report["status"] = "COMPLETED_WITH_FAILURES" if any(
    value["status"] in {"FAILED", "COMPLETED_WITH_FAILURES", "INTERRUPTED"}
    for value in stages.values()) else "GREEN"
save_json(compiler.arc_dir / "compilation.json", compiler.report)
print("11:", stages["11_design_frontend_triggers"]["status"])
print("12:", stages["12_implement_frontend_tdd"]["status"])
print("overall:", compiler.report["status"])
raise SystemExit(compiler.report["status"] != "GREEN")
