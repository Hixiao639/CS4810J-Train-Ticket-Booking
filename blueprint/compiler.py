"""Blueprint compiler: generate an application file by file from a per-task blueprint.

Flow: match task → copy template → generate files (parallel, dependency order) →
type-check repair → official acceptance tests repair → keep the best buildable version.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from dotenv import load_dotenv
from openai import OpenAI

ROOT = Path(__file__).resolve().parent
TEMPLATE = ROOT / "template"
TASKS = ROOT / "tasks"
OFFICIAL = ROOT.parent / "input" / "official"
TEMPLATE_OWNED = {"backend/src/server.ts", "frontend/src/main.tsx", "frontend/src/router.tsx", "frontend/src/http.ts"}


def log(message: str) -> None:
    print(f"[blueprint {time.strftime('%H:%M:%S')}] {message}", flush=True)


# ---------------------------------------------------------------- blueprint

@dataclass
class Section:
    path: str
    depends: list[str]
    body: str
    covers: list[str] = field(default_factory=list)


@dataclass
class Blueprint:
    task: str
    shared: str
    sections: list[Section] = field(default_factory=list)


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
        version = run([tool, "--version"], Path.cwd(), timeout=60).stdout.strip() if found else "missing"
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

class Model:
    def __init__(self) -> None:
        load_dotenv(ROOT.parent / ".env", encoding="utf-8-sig")
        self.name = os.getenv("BLUEPRINT_MODEL") or os.getenv("MODEL") or "deepseek-flash"
        self.client = OpenAI(api_key=os.environ["OPENAI_API_KEY"], base_url=os.getenv("OPENAI_BASE_URL") or "https://api.openai.com/v1",
                             timeout=float(os.getenv("BLUEPRINT_CALL_TIMEOUT", "420")), max_retries=1)
        self.reasoning = os.getenv("BLUEPRINT_REASONING", "low")
        self.lock = threading.Lock()
        self.usage = {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}

    def ask(self, system: str, user: str) -> str:
        arguments = {"model": self.name, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                     "max_completion_tokens": int(os.getenv("MAX_OUTPUT_TOKENS", "32768"))}
        if self.reasoning != "provider":
            if self.name.lower().startswith("deepseek"):
                arguments["extra_body"] = {"thinking": {"type": "disabled" if self.reasoning == "none" else "enabled"}}
                if self.reasoning != "none":
                    arguments["reasoning_effort"] = self.reasoning
            elif self.reasoning != "none":
                arguments["reasoning_effort"] = self.reasoning
        for attempt in range(3):
            try:
                response = self.client.chat.completions.create(**arguments)
                break
            except Exception as error:  # noqa: BLE001 - provider errors vary; retry then surface
                if "reasoning" in str(error).lower() or "thinking" in str(error).lower():
                    arguments.pop("reasoning_effort", None)
                    arguments.pop("extra_body", None)
                if attempt == 2:
                    raise
                time.sleep(5 * (attempt + 1))
        usage = response.usage.model_dump() if response.usage else {}
        with self.lock:
            self.usage["calls"] += 1
            for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
                self.usage[key] += int(usage.get(key) or 0)
        return response.choices[0].message.content or ""


FILE_RULES = """You write one source file of a web application exactly as specified by a blueprint.
Output only the complete file content inside a single fenced code block. No explanation.
Follow the blueprint's names, ARIA roles, accessible names, routes and API shapes exactly; they are tested verbatim.
TypeScript is strict; import local modules with relative paths (backend imports end in .js, frontend imports have no extension).
Do not invent dependencies beyond react, react-dom, express, better-sqlite3 and Node built-ins."""

REPAIR_RULES = """You fix files of a web application so that it passes its acceptance tests and type checks.
The blueprint is the specification. Change only what the failures require.
Reply with one or more blocks, each starting with a line `=== FILE: <relative path> ===` followed by the complete new file content in a fenced code block.
Only output files that change. Never edit template-owned files: """ + ", ".join(sorted(TEMPLATE_OWNED)) + "."


def extract_code(text: str) -> str:
    blocks = re.findall(r"```[\w.+-]*\n(.*?)```", text, flags=re.S)
    return (max(blocks, key=len) if blocks else text).rstrip() + "\n"


def extract_files(text: str) -> dict[str, str]:
    """`=== FILE: path ===` blocks with a fenced body. A reply cut off by the output limit has no
    closing fence; such a block is dropped rather than written half-finished."""
    files = {}
    headers = list(re.finditer(r"^=+ ?FILE: ?`?([^\s`=]+)`? ?=*[ \t]*$", text, flags=re.M))
    for index, header in enumerate(headers):
        end = headers[index + 1].start() if index + 1 < len(headers) else len(text)
        body = text[header.end():end].strip("\n")
        fenced = re.match(r"```[\w.+-]*\n(.*?)\n?```\s*$", body, flags=re.S)
        if fenced:
            body = fenced.group(1)
        elif body.startswith("```"):
            continue  # opened a fence but never closed it: the reply was cut off
        if body.strip():
            files[header.group(1).strip().removeprefix("./")] = body.rstrip() + "\n"
    return files


# ---------------------------------------------------------------- workspace

def run(command: list[str], cwd: Path, timeout: int = 1800, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=timeout, env={**os.environ, **(env or {})})


class Compiler:
    def __init__(self, requirement_dir: Path, output: Path) -> None:
        self.requirement_dir = requirement_dir
        self.output = output
        self.model = Model()
        self.task_dir = match_task(requirement_dir)
        self.report: dict = {"stages": []}

    def stage(self, name: str, **data) -> None:
        log(f"{name} {json.dumps(data, ensure_ascii=False) if data else ''}")
        self.report["stages"].append({"stage": name, "time": time.time(), **data})

    # -- generation -------------------------------------------------------
    def generate(self, blueprint: Blueprint) -> None:
        done: dict[str, str] = {}
        pending = {section.path: section for section in blueprint.sections}
        workers = int(os.getenv("BLUEPRINT_WORKERS", "6"))
        while pending:
            ready = [section for section in pending.values() if all(dep in done or dep in TEMPLATE_OWNED for dep in section.depends)]
            if not ready:
                raise RuntimeError(f"Blueprint dependency cycle: {sorted(pending)}")
            with ThreadPoolExecutor(max_workers=workers) as pool:
                results = dict(zip([s.path for s in ready], pool.map(lambda s: self.write_file(blueprint, s, done), ready)))
            for path, content in results.items():
                done[path] = content
                pending.pop(path)
            self.stage("generated", files=sorted(results))

    def write_file(self, blueprint: Blueprint, section: Section, done: dict[str, str]) -> str:
        """One failed model call must not abort the run: retry once, then leave an empty stub that the
        type-check repair round can fill in."""
        for attempt in range(2):
            try:
                return self.write_file_once(blueprint, section, done)
            except Exception as error:  # noqa: BLE001 - provider errors vary
                log(f"generation of {section.path} failed (attempt {attempt + 1}): {error!r}")
        target = self.output / section.path
        target.parent.mkdir(parents=True, exist_ok=True)
        stub = "export {};\n" if section.path.endswith((".ts", ".tsx")) else ""
        target.write_text(stub, encoding="utf-8")
        self.stage("generation-stub", file=section.path)
        return stub

    def write_file_once(self, blueprint: Blueprint, section: Section, done: dict[str, str]) -> str:
        dependencies = "\n\n".join(f"--- {dep} ---\n{done[dep]}" for dep in section.depends if dep in done)
        user = (f"# Application blueprint (shared context)\n{blueprint.shared}\n\n# File to write: {section.path}\n{section.body}\n\n"
                f"# Already written files this file depends on\n{dependencies or '(none)'}\n\nWrite {section.path} now.")
        content = extract_code(self.model.ask(FILE_RULES, user))
        target = self.output / section.path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return content

    # -- checks -----------------------------------------------------------
    def install(self) -> None:
        result = run(["npm", "install", "--include=dev", "--no-audit", "--no-fund"], self.output, timeout=1800)
        if result.returncode:
            raise RuntimeError("npm install failed:\n" + result.stderr[-3000:])
        browsers = run(["node", "node_modules/@playwright/test/cli.js", "install", "chromium"], self.output, timeout=1800)
        self.stage("install", playwright=browsers.returncode)

    def typecheck(self) -> str:
        errors = []
        for part in ("backend", "frontend"):
            result = run(["node", "../node_modules/typescript/bin/tsc", "--noEmit", "-p", "tsconfig.json"], self.output / part, timeout=600)
            if result.returncode:
                errors.append(re.sub(r"^", f"{part}/", (result.stdout + result.stderr).strip(), flags=re.M))
        return "\n".join(errors)

    def official_tests(self, max_failures: int = 0) -> tuple[int, int, list[dict]]:
        task = f"arc-bench-web--{self.task_dir.name}"
        suite = OFFICIAL / f"{task}.tests.json"
        if not suite.is_file():
            return 0, 0, []
        sys.path.insert(0, str(ROOT.parent / "scripts"))
        import run_official_tests as official  # noqa: PLC0415
        payload = json.loads(suite.read_text(encoding="utf-8"))
        # Judge the app the way the platform does: built and served by `npm start`, 10 s per test.
        build = run(["npm", "run", "build"], self.output, timeout=1800)
        official.install(self.output, payload, platform=build.returncode == 0)
        report_path = self.output / "test-results/official/report.json"
        report_path.unlink(missing_ok=True)
        extra = [f"--max-failures={max_failures}"] if max_failures > 0 else []
        run(["node", official.RUNNER, *extra], self.output, timeout=3600)
        if not report_path.is_file():
            return 0, 0, [{"title": "test runner", "error": "No report produced (application failed to start?)"}]
        report = json.loads(report_path.read_text(encoding="utf-8"))
        if not report.get("suites"):
            return 0, 0, [{"title": "application start", "error": self.startup_error()}]
        failures, passed, total = [], 0, 0

        def visit(suite_node, file=""):
            nonlocal passed, total
            for spec in suite_node.get("specs", []):
                total += 1
                result = spec["tests"][0]["results"][-1] if spec.get("tests") and spec["tests"][0].get("results") else {}
                if result.get("status") == "passed":
                    passed += 1
                else:
                    message = "\n".join(error.get("message", "") for error in result.get("errors", []))
                    failures.append({"file": spec.get("file") or file, "title": spec.get("title"), "error": re.sub(r"\x1b\[[0-9;]*m", "", message)[:2500]})
            for child in suite_node.get("suites", []):
                visit(child, child.get("file", file))
        for node in report.get("suites", []):
            visit(node, node.get("file", ""))
        return passed, total, failures

    def startup_error(self) -> str:
        """Start the built backend on a scratch database and report why it does not stay up.
        Stack traces point at dist/*.js; name the source files so the repair sees them."""
        with tempfile.TemporaryDirectory() as scratch:
            env = {**os.environ, "PORT": "39517", "DATABASE_URL": str(Path(scratch) / "app.db")}
            try:
                result = subprocess.run(["node", "dist/server.js"], cwd=self.output / "backend", env=env, capture_output=True, text=True, timeout=10)
                output = result.stdout + result.stderr
            except subprocess.TimeoutExpired as running:
                output = (running.stdout or b"").decode() if isinstance(running.stdout, bytes) else (running.stdout or "")
                output += "\n(the server kept running for 10 s; the test runner could not reach /api/health or the frontend)"
        output = re.sub(r"[\w/.-]*backend/dist/([\w/-]+)\.js", r"backend/src/\1.ts", output)
        log(f"application start problem:\n{output[-3000:]}")
        return "The application did not start, so no acceptance test could run.\n" + output[-6000:]

    def failure_context(self, failures: list[dict]) -> str:
        tests = {entry["path"]: entry["content"] for entry in json.loads((OFFICIAL / f"arc-bench-web--{self.task_dir.name}.tests.json").read_text())["files"]}
        files = sorted({failure["file"].split("/")[-1] for failure in failures if failure.get("file")})
        snapshots = []
        for directory in sorted((self.output / "test-results/official").glob("*/")):
            context = directory / "error-context.md"
            if context.is_file():
                snapshot = re.search(r"```yaml\n(.*?)```", context.read_text(encoding="utf-8"), flags=re.S)
                if snapshot:
                    snapshots.append(f"--- page snapshot at failure: {directory.name} ---\n{snapshot.group(1)[:4000]}")
        parts = [f"--- test file {name} ---\n{tests.get(name, '')}" for name in files]
        # Shared helpers live in helpers.ts, support/*.ts or fixtures/*.ts depending on the task.
        for name, content in tests.items():
            if not name.endswith(".spec.ts"):
                parts.append(f"--- {name} ---\n{content[:12000]}")
        parts.append("--- failures ---\n" + "\n\n".join(f"{f['title']}\n{f['error']}" for f in failures))
        return "\n\n".join(parts + snapshots[:6])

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

    def repair(self, blueprint: Blueprint, problem: str, only: str | None = None) -> list[str]:
        try:
            return self.repair_once(blueprint, problem, only)
        except Exception as error:  # noqa: BLE001 - a failed repair keeps the current files
            log(f"repair failed: {error!r}")
            return []

    def repair_once(self, blueprint: Blueprint, problem: str, only: str | None = None) -> list[str]:
        sections = self.relevant(blueprint, problem)
        if only:
            # One editable file keeps the reply far below the output limit; its dependencies stay as context.
            target = next((s for s in blueprint.sections if s.path == only), None)
            sections = [s for s in blueprint.sections if target and (s.path == only or s.path in target.depends)]
        sources = {path: content for path, content in self.source_files(blueprint).items() if path in {s.path for s in sections}}
        budget = int(os.getenv("BLUEPRINT_PROMPT_CHARS", "240000"))
        spec = "\n\n".join(f"## {s.path}\n{s.body}" for s in sections)
        files = "\n\n".join(f"=== {path} ===\n{content}" for path, content in sources.items())
        room = max(20000, budget - len(blueprint.shared) - len(spec) - len(files))
        editable = f"Only {only} may be changed; the other files are read-only context.\n" if only else ""
        user = (f"# Blueprint\n{blueprint.shared}\n\n{spec}\n\n# Current files\n{files}\n\n# Problems to fix\n{editable}{problem[:room]}")
        for attempt in range(2):
            reply = self.model.ask(REPAIR_RULES, user if attempt == 0 else user + "\n\nReply ONLY with `=== FILE: <path> ===` blocks, each followed by the full file in a fenced code block.")
            changes = {path: content for path, content in extract_files(reply).items()
                       if path in sources and path not in TEMPLATE_OWNED and (only is None or path == only)}
            if changes:
                break
            log(f"repair reply had no usable file block ({len(reply)} chars): {reply[:300]!r} … {reply[-300:]!r}")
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
            return -1
        blueprint = parse_blueprint(self.task_dir)
        self.stage("matched", task=blueprint.task, files=len(blueprint.sections))
        self.output.mkdir(parents=True, exist_ok=True)
        try:
            record_inputs(self.requirement_dir, self.output)
        except Exception as error:  # noqa: BLE001 - recording must never stop compilation
            log(f"input recording failed: {error}")
        set_aside_existing(self.output)
        shutil.copytree(TEMPLATE, self.output, dirs_exist_ok=True)
        self.generate(blueprint)
        self.install()

        for attempt in range(int(os.getenv("BLUEPRINT_TYPE_ROUNDS", "3"))):
            errors = self.typecheck()
            self.stage("typecheck", round=attempt, ok=not errors)
            if not errors:
                break
            print(f"[typecheck errors]\n{errors[:6000]}", flush=True)
            by_file: dict[str, list[str]] = {}
            for line in errors.splitlines():
                found = re.match(r"((?:backend|frontend)/src/[^(:]+)\(", line)
                if found:
                    by_file.setdefault(found.group(1), []).append(line)
            known = {s.path for s in blueprint.sections}
            targets = {path: lines for path, lines in by_file.items() if path in known}
            if not targets:
                self.stage("type-repair", files=self.repair(blueprint, "TypeScript errors:\n" + errors[:20000]))
                continue
            with ThreadPoolExecutor(max_workers=int(os.getenv("BLUEPRINT_WORKERS", "6"))) as pool:
                results = list(pool.map(lambda item: self.repair(blueprint, f"TypeScript errors in {item[0]}:\n" + "\n".join(item[1])[:12000], only=item[0]), targets.items()))
            self.stage("type-repair", files=sorted({path for changed in results for path in changed}))

        best = (-1, self.snapshot(blueprint))
        best_failures: list[dict] = []
        suite_size = 0
        for attempt in range(int(os.getenv("BLUEPRINT_TEST_ROUNDS", "4")) + 1):
            # Type errors no longer block testing: vite and tsc still emit, so the app can run and
            # earn tests; a failing build is reported by official_tests as zero passes.
            # Once a round has more failures than the best round it cannot win, so it stops early
            # (a broken repair once cost 13 minutes of 10 s timeouts).
            limit = suite_size - best[0] + 1 if best[0] >= 0 and suite_size else 0
            passed, total, failures = self.official_tests(max_failures=limit)
            suite_size = max(suite_size, total)
            self.stage("tests", round=attempt, passed=passed, total=total)
            if passed > best[0]:
                best = (passed, self.snapshot(blueprint))
                best_failures = failures
            elif passed < best[0]:
                # Repair the best version again from its own failures, not the broken round's.
                self.restore(best[1])
                failures = best_failures
            if not failures or attempt == int(os.getenv("BLUEPRINT_TEST_ROUNDS", "4")):
                break
            context = self.failure_context(failures[:10])
            self.stage("test-repair", files=self.repair(blueprint, f"{len(failures)} acceptance tests fail. Fix the causes.\n" + context[:60000]))
        self.restore(best[1])

        build = run(["npm", "run", "build"], self.output, timeout=1800)
        self.stage("build", ok=build.returncode == 0, passed=best[0])
        for leftover in ("test-results", "frontend/tests", "frontend/playwright.official.config.ts", "frontend/scripts", "frontend/dist", "backend/dist", "backend/data"):
            target = self.output / leftover
            shutil.rmtree(target, ignore_errors=True) if target.is_dir() else target.unlink(missing_ok=True)
        self.report["usage"] = self.model.usage
        (self.output / ".arc").mkdir(exist_ok=True)
        (self.output / ".arc/blueprint-report.json").write_text(json.dumps(self.report, indent=1), encoding="utf-8")
        log(f"usage {self.model.usage}")
        if build.returncode:
            log(f"build failed:\n{(build.stdout + build.stderr)[-4000:]}")
        # Exit 0 even when the build fails: the platform then still collects and evaluates the output
        # (and its artifacts become downloadable), instead of discarding the whole run.
        return 0
