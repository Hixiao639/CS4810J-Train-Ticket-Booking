"""Runtime plan derivation for tasks that have no hand-written blueprint.

A task normally ships a `blueprint/tasks/<name>/blueprint.md`. For tasks that do
not, this module derives an equivalent `Blueprint` from the requirement document
at compile time, so the exact same generate → gate → repair pipeline runs either
way.

The derivation is intentionally generic: it reads only `requirements.yaml` and
the images it references, and it never hard-codes a task name, a test title, or
any task-specific vocabulary. Everything task-specific lives in the runtime
artifact `output/.arc/plan.md`, which is never committed.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


# ---------------------------------------------------------------- blueprint model

@dataclass
class Section:
    """One file the plan instructs the generator to produce."""

    path: str
    depends: list[str]
    body: str
    covers: list[str] = field(default_factory=list)


@dataclass
class Blueprint:
    """A task's implementation plan: shared context plus ordered file sections."""

    task: str
    shared: str
    sections: list[Section] = field(default_factory=list)


# ---------------------------------------------------------------- digest

# A fixed, generic file pool. New top-level structures are not invented; every
# generated plan must map its sections onto this set. `pages/*` is a namespace
# expanded by the architect to concrete routes.
GENERIC_FILES = {
    "backend/src/schema.sql",
    "backend/src/seed.ts",
    "backend/src/auth.ts",
    "backend/src/routes.ts",
    "backend/src/api.ts",
    "frontend/src/api.ts",
    "frontend/src/store.tsx",
    "frontend/src/components.tsx",
    "frontend/src/App.tsx",
    "frontend/src/pages",  # namespace marker, never emitted as-is
}

# Template files the plan must never rewrite.
TEMPLATE_OWNED = {
    "backend/src/server.ts",
    "frontend/src/main.tsx",
    "frontend/src/router.tsx",
    "frontend/src/http.ts",
}

# Curly quotes and their straight equivalents used to quote UI copy in requirements.
QUOTE_PAIRS = [("\u201c", "\u201d"), ("\u2018", "\u2019")]


@dataclass
class Requirement:
    """One atomic requirement leaf (REQ-x.y.z) plus the text it carries."""

    id: str
    name: str
    text: str
    scenarios: list[dict[str, Any]] = field(default_factory=list)
    images: list[dict[str, str]] = field(default_factory=list)
    # Literal surface extracted from the text: quoted copy, backtick values, routes.
    quoted: list[str] = field(default_factory=list)
    values: list[str] = field(default_factory=list)
    routes: list[str] = field(default_factory=list)


@dataclass
class Digest:
    """The requirement side of a task, distilled for the architect and for linting."""

    title: str
    requirements: list[Requirement] = field(default_factory=list)
    pages: dict[str, list[str]] = field(default_factory=dict)  # page id -> image refs
    images: list[dict[str, str]] = field(default_factory=list)

    def all_quoted(self) -> list[str]:
        out: list[str] = []
        for req in self.requirements:
            for item in req.quoted:
                if item not in out:
                    out.append(item)
        return out

    def all_values(self) -> list[str]:
        out: list[str] = []
        for req in self.requirements:
            for item in req.values:
                if item not in out:
                    out.append(item)
        return out

    def req_ids(self) -> list[str]:
        return [req.id for req in self.requirements]


_QUOTED_RE = re.compile(r"\u201c([^\u201c\u201d\n]{1,80})\u201d")
_QUOTED_SINGLE_RE = re.compile(r"\u2018([^\u2018\u2019\n]{1,80})\u2019")
# Some requirement documents quote UI copy with straight double quotes instead of
# curly ones. Keep them, but reject tokens that are clearly data rows or booleans.
_STRAIGHT_QUOTED_RE = re.compile(r'"([^"\n]{1,80})"')
_BACKTICK_RE = re.compile(r"`([^`\n]{1,80})`")
_ROUTE_RE = re.compile(r"(?<![A-Za-z0-9])(/[/A-Za-z0-9_?:=&%.-]{2,80})(?![A-Za-z0-9])")
# Only API routes (`/api/...`) are reliably literal in requirements; frontend page
# routes are derived by the architect from page semantics, not guessed here.
_API_ROUTE_RE = re.compile(r"^/api/[A-Za-z0-9_/?:=&%.-]+$")


