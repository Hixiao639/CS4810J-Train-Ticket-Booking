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
import os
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
  "api": [{{"method": "GET|POST|PUT|PATCH|DELETE", "path": "/api/...", "summary": "one line", "errors": ["exact message"], "file": "backend/src/routes-<area>.ts"}}],
  "pages": [{{"route": "/path", "name": "short neutral name", "file": "frontend/src/pages/<Name>.tsx", "elements": [{{"role": "button|link|textbox|checkbox|combobox|tab|heading|region|dialog|gridcell", "name": "exact accessible name or message"}}], "covers": ["REQ-.."]}}],
  "files": [
    {{"path": "backend/src/schema.sql", "depends": [], "summary": "...", "covers": ["all"]}},
    {{"path": "backend/src/auth.ts", "depends": ["backend/src/schema.sql"], "summary": "...", "covers": ["REQ-.."]}},
    {{"path": "backend/src/seed.ts", "depends": ["backend/src/schema.sql", "backend/src/auth.ts"], "summary": "...", "covers": ["all"]}},
    {{"path": "backend/src/routes-<area>.ts", "depends": ["backend/src/auth.ts"], "summary": "...", "covers": ["REQ-.."]}},
    {{"path": "backend/src/routes.ts", "depends": ["backend/src/routes-<area>.ts"], "summary": "...", "covers": ["all"]}},
    {{"path": "frontend/src/api.ts", "depends": [], "summary": "...", "covers": ["all"]}},
    {{"path": "frontend/src/pages/<Name>.tsx", "depends": ["frontend/src/api.ts"], "summary": "...", "covers": ["REQ-.."]}},
    {{"path": "frontend/src/App.tsx", "depends": ["frontend/src/pages/<Name>.tsx"], "summary": "...", "covers": ["all"]}}
  ]
}}

Rules:
- File paths must come only from this pool: backend/src/schema.sql, backend/src/auth.ts,
  backend/src/seed.ts, backend/src/routes-<area>.ts, backend/src/routes.ts, frontend/src/api.ts,
  frontend/src/store.tsx, frontend/src/components.tsx, frontend/src/pages/<Name>.tsx,
  frontend/src/App.tsx. backend/src/server.ts, frontend/src/main.tsx, frontend/src/router.tsx,
  frontend/src/http.ts are template-owned and must NOT be listed.
- Split the HTTP API by functional area into several backend/src/routes-<area>.ts files
  (<area> is a short lowercase word; keep each file to roughly 15 endpoints or fewer) and name
  the owning file in every "api" entry. backend/src/routes.ts only wires those files together.
- Group closely related views into one page file when that keeps a page file small; a page
  file may serve several routes. Every page entry names the page file that renders it.
- Every page must have a route; every page element must carry the exact accessible name or
  message copied from the requirement (quoted copy), never a paraphrase.
- Every atomic requirement (REQ-...) must be covered by at least one file or page "covers" list.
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


_ROUTES_AREA_RE = re.compile(r"^backend/src/routes-([a-z][a-z0-9-]{0,30})\.ts$")
_PAGE_RE = re.compile(r"^frontend/src/pages/([A-Z][A-Za-z0-9]{0,60})\.tsx$")

# Layer order of the generic pool. A file may only depend on files of a lower layer (or an
# earlier file of the same layer), which makes every derived plan a DAG by construction.
_LAYERS = [
    ("backend/src/schema.sql", 0),
    ("backend/src/auth.ts", 1),
    ("backend/src/seed.ts", 2),
    ("backend/src/routes-", 3),
    ("backend/src/routes.ts", 4),
    ("frontend/src/api.ts", 5),
    ("frontend/src/store.tsx", 6),
    ("frontend/src/components.tsx", 7),
    ("frontend/src/pages/", 8),
    ("frontend/src/App.tsx", 9),
]

# Files the template entry points import; a plan without them cannot start.
_REQUIRED_FILES = {
    "backend/src/schema.sql": "SQLite schema (CREATE TABLE IF NOT EXISTS) for every table of the architecture.",
    "backend/src/seed.ts": "Idempotent seed data for every account and row the requirement names.",
    "backend/src/routes.ts": "Registers every HTTP route of the application.",
    "frontend/src/api.ts": "Typed client helpers for every backend route, built on the ./http helpers.",
    "frontend/src/App.tsx": "Chooses the page for the current URL path.",
}


