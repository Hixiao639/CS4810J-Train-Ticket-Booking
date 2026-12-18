"""Run published ARC-Bench Playwright suites against generated apps in clean containers."""

from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import re
import os
from pathlib import Path, PurePosixPath
import shutil
import signal
import subprocess
import tempfile
import time
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import build_opener, ProxyHandler, urlopen


API = "https://arc-bench.com/api"
COMPETITION = "arc-bench-lite"


def read_json(url):
    with urlopen(url, timeout=30) as response:
        return json.load(response)


def fetch_suite(task_id, directory, runner):
    url = f"{API}/requirements/{quote(task_id, safe='')}/tests?catalog=competition"
    try:
        pack = read_json(url)
    except HTTPError as error:
        if error.code != 404 or not task_id.startswith("arc-bench-web--"):
            raise
        task_name = task_id.removeprefix("arc-bench-web--")
        relative_suite = f"arc-bench/{task_name}/tests"
        suite = runner / relative_suite
        if not suite.is_dir():
            raise
        changes = subprocess.check_output(
            ["git", "-C", str(runner), "status", "--porcelain", "--untracked-files=all", "--", relative_suite],
            text=True, timeout=10,
        )
        if changes:
            raise ValueError(f"Practice suite has local changes: {suite}")
        shutil.copytree(suite, directory)
        hashes = {
            path.relative_to(directory).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(directory.rglob("*")) if path.is_file()
        }
        revision = subprocess.check_output(
            ["git", "-C", str(runner), "rev-parse", "HEAD"], text=True, timeout=10,
        ).strip()
        return hashes, {"repository_revision": revision, "path": relative_suite}
    hashes = {}
    for entry in pack["files"]:
        path = PurePosixPath(entry["path"])
        if path.is_absolute() or ".." in path.parts or path.as_posix() in hashes:
            raise ValueError(f"Invalid suite path: {path}")
        data = entry["content"].encode()
        destination = directory.joinpath(*path.parts)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(data)
        hashes[path.as_posix()] = hashlib.sha256(data).hexdigest()
    return hashes, {"catalog_url": url}


def collect(task, runner):
    task_id = task["id"]
    expected = task["total_tests"]
    with tempfile.TemporaryDirectory(prefix="pi-arcbench-collect-") as scratch:
        directory = Path(scratch)
        hashes, source = fetch_suite(task_id, directory / "tests", runner)
        report = directory / "playwright.json"
        result = subprocess.run(
            [
                "node", str(runner / "run-tests.cjs"), str(directory / "tests"),
                "http://127.0.0.1:3000", "--list", "--reporter=json",
                "--output", str(directory / "test-results"),
            ],
            capture_output=True, text=True, timeout=90, check=False,
            env={**os.environ, "PLAYWRIGHT_JSON_OUTPUT_FILE": str(report)},
        )
        if result.returncode or not report.is_file():
            raise RuntimeError(f"Could not collect {task_id}: {result.stderr.strip() or result.stdout.strip()}")

        def count(suite):
            return sum(len(spec["tests"]) for spec in suite.get("specs", [])) + sum(
                count(child) for child in suite.get("suites", [])
            )

        collected = count(json.loads(report.read_text()))
        return {
            "task": task_id, "expected": expected, "collected": collected,
            "catalog_count_matches": collected == expected, "suite_sha256": hashes, "suite_source": source,
        }


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True, timeout=30).strip()


CLOCK_PRELOAD = """
const start = Date.parse(process.env.ARC_EVALUATOR_CLOCK);
if (!Number.isNaN(start)) {
  const RealDate = Date;
  const offset = start - RealDate.now();
  class ShiftedDate extends RealDate {
    constructor(...args) { if (args.length) super(...args); else super(RealDate.now() + offset); }
    static now() { return RealDate.now() + offset; }
  }
  globalThis.Date = ShiftedDate;
}
"""