def _flatten_text(node: dict[str, Any]) -> str:
    """Collect the description and every scenario step text of a node."""
    chunks: list[str] = []
    desc = node.get("description") or {}
    chunks.append(desc.get("text") or "")
    for scenario in node.get("scenarios") or []:
        for step in scenario.get("steps") or []:
            for key in ("Given", "When", "Then"):
                chunks.append(step.get(key) or "")
    return "\n".join(chunks)


def _extract_quoted(text: str) -> list[str]:
    """Quoted UI copy is the exact accessible name or message; keep order, dedupe.

    Supports both curly quotes (``“X”``) and straight quotes (``"X"``) used by
    different requirement documents.
    """
    out: list[str] = []

    def keep(val: str) -> bool:
        val = val.strip()
        if not val:
            return False
        # Reject booleans, pure data rows, and code-like tokens.
        if val.lower() in {"true", "false", "null", "none"}:
            return False
        if "\\" in val or "\n" in val or "\r" in val:
            return False
        if "," in val and re.search(r",\s*\d", val):
            return False
        if re.fullmatch(r"[A-Za-z_$][\w$]*", val):
            return False
        return True

    for match in _QUOTED_RE.finditer(text):
        val = match.group(1).strip()
        if keep(val) and val not in out:
            out.append(val)
    for match in _QUOTED_SINGLE_RE.finditer(text):
        val = match.group(1).strip()
        if keep(val) and val not in out:
            out.append(val)
    if not out:
        # Straight-quote fallback for documents that do not use curly quotes.
        for match in _STRAIGHT_QUOTED_RE.finditer(text):
            val = match.group(1).strip()
            if keep(val) and val not in out:
                out.append(val)
    return out


def _extract_values(text: str) -> list[str]:
    """Backticked tokens are seed data / literal values (usernames, emails, codes)."""
    out: list[str] = []
    for match in _BACKTICK_RE.finditer(text):
        val = match.group(1).strip()
        # Skip empty tokens, long prose spans, and route-looking tokens.
        if not val or len(val) > 80:
            continue
        if val.startswith("/") and re.fullmatch(r"/[/A-Za-z0-9_?:=&%.-]+", val):
            continue  # route, handled separately
        if val not in out:
            out.append(val)
    return out


def _extract_routes(text: str) -> list[str]:
    out: list[str] = []
    for match in _ROUTE_RE.finditer(text):
        val = match.group(1)
        if not _API_ROUTE_RE.match(val):
            continue
        if val not in out:
            out.append(val)
    return out


def digest_requirements(requirement_dir: Path) -> Digest:
    """Parse `requirements.yaml` into a Digest. Zero model calls, pure function.

    Extracts the REQ tree (leaf requirements with their scenario steps), the
    quoted UI copy, backticked seed values, routes, and image→page bindings.
    """
    document = yaml.safe_load((requirement_dir / "requirements.yaml").read_text(encoding="utf-8"))
    digest = Digest(title=str(document.get("name") or "").strip())

    def walk(node: dict[str, Any], depth: int) -> None:
        children = node.get("children") or []
        if not children and depth >= 3:
            # A leaf requirement (REQ-x.y.z). Its constraint context includes its own
            # description and every ancestor's, since module-level descriptions carry
            # shared UI contracts (grid roles, tab conventions, exact names).
            lineage: list[dict[str, Any]] = []
            cur = node
            while isinstance(cur, dict):
                lineage.append(cur)
                cur = cur.get("_parent")  # set below during walk
            text = "\n\n".join(_flatten_text(ancestor) for ancestor in reversed(lineage))
            images: list[dict[str, str]] = []
            for ancestor in reversed(lineage):
                for img in (ancestor.get("description") or {}).get("image") or []:
                    images.append({"id": img.get("id", ""), "reference": img.get("reference", ""),
                                   "page": img.get("page", "")})
            req = Requirement(
                id=str(node.get("id") or ""),
                name=str(node.get("name") or ""),
                text=text,
                scenarios=node.get("scenarios") or [],
                images=images,
                quoted=_extract_quoted(text),
                values=_extract_values(text),
                routes=_extract_routes(text),
            )
            digest.requirements.append(req)
            for img in images:
                if img.get("reference"):
                    digest.images.append(img)
                    digest.pages.setdefault(img.get("page") or "", []).append(img["reference"])
            return
        for child in children:
            if isinstance(child, dict):
                child["_parent"] = node
                walk(child, depth + 1)

    walk(document, 0)
    # Dedupe page image refs.
    for page, refs in digest.pages.items():
        digest.pages[page] = list(dict.fromkeys(refs))
    return digest