def _layer(path: str) -> int:
    for prefix, rank in _LAYERS:
        if path == prefix or (prefix.endswith(("-", "/")) and path.startswith(prefix)):
            return rank
    return 10


def _pascal(text: str) -> str:
    return "".join(part[:1].upper() + part[1:] for part in re.split(r"[^A-Za-z0-9]+", text) if part)


def routes_register_name(path: str) -> str:
    """`backend/src/routes-foo-bar.ts` -> `registerFooBarRoutes`."""
    match = _ROUTES_AREA_RE.match(path)
    return f"register{_pascal(match.group(1))}Routes" if match else "registerRoutes"


def _normalize_path(path: str) -> str | None:
    path = path.strip().strip("`").removeprefix("./")
    if path.startswith("frontend/src/pages/"):
        stem = path.removeprefix("frontend/src/pages/").rsplit(".", 1)[0]
        stem = _pascal(stem.replace("/", "-"))
        return f"frontend/src/pages/{stem}.tsx" if stem and stem[0].isalpha() else None
    if path.startswith("backend/src/routes-"):
        area = path.removeprefix("backend/src/routes-").removesuffix(".ts").lower()
        area = re.sub(r"[^a-z0-9]+", "-", area).strip("-")
        return f"backend/src/routes-{area}.ts" if area and area[0].isalpha() else None
    allowed = {p for p in GENERIC_FILES if p != "frontend/src/pages"}
    return path if path in allowed else None


