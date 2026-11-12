"""Rebuild a pre-frontend snapshot for a run that finished before snapshots existed.

Resuming needs the output directory as it stood after pass 09. Runs made before the
compiler wrote snapshots only have their finished state, in which passes 10-12 have
already written pages, triggers, tests and path registrations. This script removes
exactly those, and refuses when the run does not fit the assumptions that make the
removal exact:

- passes 10-12 changed nothing under backend/; every model edit after pass 10 is
  checked against the run's compiler.log, and any backend path aborts;
- the only root file passes 10-12 change is package.json, where pass 10 adds the
  test:ui script and the Playwright devDependency and pass 12 adds test:e2e;
- frontend/ before pass 10 is exactly what pass 00 writes, which is deterministic and
  is regenerated here rather than guessed.

The result is marked "reconstructed" in its manifest and in every resumed report, so a
reconstructed starting point is never mistaken for a recorded one.

    python scripts/reconstruct_snapshot.py outputs/<finished-run>
"""

import argparse
from importlib import import_module
import json
from pathlib import Path
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from infrastructure.utils.snapshots import EXCLUDED, MANIFEST, snapshot_root  # noqa: E402

STAGE = "09_design_ui"
FRONTEND_ARTIFACTS = ("ui_checks.json", "frontend_triggers.json", "frontend_e2e.json",
    "trigger_reload_diagnosis.json", "implementation_paths.json")
FRONTEND_PATH_KINDS = ("page", "trigger", "e2e_test")


def edits_after_pass_10(log: Path) -> set[str]:
    """Every file a model edit wrote from the start of pass 10, read from compiler.log."""
    lines = log.read_text(encoding="utf-8", errors="replace").split("\n")
    try:
        start = next(index for index, line in enumerate(lines) if "[START] Stage 10" in line)
    except StopIteration:
        raise SystemExit(f"{log} never reached pass 10; nothing to reconstruct") from None
    paths = set()
    for line in lines[start:]:
        if line.startswith("{") and '"edits"' in line:
            try:
                paths.update(edit["path"] for edit in json.loads(line).get("edits", []))
            except (ValueError, KeyError, TypeError):
                continue
    return paths


def initial_frontend(port: int) -> Path:
    directory = Path(tempfile.mkdtemp(prefix="arc-init-"))
    import_module("00_project_initialization").project_initialization(directory, port=port)
    return directory


def reconstruct(run: Path, port: int) -> Path:
    run = run.resolve()
    for required in ("compiler.log", ".arc/ui_design.json", "package.json"):
        if not (run / required).is_file():
            raise SystemExit(f"{run} is missing {required}")
    edited = edits_after_pass_10(run / "compiler.log")
    outside = sorted(path for path in edited if not path.startswith("frontend/"))
    if outside:
        raise SystemExit("Passes 10-12 edited files outside frontend/, so removing frontend "
            "work does not restore pass 09: " + ", ".join(outside))

    target = snapshot_root(run) / STAGE
    if target.exists():
        raise SystemExit(f"{target} already exists; remove it to rebuild")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(run, target, ignore=lambda directory, names: [n for n in names if n in EXCLUDED],
        symlinks=True)

    initial = initial_frontend(port)
    try:
        shutil.rmtree(target / "frontend")
        shutil.copytree(initial / "frontend", target / "frontend")
        package = json.loads((target / "package.json").read_text(encoding="utf-8-sig"))
        scripts = package.get("scripts", {})
        for name in ("test:ui", "test:e2e"):
            scripts.pop(name, None)
        dev = package.get("devDependencies", {})
        dev.pop("@playwright/test", None)
        if not dev:
            package.pop("devDependencies", None)
        (target / "package.json").write_text(json.dumps(package, indent=2) + "\n", encoding="utf-8")
    finally:
        shutil.rmtree(initial, ignore_errors=True)

    arc = target / ".arc"
    paths = json.loads((arc / "implementation_paths.json").read_text(encoding="utf-8-sig"))
    for kind in FRONTEND_PATH_KINDS:
        paths.pop(kind, None)
    for name in FRONTEND_ARTIFACTS:
        (arc / name).unlink(missing_ok=True)
    (arc / "implementation_paths.json").write_text(json.dumps(paths, indent=2) + "\n", encoding="utf-8")
    shutil.rmtree(arc / "failures", ignore_errors=True)

    report = json.loads((run / ".arc/compilation.json").read_text(encoding="utf-8")) \
        if (run / ".arc/compilation.json").is_file() else {"stages": {}}
    kept = {key: value for key, value in report.get("stages", {}).items() if key <= STAGE}
    (arc / "compilation.json").write_text(json.dumps({"status": "RUNNING", "stages": kept}, indent=2) + "\n",
        encoding="utf-8")
    meta = run.with_name(run.name + ".meta")
    commit = next((part.split("=", 1)[1] for part in meta.read_text().split() if part.startswith("commit=")),
        None) if meta.is_file() else None
    (target / MANIFEST).write_text(json.dumps({"stage": STAGE, "source": str(run), "reconstructed": True,
        "commit": commit, "removed_frontend_edits": len(edited)}, indent=2) + "\n", encoding="utf-8")
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("run", type=Path)
    parser.add_argument("--port", type=int, default=3000)
    args = parser.parse_args()
    print(reconstruct(args.run, args.port))


if __name__ == "__main__":
    main()
