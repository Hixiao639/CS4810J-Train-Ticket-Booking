"""Deterministic UI existence suites and bounded browser/typecheck commands."""

import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import tempfile

from infrastructure.stages.frontend.ui.design import STATE_PROPS, page_elements, visible
from infrastructure.utils.processes import capture_process, npm_command

KEY_TYPES = {"page", "form", "input", "checkbox", "select", "button", "heading", "link", "list", "image", "alert", "table", "text"}


def presentation_run_status(result):
    """Repair existing page runtime failures; only assertion failures establish valid RED."""
    if result["returncode"] == 0:
        require_green(result)
        return "GREEN"
    headlines = [message.split("\n", 1)[0] for message in result.get("failures", [])]
    if not result.get("errors") and not result.get("skipped") and not result.get("flaky") and result.get("failed") and any("UI_RUNTIME_ERROR" in message or "UI_BUSINESS_CALL" in message for message in headlines):
        return "REPAIR_REQUIRED"
    require_red(result)
    return "RED_CONFIRMED"


def test_path(pid: str) -> str:
    """Return a stable, filesystem-safe Playwright spec path for a page ID."""
    return f"frontend/tests/ui/{pid}.spec.ts"


def repeated_items(design, uid, values):
    """Resolve one designed item repetition from the fixture, rejecting ambiguous nesting."""
    groups = []
    current = uid
    while current in design["elements"]:
        node = design["elements"][current]
        if node.get("type") == "item":
            arrays = [values[var] for var in node.get("data", []) if isinstance(values.get(var), list)]
            if len(arrays) > 1:
                raise ValueError(f"Ambiguous repeating item: {current}")
            if arrays:
                groups.append(arrays[0])
        current = node.get("parent")
    if len(groups) > 1:
        raise ValueError(f"Nested repeating items require explicit fixture indexing: {uid}")
    return groups[0] if groups else None


def fixture_text(text, values):
    """Substitute fixture fields in display templates; preserve unknown literal braces."""
    return re.sub(r"\{([^{}]+)\}", lambda match: str(values.get(match.group(1), match.group(0))), text)


def state_assertions(locator: str, prop: dict, values: dict) -> list[str]:
    """Assert designed ARIA states; a test reads aria-pressed=false as much as true.

    A state is a boolean or {var: NAME} naming the element's data. aria-current has no
    required false form, so only its true value is asserted.
    """
    lines = []
    for key, attribute in STATE_PROPS.items():
        state = prop.get(key)
        if isinstance(state, dict):
            state = values.get(state.get("var"))
        if not isinstance(state, bool) or (key == "current" and not state):
            continue
        lines.append(f'  await expect({locator}).toHaveAttribute({json.dumps(attribute)}, {json.dumps(str(state).lower())});')
    return lines


