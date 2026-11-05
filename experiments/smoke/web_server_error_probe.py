"""Run real Playwright webServer startup failures and record their repeat signatures.

Usage: PATH=/opt/homebrew/opt/node@22/bin:$PATH .venv/bin/python experiments/smoke/web_server_error_probe.py
Reuses node_modules from outputs/bookstack-lite-node22; no model calls.
"""

import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from infrastructure.shared.agent.loop import check_signature  # noqa: E402
from infrastructure.stages.frontend.ui.runtime import (PLAYWRIGHT_CONFIG, WEB_SERVER_REPORTER,  # noqa: E402
    WEB_SERVER_REPORTER_SOURCE)
from infrastructure.stages.frontend.ui.testing import FrontendChecks  # noqa: E402

SOURCE = ROOT / "outputs/bookstack-lite-node22"
CRASHES = {
    "missing_import": 'import missing from "./missing-plugin";\nexport default { plugins: [missing()] };\n',
    # The UI runner picks a fresh port per run, so a port-bearing message changes every round.
    "port_in_use": 'throw new Error(`listen EADDRINUSE: address already in use 127.0.0.1:${process.env.ARC_UI_PORT}`);\n',
}
TEST = 'import { test, expect } from "@playwright/test";\ntest("home", async ({ page }) => { await page.goto("/"); await expect(page).toHaveTitle(/./); });\n'


def run(crash: str) -> dict:
    # A generated workspace keeps one path across rounds; esbuild echoes part of it.
    output = Path("/private/tmp/arc-web-server-error-probe")
    shutil.rmtree(output, ignore_errors=True)
    output.mkdir()
    try:
        (output / "node_modules").symlink_to(SOURCE / "node_modules")
        frontend = output / "frontend"
        (frontend / "tests/ui").mkdir(parents=True)
        (frontend / "node_modules").symlink_to(SOURCE / "frontend/node_modules")
        (frontend / "playwright.ui.config.ts").write_text(PLAYWRIGHT_CONFIG.replace("timeout: 600000", "timeout: 60000"))
        (output / WEB_SERVER_REPORTER).parent.mkdir(parents=True)
        (output / WEB_SERVER_REPORTER).write_text(WEB_SERVER_REPORTER_SOURCE)
        (frontend / "vite.config.ts").write_text(CRASHES[crash])
        (frontend / "package.json").write_text('{"type": "module"}\n')
        (frontend / "tests/ui/home.spec.ts").write_text(TEST)
        return FrontendChecks(output, timeout=120).tests(["frontend/tests/ui/home.spec.ts"])
    finally:
        shutil.rmtree(output, ignore_errors=True)


def main() -> None:
    runs = [(crash, run(crash)) for crash in ("missing_import", "missing_import", "port_in_use", "port_in_use")]
    records = [{"crash": crash, "returncode": result["returncode"], "passed": result["passed"],
        "failed": result["failed"], "failures": result["failures"],
        "errors": [error.get("message") for error in result["errors"]], "stderr": result.get("stderr", ""),
        "signature": list(check_signature({"checks": result}))} for crash, result in runs]
    summary = {"missing_import_signature_repeats": records[0]["signature"] == records[1]["signature"],
        "port_in_use_raw_stderr_identical": records[2]["stderr"] == records[3]["stderr"],
        "port_in_use_signature_repeats": records[2]["signature"] == records[3]["signature"],
        "changed_cause_differs": records[0]["signature"] != records[2]["signature"], "runs": records}
    target = Path(__file__).parent / "web-server-error-20261105/probe.json"
    target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({key: value for key, value in summary.items() if key != "runs"}))


if __name__ == "__main__":
    main()
