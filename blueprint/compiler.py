"""Blueprint compiler: generate an application file by file from a per-task blueprint.

Flow: match task → copy template → generate files (parallel, dependency order) →
bounded repair → production build and cold-start checks.
"""

from __future__ import annotations

from http.client import HTTPConnection, HTTPException
import json
import os
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml
from dotenv import load_dotenv
from openai import OpenAI

from blueprint.harness import (
    TEMPLATE_OWNED,
    UNIFIED_SYSTEM_RULES,
    FatalProviderError,
    apply_repair_reply,
    autofix_generated_source,
    build_generation_prompt,
    build_repair_prompt,
    classify_reasoning_tier,
    extract_backend_wire_contract,
    extract_requirement_seed_aliases,
    extract_ts_contracts_batch,
    normalize_failure_signature,
    redact_secrets,
    verify_blueprint_contracts,
    verify_sqlite_and_sql,
)
from blueprint.planner import (
    Blueprint,
    Section,
    digest_requirements,
    lint_plan,
    plan_markdown,
    sketch_architecture,
    write_sections,
)

ROOT = Path(__file__).resolve().parent
TEMPLATE = ROOT / "template"
TASKS = ROOT / "tasks"


def log(message: str) -> None:
    print(f"[blueprint {time.strftime('%H:%M:%S')}] {message}", flush=True)


# ---------------------------------------------------------------- blueprint

def parse_blueprint(task_dir: Path) -> Blueprint:
    text = (task_dir / "blueprint.md").read_text(encoding="utf-8")
    parts = re.split(r"^## File: (.+)$", text, flags=re.M)
    shared = parts[0].split("## Shared context", 1)[-1].strip()
    common = (ROOT / "common.md").read_text(encoding="utf-8") if (ROOT / "common.md").is_file() else ""
    blueprint = Blueprint(task_dir.name, (common + "\n\n# Task-specific context\n\n" + shared).strip())
    for index in range(1, len(parts), 2):
        path, body = parts[index].strip(), parts[index + 1].strip()
        match = re.search(r"^Depends on:\s*(.*)$", body, flags=re.M)
        depends = [item.strip() for item in (match.group(1) if match else "").split(",") if item.strip() and item.strip() != "-"]
        covered = re.search(r"^Covers:\s*(.*)$", body, flags=re.M)
        covers = [item.strip() for item in (covered.group(1) if covered else "all").split(",") if item.strip()]
        blueprint.sections.append(Section(path, depends, body, covers))
    return blueprint


def match_task(requirement_dir: Path) -> Path | None:
    """The `match:` line lists `|`-separated phrases. The first phrase is tried against the ROOT
    name of every blueprint before any later phrase, so a precise name wins over a keyword."""
    document = yaml.safe_load((requirement_dir / "requirements.yaml").read_text(encoding="utf-8"))
    name = str(document.get("name", "")).strip().lower()
    candidates = []
    for task_dir in sorted(TASKS.iterdir()):
        blueprint = task_dir / "blueprint.md"
        if not blueprint.is_file():
            continue
        found = re.search(r"^match:\s*(.+)$", blueprint.read_text(encoding="utf-8"), flags=re.M)
        if found:
            candidates.append((task_dir, [p.strip().lower() for p in found.group(1).split("|") if p.strip()]))
    for rank in range(max((len(p) for _, p in candidates), default=0)):
        for task_dir, phrases in candidates:
            if rank < len(phrases) and phrases[rank] in name:
                return task_dir
    return None


def describe_environment(argv: list[str], requirement_dir: Path, output: Path) -> None:
    """Print how the platform invoked the agent; run logs are the only evidence of hidden runs."""
    log(f"argv={argv} cwd={os.getcwd()} python={sys.version.split()[0]}")
    for tool in ("node", "npm"):
        found = shutil.which(tool)
        try:
            version = run([tool, "--version"], Path.cwd(), timeout=60).stdout.strip() if found else "missing"
        except Exception as error:  # noqa: BLE001 - env probing must never stop compilation
            version = f"unavailable ({type(error).__name__})"
        log(f"{tool}={found} {version}")
    names = sorted(k for k in os.environ if k.startswith(("ARC", "OPENAI", "MODEL", "BLUEPRINT", "MAX_")))
    log(f"env names: {names}")
    model = os.getenv("BLUEPRINT_MODEL") or os.getenv("MODEL")
    log(f"model={model} base_url={os.getenv('OPENAI_BASE_URL')}")
    log(f"input dir {requirement_dir}: {sorted(p.name for p in requirement_dir.iterdir())[:40]}")
    existing = sorted(p.name for p in output.iterdir()) if output.is_dir() else []
    log(f"output dir {output} before start: {existing[:40]}")


def salvage(output: Path) -> int:
    """After a crash: exit 0 when the output still builds, so the platform evaluates it."""
    if not (output / "package.json").is_file():
        return 1
    try:
        if not (output / "node_modules").is_dir():
            run(["npm", "install", "--include=dev", "--no-audit", "--no-fund"], output, timeout=1800)
        build = run(["npm", "run", "build"], output, timeout=1800)
    except Exception as error:  # noqa: BLE001
        log(f"salvage failed: {error!r}")
        return 1
    log(f"salvage build exit={build.returncode} {(build.stdout + build.stderr)[-2000:]}")
    return 0 if build.returncode == 0 else 1


def set_aside_existing(output: Path) -> None:
    """Competition runs may inject an earlier application into the output directory. Its source files
    would be type-checked and built together with the generated ones, and the repair loop may not
    edit them, so move everything except .arc into .arc/baseline/ before generating."""
    if not output.is_dir():
        return
    entries = [p for p in output.iterdir() if p.name != ".arc"]
    if not entries:
        return
    target = output / ".arc" / "baseline"
    target.mkdir(parents=True, exist_ok=True)
    for entry in entries:
        destination = target / entry.name
        if destination.exists():
            shutil.rmtree(destination, ignore_errors=True) if destination.is_dir() else destination.unlink()
        shutil.move(str(entry), str(destination))
    log(f"moved existing output entries to {target}: {sorted(p.name for p in entries)[:40]}")