def existence_suite(design: dict, pid: str) -> str:
    """Render deterministic presence tests for key visible UI elements across the page's designed display fixtures."""
    page = design["pages"][pid]
    elements = page_elements(design, pid)
    defaults = {var: binding["initial"] for var, binding in design["bindings"].items()}
    lines = ['// Compiler-owned existence assertions, generated from the UI/data design.',
        'import { test, expect } from "@playwright/test";', '']
    for name, fixture in page["fixtures"].items():
        values = defaults | fixture
        lines.append(f'test({json.dumps(pid + " / " + name + " / UI element existence")}, async ({{ page }}) => {{')
        lines.extend([
            '  const runtimeErrors: string[] = [];',
            '  page.on("pageerror", error => runtimeErrors.push(error.message));',
            '  await page.addInitScript(fixture => { (window as unknown as { __ARC_UI_FIXTURE__: unknown }).__ARC_UI_FIXTURE__ = fixture; }, '
                + json.dumps({"page": pid, "data": fixture}, ensure_ascii=False) + ');',
            f'  await page.goto({json.dumps(page["route"])});',
            '  if (runtimeErrors.length) throw new Error("UI_RUNTIME_ERROR: " + runtimeErrors.join("\\n"));',
            '  try {',
        ])
        for uid, node in elements.items():
            kind = node.get("type", "page" if uid == page["root"] else "container")
            role = node.get("prop", {}).get("role")
            if kind not in KEY_TYPES and not isinstance(role, str):
                continue
            base_locator = f"page.getByTestId({json.dumps(uid)})"
            shown = visible(design, uid, values)
            items = repeated_items(design, uid, values)
            if items is not None and shown:
                lines.append(f"  await expect({base_locator}).toHaveCount({len(items)});")
            aliases = {var.rsplit(".", 1)[-1]: values[var] for var in node.get("data", [])
                if isinstance(values.get(var), (str, int, float, bool))}
            template_values = values | aliases
            cases = [(base_locator, template_values)] if items is None else [
                (f"{base_locator}.nth({index})", template_values | (item if isinstance(item, dict) else {"value": item}))
                for index, item in enumerate(items)]
            for locator, display_values in cases:
                lines.append(f"  await expect({locator}){'' if shown else '.not'}.toBeVisible();")
                if not shown:
                    continue
                prop = {key: fixture_text(value, display_values) if isinstance(value, str) else value
                    for key, value in node.get("prop", {}).items()}
                unresolved = sorted({match for key in ("text", "label", "placeholder") if isinstance(prop.get(key), str)
                    for match in re.findall(r"\{[A-Za-z_][\w.]*\}", prop[key])})
                if unresolved:
                    raise ValueError(f"Display text of {uid} keeps {', '.join(unresolved)} in fixture {name!r}; "
                        "a template names a record field inside an item element or the last segment of a scalar "
                        "variable in the element's own data, and the fixture must supply its value")
                if kind in {"input", "checkbox", "select"}:
                    if prop.get("label"):
                        lines.append(f'  await expect({locator}).toHaveAccessibleName({json.dumps(prop["label"])});')
                    if "placeholder" in prop:
                        lines.append(f'  await expect({locator}).toHaveAttribute("placeholder", {json.dumps(prop["placeholder"])});')
                    if kind in {"input", "checkbox"}:
                        input_type = "checkbox" if kind == "checkbox" else prop.get("input_type", "text")
                        if input_type == "textarea":
                            lines.append(f'  await expect({locator}).toHaveJSProperty("tagName", "TEXTAREA");')
                        else:
                            lines.append(f'  await expect({locator}).toHaveAttribute("type", {json.dumps(input_type)});')
                    if kind == "select":
                        for option in prop.get("options", []):
                            # The design stores {label, value}; a bare string is a value
                            # whose visible text is the same. Playwright's `name` accepts
                            # a string or RegExp only, so pass the resolved label.
                            label = option.get("label", option.get("value")) if isinstance(option, dict) else option
                            lines.append(f'  await expect({locator}.getByRole("option", {{ name: {json.dumps(str(label))}, exact: true }})).toHaveCount(1);')
                    if node.get("data"):
                        initial = values[node["data"][0]]
                        if kind == "checkbox" and isinstance(initial, bool):
                            lines.append(f"  await expect({locator}){'' if initial else '.not'}.toBeChecked();")
                        elif kind in {"input", "select"} and isinstance(initial, (str, int, float)) and not isinstance(initial, bool):
                            lines.append(f'  await expect({locator}).toHaveValue({json.dumps(str(initial))});')
                if prop.get("text") and kind in {"heading", "text", "button", "link", "alert"}:
                    lines.append(f'  await expect({locator}).toContainText({json.dumps(prop["text"])});')
                # The design's role is the contract a test locates by; an element tested
                # only by test id passes while rendering the wrong role, and a role-based
                # locator then finds nothing. Assert the role the design assigned.
                if kind in {"button", "link"}:
                    lines.append(f'  await expect({locator}).toHaveRole({json.dumps(kind)});')
                if kind == "alert":
                    lines.append(f'  await expect({locator}).toHaveAttribute("role", "alert");')
                # A designed role other than the element type's own is what the acceptance
                # test locates by role and name. Checking the test id alone passes a status
                # rendered as an unnamed div, which getByRole("status", { name }) never finds.
                if isinstance(role, str) and role:
                    lines.append(f'  await expect({locator}).toHaveRole({json.dumps(role)});')
                    if role != "navigation" and isinstance(prop.get("label"), str) and prop["label"]:
                        lines.append(f'  await expect({locator}).toHaveAccessibleName({json.dumps(prop["label"])});')
                lines.extend(state_assertions(locator, node.get("prop", {}), display_values))
                if kind in {"text", "heading", "alert"}:
                    for var in node["data"]:
                        value = values[var]
                        if isinstance(value, str) and value:
                            lines.append(f'  await expect({locator}).toContainText({json.dumps(value)});')
        lines.extend([
            '  } catch (error) {',
            '    if (runtimeErrors.length) throw new Error("UI_RUNTIME_ERROR: " + runtimeErrors.join("\\n"));',
            '    throw error;',
            '  }',
            '  if (runtimeErrors.length) throw new Error("UI_RUNTIME_ERROR: " + runtimeErrors.join("\\n"));',
            '});', '',
        ])
    return "\n".join(lines)


