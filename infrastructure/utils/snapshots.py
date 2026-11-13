"""Per-pass snapshots of a generated application, so a later run can resume mid-pipeline.

A change to a late pass should be measured against the same early results, not against
a fresh run whose earlier passes drew different model outputs. A snapshot holds the
whole output directory as it stood after one pass; resuming copies the snapshot of the
pass before the restart point into a new output directory and continues from there.

Snapshots sit beside the output directory, in `<output>.snapshots/<pass>/`, never inside
it: a snapshot inside the output would be copied into every later snapshot and shipped
with the application. Installed dependencies, build output and test results are left
out; each pass that needs them installs or produces them again.
"""

import json
from pathlib import Path
import shutil

EXCLUDED = {"node_modules", "dist", "test-results", "playwright-report"}
MANIFEST = "snapshot.json"


def snapshot_root(output: Path) -> Path:
    output = Path(output).resolve()
    return output.with_name(output.name + ".snapshots")


def _ignore(directory, names):
    return [name for name in names if name in EXCLUDED]


def save_snapshot(output: Path, root: Path, stage: str) -> Path:
    """Copy the output directory as it stands after `stage`, replacing an older copy."""
    target = Path(root) / stage
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(output, target, ignore=_ignore, symlinks=True)
    (target / MANIFEST).write_text(json.dumps({"stage": stage, "source": str(Path(output).resolve())},
        indent=2) + "\n", encoding="utf-8")
    return target


def restore_snapshot(snapshot: Path, output: Path) -> None:
    """Populate a new output directory from a snapshot; refuse to overwrite existing work."""
    snapshot, output = Path(snapshot).resolve(), Path(output).resolve()
    if not snapshot.is_dir():
        raise ValueError(f"Snapshot does not exist: {snapshot}")
    if output.exists() and any(output.iterdir()):
        raise ValueError(f"Resume needs an empty output directory: {output}")
    if output.exists():
        output.rmdir()
    shutil.copytree(snapshot, output, ignore=lambda directory, names: [n for n in names if n == MANIFEST],
        symlinks=True)
    # The copied report still says every pass ran in the source directory. The resumed
    # compiler rewrites it, but compiler.log is kept so the earlier passes stay traceable.
    for name in ("compilation.json",):
        (output / ".arc" / name).unlink(missing_ok=True)


def stage_index(stages, value: str) -> int:
    """Accept '10', '10_implement_ui' or '10_implement_ui.py' and return the pass index."""
    value = str(value).removesuffix(".py")
    for index, (module, *_rest) in enumerate(stages):
        if value == module:
            return index
    try:
        number = int(value)
    except ValueError:
        raise ValueError(f"Unknown pass: {value}") from None
    for index, (module, *_rest) in enumerate(stages):
        if int(module.split("_", 1)[0]) == number:
            return index
    raise ValueError(f"Unknown pass: {value}")