def record_inputs(requirement_dir: Path, output: Path) -> None:
    """Keep a copy of the requirement the platform mounted, and print its outline, so a downloaded
    run shows exactly which (possibly unpublished) requirement version the agent received."""
    import hashlib  # noqa: PLC0415
    target = output / ".arc" / "input"
    target.mkdir(parents=True, exist_ok=True)
    source = requirement_dir / "requirements.yaml"
    raw = source.read_bytes()
    (target / "requirements.yaml").write_bytes(raw)
    files = sorted(str(p.relative_to(requirement_dir)) for p in requirement_dir.rglob("*") if p.is_file())
    (target / "files.txt").write_text("\n".join(files) + "\n", encoding="utf-8")
    document = yaml.safe_load(raw.decode("utf-8"))
    outline: list[str] = []
    scenarios = 0

    def walk(node: dict, depth: int) -> None:
        nonlocal scenarios
        scenarios += len(node.get("scenarios") or [])
        outline.append(f"{'  ' * depth}{node.get('id')} {node.get('name')}")
        for child in node.get("children") or []:
            walk(child, depth + 1)
    walk(document, 0)
    (target / "outline.txt").write_text("\n".join(outline) + "\n", encoding="utf-8")
    log(f"input {source} sha256={hashlib.sha256(raw).hexdigest()} bytes={len(raw)} files={len(files)} scenarios={scenarios}")
    for line in outline:
        print(f"[requirement] {line}", flush=True)


# ---------------------------------------------------------------- model

class IncompleteReply(ValueError):
    """A model reply cannot be safely used as source code."""


def _is_transient_error(error: Exception, status_code: int | None) -> bool:
    """True for provider/network failures worth retrying (5xx, 429, timeouts, resets).

    A 400 carrying ``stream error`` / ``PROTOCOL_ERROR`` / ``proxy error`` is an HTTP/2
    reset dressed up as a client error, so it is retried like a 5xx. Auth/model-selection
    errors (401/403/404) and schema-level rejections are not transient and must surface
    immediately so the caller can fall back or abort.
    """
    if status_code is not None:
        if status_code >= 500 or status_code == 429:
            return True
        if status_code == 400 and any(
            marker in str(error).lower()
            for marker in ("stream error", "protocol_error", "proxy_error", "model_proxy_error")
        ):
            return True
        return False
    name = type(error).__name__
    return any(
        marker in name
        for marker in (
            "APIConnectionError",
            "APITimeoutError",
            "ConnectionError",
            "TimeoutError",
            "InternalServerError",
        )
    )


