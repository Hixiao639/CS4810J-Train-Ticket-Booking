"""Run compiler stages 00-07 (requirements through backend API checks) into a fresh output directory."""
import argparse
import shutil
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from infrastructure.compiler import Compiler  # noqa: E402
from infrastructure.utils.files import save_json  # noqa: E402
from infrastructure.utils.presentation.logging import configure_console  # noqa: E402

STAGES = [
    ("00_project_initialization", "project_initialization", "output"),
    ("01_explore_requirement", "explore_requirement", "input+arc"),
    ("02_build_db_schema", "build_db_schema", "arc"),
    ("03_infer_db_obligations", "infer_db_obligations", "arc"),
    ("04_check_db_obligations", "check_db_obligations", "arc"),
    ("05_implement_db", "implement_db", "arc"),
    ("06_design_backend_apis", "design_backend_apis", "arc"),
    ("07_check_backend_apis", "check_backend_apis", "arc"),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--reuse-requirements", type=Path,
        help="Copy this Stage 01 requirements.json and skip Stage 01 so later stages see identical input")
    args = parser.parse_args()
    if args.output.exists():
        parser.error(f"Output already exists: {args.output}")
    configure_console()
    compiler = Compiler(args.input, args.output, model_log=True)
    compiler.report = {"status": "RUNNING", "stages": {}}
    for module, function, kind in STAGES:
        if module == "01_explore_requirement" and args.reuse_requirements:
            shutil.copyfile(args.reuse_requirements, compiler.arc_dir / "requirements.json")
            compiler.report["stages"][module] = {"status": "GREEN", "reused": str(args.reuse_requirements)}
            continue
        arguments = {"output": (compiler.output_dir,), "arc": (compiler.arc_dir,),
            "input+arc": (compiler.input_dir, compiler.arc_dir)}[kind]
        try:
            compiler._run(module, function, *arguments)
        except Exception as error:
            print(f"Front half failed at {module}: {error}", file=sys.stderr)
            raise SystemExit(1)
    compiler.report["status"] = "GREEN"
    save_json(compiler.arc_dir / "compilation.json", compiler.report)


if __name__ == "__main__":
    main()