class UICheckFailure(ValueError):
    """Expose structured failures without embedding the reporter output repeatedly."""
    def __init__(self, result):
        self.feedback = {"error": "UI checks are not GREEN", "checks": result}
        super().__init__("UI checks are not GREEN")


def require_green(result: dict) -> None:
    """Require passing actual browser assertions with no reported runtime errors."""
    if result["returncode"] or result.get("errors") or not result.get("passed") or result.get("failed"):
        raise UICheckFailure(result)


def require_red(result: dict) -> None:
    """Require missing-component assertion failures rather than browser, server, or application runtime failures."""
    errors = result.get("failures", [])
    excluded = ("UI_RUNTIME_ERROR", "UI_BUSINESS_CALL", "ERR_", "browserType.launch", "page.goto:", "SyntaxError", "ReferenceError", "Cannot find module")
    # Code frames can contain the literal runtime-guard text from adjacent lines;
    # classify the actual error headline rather than those source snippets.
    headlines = [re.sub(r"\x1b\[[0-9;]*m", "", message).split("\n", 1)[0] for message in errors]
    if not result["returncode"] or not result.get("failed") or result.get("errors") or not errors or any(not re.search(r"expect\(|AssertionError", message) or any(word in message for word in excluded) for message in headlines):
        raise ValueError(f"Expected missing-component assertion RED, not infrastructure/runtime failure: {result}")


def parse_playwright_result(result: dict, include_files: bool = False) -> dict:
    """Parse the Playwright JSON reporter into counts, failures, runtime errors, and optional per-file totals."""
    stderr = result.pop("stderr", "")
    try:
        report = json.loads(result.pop("stdout"))
    except (ValueError, KeyError) as error:
        raise ValueError(f"Playwright did not return its JSON report: {result['output']}") from error
    failures = []
    files = {}

    def visit(suite):
        """Accumulate nested Playwright suite/spec results into the normalized browser-check report."""
        for spec in suite.get("specs", []):
            filename = spec.get("file", suite.get("file", ""))
            files[filename] = files.get(filename, 0) + len(spec.get("tests", []))
            for test in spec.get("tests", []):
                for run in test.get("results", []):
                    if run.get("status") not in {"passed", "skipped"}:
                        failures.append("\n".join(item.get("message", "") for item in run.get("errors", [])))
        for child in suite.get("suites", []):
            visit(child)

    for suite in report.get("suites", []):
        visit(suite)
    stats = report.get("stats", {})
    if isinstance(stats.get("duration"), (int, float)):
        result["test_seconds"] = stats["duration"] / 1000
    result.update({"passed": stats.get("expected", 0), "failed": stats.get("unexpected", 0),
        "skipped": stats.get("skipped", 0), "flaky": stats.get("flaky", 0),
        "errors": report.get("errors", []), "failures": failures})
    if include_files:
        result["files"] = files
    # Playwright reports webServer startup failures without their cause; the
    # server's own crash output only reaches stderr as [WebServer] lines.
    if result["errors"] and stderr.strip():
        result["stderr"] = re.sub(r"\x1b\[[0-9;]*m", "", stderr)[-8000:]
    result["output"] = json.dumps({key: value for key, value in result.items() if key != "output"}, ensure_ascii=False, indent=2)[-24000:]
    return result