def normalize_files(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Map the architect's file list onto the generic pool, add the files the template needs,
    order it by layer and drop dependencies that would point upward (so it is always a DAG)."""
    files: dict[str, dict[str, Any]] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        path = _normalize_path(str(entry.get("path") or ""))
        if not path or path in TEMPLATE_OWNED or path in files:
            continue
        covers = [str(c).strip() for c in (entry.get("covers") or []) if str(c).strip()]
        files[path] = {"path": path, "depends": [str(d) for d in (entry.get("depends") or [])],
                       "summary": str(entry.get("summary") or ""), "covers": covers}
    for path, summary in _REQUIRED_FILES.items():
        files.setdefault(path, {"path": path, "depends": [], "summary": summary, "covers": ["all"]})

    ordered = sorted(files.values(), key=lambda f: _layer(f["path"]))  # stable: keeps model order inside a layer
    position = {f["path"]: i for i, f in enumerate(ordered)}
    route_files = [f["path"] for f in ordered if _ROUTES_AREA_RE.match(f["path"])]
    page_files = [f["path"] for f in ordered if _PAGE_RE.match(f["path"])]
    backend_base = ["backend/src/schema.sql"] + (["backend/src/auth.ts"] if "backend/src/auth.ts" in position else [])
    for f in ordered:
        path = f["path"]
        depends: list[str] = []
        for dep in f["depends"]:
            dep = _normalize_path(dep) or dep
            if dep in position and position[dep] < position[path] and dep not in depends:
                depends.append(dep)
        # Wiring the template relies on, independent of what the architect listed.
        implied: list[str] = []
        if path == "backend/src/seed.ts" or _ROUTES_AREA_RE.match(path):
            implied = backend_base
        elif path == "backend/src/routes.ts":
            implied = backend_base + route_files
        elif _PAGE_RE.match(path):
            implied = ["frontend/src/api.ts", "frontend/src/store.tsx", "frontend/src/components.tsx"]
        elif path in {"frontend/src/store.tsx", "frontend/src/components.tsx"}:
            implied = ["frontend/src/api.ts", "frontend/src/store.tsx"]
        elif path == "frontend/src/App.tsx":
            implied = ["frontend/src/store.tsx", "frontend/src/components.tsx", *page_files]
        for dep in implied:
            if dep in position and position[dep] < position[path] and dep not in depends:
                depends.append(dep)
        f["depends"] = depends
    return ordered


def sketch_architecture(digest: Digest, template_files: list[str], ask) -> dict[str, Any]:
    """1 model call: turn the digest into a JSON architecture.

    `ask(system, user)` is the model-call function injected by the caller (the
    Compiler's `Model.ask`), so this module stays independent of the provider.
    """
    reply = ask(ARCHITECT_SYSTEM, ARCHITECT_PROMPT.format(requirement=_compact_digest(digest)))
    architecture = _parse_json_object(reply)
    architecture["files"] = normalize_files(architecture.get("files") or [])
    for key in ("pages", "api"):
        for item in architecture.get(key) or []:
            if isinstance(item, dict) and item.get("file"):
                item["file"] = _normalize_path(str(item["file"])) or ""
    return architecture


# ---------------------------------------------------------------- sections

SECTION_SYSTEM = (
    "You write one section of an implementation plan for a web application. "
    "Output only the plan section as Markdown, no surrounding prose. Copy UI copy verbatim "
    "from the provided requirement digest; do not paraphrase accessible names, roles, or messages."
)

# Generic rules every derived plan carries. They sit after the task-context marker so a
# plan reloaded from `.arc/plan.md` keeps them.
DERIVED_RULES = """## Derived-plan implementation rules

- `frontend/src/router.tsx` exports exactly `navigate`, `useLocation`, `matchRoute` and `Link`. There is no `useParams`, `Routes`, `Route`, `BrowserRouter` or `Navigate`: `App.tsx` matches `useLocation().path` with `matchRoute` and passes the decoded params to pages as props.
- `frontend/src/main.tsx` imports the named export `App`; `frontend/src/App.tsx` must declare `export function App()`.
- Every page file `frontend/src/pages/<Name>.tsx` default-exports its page component and may export named helpers; `App.tsx` imports pages with default imports.
- `backend/src/server.ts` imports `seed` from `./seed.js` and `registerRoutes` from `./routes.js`; both must exist with exactly these names.
- Express 5 types `req.params.x` as `string | string[]` and `req.query.x` as `string | ParsedQs | (string | ParsedQs)[] | undefined`. Never pass them on directly: read every value through a local helper such as `const text = (v: unknown): string => (Array.isArray(v) ? String(v[0] ?? "") : v == null ? "" : String(v));`.
- Backend route files that need the signed-in user share one helper exported by `backend/src/auth.ts` when that file exists.
"""


def _shared_context(digest: Digest) -> str:
    common_path = Path(__file__).resolve().parent / "common.md"
    common = common_path.read_text(encoding="utf-8") if common_path.is_file() else ""
    return (common + "\n\n# Task-specific context\n\n" + DERIVED_RULES + "\n" + _compact_digest(digest)).strip()


def _template_contract(path: str, files: list[dict[str, Any]]) -> str:
    """Deterministic interface lines for files the template entry points import."""
    route_files = [f["path"] for f in files if _ROUTES_AREA_RE.match(f["path"])]
    if path == "backend/src/seed.ts":
        return ("Template contract: `export function seed(db: Database.Database): void` (called by "
                "server.ts before routes are registered; idempotent).")
    if _ROUTES_AREA_RE.match(path):
        return (f"Template contract: `export function {routes_register_name(path)}(app: Express, db: Database.Database): void` "
                "(`import type { Express } from \"express\"`, `import type Database from \"better-sqlite3\"`). "
                "It registers only this area's handlers, under their full `/api/...` paths.")
    if path == "backend/src/routes.ts":
        if route_files:
            calls = ", ".join(f"`{routes_register_name(p)}` from `./{p.rsplit('/', 1)[1][:-3]}.js`" for p in route_files)
            return ("Template contract: `export function registerRoutes(app: Express, db: Database.Database): void`. "
                    f"It imports {calls} and calls each with `(app, db)` in that order. It defines no handlers itself.")
        return "Template contract: `export function registerRoutes(app: Express, db: Database.Database): void` registers every handler."
    if path == "frontend/src/App.tsx":
        return ("Template contract: `export function App()` (named export). It reads `useLocation().path`, tries each "
                "route pattern with `matchRoute`, renders the matching page (keyed by its params) and passes params as props. "
                "Import only `navigate`, `useLocation`, `matchRoute`, `Link` from `./router`.")
    if _PAGE_RE.match(path):
        return ("Template contract: default-export the page component. Routing helpers come only from `../router` "
                "(`navigate`, `useLocation`, `matchRoute`, `Link`); HTTP calls go through `../api`.")
    return ""


def _pages_for(path: str, architecture: dict[str, Any]) -> list[dict[str, Any]]:
    pages = [p for p in (architecture.get("pages") or []) if isinstance(p, dict) and p.get("route")]
    if path == "frontend/src/App.tsx":
        return pages
    if not _PAGE_RE.match(path):
        return []
    own = [p for p in pages if p.get("file") == path]
    if own:
        return own
    stem = path.rsplit("/", 1)[1][:-4].lower()
    return [p for p in pages if _pascal(str(p.get("name") or "")).lower() == stem]


def _api_for(path: str, architecture: dict[str, Any]) -> list[dict[str, Any]]:
    api = [a for a in (architecture.get("api") or []) if isinstance(a, dict) and a.get("path")]
    split = any(_ROUTES_AREA_RE.match(f["path"]) for f in architecture.get("files") or [])
    if path == "frontend/src/api.ts":
        return api
    if path == "backend/src/routes.ts":
        return [] if split else api
    if _ROUTES_AREA_RE.match(path):
        own = [a for a in api if a.get("file") == path]
        # Without owner hints every area sees the whole surface and keeps only its own part.
        return own if own or any(a.get("file") for a in api) else api
    return []


def _page_line(page: dict[str, Any], default_file: str) -> str:
    return f"- route `{page.get('route')}` ({page.get('file') or default_file}): " + "; ".join(
        f"{e.get('role')} \"{e.get('name')}\"" for e in page.get("elements") or [] if isinstance(e, dict))


def _api_line(endpoint: dict[str, Any]) -> str:
    errors = ", ".join(f'"{e}"' for e in endpoint.get("errors") or [])
    return (f"- `{endpoint.get('method')} {endpoint.get('path')}`: {endpoint.get('summary', '')}"
            + (f" Errors: {errors}." if errors else ""))


def _fallback_body(f: dict[str, Any], architecture: dict[str, Any]) -> str:
    """A section body built only from the architecture, used when the section call failed."""
    lines = [f["summary"] or f"Implements {f['path']}."]
    lines.extend(_page_line(page, f["path"]) for page in _pages_for(f["path"], architecture))
    lines.extend(_api_line(endpoint) for endpoint in _api_for(f["path"], architecture))
    if f["path"] == "backend/src/schema.sql":
        for table in architecture.get("tables") or []:
            if isinstance(table, dict):
                cols = ", ".join(str(c.get("name")) for c in table.get("columns") or [] if isinstance(c, dict))
                lines.append(f"- Table `{table.get('name')}`: {cols}")
    if f["path"] == "backend/src/seed.ts" and architecture.get("seed"):
        lines.append(str(architecture["seed"]))
    return "\n".join(lines)


def write_sections(architecture: dict[str, Any], digest: Digest, ask) -> Blueprint:
    """Expand the architecture into a Blueprint with `## File:` sections.

    Files are written in small batches (several sections per call, batches in parallel) so
    no single reply approaches the completion limit. A batch that fails falls back to a
    section built from the architecture alone; the generate/repair loop is the real net.
    """
    from concurrent.futures import ThreadPoolExecutor  # noqa: PLC0415

    blueprint = Blueprint(task=digest.title, shared=_shared_context(digest))
    files = architecture["files"]
    groups = [
        [f for f in files if f["path"].startswith("backend/")],
        [f for f in files if f["path"].startswith("frontend/src/") and not _PAGE_RE.match(f["path"])],
        [f for f in files if _PAGE_RE.match(f["path"])],
    ]
    size = max(1, int(os.getenv("BLUEPRINT_PLAN_BATCH", "5")))
    batches = [group[i : i + size] for group in groups for i in range(0, len(group), size)]

    def run(batch: list[dict[str, Any]]) -> list[Section]:
        try:
            return _parse_sections(ask(SECTION_SYSTEM, _section_prompt(batch, architecture, digest)), batch, digest)
        except Exception as error:  # noqa: BLE001 - only provider-fatal errors abort the plan
            if type(error).__name__ == "FatalProviderError":
                raise
            return []

    workers = max(1, int(os.getenv("BLUEPRINT_PLAN_WORKERS", "4")))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(run, batches))
    parsed = {s.path: s for group in results for s in group}
    if batches and not parsed:
        raise RuntimeError("every plan section call failed")

    split = any(_ROUTES_AREA_RE.match(f["path"]) for f in files)
    sections: list[Section] = []
    for f in files:
        section = parsed.get(f["path"])
        body = section.body if section else _fallback_body(f, architecture)
        covers = (section.covers if section else None) or f.get("covers") or ["all"]
        # Header lines are re-rendered from the normalized DAG by plan_markdown.
        body = re.sub(r"^(Depends on|Covers):.*\n?", "", body, flags=re.M).strip()
        if f["path"] == "backend/src/routes.ts" and split:
            body = "Aggregates the per-area route files; every handler lives in its backend/src/routes-<area>.ts file."
        contract = _template_contract(f["path"], files)
        if contract:
            body = f"{contract}\n\n{body}"
        sections.append(Section(f["path"], list(f["depends"]), body, covers))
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
        "<the contract: exports with signatures, props, state, every route/endpoint it owns, exact labels and messages, referenced REQ ids>",
        "",
        "Files to write:",
    ]
    for f in batch:
        lines.append(f"- {f['path']} (depends on {', '.join(f['depends']) or '-'}): {f['summary']}")
        contract = _template_contract(f["path"], architecture["files"])
        if contract:
            lines.append(f"  {contract}")
    lines.append("")
    lines.append("All files of the application (for imports): " + ", ".join(f["path"] for f in architecture["files"]))
    lines.append("")
    page_lines: list[str] = []
    api_lines: list[str] = []
    for f in batch:
        page_lines.extend(_page_line(page, f["path"]) for page in _pages_for(f["path"], architecture))
        api_lines.extend(_api_line(endpoint) for endpoint in _api_for(f["path"], architecture))
    if any(f["path"] in {"backend/src/schema.sql", "backend/src/seed.ts"} for f in batch):
        lines.append("Tables: " + json.dumps(architecture.get("tables") or [], ensure_ascii=False))
        lines.append("Seed: " + str(architecture.get("seed") or ""))
        lines.append("")
    if page_lines:
        lines.append("Page contracts:")
        lines.extend(dict.fromkeys(page_lines))
        lines.append("")
    if api_lines:
        lines.append("API surface:")
        lines.extend(dict.fromkeys(api_lines))
        lines.append("")
    lines.append("Requirement digest for verbatim copy:")
    lines.append(_compact_digest(digest))
    return "\n".join(lines)


def _parse_sections(reply: str, batch: list[dict[str, Any]], digest: Digest) -> list[Section]:
    """Parse `## File:` blocks out of a model reply; tolerate prose around them."""
    parts = re.split(r"^#{2,3} File:\s*(.+)$", reply, flags=re.M)
    wanted = {f["path"] for f in batch}
    sections: list[Section] = []
    for index in range(1, len(parts), 2):
        raw = parts[index].strip().strip("`")
        path = _normalize_path(raw) or raw
        body = parts[index + 1].strip()
        if path not in wanted or not body:
            continue
        match = re.search(r"^Depends on:\s*(.*)$", body, flags=re.M)
        depends = [d.strip() for d in (match.group(1) if match else "").split(",") if d.strip() and d.strip() != "-"]
        covered = re.search(r"^Covers:\s*(.*)$", body, flags=re.M)
        covers = [c.strip() for c in (covered.group(1) if covered else "all").split(",") if c.strip()]
        sections.append(Section(path, depends, body, covers))
    return sections


def patch_plan(blueprint: Blueprint, digest: Digest) -> None:
    """Zero-token fix for lint findings: place uncovered requirements and missing UI copy on
    the sections most likely to own them, so no extra model round-trip is needed."""
    sections = {s.path: s for s in blueprint.sections}
    fallback = sections.get("frontend/src/App.tsx") or (blueprint.sections[-1] if blueprint.sections else None)
    if fallback is None:
        return

    def owns(section: Section, req_id: str) -> bool:
        return any(c == req_id or req_id.startswith(c + ".") or c.startswith(req_id + ".") for c in section.covers)

    for req in digest.requirements:
        owners = [s for s in blueprint.sections if owns(s, req.id)]
        if not owners and not any("all" in s.covers for s in blueprint.sections):
            fallback.covers.append(req.id)
            owners = [fallback]
        missing = [item for item in req.quoted if not any(item in s.body for s in blueprint.sections)]
        if missing:
            ui = [s for s in owners if _PAGE_RE.match(s.path)] or [s for s in owners if s.path.startswith("frontend/")] or [fallback]
            ui[0].body += f"\n\nExact UI copy for {req.id} ({req.name}): " + ", ".join(f'"{m}"' for m in missing)
        for route in req.routes:
            if not any(route in s.body for s in blueprint.sections):
                target = sections.get("frontend/src/api.ts") or fallback
                target.body += f"\n\nAPI route from {req.id}: `{route}`"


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