def _compact_digest(digest: Digest) -> str:
    """Render a bounded, requirement-numbered digest for the architect prompt."""
    lines = [f"# Requirement digest: {digest.title}", ""]
    for req in digest.requirements:
        lines.append(f"## {req.id} {req.name}")
        if req.quoted:
            lines.append("Exact UI copy (quoted in the requirement):")
            for item in req.quoted:
                lines.append(f"- \"{item}\"")
        if req.values:
            lines.append("Seed data / literal values (backticked):")
            for item in req.values:
                lines.append(f"- `{item}`")
        if req.routes:
            lines.append(f"Routes: {' '.join(req.routes)}")
        lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------- architecture

ARCHITECT_SYSTEM = (
    "You derive the implementation plan of a small web application from its requirement document. "
    "You output only JSON, no prose. The plan must reuse a fixed, generic file layout and must not "
    "invent new top-level files or task-specific vocabulary in file paths. UI copy you emit must be "
    "copied verbatim from the requirement; do not paraphrase accessible names or messages."
)

ARCHITECT_PROMPT = """Produce a JSON architecture for the requirement below.

Output exactly this JSON shape:
{{
  "title": "<short neutral title>",
  "tables": [{{"name": "TableName", "columns": [{{"name": "col", "type": "TEXT|INTEGER", "pk": false, "unique": false, "refs": "Other(col)"}}]}}],
  "seed": "<one paragraph describing the seed data, quoting the exact accounts/rows and their literal values from the requirement>",
  "api": [{{"method": "GET|POST|PUT|PATCH|DELETE", "path": "/api/...", "summary": "one line", "errors": ["exact message"]}}],
  "pages": [{{"route": "/path", "name": "short neutral name", "elements": [{{"role": "button|link|textbox|checkbox|combobox|tab|heading|region|dialog|gridcell", "name": "exact accessible name or message"}}], "covers": ["REQ-.."]}}],
  "files": [
    {{"path": "backend/src/schema.sql", "depends": [], "summary": "..."}},
    {{"path": "backend/src/seed.ts", "depends": ["backend/src/schema.sql"], "summary": "..."}},
    {{"path": "backend/src/routes.ts", "depends": ["backend/src/seed.ts"], "summary": "..."}},
    {{"path": "frontend/src/api.ts", "depends": [], "summary": "..."}},
    {{"path": "frontend/src/pages/Home.tsx", "depends": ["frontend/src/api.ts"], "summary": "..."}},
    {{"path": "frontend/src/App.tsx", "depends": ["frontend/src/pages/Home.tsx"], "summary": "..."}}
  ]
}}

Rules:
- File paths must come only from this pool: backend/src/schema.sql, backend/src/seed.ts,
  backend/src/routes.ts, frontend/src/api.ts, frontend/src/store.tsx, frontend/src/components.tsx,
  frontend/src/pages/*.tsx, frontend/src/App.tsx. backend/src/server.ts, frontend/src/main.tsx,
  frontend/src/router.tsx, frontend/src/http.ts are template-owned and must NOT be listed.
- Every page must have a route; every page element must carry the exact accessible name or
  message copied from the requirement (quoted copy), never a paraphrase.
- Every atomic requirement (REQ-...) must be covered by at least one file or page "covers"/list.
- The "files" list is a DAG: every "depends" entry must name a file listed above it.
- Do not add files or routes beyond what the requirement describes.

{requirement}

Return JSON only."""


def _parse_json_object(text: str) -> dict[str, Any]:
    """Extract the first JSON object from a possibly prose-wrapped model reply."""
    text = text.strip()
    start = text.find("{")
    if start == -1:
        raise ValueError("architect reply contained no JSON object")
    end = text.rfind("}")
    if end <= start:
        raise ValueError("architect reply contained no closing brace")
    return json.loads(text[start : end + 1])


