"""Run requirement-derived smoke checks against a generated application.

Builds the application, starts it on a free port with a temporary SQLite file,
drives the derived checks with the Playwright package the application already
depends on, and writes `.arc/selfcheck.json`.

With `--strict`, the run exits 0 only when every derived check was interpretable
and passed. Without it, the report is informational.

    python -m scripts.selfcheck.run_selfcheck ../_runs/gh5/out --requirements input/github --strict
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

from scripts.selfcheck.derive_checks import derive

RESULT_PREFIX = "SELFCHECK_RESULT:"
# npm is a .cmd shim on Windows, which CreateProcess cannot launch directly.
NPM = ["cmd", "/c", "npm"] if os.name == "nt" else ["npm"]

RUNNER = r"""
import { chromium } from "@playwright/test";
import { readFileSync } from "node:fs";

const [checksPath, base] = process.argv.slice(2);
const payload = JSON.parse(readFileSync(checksPath, "utf8"));
const browser = await chromium.launch();
const page = await browser.newPage();
const results = [];
for (const check of payload.checks) {
  const errors = [];
  try {
    await page.goto(base + "/", { waitUntil: "domcontentloaded", timeout: 15000 });
    for (const action of check.actions) {
      if (action.action === "goto") {
        await page.goto(base + action.path, { waitUntil: "domcontentloaded", timeout: 15000 });
      } else if (action.action === "click") {
        const locator = action.role
          ? page.getByRole(action.role, { name: action.name, exact: true })
          : page.getByText(action.name, { exact: true });
        await locator.first().click({ timeout: 5000 });
      } else if (action.action === "fill") {
        let locator = page.getByLabel(action.name).first();
        if ((await locator.count()) === 0) {
          locator = page.getByRole("textbox", { name: action.name }).first();
        }
        await locator.fill(action.value, { timeout: 5000 });
      }
    }
    for (const assertion of check.asserts) {
      await page.getByText(assertion.name, { exact: true }).first().waitFor({ state: "visible", timeout: 5000 });
    }
  } catch (error) {
    errors.push(String(error && error.message ? error.message : error).split("\n")[0].slice(0, 300));
  }
  results.push({ ...check, passed: errors.length === 0, errors });
}
await browser.close();
console.log("SELFCHECK_RESULT:" + JSON.stringify({ results }));
"""


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def wait_health(base: str, timeout: float = 120.0, proc: subprocess.Popen | None = None) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc is not None and proc.poll() is not None:
            return False
        try:
            with urllib.request.urlopen(base + "/api/health", timeout=2) as response:
                if response.status == 200:
                    return True
        except Exception:  # noqa: BLE001 - the server is still starting
            pass
        time.sleep(0.5)
    return False


def run_checks(app: Path, base: str, checks: dict) -> list[dict]:
    """Execute the derived checks with the application's own Playwright dependency."""
    with tempfile.TemporaryDirectory(dir=app) as directory:
        work = Path(directory)
        (work / "checks.json").write_text(json.dumps(checks), encoding="utf-8")
        (work / "runner.mjs").write_text(RUNNER, encoding="utf-8")
        completed = subprocess.run(
            ["node", str(work / "runner.mjs"), str(work / "checks.json"), base],
            cwd=app, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1800,
        )
    for line in completed.stdout.splitlines():
        if line.startswith(RESULT_PREFIX):
            return json.loads(line[len(RESULT_PREFIX):])["results"]
    raise RuntimeError(f"selfcheck runner produced no result: {completed.stderr[-2000:]}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", type=Path, help="Generated application directory")
    parser.add_argument("--requirements", type=Path, required=True, help="Requirement directory")
    parser.add_argument("--strict", action="store_true", help="Fail unless every derived check passed")
    parser.add_argument("--skip-build", action="store_true", help="Use an existing build")
    args = parser.parse_args(argv)

    app = args.app.expanduser().resolve()
    payload = derive(args.requirements.expanduser().resolve())
    checks = payload["checks"]
    report_path = app / ".arc" / "selfcheck.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)

    if not args.skip_build:
        if not (app / "node_modules").is_dir():
            subprocess.run([*NPM, "install", "--include=dev", "--no-audit", "--no-fund"], cwd=app, check=True)
        subprocess.run([*NPM, "run", "build"], cwd=app, check=True)

    port = free_port()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary:
        env = {**os.environ, "PORT": str(port), "DATABASE_URL": str(Path(temporary) / "selfcheck.db"),
               "NODE_ENV": "production"}
        proc = subprocess.Popen([*NPM, "start"], cwd=app, env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
        base = f"http://127.0.0.1:{port}"
        try:
            if not wait_health(base, proc=proc):
                payload.update(status="start-failed", results=[])
                report_path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
                print("application did not become healthy", file=sys.stderr)
                return 1
            try:
                results = run_checks(app, base, payload)
            except Exception as error:  # noqa: BLE001 - report, never crash the run
                payload.update(status="runner-failed", error=str(error), results=[])
                report_path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
                print(f"selfcheck runner failed: {error}", file=sys.stderr)
                return 1
        finally:
            # npm start spawns node as a child; kill the whole tree so the temp database is released.
            if os.name == "nt" and proc.poll() is None:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True)
            else:
                proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()

    passed = sum(1 for item in results if item["passed"])
    uninterpreted = sum(1 for item in results if item["uninterpreted"])
    payload.update(status="ok", results=results, passed=passed, total=len(results), uninterpreted=uninterpreted)
    report_path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"selfcheck: {passed}/{len(results)} passed, {uninterpreted} uninterpreted -> {report_path}")
    if args.strict:
        return 0 if results and passed == len(results) and uninterpreted == 0 else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