def run_playwright(command, log, report, timeout_seconds, clock=None):
    # run-tests.cjs launches Playwright as a child, which would otherwise
    # survive a timeout on the wrapper and continue writing the report.
    env = {**os.environ, "PLAYWRIGHT_JSON_OUTPUT_FILE": str(report)}
    if clock:
        preload = report.parent / "evaluator-clock.cjs"
        preload.write_text(CLOCK_PRELOAD)
        env["ARC_EVALUATOR_CLOCK"] = clock
        env["NODE_OPTIONS"] = f"{env.get('NODE_OPTIONS', '')} --require {preload}".strip()
    with subprocess.Popen(
        command, stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
        env=env,
    ) as process:
        try:
            return process.wait(timeout=timeout_seconds)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
            raise


def wait_for_app(container, url, timeout_seconds):
    deadline = time.monotonic() + timeout_seconds
    local = build_opener(ProxyHandler({}))
    while time.monotonic() < deadline:
        if docker("inspect", "-f", "{{.State.Running}}", container) != "true":
            raise RuntimeError("The build or startup process exited")
        try:
            with local.open(url, timeout=2) as response:
                if response.status == 200:
                    return
        except OSError:
            pass
        time.sleep(1)
    raise TimeoutError(f"The production app did not become ready within {timeout_seconds}s")


def strip_scenario_suffixes(suite):
    pattern = re.compile(r"\b([a-z][a-z0-9_]*?)__[0-9a-f]{10}\b")
    changed = 0
    for path in suite.rglob("*"):
        if path.is_file() and path.suffix in {".ts", ".js", ".json", ".mjs", ".cjs"}:
            text = path.read_text()
            updated, count = pattern.subn(r"\1", text)
            if count:
                path.write_text(updated)
                changed += count
    return changed


