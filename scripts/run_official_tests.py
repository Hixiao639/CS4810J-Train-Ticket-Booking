"""Score a generated application with the benchmark's own acceptance tests.

The platform publishes each task's acceptance suite at
`/api/requirements/<task>/tests?catalog=competition`, unauthenticated. Stage 12
instead writes its own Playwright suite from the requirement text, so a green local
run says nothing about the platform score: the two suites locate elements by
different names and cover different behavior. This script copies the official suite
into the generated application and runs it against the real backend and frontend,
which is the only local check that predicts the platform result.

The official suite is read-only input. Do not edit it to make a run pass; a failure
is evidence about the generated application.

Usage:
    python scripts/run_official_tests.py outputs/<run> --task arc-bench-lite--bookstack
    python scripts/run_official_tests.py outputs/<run> --task arc-bench-lite--bookstack --suite ./saved.json
"""

import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.request import urlopen

API = "https://arc-bench.com/api/requirements/{task}/tests?catalog={catalog}"
CONFIG = "playwright.official.config.ts"
RUNNER = "frontend/scripts/run-official-tests.mjs"
CONFIG_SOURCE = """import { defineConfig } from "@playwright/test";
const frontendPort = process.env.ARC_E2E_FRONTEND_PORT;
const backendPort = process.env.ARC_E2E_BACKEND_PORT;
const database = process.env.ARC_E2E_DB_FILE;
if (!frontendPort || !backendPort || !database) throw new Error("Run through run-official-tests.mjs");
export default defineConfig({
  testDir: "./tests/official", outputDir: "../test-results/official", workers: 1,
  fullyParallel: false, retries: 0, forbidOnly: true,
  timeout: 30000, expect: { timeout: 5000 },
  reporter: [["list"], ["json", { outputFile: "../test-results/official/report.json" }]],
  use: { baseURL: `http://127.0.0.1:${frontendPort}`, browserName: "chromium", headless: true,
    trace: "retain-on-failure", screenshot: "only-on-failure" },
  webServer: [
    { command: "node --import tsx ../backend/src/server.ts",
      url: `http://127.0.0.1:${backendPort}/api/health`, reuseExistingServer: false, timeout: 600000,
      gracefulShutdown: { signal: "SIGTERM", timeout: 3000 },
      env: { PORT: backendPort, DATABASE_URL: database } },
    { command: `node ../node_modules/vite/bin/vite.js --config vite.e2e.config.ts --host 127.0.0.1 --port ${frontendPort} --strictPort`,
      url: `http://127.0.0.1:${frontendPort}`, reuseExistingServer: false, timeout: 600000,
      gracefulShutdown: { signal: "SIGTERM", timeout: 3000 },
      env: { ARC_BACKEND_URL: `http://127.0.0.1:${backendPort}` } },
  ],
});
"""
# Mirrors upstream code-philia/arc-bench playwright.config.cjs (commit 4ea079a), which the
# platform suites match byte for byte: 10 s per test, Desktop Chrome, UTC unless the
# fixtures use +08:00. The app runs as deployed: built frontend served by `npm start`.
PLATFORM_CONFIG_SOURCE = """import { defineConfig, devices } from "@playwright/test";
import { existsSync, readFileSync } from "node:fs";
const backendPort = process.env.ARC_E2E_BACKEND_PORT;
const database = process.env.ARC_E2E_DB_FILE;
if (!backendPort || !database) throw new Error("Run through run-official-tests.mjs");
const fixtures = "./tests/official/fixtures/data.ts";
const timezoneId = existsSync(fixtures) && readFileSync(fixtures, "utf8").includes("+08:00") ? "Asia/Shanghai" : "UTC";
export default defineConfig({
  testDir: "./tests/official", testMatch: "**/*.spec.ts", outputDir: "../test-results/official", workers: 1,
  fullyParallel: false, retries: 0, forbidOnly: true,
  timeout: 10000, expect: { timeout: 10000 },
  reporter: [["list"], ["json", { outputFile: "../test-results/official/report.json" }]],
  use: { baseURL: `http://127.0.0.1:${backendPort}`, timezoneId, actionTimeout: 15000, navigationTimeout: 30000,
    trace: "retain-on-failure", screenshot: "only-on-failure" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    { command: "npm start", cwd: "..",
      url: `http://127.0.0.1:${backendPort}/api/health`, reuseExistingServer: false, timeout: 600000,
      gracefulShutdown: { signal: "SIGTERM", timeout: 3000 },
      env: { PORT: backendPort, DATABASE_URL: database } },
  ],
});
"""
RUNNER_SOURCE = """// Every invocation owns a new database, as stage 12 does; no persisted data is reused.
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { createServer } from "node:net";
import { spawnSync } from "node:child_process";
const root = fileURLToPath(new URL("../../", import.meta.url));
async function freePort() {
  const server = createServer();
  await new Promise((resolve, reject) => { server.once("error", reject); server.listen(0, "127.0.0.1", resolve); });
  const port = server.address().port;
  await new Promise((resolve, reject) => server.close(error => error ? reject(error) : resolve()));
  return port;
}
const directory = mkdtempSync(join(tmpdir(), "arc-official-"));
try {
  const backend = await freePort();
  let frontend = await freePort();
  while (frontend === backend) frontend = await freePort();
  const result = spawnSync(process.execPath, ["node_modules/@playwright/test/cli.js", "test",
    "--config", "frontend/playwright.official.config.ts", ...process.argv.slice(2)],
    { cwd: root, stdio: "inherit", env: { ...process.env, ARC_E2E_BACKEND_PORT: String(backend),
      ARC_E2E_FRONTEND_PORT: String(frontend), ARC_E2E_DB_FILE: join(directory, "app.db") } });
  process.exitCode = result.status ?? 1;
} finally { rmSync(directory, { recursive: true, force: true, maxRetries: 20, retryDelay: 100 }); }
"""