def sketch_architecture(digest: Digest, template_files: list[str], ask) -> dict[str, Any]:
    """1 model call: turn the digest into a JSON architecture.

    `ask(system, user)` is the model-call function injected by the caller (the
    Compiler's `Model.ask`), so this module stays independent of the provider.
    """
    reply = ask(ARCHITECT_SYSTEM, ARCHITECT_PROMPT.format(requirement=_compact_digest(digest)))
    architecture = _parse_json_object(reply)
    # Normalize onto the generic file pool; drop any invented path.
    allowed = {p for p in GENERIC_FILES if not p.endswith("/")} | {
        p for p in template_files if p not in TEMPLATE_OWNED
    }
    files = []
    seen: set[str] = set()
    for entry in architecture.get("files") or []:
        path = str(entry.get("path") or "")
        if not path:
            continue
        if path.startswith("frontend/src/pages/"):
            if not path.endswith(".tsx"):
                path += ".tsx"
        elif path not in allowed:
            continue
        if path in seen:
            continue
        seen.add(path)
        depends = [d for d in (entry.get("depends") or []) if d in allowed or d.startswith("frontend/src/pages/")]
        files.append({"path": path, "depends": depends, "summary": str(entry.get("summary") or "")})
    architecture["files"] = files
    return architecture


# ---------------------------------------------------------------- sections

SECTION_SYSTEM = (
    "You write one section of an implementation plan for a web application. "
    "Output only the plan section as Markdown, no surrounding prose. Copy UI copy verbatim "
    "from the provided requirement digest; do not paraphrase accessible names, roles, or messages."
)


def write_sections(architecture: dict[str, Any], digest: Digest, ask) -> Blueprint:
    """Expand the architecture into a Blueprint with `## File:` sections.

    A few batched model calls (backend, frontend-state, pages), each writing the
    contract for several files at once, so the total call count stays low.
    """
    shared = "# Task-specific context\n\n" + _compact_digest(digest)
    blueprint = Blueprint(task=digest.title, shared=shared)

    pages = [p for p in (architecture.get("pages") or []) if p.get("route")]
    # Group files into at most three batches: backend, frontend-state, pages.
    backend_files = [f for f in architecture["files"] if f["path"].startswith("backend/")]
    state_files = [f for f in architecture["files"] if f["path"].startswith("frontend/src/") and not f["path"].startswith("frontend/src/pages/")]
    page_files = [f for f in architecture["files"] if f["path"].startswith("frontend/src/pages/")]

    batches: list[list[dict[str, Any]]] = []
    if backend_files:
        batches.append(backend_files)
    if state_files:
        batches.append(state_files)
    if page_files:
        batches.append(page_files)

    sections: list[Section] = []
    for batch in batches:
        reply = ask(
            SECTION_SYSTEM,
            _section_prompt(batch, architecture, digest),
        )
        sections.extend(_parse_sections(reply, batch, digest))

    # Order sections by the architecture DAG so generate() can topologically schedule them.
    path_order = {f["path"]: i for i, f in enumerate(architecture["files"])}
    sections.sort(key=lambda s: path_order.get(s.path, len(path_order)))
    blueprint.sections = sections
    return blueprint


def _section_prompt(batch: list[dict[str, Any]], architecture: dict[str, Any], digest: Digest) -> str:
    lines = [
        "Write the plan section for each file below. Use this exact Markdown format, one block per file:",
        "",
        "## File: <path>",
        "Depends on: <comma-separated paths or ->",
        "Covers: <comma-separated REQ ids or all>",
        "",
        "<the contract: exports, props, state, exact labels and messages, referenced REQ ids>",
        "",
        "Files to write:",
    ]
    for f in batch:
        lines.append(f"- {f['path']} (depends on {', '.join(f['depends']) or '-'}): {f['summary']}")
    lines.append("")
    lines.append("Relevant page contracts and API surface:")
    for page in architecture.get("pages") or []:
        route = page.get("route", "")
        if any(route in f["summary"] or route in f["path"] for f in batch):
            lines.append(f"- route {route}: " + "; ".join(
                f"{e.get('role')} \"{e.get('name')}\"" for e in page.get("elements") or []
            ))
    lines.append("")
    lines.append("Requirement digest for verbatim copy:")
    lines.append(_compact_digest(digest))
    return "\n".join(lines)