def evaluate(task, runner, generation, evidence, timeout_seconds=None, *, startup_timeout_seconds=240, artifact="app", practice_identities=False, clock=None):
    task_id = task["id"]
    expected = task["total_tests"]
    timeout_seconds = timeout_seconds if timeout_seconds is not None else max(900, expected * 20 + 120)
    summary = {
        "task": task_id, "expected": expected, "passed": None,
        "artifact": artifact,
        "runner_timeout_seconds": timeout_seconds, "startup_timeout_seconds": startup_timeout_seconds,
        "evaluator_clock": clock,
    }
    evidence.mkdir(parents=True, exist_ok=False)
    try:
        with tempfile.TemporaryDirectory(prefix="pi-arcbench-eval-") as scratch:
            directory = Path(scratch)
            suite = directory / "tests"
            files, source = fetch_suite(task_id, suite, runner)
            summary["suite_source"] = source
            if practice_identities:
                summary["practice_identity_rewrites"] = strip_scenario_suffixes(suite)
            (evidence / "suite-sha256.json").write_text(json.dumps(files, indent=2) + "\n")
            app = directory / "app"
            shutil.copytree(
                generation / artifact, app, symlinks=True,
                ignore=shutil.ignore_patterns("node_modules", "dist", ".git", ".arc", "test-results"),
            )
            container = docker(
                "run", "--detach", "--init", "-p", "127.0.0.1::3000", "-e", "PORT=3000",
                "--mount", f"type=bind,source={app},target=/app",
                "--workdir", "/app", "node:22-bookworm", "sh", "-ec",
                "cd frontend; echo 'Installing frontend dependencies'; npm install --no-audit --no-fund; "
                "echo 'Building frontend'; npm run build; "
                "cd ../backend; echo 'Installing backend dependencies'; npm install --no-audit --no-fund; "
                "echo 'Starting backend'; exec npm start",
            )
            try:
                address = docker("port", container, "3000/tcp")
                url = f"http://{address}/"
                wait_for_app(container, url, startup_timeout_seconds)
                report = evidence / "playwright.json"
                with (evidence / "playwright.log").open("w") as log:
                    exit_code = run_playwright(
                        [
                            "node", str(runner / "run-tests.cjs"), str(suite), url,
                            "--reporter=list,json", "--output", str(evidence / "test-results"),
                        ],
                        log, report, timeout_seconds, clock,
                    )
                if not report.is_file():
                    raise RuntimeError(f"Playwright exited {exit_code} without a report")
                stats = json.loads(report.read_text())["stats"]
                count = sum(stats[key] for key in ("expected", "unexpected", "flaky", "skipped"))
                summary.update(
                    passed=stats["expected"], collected=count, stats=stats,
                    catalog_count_matches=count == expected, playwright_exit=exit_code,
                )
            finally:
                with (evidence / "app.log").open("w") as log:
                    subprocess.run(["docker", "logs", container], stdout=log, stderr=subprocess.STDOUT, check=False)
                subprocess.run(["docker", "rm", "-f", container], capture_output=True, check=False, timeout=30)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        summary["error"] = str(error)
    (evidence / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary), flush=True)
    return summary


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("evidence_root", type=Path)
    parser.add_argument("run")
    parser.add_argument("official_runner", type=Path)
    parser.add_argument("tasks", nargs="+")
    parser.add_argument("--competition", choices=(COMPETITION, "arc-bench-web"), default=COMPETITION)
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--artifact", choices=("app", "implementation"), default="app", help="Evaluate the delivered application or the saved pre-review checkpoint")
    parser.add_argument("--runner-timeout-seconds", type=int, help="Overall time limit for each Playwright process")
    parser.add_argument("--startup-timeout-seconds", type=int, default=240, help="Time limit for dependency installation, build and startup")
    parser.add_argument("--practice-identities", action="store_true", help="Rewrite per-scenario Lite account suffixes to the shared Practice identities when scoring Practice-generated apps with Lite suites")
    parser.add_argument("--clock", action="append", default=[], metavar="TASK=ISO", help="Start the evaluator clock for a task at the benchmark time stated in its requirements, for example ctrip=2026-07-19T08:00:00+08:00")
    parser.add_argument("--score-name", help="Evidence directory name inside each task run (default: score or score-implementation)")
    parser.add_argument("--list-only", action="store_true", help="Collect official cases without generating or deploying an app")
    args = parser.parse_args()
    if args.runner_timeout_seconds is not None and args.runner_timeout_seconds <= 0:
        parser.error("--runner-timeout-seconds must be positive")
    if args.startup_timeout_seconds <= 0:
        parser.error("--startup-timeout-seconds must be positive")
    root = args.evidence_root.resolve()
    runner = args.official_runner.resolve()
    catalog = {task["id"]: task for task in read_json(f"{API}/competitions/{args.competition}")["tasks"]}
    selected = [catalog[f"{args.competition}--{task}"] for task in args.tasks]
    if args.list_only:
        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            results = list(pool.map(lambda task: collect(task, runner), selected))
        evidence = root / "runs" / args.run
        evidence.mkdir(parents=True, exist_ok=True)
        (evidence / "suite-collection.json").write_text(json.dumps(results, indent=2) + "\n")
        for task in results:
            print(f"{task['task']}: {task['collected']}/{task['expected']} collected")
        return int(any(not task["catalog_count_matches"] for task in results))
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        score_dir = args.score_name or ("score" if args.artifact == "app" else "score-implementation")
        clocks = dict(entry.split("=", 1) for entry in args.clock)
        jobs = [
            pool.submit(
                evaluate, task, runner, root / "runs" / args.run / name,
                root / "runs" / args.run / name / score_dir, args.runner_timeout_seconds,
                startup_timeout_seconds=args.startup_timeout_seconds,
                artifact=args.artifact,
                practice_identities=args.practice_identities,
                clock=clocks.get(name),
            )
            for task, name in zip(selected, args.tasks, strict=True)
        ]
        results = [job.result() for job in jobs]
    return int(any(not task.get("catalog_count_matches") for task in results))


if __name__ == "__main__":
    raise SystemExit(main())