class FrontendChecks:
    """Compiler-owned browser installation, TypeScript, Playwright, and workspace build commands."""
    def __init__(self, output: Path, timeout: int = 600) -> None:
        """Bind browser/build checks to the generated workspace and locate Node.js and npm."""
        self.output, self.timeout = output.resolve(), timeout
        self.node = shutil.which("node")
        if not self.node:
            raise ValueError("Node.js is required for UI checks")
        self.node = str(Path(self.node).resolve())

    def execute(self, args: list[str], timeout: int | None = None, env: dict | None = None, executable: str | None = None) -> dict:
        """Run a fixed check command, capture its output, and stop its process group on timeout or interruption."""
        try:
            return capture_process([executable or self.node, *args], cwd=self.output,
                timeout=timeout or self.timeout, env=env)
        except subprocess.TimeoutExpired as error:
            raise ValueError(f"Frontend check timed out after {timeout or self.timeout}s") from error

    def install_browser(self) -> None:
        """Install the Chromium browser used by the generated Playwright tests."""
        result = self.execute(["node_modules/@playwright/test/cli.js", "install", "chromium"], timeout=600)
        print(result["output"], flush=True)
        if result["returncode"]:
            raise ValueError("Playwright Chromium installation failed; install its OS libraries if reported above")

    def typecheck(self, files: list[str], *, test_roots=("frontend/tests/ui",), source_files=("src/**/*.ts", "src/**/*.tsx")) -> dict:
        """Compile selected frontend/test roots with a temporary TypeScript configuration, then remove that configuration."""
        includes = list(source_files)
        for relative in files:
            path = (self.output / relative).resolve()
            if not any(path.is_relative_to(self.output / root) for root in test_roots):
                raise ValueError("Typecheck only the supplied frontend test roots")
            includes.append(path.relative_to(self.output / "frontend").as_posix())
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n", suffix=".json", prefix=".tsconfig-ui-", dir=self.output / "frontend", delete=False) as config:
            path = Path(config.name)
            json.dump({"extends": "./tsconfig.json", "compilerOptions": {"types": ["vite/client", "node"], "forceConsistentCasingInFileNames": True}, "include": includes}, config)
        try:
            result = self.execute(["node_modules/typescript/bin/tsc", "--noEmit", "-p", str(path)])
            result.pop("stdout", None)
            result.pop("stderr", None)
            return result
        finally:
            path.unlink(missing_ok=True)

    def tests(self, files: list[str]) -> dict:
        """Run selected UI-existence specs with Playwright and normalize the reporter output."""
        if not files:
            raise ValueError("Do not run an empty UI suite")
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
        env = {**os.environ, "ARC_UI_PORT": str(port)}
        result = self.execute(["node_modules/@playwright/test/cli.js", "test", "--config", "frontend/playwright.ui.config.ts", *files], env=env)
        return parse_playwright_result(result)

    def build(self) -> dict:
        """Run the generated workspace's frontend and backend build command and return the captured result."""
        command = npm_command()
        return self.execute([*command[1:], "run", "build"], executable=command[0])