class Model:
    def __init__(self) -> None:
        load_dotenv(ROOT.parent / ".env", encoding="utf-8-sig")
        self.name = os.getenv("BLUEPRINT_MODEL") or os.getenv("MODEL") or "deepseek-flash"
        self.client = OpenAI(api_key=os.environ["OPENAI_API_KEY"], base_url=os.getenv("OPENAI_BASE_URL") or "https://api.openai.com/v1",
                             timeout=float(os.getenv("BLUEPRINT_CALL_TIMEOUT", "420")), max_retries=0)
        self.reasoning = os.getenv("BLUEPRINT_REASONING", "low")
        self.lock = threading.Lock()
        self.usage = {"calls": 0, "attempts": 0, "prompt_tokens": 0, "completion_tokens": 0,
                      "total_tokens": 0, "cached_tokens": 0, "truncated": 0}
        self.requests: list[dict] = []
        self.consecutive_failures = 0

    def ask(
        self,
        system: str,
        user: str,
        *,
        phase: str,
        target: str,
        compact: bool = False,
        tier: str | None = None,
    ) -> str:
        arguments = {"model": self.name, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                     "max_completion_tokens": int(os.getenv("MAX_OUTPUT_TOKENS", "32768"))}
        deepseek = self.name.lower().startswith("deepseek")
        if self.reasoning == "provider":
            reasoning = "provider"
        elif tier is None:
            # Reserve the retry's completion budget for source if the first response exhausted it.
            reasoning = "none" if compact and deepseek else self.reasoning
        elif tier == "fast":
            reasoning = "none"
        elif tier == "deep":
            reasoning = "medium"
        else:
            reasoning = self.reasoning
        if reasoning != "provider":
            if deepseek:
                arguments["extra_body"] = {"thinking": {"type": "disabled" if reasoning == "none" else "enabled"}}
                if reasoning != "none":
                    arguments["reasoning_effort"] = reasoning
            elif reasoning != "none":
                arguments["reasoning_effort"] = reasoning
        start = time.monotonic()
        retries = int(os.getenv("BLUEPRINT_CALL_RETRIES", "4"))
        base_delay = float(os.getenv("BLUEPRINT_CALL_RETRY_DELAY", "3"))
        for attempt in range(retries + 1):
            with self.lock:
                self.usage["attempts"] += 1
            try:
                response = self.client.chat.completions.create(**arguments)
                break
            except Exception as error:
                status_code = getattr(error, "status_code", None)
                transient = _is_transient_error(error, status_code)
                if status_code in {401, 403, 404}:
                    with self.lock:
                        self.requests.append(dict(phase=phase, target=target, attempts=attempt + 1,
                                                  seconds=round(time.monotonic() - start, 3),
                                                  status_code=status_code,
                                                  error=type(error).__name__))
                    raise FatalProviderError(
                        f"Provider rejected model {self.name} ({status_code}): {redact_secrets(str(error))[:240]}"
                    ) from error
                # A reasoning/thinking knob the provider does not accept is retried once
                # without it; that is orthogonal to transient network failures.
                if not transient and (
                    "reasoning" in str(error).lower() or "thinking" in str(error).lower()
                ):
                    arguments.pop("reasoning_effort", None)
                    arguments.pop("extra_body", None)
                if attempt >= retries:
                    with self.lock:
                        failures = getattr(self, "consecutive_failures", 0) + 1
                        self.consecutive_failures = failures
                        no_success_yet = self.usage.get("calls", 0) == 0
                        self.requests.append(dict(phase=phase, target=target, attempts=attempt + 1,
                                                  seconds=round(time.monotonic() - start, 3),
                                                  status_code=status_code,
                                                  error=type(error).__name__))
                    if no_success_yet and failures >= 3:
                        raise FatalProviderError(
                            f"Provider failed {failures} consecutive requests before any success: {redact_secrets(str(error))[:240]}"
                        ) from error
                    raise
                # Exponential backoff with a light jitter for transient failures (5xx,
                # 429, connection reset, timeout). A long downstream stall can outlast a
                # single retry window, so the delay grows instead of retrying immediately.
                delay = base_delay * (2 ** attempt) + (time.monotonic() % 1.0)
                time.sleep(min(delay, 30.0))
        usage = response.usage.model_dump() if response.usage else {}
        choice = response.choices[0]
        counts = {key: int(usage.get(key) or 0) for key in ("prompt_tokens", "completion_tokens", "total_tokens")}
        counts["cached_tokens"] = int((usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0)
        counts["truncated"] = int(choice.finish_reason == "length")
        with self.lock:
            self.consecutive_failures = 0
            self.usage["calls"] += 1
            for key, value in counts.items():
                self.usage[key] += value
            self.requests.append(dict(phase=phase, target=target, attempts=attempt + 1,
                                      seconds=round(time.monotonic() - start, 3),
                                      finish_reason=choice.finish_reason, reasoning=reasoning,
                                      tier=tier or ("fast" if compact else "default"),
                                      completion_limit=arguments["max_completion_tokens"], **counts))
        if choice.finish_reason == "length":
            raise IncompleteReply("model reached the completion limit")
        content = choice.message.content or ""
        if not content.strip():
            raise IncompleteReply("model returned no source text")
        return content


FILE_RULES = UNIFIED_SYSTEM_RULES
REPAIR_RULES = UNIFIED_SYSTEM_RULES


def extract_code(text: str) -> str:
    text = text.strip()
    fenced = re.fullmatch(r"```[\w.+-]*\r?\n(.*?)^```[ \t]*$", text, flags=re.S | re.M)
    if re.search(r"(?m)^```", text) and (not fenced or re.search(r"(?m)^```", fenced[1])):
        raise IncompleteReply("expected one complete source fence")
    content = (fenced[1] if fenced else text).rstrip()
    if not content.strip():
        raise IncompleteReply("source is empty")
    return content + "\n"


def extract_files(text: str) -> dict[str, str]:
    """`=== FILE: path ===` blocks with a fenced body. A reply cut off by the output limit has no
    closing fence; such a block is dropped rather than written half-finished."""
    files = {}
    headers = list(re.finditer(r"^=+ ?FILE: ?`?([^\s`=]+)`? ?=*[ \t]*$", text, flags=re.M))
    for index, header in enumerate(headers):
        end = headers[index + 1].start() if index + 1 < len(headers) else len(text)
        body = text[header.end():end].strip("\n")
        if body.strip():
            try:
                files[header.group(1).strip().removeprefix("./")] = extract_code(body)
            except IncompleteReply:
                continue
    return files


def repair_targets(
    blueprint: Blueprint,
    errors: str,
    problem: str,
    stubs: set[str],
    extra_diagnostics: dict[str, list[str]] | None = None,
) -> dict[str, str]:
    """Route missing imports to the provider before trying to rewrite the consumer."""
    editable = {section.path: section for section in blueprint.sections if section.path not in TEMPLATE_OWNED}
    diagnostics = {path: [f"Generation failed for {path}. Implement the complete blueprint section."]
                   for path in editable if path in stubs}
    if extra_diagnostics:
        for path, items in extra_diagnostics.items():
            if path in editable and items:
                diagnostics.setdefault(path, []).extend(items)
    for line in errors.splitlines():
        match = re.match(r"((?:backend|frontend)/\S+)\(\d+,\d+\): error TS(\d+):", line)
        if not match:
            continue
        path, code = match.groups()
        if code in {"1192", "2305", "2307", "2459", "2614", "2724", "2792"}:
            module = re.search(r"[Mm]odule ['\"]{1,2}(\.[^'\"]+)['\"]", line)
            if module:
                base = posixpath.normpath(posixpath.join(posixpath.dirname(path), module[1])).removesuffix(".js")
                provider = next((name for name in (base, base + ".ts", base + ".tsx", base + "/index.ts", base + "/index.tsx")
                                 if name in editable), None)
                if provider:
                    path = provider
        if path in editable:
            diagnostics.setdefault(path, []).append(line)
    blockers: list[str] = []
    rollup_providers = [f"frontend/{provider}" for provider in re.findall(r'not exported by "(src/[^"\n]+)"', problem)]
    for path in rollup_providers:
        if path in editable:
            blockers.append(path)
            diagnostics.setdefault(path, []).append(problem.split("\nfile:", 1)[0].strip())
    if not blockers:
        for path in dict.fromkeys(re.findall(r"(?:backend|frontend)/src/[\w/.-]+", problem)):
            if path in editable:
                blockers.append(path)
                diagnostics.setdefault(path, []).append(problem)

    ordered: dict[str, str] = {}
    visiting: set[str] = set()

    def visit(path: str) -> None:
        if path in ordered or path in visiting:
            return
        visiting.add(path)
        for dependency in editable[path].depends:
            if dependency in diagnostics:
                visit(dependency)
        ordered[path] = "\n".join(dict.fromkeys(diagnostics[path]))
        visiting.remove(path)

    for path in dict.fromkeys([*blockers, *diagnostics]):
        visit(path)
    return ordered


# ---------------------------------------------------------------- workspace

TS_PARSE_CHECK = """
const ts = require('typescript');
const fs = require('node:fs');
for (const [path, content] of Object.entries(JSON.parse(fs.readFileSync(0, 'utf8')))) {
  const source = ts.createSourceFile(path, content, ts.ScriptTarget.Latest, true);
  if (source.parseDiagnostics.length) console.log(path);
}
"""


def invalid_typescript(output: Path, changes: dict[str, str]) -> set[str]:
    sources = {path: content for path, content in changes.items() if path.endswith((".ts", ".tsx"))}
    if not sources or not (output / "node_modules/typescript").is_dir():
        return set()
    result = subprocess.run(["node", "-e", TS_PARSE_CHECK], cwd=output, input=json.dumps(sources),
                            capture_output=True, text=True, timeout=30, check=True)
    return set(result.stdout.splitlines())


def run(command: list[str], cwd: Path, timeout: int = 1800, env: dict | None = None) -> subprocess.CompletedProcess:
    # On Windows, `npm` resolves to npm.CMD, which cannot be spawned without a shell.
    # Use shell=True there so local Windows runs can install/build; Linux is unchanged.
    use_shell = os.name == "nt" and command and command[0] in {"npm", "npx"}
    return subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=timeout,
                          env={**os.environ, **(env or {})}, shell=use_shell)