def _parse_sections(reply: str, batch: list[dict[str, Any]], digest: Digest) -> list[Section]:
    """Parse `## File:` blocks out of a model reply; tolerate prose around them."""
    parts = re.split(r"^## File:\s*(.+)$", reply, flags=re.M)
    wanted = {f["path"] for f in batch}
    sections: list[Section] = []
    for index in range(1, len(parts), 2):
        path = parts[index].strip()
        body = parts[index + 1].strip()
        if path not in wanted or not body:
            continue
        match = re.search(r"^Depends on:\s*(.*)$", body, flags=re.M)
        depends = [d.strip() for d in (match.group(1) if match else "").split(",") if d.strip() and d.strip() != "-"]
        covered = re.search(r"^Covers:\s*(.*)$", body, flags=re.M)
        covers = [c.strip() for c in (covered.group(1) if covered else "all").split(",") if c.strip()]
        sections.append(Section(path, depends, body, covers))
    return sections


# ---------------------------------------------------------------- lint

def lint_plan(blueprint: Blueprint, digest: Digest) -> list[str]:
    """Zero-token static check of a derived plan against its digest.

    Returns a list of human-readable problems (empty means the plan is sound).
    A first-pass auto-fix is attempted by the caller when possible.
    """
    problems: list[str] = []
    sections = {s.path: s for s in blueprint.sections}
    paths = set(sections)

    # 1. Every atomic requirement must be covered by at least one section's Covers.
    covered = set()
    for s in blueprint.sections:
        for c in s.covers:
            if c == "all":
                covered.update(digest.req_ids())
            else:
                covered.add(c)
    for req in digest.requirements:
        if req.id not in covered and "all" not in covered and not any(
            req.id.startswith(c + ".") or c.startswith(req.id + ".") for c in covered
        ):
            problems.append(f"requirement {req.id} is not covered by any section's Covers")

    # 2. DAG acyclicity + unknown dependencies.
    done: set[str] = set()
    pending = set(paths)
    while pending:
        ready = {
            p for p in pending
            if all(d in done or d in TEMPLATE_OWNED or d not in paths for d in sections[p].depends)
        }
        if not ready:
            problems.append(f"dependency cycle among {sorted(pending)}")
            break
        done |= ready
        pending -= ready

    # 3. API routes mentioned by the requirement must be declared in a backend section.
    for req in digest.requirements:
        for route in req.routes:
            if not route.startswith("/api/"):
                continue
            if not any(route in s.body for s in blueprint.sections):
                problems.append(f"API route {route} (from {req.id}) is not declared in any section")

    # 4. Quoted UI copy belonging to a page must appear verbatim in some section body.
    for req in digest.requirements:
        for item in req.quoted:
            if not any(item in s.body for s in blueprint.sections):
                problems.append(f"UI copy \"{item}\" (from {req.id}) is missing from every section")

    # 5. No section may declare a template-owned file.
    for path in paths & TEMPLATE_OWNED:
        problems.append(f"section declares template-owned file {path}")

    return problems


def plan_markdown(blueprint: Blueprint, architecture: dict[str, Any] | None = None) -> str:
    """Render the derived plan to Markdown for `output/.arc/plan.md` (replay/resume aid)."""
    lines = [f"# Derived plan: {blueprint.task}", ""]
    if architecture:
        lines.append("## Architecture (JSON)")
        lines.append("```json")
        lines.append(json.dumps(architecture, ensure_ascii=False, indent=1))
        lines.append("```")
        lines.append("")
    lines.append(blueprint.shared)
    lines.append("")
    for section in blueprint.sections:
        lines.append(f"## File: {section.path}")
        lines.append(f"Depends on: {', '.join(section.depends) or '-'}")
        lines.append(f"Covers: {', '.join(section.covers) or 'all'}")
        lines.append("")
        lines.append(section.body)
        lines.append("")
    return "\n".join(lines)