def fetch(task, catalog, destination):
    """Download the official suite once and keep it, so reruns do not depend on the network."""
    with urlopen(API.format(task=task, catalog=catalog), timeout=60) as response:
        payload = json.load(response)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(payload, ensure_ascii=False, indent=1))
    return payload


def install(output, payload, platform=False):
    """Write the suite and a dedicated config so the stage's own suite stays untouched."""
    directory = output / "frontend/tests/official"
    shutil.rmtree(directory, ignore_errors=True)
    directory.mkdir(parents=True)
    for entry in payload["files"]:
        target = directory / entry["path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(entry["content"])
    (output / "frontend" / CONFIG).write_text(PLATFORM_CONFIG_SOURCE if platform else CONFIG_SOURCE)
    runner = output / RUNNER
    runner.parent.mkdir(parents=True, exist_ok=True)
    runner.write_text(RUNNER_SOURCE)
    return directory


def summarize(report):
    """Report passed/failed counts per spec file, matching the platform's per-requirement view."""
    rows = []
    def visit(suite):
        for spec in suite.get("specs", []):
            result = spec["tests"][0]["results"][-1] if spec.get("tests") and spec["tests"][0].get("results") else {}
            status = result.get("status", "skipped")
            rows.append((spec.get("file", suite.get("file", "")), spec.get("title", ""), status, result.get("duration", 0)))
        for child in suite.get("suites", []):
            visit(child)
    for suite in report.get("suites", []):
        visit(suite)
    return rows


def lite_titles(task):
    """Titles (without the REQ number) of the Lite suite that pairs with a full-competition task."""
    if not task.startswith("arc-bench-web--"):
        return None
    path = Path(__file__).resolve().parent.parent / f"input/official/{task.replace('arc-bench-web--', 'arc-bench-lite--')}.tests.json"
    if not path.is_file():
        return None
    titles = set()
    for entry in json.loads(path.read_text())["files"]:
        titles.update(re.findall(r"test\(\s*['\"`]([^'\"`]+)['\"`]", entry["content"]))
    return {strip_req(title) for title in titles}


def strip_req(title):
    return re.sub(r"REQ-[\d.]+:?\s*", "", title).strip().lower()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("output", type=Path, help="Generated application directory (the one holding package.json)")
    parser.add_argument("--task", default="arc-bench-lite--bookstack")
    parser.add_argument("--catalog", default="competition")
    parser.add_argument("--suite", type=Path, help="Saved suite JSON; downloads when omitted")
    parser.add_argument("--refresh", action="store_true", help="Re-download even when a saved suite exists")
    parser.add_argument("--shared", action="store_true", help="Full-competition task: run only tests whose title also appears in the Lite suite")
    parser.add_argument("--grep", help="Playwright --grep pattern")
    parser.add_argument("--dev", action="store_true",
        help="Old local mode: vite dev server, 30 s per test. Default mirrors the platform (built app, 10 s per test)")
    parser.add_argument("--no-build", action="store_true", help="Platform mode: reuse the existing build")
    parser.add_argument("--expected-count", type=int, help="Require exactly this many reported cases in a full run")
    args = parser.parse_args()
    if args.expected_count is not None and (args.expected_count <= 0 or args.grep or args.shared):
        parser.error("--expected-count requires a positive count and an unfiltered run")

    output = args.output.resolve()
    if not (output / "package.json").is_file():
        sys.exit(f"{output} is not a generated application: package.json is missing")
    saved = args.suite or Path(__file__).resolve().parent.parent / f"input/official/{args.task}.tests.json"
    if args.suite and not saved.is_file() and not args.refresh:
        sys.exit(f"Suite file not found: {saved}")
    payload = fetch(args.task, args.catalog, saved) if args.refresh or not saved.is_file() else json.loads(saved.read_text())
    install(output, payload, platform=not args.dev)
    if not args.dev and not args.no_build:
        build = subprocess.run(["npm", "run", "build"], cwd=output, capture_output=True, text=True)
        if build.returncode:
            sys.exit("npm run build failed:\n" + (build.stdout + build.stderr)[-4000:])

    lite = lite_titles(args.task)
    extra = []
    if args.shared and lite:
        titles = [re.escape(title) for title in sorted(lite)]
        extra += ["--grep", "(?i)(" + "|".join(titles) + ")$"]
    elif args.grep:
        extra += ["--grep", args.grep]
    report_path = output / "test-results/official/report.json"
    report_path.unlink(missing_ok=True)
    result = subprocess.run(["node", RUNNER, *extra], cwd=output)
    if not report_path.is_file():
        sys.exit(f"Playwright produced no report (exit {result.returncode}).")
    rows = summarize(json.loads(report_path.read_text()))
    if not rows:
        sys.exit("Playwright reported zero cases.")
    if args.expected_count is not None and len(rows) != args.expected_count:
        sys.exit(f"Expected {args.expected_count} cases, but Playwright reported {len(rows)}.")
    passed = sum(1 for row in rows if row[2] == "passed")
    for path, title, status, duration in rows:
        mark = "" if lite is None else ("L " if strip_req(title) in lite else "F ")
        print(f"{'PASS' if status == 'passed' else 'FAIL'}  {mark}{path}  {title}  ({duration / 1000:.1f}s)")
    if lite is not None:
        shared = [row for row in rows if strip_req(row[1]) in lite]
        print(f"shared with Lite (L): {sum(row[2] == 'passed' for row in shared)}/{len(shared)}; full-only (F): "
              f"{sum(row[2] == 'passed' for row in rows if row not in shared)}/{len(rows) - len(shared)}")
    print(f"\n{passed}/{len(rows)} official acceptance tests passed")
    sys.exit(result.returncode or int(passed != len(rows)))


if __name__ == "__main__":
    main()