class Compiler:
    def __init__(self, requirement_dir: Path, output: Path) -> None:
        self.requirement_dir = requirement_dir
        self.output = output
        self.model = Model()
        self.task_dir = match_task(requirement_dir)
        self.report: dict = {"stages": []}
        self._derived_blueprint: Blueprint | None = None

    def stage(self, name: str, **data) -> None:
        log(f"{name} {json.dumps(data, ensure_ascii=False) if data else ''}")
        self.report["stages"].append({"stage": name, "time": time.time(), **data})

    # -- runtime plan derivation -----------------------------------------
    def _derive_plan(self) -> Blueprint | None:
        """Build a Blueprint from the requirement when no hand-written blueprint matched.

        Runs only when BLUEPRINT_PLANNER is enabled (default on). Falls back to None on
        any planner error or timeout, so the caller can route to the staged compiler.
        """
        if os.getenv("BLUEPRINT_PLANNER", "1") == "0":
            return None
        planner_timeout = float(os.getenv("BLUEPRINT_PLAN_TIMEOUT", "900"))
        plan_attempts = int(os.getenv("BLUEPRINT_PLAN_ATTEMPTS", "3"))
        started = time.monotonic()

        def _elapsed() -> float:
            return time.monotonic() - started

        def _timed_out() -> bool:
            return _elapsed() > planner_timeout

        try:
            digest = digest_requirements(self.requirement_dir)
            # Reuse a cached plan when the input requirement is unchanged, so a resumed
            # or repeated run does not re-spend planner calls.
            cache_enabled = os.getenv("BLUEPRINT_PLAN_CACHE", "1") != "0"
            if cache_enabled:
                cached_plan = self._load_plan_cache()
                if cached_plan is not None:
                    self.stage("plan-cache", source="output/.arc/plan.md")
                    return cached_plan

            template_files = sorted(str(p.relative_to(TEMPLATE)) for p in TEMPLATE.rglob("*") if p.is_file())
            last_error: Exception | None = None
            # A transient provider outage (5xx / reset / timeout) must not throw away the
            # whole derivation. Retry the entire plan a bounded number of times; each inner
            # model call already backs off on transient failures, so this only re-runs when
            # a later step (a different batch, or JSON parsing) hit a fresh outage.
            for attempt in range(plan_attempts):
                if _timed_out():
                    raise TimeoutError("planner budget exceeded before completion")
                try:
                    architecture = sketch_architecture(
                        digest,
                        template_files,
                        lambda system, user: self._plan_ask(system, user, _timed_out, phase="architecture"),
                    )
                    if _timed_out():
                        raise TimeoutError("planner architecture exceeded budget")
                    blueprint = write_sections(
                        architecture,
                        digest,
                        lambda system, user: self._plan_ask(system, user, _timed_out, phase="section"),
                    )
                    if _timed_out():
                        raise TimeoutError("planner sections exceeded budget")

                    problems = lint_plan(blueprint, digest)
                    if problems:
                        self.stage("plan-lint", issues=len(problems))
                        # One bounded auto-repair pass: re-derive sections once, then accept
                        # whatever remains (the runtime generate/repair loop is the real net).
                        blueprint = write_sections(
                            architecture,
                            digest,
                            lambda system, user: self._plan_ask(system, user, _timed_out, phase="section-repair"),
                        )
                        remaining = lint_plan(blueprint, digest)
                        self.stage("plan-lint-after-repair", issues=len(remaining))

                    self._save_plan_cache(blueprint, architecture)
                    return blueprint
                except FatalProviderError:
                    raise
                except Exception as error:  # noqa: BLE001 - retry, then fall back
                    last_error = error
                    log(f"plan attempt {attempt + 1}/{plan_attempts} failed: {error!r}")
                    if _timed_out():
                        raise
                    if attempt < plan_attempts - 1:
                        time.sleep(min(2.0 * (2 ** attempt), 15.0))

            log(f"plan derivation failed, falling back: {last_error!r}")
            self.stage("plan-failed", reason=type(last_error).__name__ if last_error else "unknown")
            return None
        except FatalProviderError:
            raise
        except Exception as error:  # noqa: BLE001 - fall back to the staged compiler
            log(f"plan derivation failed, falling back: {error!r}")
            self.stage("plan-failed", reason=type(error).__name__)
            return None

    def _plan_ask(self, system: str, user: str, timed_out, *, phase: str) -> str:
        if timed_out():
            raise TimeoutError("planner budget exceeded")
        return self.model.ask(system, user, phase=f"plan-{phase}", target="plan")

    def _plan_cache_path(self) -> Path:
        return self.output / ".arc" / "plan.md"

    def _load_plan_cache(self) -> Blueprint | None:
        cache = self._plan_cache_path()
        if not cache.is_file():
            return None
        text = cache.read_text(encoding="utf-8")
        return self._blueprint_from_plan_markdown(text)

    def _save_plan_cache(self, blueprint: Blueprint, architecture: dict | None) -> None:
        try:
            self.output.mkdir(parents=True, exist_ok=True)
            (self.output / ".arc").mkdir(exist_ok=True)
            self._plan_cache_path().write_text(plan_markdown(blueprint, architecture), encoding="utf-8")
            self.stage("plan-saved", sections=len(blueprint.sections))
        except Exception as error:  # noqa: BLE001 - cache is a best-effort aid
            log(f"plan cache write failed: {error!r}")

    @staticmethod
    def _blueprint_from_plan_markdown(text: str) -> Blueprint | None:
        """Reconstruct a Blueprint from the saved `plan.md` (mirrors parse_blueprint)."""
        parts = re.split(r"^## File: (.+)$", text, flags=re.M)
        if len(parts) < 3:
            return None
        shared = parts[0].split("# Task-specific context", 1)[-1].strip()
        common = (ROOT / "common.md").read_text(encoding="utf-8") if (ROOT / "common.md").is_file() else ""
        blueprint = Blueprint("derived", (common + "\n\n# Task-specific context\n\n" + shared).strip())
        for index in range(1, len(parts), 2):
            path, body = parts[index].strip(), parts[index + 1].strip()
            match = re.search(r"^Depends on:\s*(.*)$", body, flags=re.M)
            depends = [d.strip() for d in (match.group(1) if match else "").split(",") if d.strip() and d.strip() != "-"]
            covered = re.search(r"^Covers:\s*(.*)$", body, flags=re.M)
            covers = [c.strip() for c in (covered.group(1) if covered else "all").split(",") if c.strip()]
            blueprint.sections.append(Section(path, depends, body, covers))
        return blueprint


    # -- generation -------------------------------------------------------
    def _await_install(self) -> None:
        pending_installer = getattr(self, "_pending_installer", None)
        if pending_installer is None:
            return
        self._pending_installer = None
        installer, install_errors = pending_installer
        installer.join()
        if install_errors:
            raise install_errors[0]

    def generate(self, blueprint: Blueprint, *, initial_done: dict[str, str] | None = None) -> None:
        done: dict[str, str] = dict(initial_done or {})
        contracts: dict[str, str] = {}
        pending = {section.path: section for section in blueprint.sections if section.path not in done}
        workers = int(os.getenv("BLUEPRINT_WORKERS", "6"))
        section_map = {s.path: s for s in blueprint.sections}
        split_routes = [
            s.path
            for s in blueprint.sections
            if s.path.startswith("backend/src/routes") and s.path != "backend/src/routes.ts" and s.path.endswith(".ts")
        ]
        backend_wire_providers = split_routes or (
            ["backend/src/routes.ts"] if "backend/src/routes.ts" in section_map else []
        )

        def _depends_transitively_on(start: str, goal: str, seen_nodes: set[str] | None = None) -> bool:
            visited = seen_nodes or set()
            if start in visited or start not in section_map:
                return False
            visited.add(start)
            for d in section_map[start].depends:
                if d == goal or _depends_transitively_on(d, goal, visited):
                    return True
            return False

        implicit_api_deps = [
            rp for rp in backend_wire_providers if not _depends_transitively_on(rp, "frontend/src/api.ts")
        ]

        def _is_ready(sec: Section) -> bool:
            if not all(dep in done or dep in TEMPLATE_OWNED for dep in sec.depends):
                return False
            if sec.path == "frontend/src/api.ts":
                return all(rp in done or rp not in pending for rp in implicit_api_deps)
            return True

        if not done and len(pending) > 1:
            ready_initial = [section for section in pending.values() if _is_ready(section)]
            if ready_initial:
                warmup = next((s for s in ready_initial if s.path.endswith(".sql")), ready_initial[0])
                done[warmup.path] = self.write_file(blueprint, warmup, done, contracts=contracts)
                pending.pop(warmup.path)
                self.stage("cache-warmup", file=warmup.path)
        # Ensure concurrent npm install completes before parallel TS waves and AST extraction run.
        self._await_install()
        if done:
            contracts.update(extract_ts_contracts_batch(self.output, done))
        while pending:
            ready = [section for section in pending.values() if _is_ready(section)]
            if not ready:
                ready = [
                    section
                    for section in pending.values()
                    if all(dep in done or dep in TEMPLATE_OWNED for dep in section.depends)
                ]
            if not ready:
                raise RuntimeError(f"Blueprint dependency cycle: {sorted(pending)}")
            with ThreadPoolExecutor(max_workers=workers) as pool:
                results = dict(
                    zip(
                        [s.path for s in ready],
                        pool.map(lambda s: self.write_file(blueprint, s, done, contracts=contracts), ready),
                    )
                )
            for path, content in results.items():
                done[path] = content
                pending.pop(path)
            contracts.update(extract_ts_contracts_batch(self.output, results))
            self.stage("generated", files=sorted(results))

    def write_file(
        self,
        blueprint: Blueprint,
        section: Section,
        done: dict[str, str],
        *,
        contracts: dict[str, str] | None = None,
    ) -> str:
        """A failed file generation leaves a stub for bounded repair."""
        try:
            return self.write_file_once(blueprint, section, done, contracts=contracts)
        except FatalProviderError:
            raise
        except IncompleteReply as error:
            self.stage("generation-retry", file=section.path, reason=str(error))
            try:
                return self.write_file_once(blueprint, section, done, compact=True, contracts=contracts)
            except FatalProviderError:
                raise
            except Exception as retry_error:
                log(f"generation retry for {section.path} failed: {retry_error!r}")
        except Exception as error:
            log(f"generation of {section.path} failed: {error!r}")
        target = self.output / section.path
        target.parent.mkdir(parents=True, exist_ok=True)
        stub = "export {};\n" if section.path.endswith((".ts", ".tsx")) else ""
        target.write_text(stub, encoding="utf-8")
        self.stage("generation-stub", file=section.path)
        return stub

    def write_file_once(
        self,
        blueprint: Blueprint,
        section: Section,
        done: dict[str, str],
        *,
        compact: bool = False,
        contracts: dict[str, str] | None = None,
    ) -> str:
        sections = {item.path: item for item in blueprint.sections}
        known_paths = set(sections) | TEMPLATE_OWNED
        dependencies = []
        for path in section.depends:
            if path not in done:
                continue
            raw = done[path]
            if path.endswith((".ts", ".tsx")):
                if not raw.strip() or raw == "export {};\n":
                    dep_view = sections[path].body
                else:
                    contract = (contracts or {}).get(path)
                    if contract is None:
                        contract = extract_ts_contracts_batch(self.output, {path: raw}).get(path, "")
                    dep_view = (
                        f"{sections[path].body}\n\nExported contracts:\n{contract[:4000]}"
                        if contract.strip()
                        else sections[path].body
                    )
            else:
                dep_view = raw if raw.strip() else sections[path].body
            dependencies.append(f"--- {path} ---\n{dep_view}")
        if section.path == "frontend/src/api.ts":
            wire = extract_backend_wire_contract(done)
            if wire.strip():
                dependencies.append(
                    "--- Implemented backend HTTP routes (match exact methods, paths, query/body keys, and JSON envelopes) ---\n"
                    f"{wire}"
                )
        system, user = build_generation_prompt(
            blueprint.shared, section.path, section.body, dependencies, compact=compact
        )
        tier = classify_reasoning_tier(section.path, section.body, phase="generation", compact=compact)
        content = extract_code(
            self.model.ask(system, user, phase="generation", target=section.path, compact=compact, tier=tier)
        )
        content = autofix_generated_source(section.path, content, known_paths)
        if invalid_typescript(self.output, {section.path: content}):
            raise IncompleteReply("typescript syntax error")
        target = self.output / section.path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return content

    # -- checks -----------------------------------------------------------
    def _run_install_into(self, errors: list[Exception]) -> None:
        try:
            self.install()
        except Exception as error:  # noqa: BLE001
            errors.append(error)

    def install(self) -> None:
        result = run(["npm", "install", "--include=dev", "--no-audit", "--no-fund"], self.output, timeout=1800)
        if result.returncode:
            raise RuntimeError("npm install failed:\n" + result.stderr[-3000:])
        self.stage("install")

    def typecheck(self) -> str:
        errors = []
        for part in ("backend", "frontend"):
            result = run(["node", "../node_modules/typescript/bin/tsc", "--noEmit", "--pretty", "false", "-p", "tsconfig.json"], self.output / part, timeout=600)
            if result.returncode:
                output = (result.stdout + result.stderr).strip()
                errors.append(re.sub(r"(?m)^src/", f"{part}/src/", output) or f"{part}: typecheck exited {result.returncode}")
        return "\n".join(errors)

    def _probe_backend(self, *, check_frontend: bool) -> tuple[int, str, str]:
        with tempfile.TemporaryDirectory() as directory:
            scratch = Path(directory)
            env = {**os.environ, "PORT": "0", "DATABASE_URL": str(scratch / "app.db")}
            with (scratch / "startup.log").open("w+") as output:
                with subprocess.Popen(["node", "dist/server.js"], cwd=self.output / "backend",
                                      env=env, stdout=output, stderr=subprocess.STDOUT) as server:
                    try:
                        deadline = time.monotonic() + float(os.getenv("BLUEPRINT_START_TIMEOUT", "15"))
                        while time.monotonic() < deadline and server.poll() is None:
                            logs = (scratch / "startup.log").read_text(errors="replace")
                            listening = re.search(r"Application listening at http://localhost:(\d+)", logs)
                            if not listening:
                                time.sleep(0.1)
                                continue
                            connection = HTTPConnection("127.0.0.1", int(listening[1]), timeout=2)
                            try:
                                connection.request("GET", "/api/health")
                                health = connection.getresponse()
                                if health.status != 200 or json.loads(health.read()).get("status") != "ok":
                                    return 1, "health-failed", "GET /api/health did not return status ok."
                                if check_frontend:
                                    connection.request("GET", "/")
                                    page = connection.getresponse()
                                    page.read()
                                    if page.status != 200 or "text/html" not in page.getheader("Content-Type", ""):
                                        return 2, "frontend-failed", "GET / did not serve the production HTML."
                                if "Seeding failed;" in logs:
                                    logs = re.sub(r"backend/dist/([\w/-]+)\.js", r"backend/src/\1.ts", logs)
                                    return 2, "seed-failed", logs[-8000:]
                                # Probe static parameterless GET /api/... routes for unhandled 500s or 404 route mismatches.
                                backend_src_dir = self.output / "backend" / "src"
                                if backend_src_dir.is_dir():
                                    smoke_routes: list[str] = []
                                    for ts_file in sorted(backend_src_dir.glob("routes*.ts")):
                                        for rm in re.finditer(
                                            r"\b(?:app|router)\.get\s*\(\s*['\"](/api/[A-Za-z0-9_/-]+)['\"]",
                                            ts_file.read_text(encoding="utf-8", errors="ignore"),
                                        ):
                                            rp = rm.group(1)
                                            if ":" not in rp and rp != "/api/health" and rp not in smoke_routes:
                                                smoke_routes.append(rp)
                                    for rp in smoke_routes[:8]:
                                        connection.request("GET", rp)
                                        resp = connection.getresponse()
                                        body_bytes = resp.read()
                                        if resp.status >= 500 or (
                                            resp.status == 404 and b"Unknown API route" in body_bytes
                                        ):
                                            time.sleep(0.05)
                                            err_logs = (scratch / "startup.log").read_text(errors="replace")
                                            err_logs = re.sub(r"backend/dist/([\w/-]+)\.js", r"backend/src/\1.ts", err_logs)
                                            return (
                                                2,
                                                "api-smoke-failed",
                                                f"GET {rp} returned HTTP {resp.status}: {body_bytes.decode('utf-8', 'replace')[:400]}\n{err_logs[-6000:]}",
                                            )
                                return 3, "ready", ""
                            except (OSError, HTTPException, ValueError, AttributeError) as error:
                                return 1, "health-failed", str(error)
                            finally:
                                connection.close()
                        logs = (scratch / "startup.log").read_text(errors="replace")
                        logs = re.sub(r"backend/dist/([\w/-]+)\.js", r"backend/src/\1.ts", logs)
                        status = "startup-timeout" if server.poll() is None else "startup-failed"
                        return 1, status, logs[-8000:] or status
                    finally:
                        if server.poll() is None:
                            server.terminate()
                            try:
                                server.wait(timeout=3)
                            except subprocess.TimeoutExpired:
                                server.kill()

    def check_candidate(self) -> tuple[int, str, str]:
        """Rank buildable, bootable, and smoke-checked candidates with decoupled workspaces."""
        backend_build = run(["npm", "run", "build", "-w", "@arc/backend"], self.output, timeout=1800)
        frontend_build = run(["npm", "run", "build", "-w", "@arc/frontend"], self.output, timeout=1800)
        backend_ok = backend_build.returncode == 0
        frontend_ok = frontend_build.returncode == 0
        if not backend_ok or not frontend_ok:
            parts: list[str] = []
            if not backend_ok:
                parts.append((backend_build.stdout + backend_build.stderr).strip())
            if not frontend_ok:
                parts.append((frontend_build.stdout + frontend_build.stderr).strip())
            if backend_ok and (self.output / "backend/dist/server.js").is_file():
                _, probe_status, probe_problem = self._probe_backend(check_frontend=False)
                if probe_status != "ready" and probe_problem:
                    parts.append(f"Backend {probe_status}:\n{probe_problem}")
            return 0, "build-failed", "\n\n".join(filter(None, parts))[-12000:]
        return self._probe_backend(check_frontend=True)

    # -- repair -----------------------------------------------------------
    def source_files(self, blueprint: Blueprint) -> dict[str, str]:
        return {section.path: (self.output / section.path).read_text(encoding="utf-8") for section in blueprint.sections if (self.output / section.path).is_file()}

    def relevant(self, blueprint: Blueprint, problem: str) -> list[Section]:
        """Sections worth showing for a problem: files named in it, sections covering a failing
        requirement, and their direct dependencies. Large tasks do not fit in one prompt."""
        failing = set(re.findall(r"REQ-[\d.]+\d", problem))
        named = {section.path for section in blueprint.sections if section.path in problem}
        def covers(section: Section) -> bool:
            return any(item != "all" and any(req == item or req.startswith(item + ".") or item.startswith(req + ".") for req in failing)
                       for item in section.covers)
        specific = {section.path for section in blueprint.sections if section.path in named or covers(section)}
        if not specific:
            return blueprint.sections
        chosen = set(specific)
        for section in blueprint.sections:
            if section.path in specific:
                chosen.update(section.depends)
        chosen.update(path for path in ("frontend/src/App.tsx", "frontend/src/api.ts", "backend/src/seed.ts") if any(s.path == path for s in blueprint.sections))
        return [section for section in blueprint.sections if section.path in chosen]

    def repair(
        self,
        blueprint: Blueprint,
        problem: str,
        only: str | None = None,
        *,
        stubs: set[str] | None = None,
        tier: str | None = None,
        force_full_file: bool = False,
    ) -> list[str]:
        try:
            return self.repair_once(
                blueprint,
                problem,
                only,
                stubs=stubs,
                tier=tier,
                force_full_file=force_full_file,
            )
        except FatalProviderError:
            raise
        except Exception as error:  # noqa: BLE001 - a failed repair keeps the current files
            log(f"repair failed: {error!r}")
            return []

    def repair_once(
        self,
        blueprint: Blueprint,
        problem: str,
        only: str | None = None,
        *,
        stubs: set[str] | None = None,
        tier: str | None = None,
        force_full_file: bool = False,
    ) -> list[str]:
        sections = [section for section in blueprint.sections if section.path == only] if only else self.relevant(blueprint, problem)
        if not only:
            # Prefer files mentioned in diagnostics. Otherwise allow a small, bounded batch.
            sections = sorted(sections, key=lambda section: section.path not in problem)[:3]
        sources = self.source_files(blueprint)
        editable_candidates = [
            (section.path, section.body, sources[section.path])
            for section in sections
            if section.path in sources and (not only or section.path == only) and section.path not in TEMPLATE_OWNED
        ]
        section_map = {item.path: item for item in blueprint.sections}
        known_paths = set(section_map) | TEMPLATE_OWNED
        editable_depends = {path: section_map[path].depends for path, _, _ in editable_candidates if path in section_map}
        needed_deps = {
            path
            for deps in editable_depends.values()
            for path in deps
            if path in sources
        }
        extracted_ts = extract_ts_contracts_batch(
            self.output,
            {path: sources[path] for path in needed_deps if path.endswith((".ts", ".tsx"))},
        )
        dep_contracts: dict[str, str] = {}
        for path in sorted(needed_deps):
            dependency = section_map.get(path)
            if path.endswith((".ts", ".tsx")):
                contract = extracted_ts.get(path, "").strip()
                if contract and contract != "export {};":
                    dep_contracts[path] = (
                        f"{contract}\n\n{dependency.body[:1500]}"
                        if dependency and dependency.body.strip()
                        else contract
                    )
                else:
                    dep_contracts[path] = dependency.body[:2000] if dependency else ""
            else:
                dep_contracts[path] = sources[path][:4000]
        if "frontend/src/api.ts" in editable_depends:
            wire = extract_backend_wire_contract(sources)
            if wire.strip():
                dep_contracts["backend/src/routes (HTTP wire summary)"] = wire
                editable_depends["frontend/src/api.ts"] = [
                    *editable_depends["frontend/src/api.ts"],
                    "backend/src/routes (HTTP wire summary)",
                ]

        stub_set = stubs or set()
        use_patch = (
            not force_full_file
            and bool(editable_candidates)
            and all(
                path not in stub_set
                and content.strip() not in {"", "export {};"}
                and len(content.splitlines()) > 60
                for path, _, content in editable_candidates
            )
        )
        prompt_chars = int(os.getenv("BLUEPRINT_PROMPT_CHARS", "90000"))
        system, user, editable = build_repair_prompt(
            blueprint.shared,
            problem,
            editable_candidates,
            dep_contracts,
            editable_depends,
            prompt_chars=prompt_chars,
            use_patch=use_patch,
        )
        if not editable:
            self.stage("repair-stopped", reason="no-editable-file-fits-prompt")
            return []
        effective_tier = tier or classify_reasoning_tier(only or "batch", "", phase="repair")
        reply = self.model.ask(system, user, phase="repair", target=",".join(editable), tier=effective_tier)
        changes, rejections = apply_repair_reply(reply, editable, known_paths)
        for reason in rejections:
            self.stage("repair-patch-rejected", reason=reason)
        for path in invalid_typescript(self.output, changes):
            self.stage("repair-rejected", file=path, reason="typescript-syntax")
            changes.pop(path, None)
        for path, content in changes.items():
            (self.output / path).write_text(content, encoding="utf-8")
        return sorted(changes)

    def snapshot(self, blueprint: Blueprint) -> dict[str, str]:
        return self.source_files(blueprint)

    def restore(self, files: dict[str, str]) -> None:
        for path, content in files.items():
            (self.output / path).write_text(content, encoding="utf-8")

    # -- main -------------------------------------------------------------
    def compile(self) -> int:
        if self.task_dir is None:
            # No hand-written blueprint: try to derive one at runtime. On failure (or
            # when disabled), return -1 so the caller falls through to the staged compiler.
            blueprint = self._derive_plan()
            if blueprint is None:
                return -1
            self._derived_blueprint = blueprint
            self.stage("derived", task=blueprint.task, files=len(blueprint.sections))
            return self._compile_blueprint(blueprint)
        blueprint = parse_blueprint(self.task_dir)
        self.stage("matched", task=blueprint.task, files=len(blueprint.sections))
        return self._compile_blueprint(blueprint)

    def _compile_blueprint(self, blueprint: Blueprint) -> int:
        self.output.mkdir(parents=True, exist_ok=True)
        try:
            record_inputs(self.requirement_dir, self.output)
        except Exception as error:  # noqa: BLE001 - recording must never stop compilation
            log(f"input recording failed: {error}")
        set_aside_existing(self.output)
        shutil.copytree(TEMPLATE, self.output, dirs_exist_ok=True)
        try:
            req_yaml_path = self.requirement_dir / "requirements.yaml"
            if req_yaml_path.is_file():
                seed_aliases = extract_requirement_seed_aliases(req_yaml_path.read_text(encoding="utf-8", errors="ignore"))
                if seed_aliases:
                    alias_target = self.output / "backend" / "src" / "seed-aliases.json"
                    alias_target.parent.mkdir(parents=True, exist_ok=True)
                    alias_target.write_text(json.dumps(seed_aliases, indent=1), encoding="utf-8")
                    self.stage("seed-aliases", count=len(seed_aliases))
        except Exception as error:  # noqa: BLE001 - seed alias extraction must never abort compilation
            log(f"seed alias extraction failed: {error}")
        install_errors: list[Exception] = []
        installer = threading.Thread(
            target=lambda: self._run_install_into(install_errors),
            daemon=True,
        )
        self._pending_installer = (installer, install_errors)
        installer.start()
        self.generate(blueprint)
        self._await_install()

        best_rank = -1
        best_quality = (-1, 0, 0, 0)
        best_status = "unchecked"
        best = self.snapshot(blueprint)
        seen: set[tuple[str, tuple[tuple[str, str], ...], int]] = set()
        target_attempts: dict[tuple[str, str], int] = {}
        target_last_changed: dict[tuple[str, str], bool] = {}
        rounds = max(0, int(os.getenv("BLUEPRINT_TYPE_ROUNDS", "3")))
        repair_budget = max(0, int(os.getenv("BLUEPRINT_REPAIR_CALLS", "24")))
        stubs = {stage["file"] for stage in self.report["stages"] if stage["stage"] == "generation-stub"}
        for attempt in range(rounds + 1):
            errors = self.typecheck()
            rank, status, problem = self.check_candidate()
            current = self.snapshot(blueprint)
            sqlite_diags = verify_sqlite_and_sql(self.output)
            contract_diags = verify_blueprint_contracts(blueprint, current)
            extra_diags: dict[str, list[str]] = {}
            for source_diags in (sqlite_diags, contract_diags):
                for path, items in source_diags.items():
                    extra_diags.setdefault(path, []).extend(items)
            extra_count = sum(len(items) for items in extra_diags.values())
            extra_text = "\n".join(msg for items in extra_diags.values() for msg in items)
            self.stage(
                "candidate",
                round=attempt,
                status=status,
                typecheck_ok=not errors,
                sqlite_issues=sum(len(v) for v in sqlite_diags.values()),
                contract_issues=sum(len(v) for v in contract_diags.values()),
                diagnostic=problem[:2500],
                typecheck_diagnostic=errors[:8000],
            )
            quality = (rank, -len(errors.splitlines()), -extra_count, -len(stubs))
            if quality >= best_quality:
                best_quality = quality
                best_rank, best_status, best = rank, status, current
            if (
                rank < best_rank
                or (status == "ready" and not errors and not extra_count and not stubs)
                or attempt == rounds
                or not repair_budget
            ):
                break
            diagnostic = "\n".join(filter(None, (errors, problem, extra_text)))
            targets = repair_targets(blueprint, errors, problem, stubs, extra_diagnostics=extra_diags)
            if status == "seed-failed" and "backend/src/seed.ts" in current:
                targets.setdefault("backend/src/seed.ts", problem)
            planned_items = list((targets or {None: diagnostic}).items())
            max_prior = max(
                (
                    target_attempts.get((t or "__batch__", normalize_failure_signature(ev)), 0)
                    for t, ev in planned_items
                ),
                default=0,
            )
            signature = (
                normalize_failure_signature(diagnostic),
                tuple(sorted(current.items())),
                min(max_prior, 2),
            )
            if signature in seen:
                self.stage("repair-stopped", reason="repeated-candidate")
                break
            seen.add(signature)
            changed = set()
            escalatable = False
            for target, evidence in planned_items:
                sig_key = (target or "__batch__", normalize_failure_signature(evidence))
                prior_count = target_attempts.get(sig_key, 0)
                if prior_count >= 2:
                    self.stage("repair-target-stalled", file=target, attempts=prior_count)
                    continue
                if repair_budget == 0:
                    break
                repair_budget -= 1
                call_tier = classify_reasoning_tier(
                    target or "batch", "", phase="repair", repeat_count=prior_count
                )
                force_full = prior_count >= 1 and not target_last_changed.get(sig_key, True)
                files = self.repair(
                    blueprint,
                    evidence,
                    only=target,
                    stubs=stubs,
                    tier=call_tier,
                    force_full_file=force_full,
                )
                target_attempts[sig_key] = prior_count + 1
                target_last_changed[sig_key] = bool(files)
                if prior_count == 0 and not files:
                    escalatable = True
                self.stage(
                    "repair",
                    target=target,
                    tier=call_tier,
                    force_full_file=force_full,
                    files=files,
                )
                changed.update(files)
            stubs.difference_update(changed)
            if not changed and not escalatable:
                break
        self.restore(best)
        # Deployers rebuild from the selected source, so never leave a rejected build in dist.
        for leftover in ("frontend/dist", "backend/dist"):
            target = self.output / leftover
            if target.is_dir():
                shutil.rmtree(target)
        phase_stats: dict[str, dict[str, int | float]] = {}
        for req in getattr(self.model, "requests", []) or []:
            if not isinstance(req, dict) or "error" in req:
                continue
            ph = str(req.get("phase", "unknown"))
            bucket = phase_stats.setdefault(
                ph, {"calls": 0, "prompt_tokens": 0, "cached_tokens": 0, "completion_tokens": 0}
            )
            bucket["calls"] += 1
            bucket["prompt_tokens"] += int(req.get("prompt_tokens", 0))
            bucket["cached_tokens"] += int(req.get("cached_tokens", 0))
            bucket["completion_tokens"] += int(req.get("completion_tokens", 0))
        for bucket in phase_stats.values():
            pt = int(bucket["prompt_tokens"])
            bucket["cache_hit_ratio"] = round(int(bucket["cached_tokens"]) / pt, 4) if pt > 0 else 0.0
        harness_summary = {
            "phase_usage": phase_stats,
            "patch_rejections": sum(1 for s in self.report["stages"] if s["stage"] == "repair-patch-rejected"),
            "stalled_targets": [s["file"] for s in self.report["stages"] if s["stage"] == "repair-target-stalled"],
        }
        self.report.update(
            usage=self.model.usage,
            model=self.model.name,
            requests=self.model.requests,
            selected_status=best_status,
            harness=harness_summary,
        )
        (self.output / ".arc").mkdir(exist_ok=True)
        (self.output / ".arc/blueprint-report.json").write_text(json.dumps(self.report, indent=1), encoding="utf-8")
        log(f"usage {self.model.usage}")
        return 0 if best_rank >= 1 else 1
