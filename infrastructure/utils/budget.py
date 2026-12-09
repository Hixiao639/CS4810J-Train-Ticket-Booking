"""Optional spending cap shared by local runs, so a stopped run can resume without waste.

Enabled only when ARC_BUDGET_DIR is set; the platform never sets it, so uploaded agents
behave as before. The directory holds:

- `cap_cny`: the cap in CNY, re-read on every check, so raising it takes effect at once;
- `ledger.jsonl`: one line per model call (run, stage, tokens, estimated CNY), shared
  by every run that points at the same directory;
- `reservations/<pid>.json`: the estimated cost of the pass each running process is in.

The proxy reports token usage but no price, so cost is estimated as total tokens times
ARC_BUDGET_CNY_PER_MTOKEN (default 3.27, the ratio of the platform's recorded cost to
tokens on run f2de54f8648d).

A pass starts only if its estimated cost fits in the cap after what has been spent and
what other running passes have reserved; otherwise the run stops at the pass boundary,
where the previous pass's snapshot lets `--resume-from` continue with nothing lost. A
call is refused once spending reaches the cap, which wastes at most the unfinished part
of one pass when an estimate was too low.
"""

from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows lacks fcntl; budget is never enabled there
    fcntl = None

DEFAULT_PRICE = 3.27

# Highest tokens per pass over three Lite stackoverflow runs (59 KB requirement), plus 20%.
# Passes 00 and 04 make no model calls.
PASS_TOKENS = {"01": 60_000, "02": 100_000, "03": 80_000, "05": 30_000, "06": 460_000,
    "07": 10_000, "08": 1_020_000, "09": 720_000, "10": 320_000, "11": 1_200_000, "12": 4_600_000}
REFERENCE_REQUIREMENT_BYTES = 59_000


class BudgetStop(BaseException):
    """Stop the compiler without letting a pass treat it as a recoverable model failure.

    Passes catch Exception to fall back or retry; a BaseException passes through them,
    like KeyboardInterrupt, so no pass ships a degraded result because money ran out.
    """


def directory() -> Path | None:
    value = os.getenv("ARC_BUDGET_DIR")
    return Path(value).expanduser().resolve() if value else None


def price() -> float:
    return float(os.getenv("ARC_BUDGET_CNY_PER_MTOKEN") or DEFAULT_PRICE)


@contextmanager
def _locked(root: Path):
    root.mkdir(parents=True, exist_ok=True)
    if fcntl is None:  # pragma: no cover - Windows: no advisory locking; budget stays off
        yield
        return
    with (root / ".lock").open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def _cap(root: Path) -> float:
    path = root / "cap_cny"
    if not path.is_file():
        raise BudgetStop(f"Budget enabled but {path} is missing")
    return float(path.read_text(encoding="utf-8").strip())


def _spent(root: Path) -> float:
    path = root / "ledger.jsonl"
    if not path.is_file():
        return 0.0
    return sum(json.loads(line)["cny"] for line in path.read_text(encoding="utf-8").splitlines() if line.strip())


def _alive(pid: int) -> bool:
    if os.name == "nt":
        # On Windows os.kill(pid, 0) is not a liveness probe: signal 0 is
        # CTRL_C_EVENT, so it posts Ctrl+C to that process group (which can be our
        # own) instead of testing whether the pid exists. Query the process handle.
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.windll.kernel32
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel32.GetLastError.restype = wintypes.DWORD
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        SYNCHRONIZE = 0x00100000
        ERROR_ACCESS_DENIED = 5
        WAIT_TIMEOUT = 0x102
        handle = kernel32.OpenProcess(SYNCHRONIZE, False, pid)
        if not handle:
            # A process we may not touch still exists; an unknown pid does not.
            return kernel32.GetLastError() == ERROR_ACCESS_DENIED
        try:
            return kernel32.WaitForSingleObject(handle, 0) == WAIT_TIMEOUT
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True
    except OSError:
        # ProcessLookupError on POSIX; on Windows an unknown pid raises a generic OSError.
        return False
    return True


def _reserved(root: Path, exclude: int) -> float:
    total = 0.0
    folder = root / "reservations"
    for path in folder.glob("*.json") if folder.is_dir() else ():
        pid = int(path.stem)
        if pid == exclude:
            continue
        if not _alive(pid):
            path.unlink(missing_ok=True)
            continue
        total += json.loads(path.read_text(encoding="utf-8"))["cny"]
    return total


def status() -> dict | None:
    root = directory()
    if root is None:
        return None
    with _locked(root):
        return {"cap": _cap(root), "spent": _spent(root), "reserved": _reserved(root, exclude=-1)}


def pass_estimate(stage: str, requirement_bytes: int) -> float:
    """Estimated CNY for one pass, scaled by requirement size against the reference task."""
    tokens = PASS_TOKENS.get(stage.split("_", 1)[0], 0)
    scale = min(max(requirement_bytes / REFERENCE_REQUIREMENT_BYTES, 0.25), 3.0)
    return tokens * scale * price() / 1_000_000


def begin_pass(stage: str, requirement_bytes: int) -> None:
    """Reserve this pass's estimate, or stop before the pass starts if it does not fit."""
    root = directory()
    if root is None:
        return
    estimate = pass_estimate(stage, requirement_bytes)
    with _locked(root):
        cap, spent, reserved = _cap(root), _spent(root), _reserved(root, exclude=os.getpid())
        if spent + reserved + estimate > cap:
            raise BudgetStop(f"Budget: {stage} needs about {estimate:.2f} CNY; spent {spent:.2f}, "
                f"reserved by other runs {reserved:.2f}, cap {cap:.2f}")
        folder = root / "reservations"
        folder.mkdir(exist_ok=True)
        (folder / f"{os.getpid()}.json").write_text(json.dumps({"stage": stage, "cny": estimate}), encoding="utf-8")


def end_pass() -> None:
    root = directory()
    if root is None:
        return
    with _locked(root):
        (root / "reservations" / f"{os.getpid()}.json").unlink(missing_ok=True)


def before_call() -> None:
    root = directory()
    if root is None:
        return
    with _locked(root):
        cap, spent = _cap(root), _spent(root)
    if spent >= cap:
        raise BudgetStop(f"Budget: spent {spent:.2f} CNY reached cap {cap:.2f}")


def charge(usage: dict, stage: str | None, run: str | None) -> None:
    root = directory()
    if root is None:
        return
    tokens = usage.get("total_tokens") or 0
    entry = {"timestamp": datetime.now(timezone.utc).isoformat(), "run": run, "stage": stage,
        "tokens": tokens, "cny": tokens * price() / 1_000_000}
    with _locked(root):
        with (root / "ledger.jsonl").open("a", encoding="utf-8") as ledger:
            ledger.write(json.dumps(entry) + "\n")
