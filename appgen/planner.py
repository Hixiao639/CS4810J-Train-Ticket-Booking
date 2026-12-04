"""Runtime plan derivation from the requirement document.

The compiler turns `requirements.yaml` into a `Plan` at compile time: a shared
context plus one section per generated file, so the same generate → gate → repair
pipeline runs for every requirement.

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


# ---------------------------------------------------------------- plan model

@dataclass
class Section:
    """One file the plan instructs the generator to produce."""

    path: str
    depends: list[str]
    body: str
    covers: list[str] = field(default_factory=list)


@dataclass
class Plan:
    """A task's implementation plan: shared context plus ordered file sections."""

    title: str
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

# First line of `output/.arc/plan.md`; bump the format when the derivation changes so an
# old cached plan cannot be replayed into the generator.
PLAN_CACHE_MARKER = "# Derived plan (format 2): "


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
    # The requirement's own description and its scenario steps (behaviour, not just copy).
    own_text: str = ""
    steps: list[str] = field(default_factory=list)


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
        if not children and depth >= 1:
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
                own_text=str((node.get("description") or {}).get("text") or "").strip(),
                steps=_scenario_steps(node),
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


def _scenario_steps(node: dict[str, Any]) -> list[str]:
    """Given/When/Then lines of every scenario, deduplicated in order."""
    out: list[str] = []
    for scenario in node.get("scenarios") or []:
        for step in scenario.get("steps") or []:
            for key in ("Given", "When", "Then"):
                value = " ".join(str(step.get(key) or "").split())
                line = f"{key}: {value}"
                if value and line not in out:
                    out.append(line)
    return out


def behaviour_text(req: Requirement, limit: int = 2500) -> str:
    """A requirement's description and scenario steps, capped to `limit` characters."""
    lines = [f"### {req.id} {req.name}", " ".join(req.own_text.split()), *(f"- {s}" for s in req.steps)]
    text = "\n".join(lines)
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."


