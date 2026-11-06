"""Rerun only stage 12 of a full run that stopped at the model budget.

Usage: continue_stage12.py <requirement dir> <output dir> <used calls> <used tokens> <max calls> <max tokens>
Earlier stages must be GREEN. Validated E2E tests are reused; model settings come from the environment.
"""
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from infrastructure.compiler import Compiler
from infrastructure.utils.files import save_json

source, output, calls, tokens, max_calls, max_tokens = sys.argv[1:7]
os.environ.update(MODEL_INITIAL_CALLS=calls, MODEL_INITIAL_TOKENS=tokens,
    MODEL_MAX_CALLS=max_calls, MODEL_MAX_TOTAL_TOKENS=max_tokens)
compiler = Compiler(Path(source).resolve(), Path(output).resolve(), model_log=False, port=3000)
compiler.report = json.loads((compiler.arc_dir / "compilation.json").read_text())
earlier = {name: value["status"] for name, value in compiler.report["stages"].items() if name < "12"}
assert all(status == "GREEN" for status in earlier.values()), earlier
compiler.report["status"] = "RUNNING"
save_json(compiler.arc_dir / "compilation.json", compiler.report)
compiler._run("12_implement_frontend_tdd", "implement_frontend_triggers", compiler.input_dir, compiler.arc_dir,
    reuse_tests=True)
failed = any(value["status"] in {"FAILED", "INTERRUPTED", "COMPLETED_WITH_FAILURES"}
    for value in compiler.report["stages"].values())
compiler.report["status"] = "COMPLETED_WITH_FAILURES" if failed else "GREEN"
save_json(compiler.arc_dir / "compilation.json", compiler.report)
print("Continuation", compiler.report["status"], flush=True)
raise SystemExit(compiler.report["status"] != "GREEN")