def behaviour_digest(digest: Digest, ids: set[str] | None = None, limit: int = 60000, per_req: int = 2500) -> str:
    """Behaviour of the selected requirements (all when `ids` is None), within `limit` characters."""
    chosen = [r for r in digest.requirements if ids is None or r.id in ids]
    if not chosen:
        return ""
    per_req = max(400, min(per_req, limit // len(chosen)))
    return "\n\n".join(behaviour_text(r, per_req) for r in chosen)[:limit]


def seed_preconditions(digest: Digest, limit: int = 24000, per_req: int = 900) -> str:
    """What each requirement assumes already exists: its Given steps and any sentence that
    names seed values. The seed file must create exactly this state."""
    blocks: list[str] = []
    per_req = max(200, min(per_req, limit // max(1, len(digest.requirements)) - 20))
    for req in digest.requirements:
        facts = [s[len("Given:"):].strip() for s in req.steps if s.startswith("Given:")]
        text = " ".join(" ".join([req.own_text, *req.steps]).split())
        facts += [m.strip() for m in re.findall(r"[^.]*\b[Ss]eed[^.]*\.", text)]
        # Split into sentences and keep the ones naming literal values first.
        sentences = [s.strip() for f in facts for s in re.split(r"(?<=\.)\s+", f) if s.strip()]
        sentences = list(dict.fromkeys(sentences))
        facts = [s for s in sentences if "`" in s] + [s for s in sentences if "`" not in s]
        if facts:
            blocks.append(f"- {req.id}: " + " | ".join(facts)[:per_req])
    return "\n".join(blocks)[:limit]


def entry_steps(digest: Digest, limit: int = 10000, per_req: int = 320) -> str:
    """The first `When:` step of every requirement: how each flow leaves the entry page."""
    lines: list[str] = []
    for req in digest.requirements:
        first = next((s for s in req.steps if s.startswith("When:")), "")
        if first:
            text = first[len("When:"):].strip()
            lines.append(f"- {req.id}: {text[:per_req]}")
    return "\n".join(lines)[:limit]


# ---------------------------------------------------------------- requirement controls

# A control the requirement names inside backticks, followed by its role word
# ("`Save title` button") or used as a click target ("clicks `Confirm`").
_CONTROL_ROLE_WORDS = {
    "button": "button",
    "link": "link",
    "field": "textbox",
    "input": "textbox",
    "textbox": "textbox",
    "searchbox": "textbox",
    "checkbox": "checkbox",
    "combobox": "combobox",
    "select": "combobox",
    "option": "option",
    "tab": "tab",
    "menu": "menuitem",
    "menuitem": "menuitem",
    "dialog": "dialog",
}
_CONTROL_ROLE_RE = re.compile(
    r"`([^`\n]{1,60})`\s+(button|link|field|input|textbox|searchbox|checkbox|combobox|select|option|tab|menu|menuitem|dialog)s?\b",
    re.I,
)
_CONTROL_CLICK_RE = re.compile(
    r"\b(?:clicks?|presses?|selects?|chooses?|opens?)\s+`([^`\n]{1,60})`",
    re.I,
)


def _plausible_control(name: str) -> bool:
    """Reject things that are values (tokens, addresses, paths) rather than names."""
    if not name or len(name) > 45:
        return False
    if any(ch in name for ch in "<>{}!") or "@" in name or name.startswith("/"):
        return False
    return True


def requirement_controls(req: Requirement) -> list[tuple[str, str]]:
    """Controls the requirement names, as (role, name) pairs in first-seen order.

    Names with an explicit role word win over bare click targets; a bare click target
    is kept only when it reads like a label (multi-word or capitalised) so plain
    literal values never turn into controls.
    """
    text = " ".join([req.own_text, *req.steps])
    found: dict[str, tuple[str, str]] = {}
    for match in _CONTROL_ROLE_RE.finditer(text):
        name = match.group(1).strip()
        if _plausible_control(name):
            role = _CONTROL_ROLE_WORDS[match.group(2).lower().rstrip("s")]
            found.setdefault(name.lower(), (role, name))
    for match in _CONTROL_CLICK_RE.finditer(text):
        name = match.group(1).strip()
        if name.lower() in found or not _plausible_control(name):
            continue
        if " " not in name and not name[:1].isupper():
            continue  # a single literal value, not a label
        found[name.lower()] = ("", name)
    return list(found.values())


def requirement_control_block(digest: Digest, ids: set[str], limit: int = 6000) -> str:
    """Per-requirement list of exact controls the pages serving it must render."""
    lines: list[str] = []
    for req in digest.requirements:
        if req.id not in ids:
            continue
        items = requirement_controls(req)
        if not items:
            continue
        rendered = []
        for role, name in items:
            rendered.append(f'{role} "{name}"' if role else f'click target "{name}"')
        lines.append(f"- {req.id}: " + "; ".join(rendered))
    text = "\n".join(lines)
    return text[:limit]


def requirement_copy_block(digest: Digest, ids: set[str], per_req: int = 12, limit: int = 6000) -> str:
    """The exact visible copy the requirements quote, per requirement, for verbatim rendering."""
    lines: list[str] = []
    seen: set[str] = set()
    for req in digest.requirements:
        if req.id not in ids:
            continue
        items = []
        for item in req.quoted:
            text = " ".join(item.split())
            if not text or len(text) > 80 or text.lower() in seen:
                continue
            if " " not in text and not text[:1].isupper():
                continue
            seen.add(text.lower())
            items.append(text)
        if items:
            lines.append(f"- {req.id}: " + "; ".join(f'"{text}"' for text in items[:per_req]))
    return "\n".join(lines)[:limit]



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
  "seed": "<one paragraph describing the seed data, quoting the exact rows and their literal values from the requirement>",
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
- The application entry point is the route `/`, rendered by frontend/src/pages/Home.tsx. Scenarios
  start there and reach every other view only by clicking visible links/buttons, so `/` must show
  what the requirement says a visitor finds on the home page, including links to the seeded
  entities that scenarios open by their visible name.
- frontend/src/components.tsx exports `Layout`, the persistent header shown on every page:
  global navigation and whatever controls the requirement describes there.
- Read the behaviour section: every Given/When step must be possible by clicking visible elements,
  and every Then step names what the page must show.
- Every step that creates or edits a record opens a form view: give that view its own route, page
  entry and every control the scenarios name. No scenario may need a control that no page lists.
- Every page must have a route; every page element must carry the exact accessible name or
  message copied from the requirement (quoted copy), never a paraphrase.
- Classify each page element by the role the requirement implies: a navigation entry named as a
  link is "link"; an action the user clicks or submits is "button"; a menu trigger is a "button"
  and each entry inside its menu is a "menuitem"; a labelled input is "textbox"; a selection is
  "combobox" with "option" entries; a toggle is "checkbox"; a visual tab that navigates is "link".
- List only real controls, headings and explicit messages in "elements". Never emit "region" for
  prose, descriptions, bodies or activity text; reserve it for messages and error states. A
  description is rendered as plain text with no accessible container name.
- Write seed descriptions that do not repeat a control or tab name as prose (do not put a noun
  that is also a button, tab or link label elsewhere on the page inside a description sentence).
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
    "backend/src/seed.ts": "Idempotent seed data for every row the requirement names.",
    "backend/src/routes.ts": "Registers every HTTP route of the application.",
    "frontend/src/api.ts": "Typed client helpers for every backend route, built on the ./http helpers.",
    "frontend/src/components.tsx": "Shared UI, including the persistent `Layout` header with navigation.",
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


def sketch_architecture(digest: Digest, ask) -> dict[str, Any]:
    """1 model call: turn the digest into a JSON architecture.

    `ask(system, user)` is the model-call function injected by the caller (the
    Compiler's `Model.ask`), so this module stays independent of the provider.
    """
    requirement = (_compact_digest(digest) + "\n\n# Behaviour (descriptions and scenario steps)\n\n"
                   + behaviour_digest(digest, limit=int(os.getenv("PLAN_BEHAVIOUR_CHARS", "60000"))))
    reply = ask(ARCHITECT_SYSTEM, ARCHITECT_PROMPT.format(requirement=requirement))
    architecture = _parse_json_object(reply)
    architecture["files"] = normalize_files(architecture.get("files") or [])
    for key in ("pages", "api"):
        for item in architecture.get(key) or []:
            if isinstance(item, dict) and item.get("file"):
                item["file"] = _normalize_path(str(item["file"])) or ""
    pages = [p for p in architecture.get("pages") or [] if isinstance(p, dict)]
    for page in pages:
        # The template router has no wildcards; a trailing `*rest` segment becomes `?path=`.
        route = str(page.get("route") or "")
        if "*" in route:
            kept = [seg for seg in route.split("/") if seg and "*" not in seg]
            page["route"] = "/" + "/".join(kept)
            page["name"] = f"{page.get('name', '')} (nested path in ?path= query)".strip()
    if not any(str(p.get("route") or "").rstrip("/") == "" for p in pages):
        pages.insert(0, {"route": "/", "name": "home", "file": "frontend/src/pages/Home.tsx", "elements": [], "covers": []})
    else:
        for p in pages:
            if str(p.get("route") or "").rstrip("/") == "":
                p["route"] = "/"
                p.setdefault("file", "frontend/src/pages/Home.tsx")
    architecture["pages"] = pages
    root = next(p for p in pages if p.get("route") == "/")
    root_file = _normalize_path(str(root.get("file") or "")) or "frontend/src/pages/Home.tsx"
    root["file"] = root_file
    if root_file not in {f["path"] for f in architecture["files"]}:
        entries = [dict(f) for f in architecture["files"]]
        entries.append({"path": root_file, "depends": [], "covers": [],
                        "summary": "The application entry page at `/`, linking to every area a visitor starts from."})
        architecture["files"] = normalize_files(entries)
    return architecture


# ---------------------------------------------------------------- sections

SECTION_SYSTEM = (
    "You write one section of an implementation plan for a web application. "
    "Output only the plan section as Markdown, no surrounding prose. Copy UI copy verbatim "
    "from the provided requirement digest; do not paraphrase accessible names, roles, or messages."
)

# Generic rules every derived plan carries. They sit after the plan-context marker so a
# plan reloaded from `.arc/plan.md` keeps them.
DERIVED_RULES = """## Derived-plan implementation rules

- `frontend/src/router.tsx` exports exactly `navigate`, `useLocation`, `matchRoute` and `Link`. There is no `useParams`, `Routes`, `Route`, `BrowserRouter` or `Navigate`: `App.tsx` matches `useLocation().path` with `matchRoute` and passes the decoded params to pages as props.
- `frontend/src/main.tsx` imports the named export `App`; `frontend/src/App.tsx` must declare `export function App()`.
- When the plan includes `frontend/src/store.tsx`, `App.tsx` imports every provider it exports and wraps the routed page in it. A page that calls a hook from `./store` must never render outside its provider: React throws on the first render and the app shows a blank page.
- Every page file `frontend/src/pages/<Name>.tsx` default-exports its page component and may export named helpers; `App.tsx` imports pages with default imports.
- Every accessible name is unique on a page: the same name rendered twice cannot be told apart, even when both targets behave identically.
- Render every navigation entry the requirements call a link as a `<Link>`/`<a>` with the exact link text, even when it is visually styled as a tab. A plain `<span>` or `<div>` with the right text is not a link.
- A control that reveals further actions (the requirement clicks it and then clicks one of several options) is a `<button>` with `aria-haspopup`; each option inside the opened menu is `role="menuitem"` with the exact option text.
- Every `href` must match a route pattern declared in `App.tsx`; never invent a URL prefix. Route patterns use fixed segment counts and `:param` segments only.
- Store enum columns in one canonical lowercase spelling and compare them case-insensitively (`lower(column)` in SQL, `String(value).toLowerCase()` in TypeScript). Seed code and route code must agree.
- A value that a scenario enters into a creation form is created through the UI; never pre-seed it.
- Search, filter and list screens treat an empty query as "everything visible", never as "nothing".
- Never replace a whole page with a loading placeholder. Render the page shell — heading, navigation links and static action controls — synchronously on the first render; only the data-dependent lists wait for the API. A click that follows a navigation must find the next named control immediately.
- Render every control listed for the page verbatim: the same role and the same accessible name. A control the acting seeded user may use must be visible as soon as the page has rendered.
- A query, search or filter state replaces only its results region. The entry page keeps its static navigation and every list page keeps its heading, tabs and action controls while results update.
- The route a list-entry link opens is the record's primary view: it renders, on first paint, every control its scenarios use right after opening the record, not only on a deeper sub-route reached by another click.
- A detail route opened directly — by reload or deep link — renders the record and all of its controls; never depend on state carried from the list page that linked to it.
- A settings or detail view with section links renders the selected section's controls as soon as the section is selected; switching sections is client state, not a round-trip that blanks the controls while it loads.
- `aria-label` belongs only to interactive controls (link, button, textbox, combobox, checkbox, tab, menuitem, searchbox) and to `role="alert"`/`role="status"` messages. Never put `aria-label` on a `section`, `div` or other prose container: `getByLabel` then resolves prose instead of the intended field.
- Validation and status messages use the exact text the requirement quotes; rendering a rephrased message fails even when the behaviour is right.

- `backend/src/server.ts` imports `seed` from `./seed.js` and `registerRoutes` from `./routes.js`; both must exist with exactly these names.
- Express 5 types `req.params.x` as `string | string[]` and `req.query.x` as `string | ParsedQs | (string | ParsedQs)[] | undefined`. Never pass them on directly: read every value through a local helper such as `const text = (v: unknown): string => (Array.isArray(v) ? String(v[0] ?? "") : v == null ? "" : String(v));`.
- `/` is the entry page and `App.tsx` never renders nothing: an unknown path renders a not-found message inside `Layout`.
- `matchRoute` compares a fixed number of segments and supports only literal and `:param` segments (no `*` wildcards). A value that may contain `/` travels in the query string (read from `useLocation().search`), never as extra path segments.
"""


def _shared_context(digest: Digest) -> str:
    common_path = Path(__file__).resolve().parent / "common.md"
    common = common_path.read_text(encoding="utf-8") if common_path.is_file() else ""
    return (common + "\n\n# Plan context\n\n" + DERIVED_RULES + "\n" + _compact_digest(digest)).strip()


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
                "route pattern with `matchRoute` (static patterns before parameterised ones of the same length), renders "
                "the matching page (keyed by its params) inside `<Layout>` from `./components`, passes params as props, "
                "renders the `Home` page for `/` and a not-found message inside `<Layout>` for any other path; it never "
                "returns null. If the plan includes `frontend/src/store.tsx`, import every provider it exports and wrap "
                "the routed page in it. Import only `navigate`, `useLocation`, `matchRoute`, `Link` from `./router`.")
    if path == "frontend/src/components.tsx":
        return ("Template contract: `export function Layout({ children }: { children: ReactNode })` renders the persistent "
                "header (global navigation and any controls the requirement describes) above "
                "`<main>{children}</main>`. Pages never render `Layout` themselves.")
    if _PAGE_RE.match(path):
        return ("Template contract: default-export the page component. Routing helpers come only from `../router` "
                "(`navigate`, `useLocation`, `matchRoute`, `Link`); HTTP calls go through `../api`.")
    return ""


def _covered_ids(f: dict[str, Any], covers: list[str], architecture: dict[str, Any], digest: Digest) -> set[str]:
    """Requirement ids a file serves: its own covers plus those of the pages it renders.
    `all` is ignored except for the shared header, which serves every requirement."""
    marks = {c for c in covers if c != "all"} | {c for c in f.get("covers") or [] if c != "all"}
    for page in _pages_for(f["path"], architecture):
        if f["path"] == "frontend/src/App.tsx":
            break
        marks.update(str(c) for c in page.get("covers") or [] if c != "all")
    if f["path"] == "frontend/src/components.tsx":
        return {r.id for r in digest.requirements}
    return {r.id for r in digest.requirements
            if any(r.id == m or r.id.startswith(m + ".") or m.startswith(r.id + ".") for m in marks)}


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


def write_sections(architecture: dict[str, Any], digest: Digest, ask) -> Plan:
    """Expand the architecture into a Plan with `## File:` sections.

    Files are written in small batches (several sections per call, batches in parallel) so
    no single reply approaches the completion limit. A batch that fails falls back to a
    section built from the architecture alone; the generate/repair loop is the real net.
    """
    from concurrent.futures import ThreadPoolExecutor  # noqa: PLC0415

    plan = Plan(title=digest.title, shared=_shared_context(digest))
    files = architecture["files"]
    groups = [
        [f for f in files if f["path"].startswith("backend/")],
        [f for f in files if f["path"].startswith("frontend/src/") and not _PAGE_RE.match(f["path"])],
        [f for f in files if _PAGE_RE.match(f["path"])],
    ]
    size = max(1, int(os.getenv("PLAN_BATCH", "5")))
    batches = [group[i : i + size] for group in groups for i in range(0, len(group), size)]

    def run(batch: list[dict[str, Any]]) -> list[Section]:
        try:
            return _parse_sections(ask(SECTION_SYSTEM, _section_prompt(batch, architecture, digest)), batch, digest)
        except Exception as error:  # noqa: BLE001 - only provider-fatal errors abort the plan
            if type(error).__name__ == "FatalProviderError":
                raise
            return []

    workers = max(1, int(os.getenv("PLAN_WORKERS", "4")))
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
        # The generator sees only the shared digest and this body, so carry the behaviour
        # (scenario steps) of the requirements this file serves verbatim.
        ids = _covered_ids(f, covers, architecture, digest)
        entry_page = any(
            p.get("route") == "/" and p.get("file") == f["path"]
            for p in architecture.get("pages") or []
        )
        if entry_page:
            starts = entry_steps(digest, limit=int(os.getenv("PLAN_ENTRY_STEPS_CHARS", "10000")))
            if starts:
                body += ("\n\nScenarios begin on this page and continue only through visible links and buttons; "
                         "these first steps must be possible from here (directly or via the Layout header). "
                         "Render a link or button with exactly the accessible name each step names, on this page "
                         "or in the persistent header, in every state the step assumes:\n" + starts)
        if _PAGE_RE.match(f["path"]):
            required: list[str] = []
            for page in _pages_for(f["path"], architecture):
                elements = [e for e in page.get("elements") or [] if isinstance(e, dict) and e.get("name")]
                if elements:
                    required.append(f"- `{page.get('route')}`: " + "; ".join(
                        f'{e.get("role")} "{e.get("name")}"' for e in elements))
            if required:
                body += ("\n\nRequired controls for this page (exact accessible role and name; render each "
                         "one visibly and synchronously whenever the acting seeded user may use it):\n"
                         + "\n".join(required))
            controls = requirement_control_block(digest, ids)
            if controls:
                body += ("\n\nControls named by the requirements this page serves (exact accessible name; "
                         "render each one visibly and synchronously whenever the acting seeded user may "
                         "use it, and wire it to the behaviour described):\n" + controls)
            copy = requirement_copy_block(digest, ids)
            if copy:
                body += ("\n\nExact visible copy the requirements quote (render verbatim, never paraphrase):\n"
                         + copy)
        if f["path"] == "backend/src/seed.ts":
            facts = seed_preconditions(digest, limit=int(os.getenv("PLAN_SEED_FACTS_CHARS", "24000")))
            if facts:
                body += ("\n\nSeeded state the scenarios assume (create every named entity with its literal "
                         "values and the relationships the scenarios describe):\n" + facts)

        if ids and not f["path"].endswith(".sql"):
            limit = int(os.getenv("PLAN_SECTION_BEHAVIOUR_CHARS", "8000"))
            behaviour = behaviour_digest(digest, ids, limit=limit, per_req=1800)
            if behaviour:
                body += "\n\nBehaviour this file must support (requirement scenarios):\n\n" + behaviour
        sections.append(Section(f["path"], list(f["depends"]), body, covers))
    plan.sections = sections
    return plan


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
    ids: set[str] = set()
    for f in batch:
        ids |= _covered_ids(f, f.get("covers") or [], architecture, digest)
    if ids:
        lines.append("Behaviour of the requirements these files serve (every step must work through visible UI):")
        lines.append(behaviour_digest(digest, ids, limit=int(os.getenv("PLAN_BATCH_BEHAVIOUR_CHARS", "30000"))))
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


def patch_plan(plan: Plan, digest: Digest) -> None:
    """Zero-token fix for lint findings: place uncovered requirements and missing UI copy on
    the sections most likely to own them, so no extra model round-trip is needed."""
    sections = {s.path: s for s in plan.sections}
    fallback = sections.get("frontend/src/App.tsx") or (plan.sections[-1] if plan.sections else None)
    if fallback is None:
        return

    def owns(section: Section, req_id: str) -> bool:
        return any(c == req_id or req_id.startswith(c + ".") or c.startswith(req_id + ".") for c in section.covers)

    for req in digest.requirements:
        owners = [s for s in plan.sections if owns(s, req.id)]
        if not owners and not any("all" in s.covers for s in plan.sections):
            fallback.covers.append(req.id)
            owners = [fallback]
        missing = [item for item in req.quoted if not any(item in s.body for s in plan.sections)]
        if missing:
            ui = [s for s in owners if _PAGE_RE.match(s.path)] or [s for s in owners if s.path.startswith("frontend/")] or [fallback]
            ui[0].body += f"\n\nExact UI copy for {req.id} ({req.name}): " + ", ".join(f'"{m}"' for m in missing)
        for route in req.routes:
            if not any(route in s.body for s in plan.sections):
                target = sections.get("frontend/src/api.ts") or fallback
                target.body += f"\n\nAPI route from {req.id}: `{route}`"


# ---------------------------------------------------------------- lint

def lint_plan(plan: Plan, digest: Digest) -> list[str]:
    """Zero-token static check of a derived plan against its digest.

    Returns a list of human-readable problems (empty means the plan is sound).
    A first-pass auto-fix is attempted by the caller when possible.
    """
    problems: list[str] = []
    sections = {s.path: s for s in plan.sections}
    paths = set(sections)

    # 1. Every atomic requirement must be covered by at least one section's Covers.
    covered = set()
    for s in plan.sections:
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
            if not any(route in s.body for s in plan.sections):
                problems.append(f"API route {route} (from {req.id}) is not declared in any section")

    # 4. Quoted UI copy belonging to a page must appear verbatim in some section body.
    for req in digest.requirements:
        for item in req.quoted:
            if not any(item in s.body for s in plan.sections):
                problems.append(f"UI copy \"{item}\" (from {req.id}) is missing from every section")

    # 5. No section may declare a template-owned file.
    for path in paths & TEMPLATE_OWNED:
        problems.append(f"section declares template-owned file {path}")

    return problems


def plan_markdown(plan: Plan, architecture: dict[str, Any] | None = None) -> str:
    """Render the derived plan to Markdown for `output/.arc/plan.md` (replay/resume aid).

    The first line is a format marker: a cache written by an older derivation is
    rejected instead of being replayed into the generator.
    """
    lines = [f"{PLAN_CACHE_MARKER}{plan.title}", ""]
    if architecture:
        lines.append("## Architecture (JSON)")
        lines.append("```json")
        lines.append(json.dumps(architecture, ensure_ascii=False, indent=1))
        lines.append("```")
        lines.append("")
    lines.append(plan.shared)
    lines.append("")
    for section in plan.sections:
        lines.append(f"## File: {section.path}")
        lines.append(f"Depends on: {', '.join(section.depends) or '-'}")
        lines.append(f"Covers: {', '.join(section.covers) or 'all'}")
        lines.append("")
        lines.append(section.body)
        lines.append("")
    return "\n".join(lines)
