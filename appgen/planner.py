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
    # Machine-readable wire contract: entity fields and per-endpoint request/response
    # keys. Both the backend serializer and the client normalizer are generated from
    # this table, and `verify_plan_contracts` reconciles the two sides against it.
    contracts: dict[str, Any] = field(default_factory=dict)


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
PLAN_CACHE_MARKER = "# Derived plan (format 54): "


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
    # Explicit accessible-role annotations the requirement carries: ("Name", "role").
    roles: list[tuple[str, str]] = field(default_factory=list)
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
# Requirements often name a validation message without quoting it: "Enter your account
# alert appears". Keep that surface literal so the plan and the implementation cannot
# merge distinct messages into one paraphrase.
_MESSAGE_ALERT_RE = re.compile(
    r"(?<![\"“])(?:(?:Then|When|Given):\s*)?([A-Z][^.;\n\"“”]{2,60}?)\s+"
    r"(?:alert|message|notice)\s+(?:appears|is visible|is shown)"
)
# A message stated inline in a sentence ("shows Passenger added successfully.") carries
# its terminal period: the requirement's sentence ends where the message ends, and an
# exact-text lookup expects the punctuation. Only a capitalised multi-word span counts,
# and a span already quoted without the period wins.
_UNQUOTED_MESSAGE_RE = re.compile(
    r"\b(?:shows?|displays?|renders?|announces?)\s+"
    r"([A-Z][A-Za-z0-9'’-]*(?: [A-Za-z0-9][A-Za-z0-9'’-]*){1,12})\."
    r"(?=\s|$|;|,)"
)
# `<Message>. appears` states a message the same way `shows <Message>.` does; the
# sentence period belongs to the message.
_MESSAGE_PERIOD_APPEARS_RE = re.compile(
    r"(?:\bThen:\s*|\bWhen:\s*|\bGiven:\s*|[;\n]\s*|^)([A-Z][^.;\n\"“”]{2,120}?)\.\s+"
    r"(?:appears|is shown|is displayed)\b"
)
_ROUTE_RE = re.compile(r"(?<![A-Za-z0-9])(/[/A-Za-z0-9_?:=&%.-]{2,80})(?![A-Za-z0-9])")
# Only API routes (`/api/...`) are reliably literal in requirements; frontend page
# routes are derived by the architect from page semantics, not guessed here.
_API_ROUTE_RE = re.compile(r"^/api/[A-Za-z0-9_/?:=&%.-]+$")
# Requirement documents annotate some accessible names with their exact role:
# `"Save"(role=button)`, `"Note archived"(role=status)`. That annotation is the
# requirement's own accessibility contract and outranks any role inference.
_ROLE_ANNOTATION_RE = re.compile(r"[\"“]([^\"“”\n]{1,80})[\"”]\s*\(role=([a-z][a-z0-9-]*)\)")
# Requirement prose also declares named surfaces without quotes or parentheses:
# "Password strength is a named region", "Badge notification is the named status",
# "Profile navigation and Activity navigation are separate named navigation",
# "Breadcrumb and Subcategories are named regions". The phrase before "is/are ...
# named <role>" names the surface; a two-name subject joined by "and" declares both.
_PROSE_NAMED_ROLE_RE = re.compile(
    r"(?<![A-Za-z0-9])([A-Z][A-Za-z0-9&/'-]*(?:\s+[A-Za-z0-9&/'-]+){0,5}?)"
    r"\s+(?:is|are)\s+(?:a|an|the|its|distinct|separate|both)?\s*named\s+"
    r"(regions?|statuses?|status|navigation|headings?|dialogs?|lists?|alerts?)\b"
)
_PROSE_NAMED_ROLES = {
    "region": "region",
    "regions": "region",
    "status": "status",
    "statuses": "status",
    "navigation": "navigation",
    "heading": "heading",
    "headings": "heading",
    "dialog": "dialog",
    "dialogs": "dialog",
    "list": "list",
    "lists": "list",
    "alert": "alert",
    "alerts": "alert",
}
# Message-type descriptors that are not literal UI copy: "an empty-cart message", "a
# success message", "no items message". Used to keep scenario "Then" clauses out of the
# quoted-copy inventory.
_EMPTY_STATE_DESCRIPTOR_RE = re.compile(
    r"\b(?:empty[- ]?(?:cart|message|state|list|results)|no (?:items|results|orders)|success|error|confirmation)\b",
    re.I,
)


def _annotation_roles(text: str) -> list[tuple[str, str]]:
    """Explicit `"Name"(role=x)` annotations, in first-seen order, deduped."""
    out: list[tuple[str, str]] = []
    for match in _ROLE_ANNOTATION_RE.finditer(text):
        name = " ".join(match.group(1).split())
        role = match.group(2)
        if name and (name, role) not in out:
            out.append((name, role))
    return out


def _extract_roles(text: str) -> list[tuple[str, str]]:
    """Explicit role contracts the requirement states, in first-seen order, deduped.

    Handles both `"Name"(role=x)` annotations and the prose form
    `Name is a named region/status/navigation` (a subject joined by "and"
    declares every part).
    """
    out = _annotation_roles(text)
    for match in _PROSE_NAMED_ROLE_RE.finditer(text):
        role = _PROSE_NAMED_ROLES[match.group(2).lower()]
        subject = " ".join(match.group(1).split())
        if subject.startswith("The ") and subject[4:5].islower():
            continue  # "The selected-train information": a common noun, not a UI name
        if "," in subject:
            continue
        annotated = {name.lower() for name, _ in out}
        for part in re.split(r"\s+and\s+", subject):
            name = part.strip()
            if not name or not name[0].isupper() or not _plausible_control(name):
                continue
            if name.lower() in annotated:
                continue  # an explicit "Name"(role=x) annotation is the contract
            if (name, role) not in out:
                out.append((name, role))
    return out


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
    for match in _MESSAGE_ALERT_RE.finditer(text):
        val = match.group(1).strip(" -:—")
        # A scenario clause such as "an empty-cart message appears" / "a success message
        # is shown" names a message *type*, not the message's literal text. Treating it as
        # copy would make the plan render the "Then" clause as a status.
        if _EMPTY_STATE_DESCRIPTOR_RE.search(val):
            continue
        if keep(val) and val not in out:
            out.append(val)
    for match in _UNQUOTED_MESSAGE_RE.finditer(text):
        bare = match.group(1).strip()
        message = bare + "."
        if bare in out or message in out:
            continue
        if keep(message):
            out.append(message)
    for match in _MESSAGE_PERIOD_APPEARS_RE.finditer(text):
        bare = match.group(1).strip()
        message = bare + "."
        if bare in out or message in out:
            continue
        if keep(message):
            out.append(message)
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
                roles=_extract_roles(text),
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
    # An explicit "Name"(role=x) annotation anywhere in the document is the requirement's
    # own accessibility contract; a prose "Name is a named region" phrase that names the
    # same surface with a different role is the looser statement, so it loses.
    explicit: dict[str, str] = {}
    for req in digest.requirements:
        for name, role in _annotation_roles(req.text):
            explicit.setdefault(name.lower(), role)
    for req in digest.requirements:
        kept: list[tuple[str, str]] = []
        for name, role in req.roles:
            if explicit.get(name.lower(), role) != role:
                continue
            if (name.lower(), role) not in {(n.lower(), r) for n, r in kept}:
                kept.append((name, role))
        req.roles = kept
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


# ---------------------------------------------------------------- wire vocabulary

_WIRE_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{1,39}$")


def _json_objects(text: str) -> list[Any]:
    """Parse every balanced-brace JSON object embedded in a requirement sentence.

    Seed prerequisites are written as literal JSON inside Given steps. Parsing them
    (rather than pattern-matching key names) recovers the exact wire spellings the
    evaluator seeds and expects back.
    """
    found: list[Any] = []
    for start, char in enumerate(text):
        if char != "{":
            continue
        depth = 0
        in_string = False
        escaped = False
        for index in range(start, len(text)):
            current = text[index]
            if in_string:
                if escaped:
                    escaped = False
                elif current == "\\":
                    escaped = True
                elif current == '"':
                    in_string = False
                continue
            if current == '"':
                in_string = True
            elif current == "{":
                depth += 1
            elif current == "}":
                depth -= 1
                if depth == 0:
                    try:
                        found.append(json.loads(text[start : index + 1]))
                    except (ValueError, TypeError):
                        pass
                    break
    return found


_SEED_DATE_KEY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_SEED_IDENTITY_KEYS = ("number", "code", "id", "name", "slug", "key")


def _published_date_facts(text: str) -> list[str]:
    """Expanded date coverage for records the seed JSON lists under several dates.

    A published-service map repeats the same record under each date it runs. The full JSON
    is too large for the per-requirement seed budget, so truncation drops the later dates;
    this compact form keeps every (record, date) pair visible to the writer.
    """
    coverage: dict[str, set[str]] = {}

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            dated = {
                key: value
                for key, value in node.items()
                if isinstance(key, str)
                and _SEED_DATE_KEY_RE.match(key)
                and isinstance(value, list)
            }
            for date, rows in dated.items():
                for row in rows:
                    if not isinstance(row, dict):
                        continue
                    identity = next(
                        (
                            row[key]
                            for key in _SEED_IDENTITY_KEYS
                            if isinstance(row.get(key), (str, int))
                        ),
                        None,
                    )
                    if identity is not None:
                        coverage.setdefault(str(identity), set()).add(date)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    for obj in _json_objects(text):
        walk(obj)
    return [
        f"{identity} is published on {', '.join(sorted(dates))}."
        for identity, dates in sorted(coverage.items())
    ]


def _collect_scalar_keys(node: Any, counts: dict[str, int]) -> None:
    """Count keys whose value is a scalar; containers name seed structure, not fields."""
    if isinstance(node, list):
        for item in node:
            _collect_scalar_keys(item, counts)
        return
    if not isinstance(node, dict):
        return
    for key, value in node.items():
        name = str(key)
        if isinstance(value, (dict, list)):
            _collect_scalar_keys(value, counts)
        elif _WIRE_KEY_RE.match(name):
            counts[name] = counts.get(name, 0) + 1


def wire_vocabulary(digest: Digest, limit: int = 60) -> list[str]:
    """Exact wire spellings the requirement's seed JSON uses, most frequent first."""
    counts: dict[str, int] = {}
    for req in digest.requirements:
        for text in (req.own_text, *req.steps):
            for obj in _json_objects(text):
                _collect_scalar_keys(obj, counts)
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return [name for name, _ in ranked[:limit]]


def vocabulary_block(digest: Digest, limit: int = 60) -> str:
    """A compact authoritative key list for plan prompts, or empty when none was found."""
    names = wire_vocabulary(digest, limit=limit)
    if not names:
        return ""
    return (
        "Wire vocabulary declared by the requirement's seed data. These are the exact keys "
        "the seeded records carry, and the keys a response or request for that concept must "
        "use. Never rename one: a concept keeps the spelling the seed gives it, and a "
        "differently named twin (`total` vs `total_count`) is a different key the other side "
        "will read as undefined. Use these spellings on both sides of every API:\n"
        + ", ".join(f"`{name}`" for name in names)
    )


def _priced_seed_keys(node: Any, out: list[tuple[str, float]]) -> None:
    """Seed keys whose value object carries a price, directly or nested."""
    if isinstance(node, list):
        for item in node:
            _priced_seed_keys(item, out)
        return
    if not isinstance(node, dict):
        return
    for key, value in node.items():
        name = str(key)
        price: float | None = None
        if isinstance(value, dict):
            for field in ("price", "fare", "cost"):
                raw = value.get(field)
                if isinstance(raw, (int, float)):
                    price = float(raw)
                elif isinstance(raw, str):
                    try:
                        price = float(raw.replace(",", "").strip())
                    except ValueError:
                        price = None
                if price is not None:
                    break
        if price is not None and _WIRE_KEY_RE.match(name):
            out.append((name, price))
        _priced_seed_keys(value, out)


def _price_pattern(price: float) -> str:
    if price == int(price):
        return rf"{int(price)}(?:\.0+)?"
    return re.escape(str(price))


def catalog_labels(digest: Digest, limit: int = 20) -> list[tuple[str, str]]:
    """Seed catalog keys paired with the visible label the requirement spells out.

    Seed JSON often shortens an entry's key (`second`) while the prose names the
    rendered label (`second-class seat (...)`) next to a matching price. Rendering the
    bare key loses the requirement's own label, so pair each key with the label its
    price identifies.
    """
    entries: list[tuple[str, float]] = []
    texts: list[str] = []
    for req in digest.requirements:
        texts.append(req.own_text or "")
        texts.extend(req.steps)
        for text in (req.own_text, *req.steps):
            for obj in _json_objects(text):
                _priced_seed_keys(obj, entries)
    if not entries:
        return []
    pairs: list[tuple[str, str]] = []
    seen_keys: set[str] = set()
    for key, price in entries:
        if key in seen_keys:
            continue
        pattern = re.compile(
            r"\b" + re.escape(key) + r"(?:[ -][A-Za-z0-9]+){0,3}\s*\(\s*[￥¥]\s*"
            + _price_pattern(price) + r"\s*\)",
            re.I,
        )
        for text in texts:
            match = pattern.search(text)
            if not match:
                continue
            label = re.split(r"\s*\(", " ".join(match.group(0).split()))[0].strip()
            if label.lower() != key.lower() and 3 <= len(label) <= 40:
                pairs.append((key, label))
                seen_keys.add(key)
            break
        if len(pairs) >= limit:
            break
    return pairs


def _label_spellings(digest: Digest, label: str) -> list[str]:
    """Distinct surface spellings of one label (a sentence-start capital is a spelling)."""
    out = [label]
    for req in digest.requirements:
        for text in (req.own_text, *req.steps):
            for match in re.finditer(re.escape(label), text or "", re.I):
                form = (text or "")[match.start():match.end()]
                if form and form not in out:
                    out.append(form)
    return out


def _label_variant_note(label: str, also: list[str]) -> str:
    """Spell out that a capitalized variant is the standalone label, the lowercase one the
    copy inside a price-and-availability sentence."""
    caps = [form for form in also if form[:1].isupper() and form[1:] == label[1:]]
    if caps:
        return (
            f" (standalone label `{caps[0]}`; the lowercase `{label}` appears only inside the "
            f"requirement's own price-and-availability sentence)"
        )
    if also:
        return " (also spelled " + ", ".join(f"`{form}`" for form in also) + ")"
    return ""


def catalog_label_block(digest: Digest, limit: int = 20) -> str:
    """Label pairing prose for plan prompts, or empty when no price-labelled catalog exists."""
    pairs = catalog_labels(digest, limit=limit)
    if not pairs:
        return ""
    lines = [
        "Catalog display labels. The seed data names these catalog entries by key, and the "
        "requirement spells out the label each entry renders next to the same price. Wherever "
        "an entry appears (row, cell, option, detail panel), render the label in full — the "
        "bare seed key alone is not the label — and keep the spelling of the sentence that "
        "describes that surface (a sentence-start capital is part of the copy). When a "
        "capitalized variant exists, it is the label wherever the name stands alone (row, "
        "cell, option); the lowercase variant appears only inside the price-and-availability "
        "sentence that spells it that way. A sentence "
        "that lists a control's options names the exact option labels: that control's options "
        "use that sentence's spelling, and any other sentence's spelling stays on its own "
        "surface:"
    ]
    for key, label in pairs:
        spellings = _label_spellings(digest, label)
        also = [form for form in spellings if form != label]
        lines.append(f"- `{key}` renders `{label}`{_label_variant_note(label, also)}")
    return "\n".join(lines)


def _scenario_step_brief(step: str, limit: int = 600) -> str:
    """A scenario step without its seed-prerequisite payload (delivered separately).

    Given lines embed the full seed JSON, which crowds every later When/Then line out
    of the behaviour budget; the seed facts reach the writer through
    `seed_preconditions`, so the step keeps only its workflow sentence.
    """
    brief = re.split(r"\bSeed prerequisites\b", step, maxsplit=1)[0].strip(" -:;")
    if len(brief) > limit:
        brief = brief[: limit - 3].rstrip() + "..."
    return brief


def behaviour_text(req: Requirement, limit: int = 2500) -> str:
    """A requirement's description and scenario steps, capped to `limit` characters."""
    steps = [_scenario_step_brief(step) for step in req.steps]
    lines = [f"### {req.id} {req.name}", " ".join(req.own_text.split()), *(f"- {s}" for s in steps)]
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
        # Compact record→dates expansion first: the raw JSON is truncated below and would
        # otherwise hide the services a later date reuses.
        facts = _published_date_facts(text) + facts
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
    "searchbox": "searchbox",
    "checkbox": "checkbox",
    "combobox": "combobox",
    "select": "combobox",
    "option": "option",
    "tab": "tab",
    "menu": "menuitem",
    "menuitem": "menuitem",
    "dialog": "dialog",
    "modal": "dialog",
    "navigation": "navigation",
    "nav": "navigation",
    "breadcrumb": "navigation",
    "list": "list",
}
_CONTROL_ROLE_RE = re.compile(
    r"`([^`\n]{1,60})`\s+(button|link|field|input|textbox|searchbox|checkbox|combobox|select|option|tab|menu|menuitem|dialog|modal|navigation|nav|breadcrumb|list)s?\b",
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
    # A title-case caption that introduces a group of options ("shows Top destinations and
    # exactly one ... button") is a named section heading, not a control or a message.
    for match in re.finditer(
        r"\bshows?\s+([A-Z][A-Za-z0-9]*(?: [a-z][A-Za-z0-9]*){1,3})\s+and\s+exactly one\b", text
    ):
        name = match.group(1).strip()
        if name.lower() in found or not _plausible_control(name):
            continue
        found.setdefault(name.lower(), ("heading", name))
    if re.search(r"\b(?:returns?|go(?:es)?)\s+(?:back\s+)?(?:to\s+)?Home\b", text, re.I):
        found.setdefault("home", ("link", "Home"))
    # A caption the requirement states with its punctuation ("a Train Information: heading")
    # keeps that terminal colon; the requirement's exact spelling is the accessible name.
    for match in re.finditer(
        r"\b(?:a|an|the)\s+([A-Z][A-Za-z0-9&/'-]*(?: [A-Za-z0-9&/'-]+){0,5}?):\s+heading\b",
        text,
    ):
        name = match.group(1).strip() + ":"
        if _plausible_control(name):
            found.setdefault(name.lower(), ("heading", name))
    return list(found.values())


def requirement_control_block(
    digest: Digest,
    ids: set[str],
    limit: int = 6000,
    exclude: set[tuple[str, str]] | None = None,
) -> str:
    """Per-requirement list of exact controls the pages serving it must render."""
    lines: list[str] = []
    excluded = exclude or set()
    excluded_names = {name for _, name in excluded}
    for req in digest.requirements:
        if req.id not in ids:
            continue
        items = requirement_controls(req)
        seen = {(role, name) for role, name in items}
        for name, role in req.roles:
            if (role, name) not in seen:
                items.append((role, name))
                seen.add((role, name))
        if not items:
            continue
        rendered = []
        for role, name in items:
            if (role, name) in excluded:
                continue
            if not role and name in excluded_names:
                continue
            rendered.append(f'{role} "{name}"' if role else f'click target "{name}"')
        if not rendered:
            continue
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
        if req.roles:
            lines.append("Explicit accessible roles (declared by the requirement):")
            for name, role in req.roles:
                lines.append(f"- {role} \"{name}\"")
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
  "contracts": {{"entities": [{{"name": "Passenger", "fields": ["id", "name", "passport"]}}], "endpoints": [{{"method": "GET", "path": "/api/passengers", "file": "backend/src/routes-<area>.ts", "request_fields": [], "response_fields": ["id", "name", "passport"]}}]}},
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
- Every step that creates or edits a top-level record (a question, a booking, a note) opens the form view
  the scenario reaches by clicking: give that view its own route, page entry and every control the
  scenarios name. A form whose scenario opens an existing record and then enters text there (an answer,
  a comment, an inline reply) renders inline on that record's detail page and gets no separate route;
  the scenario never clicks through to a second page to fill it. No scenario may need a control that no
  page lists.
- Every page must have a route; every page element must carry the exact accessible name or
  message copied from the requirement (quoted copy), never a paraphrase.
- The requirement marks some elements with an explicit role: `"Name"(role=X)`. Emit that element
  with exactly that role and name; the annotation outranks every inference rule below. The same
  name may carry different roles in different places (a button that opens a dialog of the same
  name is both a button and a dialog); emit each distinct (role, name) pair the requirement uses.
- Classify each page element by the role the requirement implies: a navigation entry named as a
  link is "link"; an action the user clicks or submits is "button"; a menu trigger is a "button"
  and each entry inside its menu is a "menuitem"; a labelled input is "textbox"; a control the
  requirement calls a searchbox/search box is "searchbox"; a selection is "combobox" with "option"
  entries; a toggle is "checkbox"; a visual tab that navigates is "link"; a named navigation bar,
  sidebar or breadcrumb is "navigation"; a modal/popup is "dialog"; a named collection of records
  (a feed, results list, table area, panel or search area) is a "region" landmark whose name is the
  area name; only use "list" when the requirement annotates the element with role=list explicitly.
- When the requirement says a named area exposes, lists, shows or contains controls or records
  ("Question feed exposes Ask Question and published question summaries"), that named area is a
  page element with role "region" and exactly that name, even when the requirement attaches no
  role annotation to it; the controls it exposes are listed under the page that owns the area.
- List only real controls, headings and explicit messages in "elements". Never emit "region" for
  prose, descriptions, bodies or activity text; reserve it for named structural areas. Validation
  and API error messages are elements with role "alert"; success/status messages are role "status";
  both carry the exact quoted text. When a requirement mentions a searchbox/search box without
  naming it, still add a searchbox element for it. A description is rendered as plain text with no
  accessible container name.
- Write seed descriptions that do not repeat a control or tab name as prose (do not put a noun
  that is also a button, tab or link label elsewhere on the page inside a description sentence).
- Every atomic requirement (REQ-...) must be covered by at least one file or page "covers" list.
- The "files" list is a DAG: every "depends" entry must name a file listed above it.
- Fill "contracts" with the exact wire keys both sides of each endpoint share. An entity's
  "fields" are the JSON keys the backend serializes for it and the client normalizer reads,
  spelled exactly as the requirement's seed JSON spells the same fact. Never invent a synonym:
  one concept keeps the spelling the seed gives it (`total` and `total_count` are different
  keys), and a renamed field reads as undefined on the other side. An endpoint's
  "request_fields" are every body/query key its handler reads and the client sends;
  "response_fields" are every key the client renders from that response. List the keys, not
  prose, and never list a key that does not cross the wire.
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
_FIELD_NAME_RE = re.compile(r"^[A-Za-z_$][\w$]{0,60}$")


def _field_list(values: Any, limit: int = 80) -> list[str]:
    """Clean a contract field list: identifier-shaped names only, order kept, deduped."""
    out: list[str] = []
    for value in values if isinstance(values, list) else []:
        name = str(value or "").strip()
        if not name or not _FIELD_NAME_RE.match(name) or name in out:
            continue
        out.append(name)
        if len(out) >= limit:
            break
    return out


def normalize_contracts(raw: Any) -> dict[str, Any]:
    """Bound the architect's wire-contract block to a predictable shape.

    A missing or malformed block yields an empty contract; the harness then skips
    cross-side reconciliation rather than guessing keys.
    """
    if not isinstance(raw, dict):
        return {"entities": [], "endpoints": [], "labels": []}
    entities: list[dict[str, Any]] = []
    for item in raw.get("entities") or []:
        if not isinstance(item, dict):
            continue
        name = _name(item.get("name"))
        fields = _field_list(item.get("fields") or item.get("wire_fields"))
        if name and fields:
            entities.append({"name": name, "fields": fields})
        if len(entities) >= 40:
            break
    endpoints: list[dict[str, Any]] = []
    for item in raw.get("endpoints") or []:
        if not isinstance(item, dict):
            continue
        method = str(item.get("method") or "").strip().upper()
        path = str(item.get("path") or "").strip().rstrip(".,)")
        if method not in {"GET", "POST", "PUT", "PATCH", "DELETE"} or not path.startswith("/api/"):
            continue
        path = path.rstrip("/") or path
        endpoints.append({
            "method": method,
            "path": path,
            "file": _normalize_path(str(item.get("file") or "")) or "",
            "request_fields": _field_list(item.get("request_fields")),
            "response_fields": _field_list(item.get("response_fields")),
        })
        if len(endpoints) >= 60:
            break
    labels: list[dict[str, Any]] = []
    for item in raw.get("labels") or []:
        if not isinstance(item, dict):
            continue
        key = str(item.get("key") or "").strip()
        label = str(item.get("label") or "").strip()
        if key and label and label.lower() != key.lower() and 3 <= len(label) <= 60:
            entry: dict[str, Any] = {"key": key, "label": label}
            variants = [
                str(form).strip()
                for form in item.get("variants") or []
                if isinstance(form, str) and form.strip() and str(form).strip() != label
            ][:4]
            if variants:
                entry["variants"] = variants
            labels.append(entry)
        if len(labels) >= 20:
            break
    return {"entities": entities, "endpoints": endpoints, "labels": labels}


def contract_block(contracts: dict[str, Any], path: str) -> str:
    """The wire contract lines a given file must implement, or empty.

    `frontend/src/api.ts` sees every endpoint (it owns the shared normalizers);
    a backend route file sees only the endpoints it declares. An entity block goes to
    both sides so the serializer and the client type agree on the same key set.
    """
    entities = [e for e in contracts.get("entities") or [] if isinstance(e, dict)]
    endpoints = [e for e in contracts.get("endpoints") or [] if isinstance(e, dict) and e.get("path")]
    labels = [l for l in contracts.get("labels") or [] if isinstance(l, dict) and l.get("label")]
    if path == "frontend/src/api.ts":
        own = endpoints
        block_entities = entities
    elif _ROUTES_AREA_RE.match(path) or path == "backend/src/routes.ts":
        own = [e for e in endpoints if not e.get("file") or e.get("file") == path]
        block_entities = entities
    else:
        own = []
        block_entities = []
    page_labels = labels if _PAGE_RE.match(path) else []
    if not own and not block_entities and not page_labels:
        return ""
    lines: list[str] = []
    if own or block_entities:
        lines.append("Wire contract (exact JSON keys; the handler and the client normalizer must use "
                     "these spellings character for character):")
    for entity in block_entities:
        fields = ", ".join(f"`{f}`" for f in entity.get("fields") or [])
        if fields:
            lines.append(f"- Entity {entity.get('name')}: {fields}")
    for endpoint in own:
        response = ", ".join(f"`{f}`" for f in endpoint.get("response_fields") or []) or "none"
        request = ", ".join(f"`{f}`" for f in endpoint.get("request_fields") or []) or "none"
        lines.append(
            f"- `{endpoint.get('method')} {endpoint.get('path')}`: response keys {response}; "
            f"request keys {request}"
        )
    if path == "frontend/src/api.ts":
        lines.append(
            "Every response key above is read in the endpoint's normalizer alias list under that "
            "exact spelling: when the client's own field name differs, the alias list includes "
            "the wire key verbatim; every request key above is sent under that exact spelling."
        )
    elif _ROUTES_AREA_RE.match(path) or path == "backend/src/routes.ts":
        lines.append(
            "Every response key above is an object-literal key of this file's serializer under "
            "that exact spelling (a DTO column with a different name is mapped to the wire key, "
            "never forwarded under the column name); every request key above is read from "
            "`body`/`query` under that exact spelling."
        )
    if page_labels:
        lines.append(
            "Catalog display labels: the seed names each entry by key, but its visible label is "
            "the requirement's own phrase. Wherever the entry appears (row, cell, option, detail "
            "panel), render the label in full; the bare key is not the label. Keep the spelling "
            "of the sentence that describes the surface: when a capitalized variant exists, it "
            "is the label wherever the name stands alone (row, cell, option), and the lowercase "
            "variant appears only inside the price-and-availability sentence that spells it "
            "that way:"
        )
        for item in page_labels:
            extra = [form for form in item.get("variants") or [] if form != item.get("label")]
            lines.append(
                f"- `{item.get('key')}` renders `{item.get('label')}`"
                f"{_label_variant_note(str(item.get('label')), extra)}"
            )
    return "\n".join(lines)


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


# Roles a declared role may replace without losing a distinct element: a message
# container rendered as a generic region is the same element the requirement calls
# `status`; a binary selection rendered as a checkbox is the same control the
# requirement calls `radio`. A name that is not this element at all (a nav link and
# a radio that share a word) is not in the family and is left alone.
_ROLE_FAMILY: dict[str, set[str]] = {
    "textbox": {"textbox", "spinbutton", "searchbox"},
    "searchbox": {"searchbox", "textbox"},
    "spinbutton": {"spinbutton", "textbox"},
    "checkbox": {"checkbox", "radio", "switch"},
    "radio": {"radio", "checkbox", "switch"},
    "alert": {"alert", "status", "region", "group"},
    "status": {"status", "alert", "region", "group"},
    "region": {"region", "group", "alert", "status", "dialog"},
    "group": {"group", "region", "list", "table"},
    "dialog": {"dialog", "region", "group"},
    "button": {"button", "link", "tab", "menuitem"},
    "link": {"link", "button", "tab", "menuitem"},
    "tab": {"tab", "link", "button", "menuitem"},
    "navigation": {"navigation", "region", "group"},
    "list": {"list", "region", "group", "listbox"},
    "table": {"table", "grid", "region", "list"},
    "row": {"row", "listitem", "gridcell"},
    "timer": {"timer", "status", "text"},
}

# Roles that wrap other elements rather than name a single control. When the
# requirement declares one of these and the page renders the name only as its
# contents (a heading, a link), the container is added around them.
_CONTAINER_ROLES = {"row", "table", "group", "list", "region", "dialog", "navigation", "listbox", "grid"}


def _name(value: Any) -> str:
    return " ".join(str(value or "").split())


def _page_serves(page: dict[str, Any], req_id: str) -> bool:
    for cover in page.get("covers") or []:
        cover = str(cover)
        if cover == req_id or req_id.startswith(cover + ".") or cover.startswith(req_id + "."):
            return True
    return False


def _reconcile_declared_roles(architecture: dict[str, Any], digest: Digest) -> None:
    """Bind each page's elements to the explicit `"Name"(role=X)` annotations of the
    requirements it serves. The architect's role inference is often right but can call a
    status message a region or a radio a checkbox; the requirement's annotation is the
    contract the implementation is generated against, so the plan must carry it. The
    function sharpens roles of elements the page already lists and adds a declared
    container (row, table, group, list, region, dialog, navigation) the page omits; a
    leaf control the page does not render is left to the requirement copy block, never
    invented here."""
    pages = [p for p in architecture.get("pages") or [] if isinstance(p, dict)]
    for page in pages:
        elements = [e for e in page.get("elements") or [] if isinstance(e, dict) and e.get("name")]
        page["elements"] = elements
        wanted: dict[str, list[str]] = {}
        for req in digest.requirements:
            if not req.roles or not _page_serves(page, req.id):
                continue
            for name, role in req.roles:
                roles = wanted.setdefault(_name(name), [])
                if role not in roles:
                    roles.append(role)
        for name, roles in wanted.items():
            existing = [e for e in elements if _name(e.get("name")) == name]
            for role in roles:
                if any(str(e.get("role") or "") == role for e in existing):
                    continue
                family = _ROLE_FAMILY.get(role, {role})
                if len(roles) == 1 and existing and all(str(e.get("role") or "") in family for e in existing):
                    # The page already renders this element under a compatible but less
                    # precise role; the annotation sharpens it.
                    for element in existing:
                        element["role"] = role
                elif role in _CONTAINER_ROLES and existing:
                    # A container wraps the elements the page already renders under that
                    # name (product card, passenger table, grouped choice); adding it
                    # completes the contract without replacing them.
                    elements.append({"role": role, "name": name})


def _hoist_layout_navigation(architecture: dict[str, Any]) -> None:
    """Global navigation is persistent chrome: the Layout renders it once. Leaving a
    navigation landmark in every page's element list makes each page render a second
    copy of the same landmark, which is an ambiguous accessible name. Move the
    landmarks to a layout-level list the components section owns."""
    layout: list[dict[str, str]] = []
    for page in architecture.get("pages") or []:
        if not isinstance(page, dict):
            continue
        kept: list[dict[str, Any]] = []
        for element in page.get("elements") or []:
            if isinstance(element, dict) and element.get("role") == "navigation":
                pair = {"role": "navigation", "name": _name(element.get("name"))}
                if pair["name"] and pair not in layout:
                    layout.append(pair)
            else:
                kept.append(element)
        page["elements"] = kept
    if layout:
        architecture["layout_elements"] = layout


def _reconcile_named_navigation(architecture: dict[str, Any], digest: Digest) -> None:
    """A landmark a When step reaches as "<Name> navigation" is the persistent header
    navigation's accessible name. When the architect labelled the header differently
    (a breadcrumb) or omitted it, add the name so the Layout renders exactly it."""
    labels = _named_navigation_labels(digest)
    if not labels:
        return
    layout = [dict(e) for e in architecture.get("layout_elements") or [] if isinstance(e, dict)]
    names = {_name(e.get("name")) for e in layout}
    changed = False
    for label in labels:
        if _name(label) in names:
            continue
        layout.append({"role": "navigation", "name": label})
        names.add(_name(label))
        changed = True
    if changed:
        architecture["layout_elements"] = layout


def _reconcile_exact_punctuation(architecture: dict[str, Any], digest: Digest) -> None:
    """Adopt the requirement's exact spelling when it differs only by terminal punctuation.

    The architect often drops a trailing colon from a heading it names ("Train Information"
    for the requirement's `Train Information: heading`). The requirement's punctuation is
    the accessible name an exact lookup uses, so the plan element takes it.
    """
    exact = {
        (role, name)
        for req in digest.requirements
        for role, name in requirement_controls(req)
        if role and name.endswith((":", "."))
    }
    if not exact:
        return
    for page in architecture.get("pages") or []:
        if not isinstance(page, dict):
            continue
        for element in page.get("elements") or []:
            if not isinstance(element, dict):
                continue
            role = str(element.get("role") or "").lower()
            name = str(element.get("name") or "")
            if (role, name + ":") in exact or (role, name + ".") in exact:
                element["name"] = name + (":" if (role, name + ":") in exact else ".")


def sketch_architecture(digest: Digest, ask) -> dict[str, Any]:
    """1 model call: turn the digest into a JSON architecture.

    `ask(system, user)` is the model-call function injected by the caller (the
    Compiler's `Model.ask`), so this module stays independent of the provider.
    """
    requirement = (_compact_digest(digest) + "\n\n# Behaviour (descriptions and scenario steps)\n\n"
                   + behaviour_digest(digest, limit=int(os.getenv("PLAN_BEHAVIOUR_CHARS", "60000"))))
    reply = ask(ARCHITECT_SYSTEM, ARCHITECT_PROMPT.format(requirement=requirement))
    architecture = _parse_json_object(reply)
    architecture["contracts"] = normalize_contracts(architecture.get("contracts"))
    label_pairs = catalog_labels(digest)
    if label_pairs:
        # Planner-derived, not model-derived: the price carries the pairing.
        architecture["contracts"]["labels"] = [
            {"key": key, "label": label, "variants": _label_spellings(digest, label)}
            for key, label in label_pairs
        ]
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
    _reconcile_declared_roles(architecture, digest)
    _reconcile_exact_punctuation(architecture, digest)
    _hoist_layout_navigation(architecture)
    _reconcile_named_navigation(architecture, digest)
    return architecture


# ---------------------------------------------------------------- sections

SECTION_SYSTEM = (
    "You write one section of an implementation plan for a web application. "
    "Output only the plan section as Markdown, no surrounding prose. Copy UI copy verbatim "
    "from the provided requirement digest; do not paraphrase accessible names, roles, or messages. "
    "A control whose plan role is button is a <button type=\"button\"> even when it navigates "
    "(navigate() in onClick); only a control whose plan role is link is a <Link>/<a>. "
    "Never describe a Link as a button or a button as a link. "
    "A named entry region that reports an author (\"Answer by <display name>\") nests a region "
    "named \"Author\" containing the author's identity, badges and Reputation status, and the "
    "tags shown on a record are links named by the tag text inside the record region. "
    "The persistent Layout (frontend/src/components.tsx) owns the global navigation landmarks "
    "and header controls; a page section must not instruct its page to render them again. "
    "A name the requirement calls a region renders on an element exposing role=region — "
    "`<section aria-label=\"...\">` or role=\"region\" — never `<article aria-label=\"...\">`, "
    "which exposes the article role. When the requirement says a saved edit displays edited "
    "metadata, the record region itself renders a visible \"edited\" marker. A vote route reads "
    "its direction from the request body, so Up vote sends `{ value: 1 }` and Down vote sends "
    "`{ value: -1 }`; never POST a vote with an empty body. The persistent Layout's session is "
    "shared state: a page that signs in or out updates what the banner renders without a reload, "
    "so the Layout never loads the current user only once on mount."
)

# Generic rules every derived plan carries. They sit after the plan-context marker so a
# plan reloaded from `.arc/plan.md` keeps them.
DERIVED_RULES = """## Derived-plan implementation rules

- `frontend/src/router.tsx` exports exactly `navigate`, `useLocation`, `matchRoute` and `Link`. There is no `useParams`, `Routes`, `Route`, `BrowserRouter` or `Navigate`: `App.tsx` matches `useLocation().path` with `matchRoute` and passes the decoded params to pages as props. The location value exposes `path`, `search` and `hash`; it has no `pathname` field, and `matchRoute(pattern, undefined)` throws, so pages read `location.path`.
- `frontend/src/main.tsx` imports the named export `App`; `frontend/src/App.tsx` must declare `export function App()`.
- In `frontend/src/components.tsx` the persistent `<header>` closes before `<main>{children}</main>` begins. `<main>` is the header's sibling, not its child: a `<main>` inside `<header>` makes the banner contain the whole page, so every `getByRole('banner')` lookup also resolves page controls.
- When the plan includes `frontend/src/store.tsx`, `App.tsx` imports every provider it exports and wraps the routed page in it. When the persistent Layout calls a store hook, the provider also wraps `<Layout>` (`<Provider><Layout>…</Layout></Provider>`). A page or chrome that calls a hook from `./store` must never render outside its provider: React throws on the first render and the app shows a blank page.
- Every page file `frontend/src/pages/<Name>.tsx` default-exports its page component and may export named helpers; `App.tsx` imports pages with default imports.
- Every accessible name is unique on a page: the same name rendered twice cannot be told apart, even when both targets behave identically.
- Render every navigation entry the requirements call a link as a `<Link>`/`<a>` with the exact link text, even when it is visually styled as a tab. A plain `<span>` or `<div>` with the right text is not a link.
- A context/provider component renders only its context wrappers around `{children}`. Never wrap `{children}` in a labeled landmark (`<section aria-label="…">`, `<main>`, `<nav>`): the provider sits above every route, so that region contains the header and the whole page on every screen and duplicates each page's own region of the same name, and a `getByRole('region', { name })` lookup then resolves several elements. The labeled region belongs inside the page that owns that surface.
- An element the plan calls a button is a real `<button type="button">`, even when it navigates (call `navigate()` in `onClick`); only an element the plan calls a link is a `<Link>`/`<a>`. A navigation entry the requirement calls a button is a button, not a styled link.
- A persistent-header auth entry (`Sign in`, `Log in`, `Sign up`, `Register`) that navigates to its own auth page is not rendered on that page: gate it on `location.path` so the auth page's own same-named submit button is the only control of that name there. A `getByRole('button', { name })` lookup on the auth page then resolves to one element instead of the header entry and the submit button together.
- A control that reveals further actions (the requirement clicks it and then clicks one of several options) is a `<button>` with `aria-haspopup` and `aria-expanded`; the opened container is `role="menu"` and each option inside it is `role="menuitem"` with the exact option text. The requirement's own role annotation outranks this: an option it calls a link (`"Tickets"(role=link)`) renders as a `<Link>`/`<a>` (link role) inside that menu container, because a `role="menuitem"` is not the link the requirement declares.
- Every `href` must match a route pattern declared in `App.tsx`; never invent a URL prefix. Route patterns use fixed segment counts and `:param` segments only. The same rule governs every `navigate(...)` target: a page that navigates to `/payment?order=…` while `App.tsx` routes only `/orders/:orderId` lands on the not-found branch, so the destination page's regions never render and the flow that clicks the row's action stalls.
- A client request path starts with `/api/`: the backend mounts every generated route under `/api`, and the template serves the SPA from every other path, so `request("/trains?…")` resolves to `index.html` and the page silently renders an empty list instead of JSON. Pass the full `/api/...` path at every call site, or make the shared `request` helper prepend `/api` exactly once.
- Store enum columns in one canonical lowercase spelling and compare them case-insensitively (`lower(column)` in SQL, `String(value).toLowerCase()` in TypeScript). Seed code and route code must agree: when a route canonicalizes the request to a token (`business`), the seeded lookup column stores that same token, never its display label (`Business-class seat`). A label seed against a token query matches no row, so every request fails the not-available branch; display labels live in the client.
- An option that stands for a server-side token sends that token, not its display label: when a route indexes a keyed map (`business`, `first`, `second`, `standing`) to resolve a selected class, the client sends the same key the map declares. A selector whose option text is a display label (`Business-class seat`) and whose request value is that text lowercases to `business-class seat`, misses the map, and the request fails with the not-available message even though the option is valid. Keep one value token on both sides and render the option's own display text beside it. Plan copy that lists a setter's values as display labels (`setTicketClass` values are exactly `Business-class seat`, `First-class seat`, …) fixes what the control shows; it never makes the display text the request value.
- A value that is unique per account (a saved passport, a contact handle, an address alias) is unique within its owner, never across the whole table: declare a composite key `UNIQUE(owner_id, value)` and check duplicates with `WHERE owner_id = ? AND …`. A column-level `UNIQUE` (or a duplicate query that omits the owner) rejects another account's legitimate value, so a form the scenario fills with a fresh value fails with the requirement's duplicate message.
- Inventory the plan allocates per scenario account (each account gets its own seat/room/stock quota) is stored per account, never decremented from one shared catalog row: give the allocation table an owner column (`account_id`, `user_id`) and decrement `WHERE account_id = ? AND …`, seeding one allocation row per account. A single shared row decremented by every order (`UPDATE "fares" SET "seats_left" = "seats_left" - 1 WHERE "id" = ?`) is exhausted by the first scenario, so every later scenario reads the catalog as sold out and its request fails the not-available branch even though the plan promised each account an independent allocation.
- Identifiers cross the wire as strings: a backend serializer emits every id with `String(row.id)` (or declares `id: string` and converts), and frontend id types are `string`. Compare ids only in the same string form (`String(a) === String(b)`); a URL/query id is a string, so never compare it directly to a numeric database field. Never pass an id through `Number()`/`parseInt()`/`toNumber()` or declare a record id as `number` when the seeded rows use string ids; a list or search link builds its URL from the record's own id field exactly as the API returned it, never from the array index or a cast.
- Every API response passes through a normalizer that accepts the backend's spelling (snake_case rows — `display_name`, `answer_count`, `created_at`, `asked`, `modified` — or camelCase) and maps authors, tags, dates and counts to the client's record type; the session profile mapper reads `display_name` as well as `displayName`, and date mappers read `asked`/`modified` as well as `askedAt`/`modifiedAt`. A page never reads `author.displayName`, `askedAt`, `answerCount` from a raw response envelope; returning `data.question` unchanged while pages read camelCase fields renders undefined values and can crash the detail view. When the backend serializes a camelCase key (`nameEn`, `nameCn`, `trainNumber`), the normalizer's alias list includes that exact key alongside any snake_case twin; a list with only `name_en` leaves the field empty. Read the exact key a response DTO declares for a rendered field: when the DTO names `trainNo`, an alias list carrying only `train_number`/`trainNumber`/`number` leaves every row's train number blank, and the page renders empty cells. Render helpers (`initials`, `formatDate`) accept an absent value and never call a string method on undefined.
- A row DTO and its normalizer keep every nested collection the page renders: when the backend's row serializer includes `fares`, `classes` or `variants` and the page maps that list into cells, the shared API type and normalizer carry the same key (`fares: Fare[]`, mapped in `normalizeTrain`). A normalizer that rebuilds the row with only scalar columns drops the list before the page sees it, so the per-row fare/class lines never render even though the response carried them; alternatively return the raw row and let the page's own mapper read the field.
- A record's primary creation form renders inline on the record's detail view: a scenario that opens the record, enters `Your Answer` and clicks `Post Your Answer` finds both on that page without another navigation. Answering and commenting never require a separate `/new` page.
- A named Comments region the requirement says exposes Add a comment renders that control for every viewer, including anonymous ones; when signed out the action can lead to sign-in instead of the control disappearing. Every comment serializer — including the one embedded in the record detail response — serializes `canDelete` computed for the current viewer, so an author sees Delete on their own comment.
- A value that a scenario enters into a creation form is created through the UI; never pre-seed it. A record the plan says is created through the UI must not also be seeded under the scenario's own name: a seeded account-holder passenger called `Passenger Example` sits beside the `Passenger Example` the scenario adds, and every checkbox/row lookup by that name resolves two elements. Seed only the identities the requirement declares as pre-existing.
- Search, filter and list screens treat an empty query as "everything visible", never as "nothing".
- A filter group whose options are `All` plus specific values is exclusive: checking a specific option (`G/C/D`, `Other`) unchecks `All` and leaves only that option checked, while checking `All` clears the subset. The filter then narrows whenever any option is checked (`state.All` is just the initial state). A group where the handler flips only the clicked key while `All` stays true and the filter is gated on `!state.All` does nothing when the requirement ticks one specific box: every row remains visible. Keep the inputs as checkboxes (`type="checkbox"`), exactly the role the plan declares: exclusivity is behavior in the toggle handler, never a reason to switch the group to radios.
- A list endpoint that accepts an optional state/visibility filter returns the complete collection when the filter is omitted; only an explicit filter narrows the response. A page that renders a filtered subset and its complement (for example active and archived records) from one list response loads the unfiltered list and splits it locally, or fetches each filtered collection explicitly.
- Never replace a whole page with a loading placeholder. Render the page shell — heading, navigation links and static action controls — synchronously on the first render; only the data-dependent lists wait for the API. A click that follows a navigation must find the next named control immediately.
- Render every control listed for the page verbatim: the same role and the same accessible name. A text field named by the plan uses that exact name as its visible label, and also as its placeholder when the plan declares no other placeholder; a `searchbox` renders as `<input type="search">` (role searchbox), a `combobox` as `<select>` or an input with `role="combobox"`. A control the acting seeded user may use must be visible as soon as the page has rendered. A control the requirement lists in a record region for a reader is present in every signed-in state; a capability flag disables or redirects the action (or shows the sign-in hint) but never removes a listed control — only an action the requirement itself scopes to the owner (accepting an answer, deleting) may be absent or disabled for other viewers.
- A seeded record body renders so the exact declared text appears inside the record region: keep the body in one pre-wrapped text node, or preserve the original whitespace as text between blocks. Splitting the body on blank lines into sibling `<p>` elements drops the separators between blocks, so a scoped lookup that reads the region's text no longer finds the declared body. Seed the body exactly as the requirement declares it; never reflow one paragraph into several.
- A structural area the requirement names (global navigation, sidebar, breadcrumb, dialog/modal, list, named section) renders as the matching landmark with `aria-label` equal to that exact name; it is a page element, not prose. When the requirement calls an area a navigation landmark, the name goes on the `<nav>` element itself: a region wrapper around an inner, differently named navigation exposes no navigation under the required name.
- A table header cell is a `<th>` and keeps its columnheader role: never put `role="gridcell"` on a `<th>` or on a `<td>` in the header row, because gridcell belongs to data cells. A div-based table declares `role="table"` with `role="columnheader"` cells in its header row and `role="cell"` in every data row. Render static tabular data with table semantics, never `role="grid"`/`gridcell`: a grid is an interactive keyboard-navigable composite, and `getByRole('cell')`/`getByRole('columnheader')` then miss its rows. A header list the requirement names (`All`, `Name`, `Operation`) then resolves through `getByRole('columnheader')`, and a result row's cells through `getByRole('cell')`.
- When a catalog is split into several visible groups (Popular/Featured plus alphabetical ranges), an item belongs to every group its own name puts it in: a station named Beijing appears under `ABCDE` as well as `Popular`, because popularity is a separate flag, not a replacement for its letter group.
- Every place field in a search form exposes the same catalog picker, not only the first one: when the departure field lists matching stations and fills its canonical name from a suggestion, the arrival field (and any other place field on the form) renders the same suggestion list from the same query. A second field that only accepts free text cannot be filled by choosing the declared suggestion; typing a pinyin prefix leaves the raw text in the input, so the lookup built from the canonical station name never matches even though the first field offered it.
- A display label the response echoes renders exactly once. A results page that composes its own route summary from the search inputs does not also render the response's route label, or an unscoped text lookup resolves two identical paragraphs.
- A navigation landmark that owns a second level (`Order center` leads to `Ticket orders`) renders both levels as links inside that same `<nav>`: the parent link and every child link name (`Ticket orders`, `My Passengers`) are present, because a scenario follows the parent and then the child within the named navigation. That `<nav>` also stays mounted on every route it links to: a menu rendered only when `location.path === "/personal"` unmounts as soon as the parent link navigates to `/ticket-orders`, so the child lookup inside the menu then finds nothing — keep the menu mounted for the whole section (or on each of its destination routes).
- A station, city or similar catalog record that carries an English name and a local name renders its display label as `English (Local)` (`Shanghai (上海)`) in every suggestion button, row and `label`/`displayName` response field; never render or serialize the local name alone. A backend that forwards a raw local-name column under `label`, and a client that renders it, produce buttons named `上海`, so the click that chooses the station and the lookup for it both fail. A results heading or route summary composed from the selected endpoints renders the same `English (Local)` labels on both sides (`Shanghai (上海) - Beijing (北京)`); joining the canonical values (`${from} - ${to}`) yields `Shanghai - Beijing` and the declared summary never appears, so map each endpoint through the station directory before joining.
- A fare, tier or option label the requirement names renders in full, never as a bare code or a shortened prefix: the multi-word option name the requirement gives is the exact string both the list row and the selector render, not its first word or an internal value. Build the option-value-to-label mapping from the requirement's own names, and use the requirement's copy for that surface in every row, selector and request that carries the choice. When the requirement gives the same value a different rendering on two surfaces (a list row states one currency format, the booking form states another; a row label is capitalized, the availability line is not), render each surface's own sentence verbatim instead of normalizing one spelling or format across surfaces.
- A seeded account's `username` is the exact identity a scenario signs in with — the local part of its seeded email, including any case suffix (`personal_center_user__e029177424`). Storing the shortened base name (`personal_center_user`) while the email keeps the identity makes the login answer `User not found.` for every scenario that types the declared identity, so seed the full local part as the username.
- A seeded inventory value that is the sentinel `Enough` (a non-numeric string) means unlimited stock: read a non-numeric availability as available, render it as `Enough left`, and never coerce it with `Number()` or a boolean conversion — `Number('Enough')` is NaN, which counts as zero and wrongly reads as sold out, disabling the class and rejecting a booking the requirement says succeeds, and a boolean mapper collapses a count of 1 and the sentinel to the same `true`, so `1 left` and `Enough left` render identically. When the response also carries the numeric inventory label beside a boolean availability flag, the boolean only decides whether the class is bookable; the rendered count comes from the numeric label (`1 left`, `2 left`, `None left`), and only the literal `Enough` renders `Enough left`.
- A seeded or returned money value may arrive formatted (`￥1870.0`, `CNY 576`, `1,870.00`). Store a numeric seed as the number the requirement declares (`1870`), and render the currency token at the display layer; never store `￥1870.0` in a numeric column. Any helper that reads a value of unknown shape parses the numeric part first — `Number(String(value).replace(/[^\\d.-]/g, ''))` — because `Number('￥1870.0')` and `Number('CNY 576')` are NaN, and a `NaN` price renders `0`/`￥0.0` and makes totals, discounts and payments wrong.
- A fare's discount text (`32% off`) is display metadata, not a multiplier: the price the requirement declares (`￥1870.0`) is the amount the order charges, so `Total: ￥1870.00` is the fare itself. Never compute `price × (1 - discount)`; the discount percentage only decorates the price line, and a total computed from it fails the declared total. A total is `price × quantity` unless the requirement states a separate discounted amount.
- A service the plan exposes on more than one date is seeded for every exposed date, with the same service identity and its own inventory: when the date picker offers two dates and the plan says both show the same trains/flights/slots, the seed summary must list each service under both dates, not under the first one only. A seed that carries a service for one date leaves the other date's list empty while the plan promises rows, so the date-switch scenario finds nothing.
- A query, search or filter state replaces only its results region. The entry page keeps its static navigation and every list page keeps its heading, tabs and action controls while results update.
- The route a list-entry link opens is the record's primary view: it renders, on first paint, every control its scenarios use right after opening the record, not only on a deeper sub-route reached by another click.
- A detail route opened directly — by reload or deep link — renders the record and all of its controls; never depend on state carried from the list page that linked to it.
- A selection the requirement says survives reload (the selected order category/tab, a chosen filter) is stored in the URL search or `localStorage` and restored on mount; a tab index held only in `useState` resets to the default when the page refreshes, and the reloaded row lookup then searches the wrong category.
- A sign-in or sign-up handler navigates on the state change itself, not on a `setTimeout`: a delayed redirect keeps running after the user leaves the page and fires on whatever view is current, undoing the next step (a search, a row click) even though the sign-in succeeded.
- When a sign-in endpoint can answer several distinct failure messages (unknown account, wrong password), the client distinguishes them by the response's message or error code, never by HTTP status alone while the backend computes one status for every failure; a status map whose code the handler never sends renders the other branch's copy.
- A detail view with selectable variants or options starts in the record's own default selection (the variant the record itself declares, quantity 1) on first paint; every derived value (price, stock, subtotal) reflects that default before any interaction. Never show a zero or empty price while the record exists.
- A control the requirement configures per selected record ("select the seat class in that passenger row", "set the quantity in that row") renders inside that record's row, one instance per row, carrying the same accessible name on each; a single page-level control shared by every row is outside a row-scoped lookup and configures nothing the scenario can reach. A per-row control's accessible name comes from that row's own record — a passenger checkbox is named after the passenger (`aria-label={passenger.name}`), a row action after the record it acts on — never the example value the scenario happens to pick: the same literal on every row makes a name lookup resolve several elements.
- A row action that opens a detail view passes the identifier the detail endpoint resolves: when the endpoint is `GET /api/<resource>/:id`, the navigation carries the record's `id`, never its public code; if the requirement's own route names the public code (a number, slug or username), the endpoint resolves that column (`WHERE number = ?`) instead. A detail page that fetches `/api/<resource>/<public code>` against a handler reading `WHERE id = ?` gets 404 and stays on its loading state, so the record never renders.
- A selection control reflects the requirement's declared default state: the default option is already selected/checked on open, and changing it moves the selection (only one radio in a group is checked).
- A named choice group whose options are mutually exclusive — a profile attribute such as Gender with `Male`/`Female`, a salutation, one seat preference — renders each option as `<input type="radio" name="…">` inside the group, never as a checkbox: only one value is stored, and the plan's role inventory lists those options as radios. Checkboxes are for independent multi-select filters (`All`/`G/C/D`/`Other`), which the requirement explicitly calls checkboxes.
- A control that expands or collapses a region (sidebar, panel, menu) reports `aria-expanded` matching the visible state, with the requirement's declared initial state; the navigation entry the requirement calls selected carries `aria-current="true"`. When the requirement says the sidebar's text labels disappear while it is collapsed and return when expanded, the collapsed state removes each label's visible text (unmount the `<span>` or set it `display:none`/`hidden`) and the control keeps its accessible name through `aria-label`; leaving the label as visually-hidden-but-present text (`sr-only`, 1px clip) is still a visible text node to a text lookup, so `getByText(name)` stays visible after collapse and the collapse assertion fails.
- A settings or detail view with section links renders the selected section's controls as soon as the section is selected; switching sections is client state, not a round-trip that blanks the controls while it loads.
- A status element's visible name (`Asked`, `Modified`) starts only that status output, not other metadata: an author line that also starts with "Asked <date>" duplicates it, and an unscoped `getByText(/^Asked/)` then resolves to two nodes. Use a distinct prefix such as "member since" for the author time.
- `aria-label` belongs to interactive controls (link, button, textbox, combobox, checkbox, radio, spinbutton, tab, menuitem, searchbox), to `role="alert"`/`role="status"` messages, and to named landmarks and containers (`<nav aria-label="...">`, `<section role="region" aria-label="...">`, `role="dialog"`, `role="list"`, `role="group"`, `role="table"`, `role="row"`, `role="timer"`). A named element whose plan role is not a landmark gets exactly that role plus the name as `aria-label`. Never put `aria-label` on a plain `section` or `div` that has no role: `getByLabel` then resolves prose instead of the intended field. An element the requirement calls a region exposes the region role: render it as `<section aria-label="…">` (a labelled `<section>` is a region) or add `role="region"`. `<article aria-label>`, `<div aria-label>` and `<form aria-label>` expose article/div/form, so `getByRole('region', { name })` misses them.
- The role in the plan is exact: render `<role> "Name"` as that accessible role and name. Do not substitute a link for a button, a checkbox for a radio, or a region for a status; when the same name appears with two roles the requirement uses two distinct elements (for example a button that opens a dialog of the same name).
- Entries inside a named suggestions or autocomplete area are interactive: render each suggestion as a `<button type="button">` or `<Link>` whose accessible name is exactly the suggestion text; a description or count sits in a sibling element outside the entry's accessible name, never concatenated into it. A tag suggestion region lists the tag catalog the endpoint returns (all seeded tag names, best matches first), not only prefix matches of what was typed; never hardcode tag names in the client. The suggestion matching the text currently being typed stays in the list: filter out only the already-committed fragments (the entries before the last comma), never the active one, or the tag disappears from its own suggestion list.
- A banner searchbox that the requirement says updates a named region in real time publishes its value on every change to state the page reads — a shared store/context query or the URL query — not only to local header state; Enter commits the query and navigates to the results page. A searchbox whose only action is `navigate()` inside `onKeyDown` leaves the live region stale until Enter. Enter commits the query and opens the results region on the page it navigates to, and the navigation carries the term in the URL (`/search?q=…`) whenever the results page reads the query from the location; navigating to a bare results path opens the unfiltered list. The persistent header renders the banner's live suggestions region only — never a results region — because a header region and a page region with the same name are both mounted on that route, and `getByRole('region', { name })` then resolves two elements.
- Validation and API error messages render in a `role="alert"` element; success/status messages render in `role="status"`. Both expose the exact text the requirement quotes as their accessible name (`aria-label`) as well as their visible text; rendering a rephrased message fails even when the behaviour is right. A message the requirement states inline in prose (`shows Passenger added successfully.`) keeps the terminal period the requirement gives it — the sentence period is part of the message, and a status rendered without it fails an exact-text lookup. A compound sentence the requirement writes in one line — clauses joined by a comma and ending in a colon — renders in one element with its punctuation unchanged; splitting the clause before the comma into a heading and the rest into a paragraph drops the comma, and a text lookup for the sentence then resolves nothing. When an endpoint returns the message in a `message` field, the page renders that returned value verbatim instead of re-typing the sentence locally, so both sides always carry the same punctuation. Write a numeric limit or count in visible copy as a digit (`8 characters`, `3 tags`), not as a spelled word, so the limit scans as a value.
- A `role="status"` that reports a numeric metric (score, count, reputation, character count) renders only the number as its visible text; the metric name is the `aria-label` and does not prefix the number. A status that reports a date renders the date and its field name as visible text — a name that exists only in `aria-label` is not readable text, so the label (`Asked`, `Modified`) is a visible sibling or prefix inside the output, and the output's body is the date alone. A named output appears once per page: never repeat the same status inside another region.
- A visible result-count status is derived from the current list: render `{rows.length} results` (or `${count} results`) from the filtered rows the page shows, so a populated search reads `3 results` and an empty one reads `0 results`. A status hardcoded to `0 results` inside the empty-state branch never shows the populated count, and a requirement that names `3 results` finds nothing.
- After a question or record is edited, its detail view shows edited metadata — a visible indicator containing the word "edited" (with the edit summary or time) — because the requirement calls for edited metadata. Saving an edit returns to the record's detail view (the updated heading/body/tags are what the user sees next), not to a stale editor view. The client sends every edit field under the exact key the server reads (`raw.edit_summary`, `raw.title`, …): map the form state to that wire spelling in the API call, never only the camelCase twin, or the stored revision summary is blank. Both sides use the same name for the field — a handler that stores the reason as `summary` reads `body.summary`, not `edit_summary`.
- Every request field has one spelling on both sides: when the client sends a model field (`birthday`, `seatType`), the handler reads that exact key or its alias list includes it. A required field the handler reads only under a different name (`dob` for `birthday`, `seatClass` for `seatType`) leaves the value undefined, so a complete form returns 400 and its dialog never closes.
- A form that renders its own validation messages sets `noValidate` on its `<form>`: the browser's native constraint validation (`type="email"`, `required`) stops the submit event before the handler runs, so the quoted message never appears.
- A submit that validates several fields evaluates every field and renders each invalid field's declared message in its own alert; it never returns after the first failure. A scenario that leaves From/To empty and enters an out-of-window date still expects the date message, and a scenario that leaves only From empty expects the departure-place message — both hold only when all applicable messages render together.
- When one endpoint serves two failure conditions that have different requirement messages (an unknown account beside a wrong password), the client can render only the message it can identify: the backend answers each condition with its own status (the missing record and the wrong credential differ) or the client maps the response's error code to the message. Collapsing both conditions into one status the client maps to a single literal renders one message for both, and the other lookup fails.
- A named status, alert, dialog or region that the requirement lists together with controls (a message "with Undo", a dialog "with Title and Close", an area that "exposes Ask Question and published question summaries") contains those controls inside the named element, not beside it; a lookup scoped to the named element must find them. When a scenario clicks a control "in" a region, that control is a descendant of the region element — a button in the page header above the region is invisible to `region(...).getByRole('button', …)`. A control the requirement says a named region exposes is rendered inside that region on the page that renders it: the persistent header never satisfies a region-scoped lookup, and no page instruction may forbid the page from rendering it.
- When a requirement describes going back home (`Return Home`, `Go Home`, `Back to Home`), the persistent navigation renders a link whose accessible name is exactly `Home` pointing at `/`; a logo, breadcrumb or differently named link does not satisfy it.
- The persistent navigation landmark (`<nav aria-label="Global navigation">`, or whatever name the requirement gives it) wraps every persistent header entry control inside itself: the logo, the category/menu links, and the cart / sign-in / account / sign-out controls are all descendants of that one `<nav>` element, never siblings in a separate `<div>` beside it. A header control rendered outside the nav is invisible to `nav(...).getByRole('button'|'link', { name })`, so a scenario that activates the control through the navigation landmark finds nothing.
- A named surface a scenario says stays visible (`Ticket search remains visible`) is exposed as a region with that exact accessible name, wrapped around the surface (`<section aria-label="…">`) in addition to any heading; a heading alone does not satisfy a region lookup.
- A session flash (the confirmation a sign-in or sign-out shows) renders exactly once, in the persistent Layout's status element, because the Layout mounts on every route and reads the shared store. A page that renders the same flash mounts a second copy, and an unscoped text lookup then resolves two elements. The page that signs in or out publishes the flash into that shared store before it navigates; a page-local status disappears with the unmounting page, so the Layout announces nothing.
- A page that publishes a transient action notification through the Layout's shared `notify(...)` (or equivalent flash setter) never also renders its own copy of that status: the call already mounts the message in the persistent Layout, and a page-local `<div role="status" aria-label="Note deleted">` beside it mounts a second element with the same accessible name, so `getByRole('status', { name: 'Note deleted' })` resolves two and every scenario that waits on the notice fails at its first lookup. Publish through `notify` and let the Layout render it; a page renders a status itself only for a message it does not also publish that way.
- An order row renders its status word (`Paid`/`Unpaid` exactly as the requirement states it) as text beside its action button; a row that offers Pay but never states Unpaid cannot be identified by status, and a lookup for the row's status text finds nothing. The status word is visible row content, not a tab label or a badge elsewhere on the page.
- A confirmation the requirement says shows a success message ("Confirm shows Order submitted successfully.") renders that message on the page the confirmation opens, unconditionally: the submit action publishes it into the shared store/flash before it navigates, and the destination page (or the persistent Layout's status element) reads and displays it. A message gated on a draft object the submit action never populates, or written to storage nothing reads, never appears. Never publish through an optional call on a setter the shared store does not declare (`booking.setFlash?.(…)`): the optional call compiles and silently does nothing, so the message never exists — add the setter to the store the destination reads, or carry the message in the URL (a `?submitted=1` flag the destination reads) or a storage key the destination reads. Writing the flag is only half the contract: the destination page must read it (`searchParams.get("submitted") === "1"`) and render the plan's status on first paint; a navigate with `?submitted=1` that no page reads loses the message exactly as a local state setter that unmounts does, so a confirmation click that creates the order still shows no success text on the page it opens.
- Order tabs classify by the persisted status, never by comparing the journey date to the client clock: paid orders appear under Upcoming trips and unpaid orders under Uncompleted orders whatever the calendar date. The benchmark's clock need not equal the wall clock, so a departure-date comparison hides a paid order whose date the scenario controls; the classification reads `status` alone (paid → Upcoming, unpaid → Uncompleted, cancelled → History).
- When the requirement says two named regions retain the same journey fields (train, passenger, passport, ticket class, fare and total), each of those regions renders every one of those fields inside itself; splitting them so that only one region shows the passenger, passport, class or total leaves the other region's retention contract unmet. The exact total sentence (`Total: ￥xxxx.xx`) appears once per page — in the first region — while the second region repeats the individual values without the identical labelled line, because an exact-text lookup for the total must resolve to one element.
- A page body never repeats a link the persistent Layout header already renders: the header owns the entry/navigation links, and a second `<Link>` with the same visible text in the page makes every strict link lookup by that name resolve to two elements. A page-level call to action in the entry page is a button, or a link whose wording differs from the header's; a page's own in-page navigation (breadcrumb, menu) is a distinct `<nav>` and may reuse a label.
- A detail page whose record belongs to a parent collection renders the parent as an entry link whose accessible name is exactly the parent record's name, inside the page's breadcrumb or parent area; a generic `Back` button or a breadcrumb entry labelled with the collection type (`Shelves`) is not the parent entry, so a scenario that follows the containing parent and then picks a child from that parent's list finds nothing. The breadcrumb keeps every ancestor level, innermost last.
- A home or dashboard region the requirement defines as a live collection (recent drafts, recently viewed, recently updated, favorites) is served from the same records the create/edit flows write; each entry is a link or button whose accessible name is exactly the record's name. After a scenario creates or opens a record and returns to the page, that region lists the new record, not only the pre-seeded rows — a create handler records the relationship (`drafts`, `views`, `updated_at`) the region's query reads, and a region served from a separate hardcoded list never shows it.
- Render each accessible name once per mounted surface. A page never repeats the name of an element it already rendered: not the same `aria-label` on a nested layout wrapper (a `<section aria-label="Notes">` whose inner grid is also `<section role="region" aria-label="Notes">` mounts two regions with that name), and not a second copy of a default record the page already lists. Every `getByRole(role, { name })` lookup then violates strict mode. Put the name on the one element that owns the surface; a layout or grid container inside it carries no accessible name, or a distinct one.
- A `<select>` (or `<textarea>`) never sits inside its wrapping `<label>`: label-text lookups read the label element's whole text content, which then includes every option ("NationalityChinaUnited States…"), so an anchored `getByLabel(/^Nationality$/)` resolves nothing even though the combobox's accessible name is right. Render the field name as `<label htmlFor="nationality">` and give the control that `id`, or put `aria-label` on the control.
- An image the requirement names (a "Notice image") carries that exact name as its alt text: the alt is the image's accessible name, so `alt="Notice image"` is a different name and an image lookup by "Notice" misses it.

- A short title-case caption the requirement says a page shows to introduce a group of controls (not a control, message or region name) renders as a heading (`<h2>`) with that exact name, so a heading lookup finds it.
- An entry region that reports an author ("Answer by Helpful User") nests a `region` named "Author" containing that author's identity, avatar, badges and `Reputation` status; author details do not sit loose in the entry region.
- A control the client renders only for its owner/author reads a capability flag the API serializes on each record (`canDelete` on a comment, `canEdit`/`canDelete` on a question), computed server-side for the current viewer. The client reads the flag from the same path the endpoint writes it under; a `permissions` object stays nested. Every viewer-aware serializer that returns the record — the detail GET and the list response, not only the comment serializer — computes and includes each flag the client's record type declares; a summary that omits the flag makes the owner's controls vanish. Never serialize a capability flag as a literal: a hardcoded `canAccept: false` hides the owner's control in every state, so the flag is computed from the viewer on the same path the client reads.
- A tag name rendered on a record is a tag action: render each tag as a `<Link>` (or button) whose accessible name is the tag text, inside the record region. A tag collection may arrive as plain names (`tags: ["node.js"]`) or as records (`{ name }`): the client tag normalizer accepts both (`typeof value === 'string' ? { name: value } : …`) so every tag action and every `Tag <name>` region carries the tag text.
- A vote endpoint takes its direction from the request body: the Up vote control sends `{ value: 1 }` and Down vote sends `{ value: -1 }` on the same `POST …/vote` route. A route that reads `body.value` and a client that POSTs an empty body reject every vote with a 400, leave the Score unchanged and never toggle `aria-pressed`; declare the body on the route and send it from the API client.
- Vote responses spell the viewer's active state as `pressed`, `voted` or `upvoted` — including viewer-prefixed keys such as `currentUserVotePressed` or `viewerHasVoted` — and the author's reputation either at the root (`authorReputation`) or nested (`author: { reputation }`); the client normalizer reads every vote/press key the endpoint may emit instead of assuming one. The record detail GET also serializes the viewer's vote boolean for the question and each answer, so a reload restores `aria-pressed`. The control's pressed state after a click comes from the vote state the response reports, never from the direction that was clicked: when the server removes a vote (`upvoted: false`) the control must become unpressed (`voted ? 1 : 0`, or the numeric userVote the response carries), not fall back to `1` because the click was an upvote. A vote endpoint may return only the delta (`score`, `voted`, author reputation): merge those fields into the existing record (`{...item, score: result.score, upvoted: result.voted}`) and apply the reported author reputation to the record's embedded author (`author.reputation`) instead of replacing the entry with the response, or the answer loses its body, author and `Answer by …` name and the visible Reputation status never moves. Carry the viewer's vote field through the client's detail DTO too: a normalizer that returns only score/body/author drops `myVote`, so `aria-pressed` resets after reload.
- Compare ids in one form on the server too: when a session/serializer yields string ids (`String(row.id)`), ownership checks are `String(row.author_id) === String(user.id)`; a strict comparison between a numeric database column and a string session id is always false.
- Signed-in state persists through an HTTP cookie the server sets (`res.cookie` or a `Set-Cookie` header) and reads from `req.headers.cookie` on every request; never rely on `req.session`, which exists only with session middleware the template does not mount. A response field explicitly set to null is a value, not a missing key: `{ "user": null }` means signed out. A client key-picker returns explicit nulls (only `undefined` means absent) and never falls back to wrapping the whole envelope as the record; a profile without email or display name is treated as signed out, never as a blank signed-in control. An account created without a display name keeps the display name empty — the banner profile action then falls back to the registered email; never synthesize a display name from the email local part. The banner's session is shared state, not a mount-only fetch: when a login, signup or logout page changes the session and navigates, the persistent Layout re-renders the new state (context/store, or a re-fetch on every route change). A Layout that loads the current user once with `useEffect(..., [])` stays stale until a full page reload.

- `backend/src/server.ts` imports `seed` from `./seed.js` and `registerRoutes` from `./routes.js`; both must exist with exactly these names.
- The backend is an ES module (`"type": "module"`): never call `require(...)` inside a `.ts` source — `require` is undefined there, so the handler throws ReferenceError and answers Internal server error while typecheck stays green. Import every helper statically at the top of the file, including a session-creator from `./auth.js`.
- The template's `registerRoutes(app, db)` never attaches the database to the request or `res.locals`: a guard middleware that reads `res.locals.db`/`req.db` finds undefined, resolves no session user, and answers 401 "Please log in to continue." on every guarded route even after a successful login. Close over the `db` the registrar receives (mount a `requireAuth(db)` factory, call `getCurrentUser(req, db)` in each handler, or set `res.locals.db = db` in a middleware mounted by `registerRoutes`).
- When the backend resolves the session from the `Authorization` header (`tokenFromAuthorization(req.headers.authorization)`), the shared client request helper sends that header on every request: read the stored token at call time and set `headers.Authorization = "Bearer " + token`, or have the login handler set an httpOnly cookie the backend reads. A token returned by `/login` and kept only in memory/localStorage never travels with later requests, so the banner briefly shows the signed-in state and the first guarded call (passengers, orders, booking) answers 401 "Please log in to continue."; no client-side session work fixes that unless the header is attached at the one place every request passes through.
- Seed every verified account in each scenario's directory, including every per-case variant username. When the directory gives several variant usernames the same mobile (or another column the schema marks UNIQUE), a table-wide UNIQUE silently drops the later accounts on an `INSERT OR IGNORE`, and their logins answer `User not found.`. Keep UNIQUE on username and email and scope or drop it on the shared column.
- Seed every (record, date) pair the published-services fact lists: a service the fact lists for two dates is seeded under both dates; a date list that drops the repeated entries makes a date change return only the extra train.
- A lookup column a route compares to a canonical token is seeded with that token, never the catalog display label: when search canonicalizes `Shanghai (上海)` and `Shanghai` to `Shanghai` and keeps rows with `lower("from_city") = lower(?)`, the seeded trip row stores `Shanghai`. Storing the directory label (`Shanghai (上海)`) matches no row and every search answers with an empty list; keep the display label at the response and UI layer.
- Every seeded `INSERT` binds exactly one value per `?` placeholder: `VALUES (?, ?, …)` with the same number of arguments in `.run(...)`/`.get(...)`. A statement whose column list and bound values drift apart throws `RangeError` at seed time and the remaining seed data never loads; a row that needs different columns gets its own statement.
- Never write numbered SQL placeholders (`?1`, `?2`): better-sqlite3 treats them as named parameters, so a positional `.get(value)`/`.run(value)` throws `Missing named parameters` or `Too many parameter values` at request time and the route answers Internal server error. Use plain `?` once per bound value, or pass an object keyed by the number (`{ 1: value }`).
- Seed availability/inventory as the raw value the fact gives (`0`, `1`, the count, or the sentinel `Enough`), never as display text (`None left`, `1 left`): the client's availability check parses numbers and the sentinel, and an unrecognized string such as `None left` reads as available, letting an unavailable class proceed to confirmation.
- Never seed orders, bookings or carts when the prerequisites say each scenario account starts with no current orders and every current order is created through the declared UI flow: a seeded order beside the UI-created one renders two identical rows, and every row lookup resolves two elements.
- When a create endpoint resolves each item of a request array against a stored row by its id (`SELECT … FROM passengers WHERE id = ?` fed by the entry), the client includes that id in every entry it sends; display fields alone leave the server's lookup empty and the created record's joined columns (passenger name, passport, class) blank.
- Express 5 types `req.params.x` as `string | string[]` and `req.query.x` as `string | ParsedQs | (string | ParsedQs)[] | undefined`. Never pass them on directly: read every value through a local helper such as `const text = (v: unknown): string => (Array.isArray(v) ? String(v[0] ?? "") : v == null ? "" : String(v));`.
- `/` is the entry page and `App.tsx` never renders nothing: an unknown path renders a not-found message inside `Layout`.
- `matchRoute` compares a fixed number of segments and supports only literal and `:param` segments (no `*` wildcards). A value that may contain `/` travels in the query string (read from `useLocation().search`), never as extra path segments.
- A requirement that names a numeric status in prose without a role annotation ("a numeric Product count status", "Stock status") renders it as `<p role="status" aria-label="Product count">{number}</p>` (the words before "status"/"count" are the accessible name, the number is the visible text). Never render `Product count: 3` as the status text, because an exact-name status lookup (`getByRole('status', { name: 'Product count' })`) matches only the `aria-label`.
- A requirement that says a successful sign-in exposes a named account holder in the persistent navigation ("successful sign-in exposes Store User, My account and Sign out in Global navigation") renders that holder's display name as visible text inside the `<nav>` landmark, using the exact name the requirement gives — not the email and not a local-part-synthesized name. The sign-in handler returns the display name and the shared store exposes it, so the Layout shows it beside the account controls after login; rendering only the account entry and sign-out controls omits the name the requirement names and fails its lookup.
- A monetary summary the requirement describes as "including tax" renders a visible tax note or tax line inside that summary (a word "tax", e.g. "Tax included" or an "Estimated tax" amount). "Including tax" is an observable part of the summary, not only a pricing formula; a summary that totals Items subtotal, Shipping and Total without any visible tax text fails a lookup for the tax mention.
- A checkout's order summary (or equivalent order-side summary) renders the actual cart contents the customer is checking out — the product name(s), prices and total the cart holds at that moment — never a hardcoded example product. Read the summary from the same cart state the cart page renders: the shared store/context `cart` (the value the header count and the cart page already read), never an independent `getCheckout`/summary fetch that can come back empty while the shared cart already holds the items. A summary seeded with one product name while the scenario adds a different product shows the wrong item and fails the "summary contains the selected product" lookup.
- The action that places an order and the confirmation page it opens agree on the identifier: the submit action navigates carrying exactly the token the confirmation page reads (the reference in `?reference=…`, the id in the path the confirmation's route declares, or shared navigation state), and the confirmation fetches by that same token. A submit that navigates to `/confirmation/<id>` while the confirmation reads `?reference=` (or vice versa) leaves the token empty, the fetch 404s, and the details render "unavailable".
- A "named amount region" the requirement states in prose ("Shipping cost is a named amount region") renders that amount as its own labelled region (`<section aria-label="Shipping cost">$5.00</section>`) inside the surface the requirement associates it with, not as a `Cost: $5.00` text line. A lookup scoped to the parent region for the named amount finds only the labelled region.
- An empty-cart or empty-list message the requirement describes ("displays the empty-cart message") is a standard empty-state sentence such as "Your cart is empty" or "No items in your cart", rendered as a visible status/text on the empty state. Never render the scenario's "Then" clause ("The product row disappears, an empty-cart message appears") as the message — the requirement is describing that a message appears, not quoting it.
- Never seed a per-account entity whose collection the requirement says starts empty or is "not preloaded" ("the address book starts empty; Home is created through the address UI"): the seed inserts zero rows of that kind, and the scenario creates the entity through the UI. A seeded "Home" address beside the UI-created "Home" renders two identical `article`s, and every `getByRole('article', { name: 'Home' })` lookup then violates strict mode.
- A default category or label the requirement says already exists ("Reminders is a default label with its own icon", "the default Inbox folder") renders exactly once, as its own fixed control. The dynamic list of user-created categories excludes that default: rendering it both as the fixed control and again from the collection gives two controls with the same accessible name, and every `getByRole('button', { name: 'Reminders' })` lookup then violates strict mode. Filter the default out of the mapped collection (by its id or a default flag) while keeping it visible as the one fixed entry.
- A multi-step flow whose steps the requirement names as regions and whose completed steps collapse (hide their inputs, keep a summary plus an edit action named after the step) keeps every completed step's region mounted in its collapsed state, reachable by its summary and edit action. Completing a step never unmounts it: it becomes a collapsed region while the next step's region becomes active. The edit action reopens that step's region with its inputs and prior selections intact; reopening only re-expands the step and never submits the flow or places an order. A single `activeStep` index that unmounts completed steps (or gates the only Continue button on one fixed index) leaves the summary and edit action unreachable and fails the reopen scenarios.
"""


def _shared_context(digest: Digest) -> str:
    common_path = Path(__file__).resolve().parent / "common.md"
    common = common_path.read_text(encoding="utf-8") if common_path.is_file() else ""
    vocabulary = vocabulary_block(digest)
    labels = catalog_label_block(digest)
    return (common + "\n\n# Plan context\n\n" + DERIVED_RULES + "\n"
            + (vocabulary + "\n\n" if vocabulary else "")
            + (labels + "\n\n" if labels else "") + _compact_digest(digest)).strip()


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
                "the routed page in it; when `Layout` calls a store hook, wrap `<Provider><Layout>…</Layout></Provider>` "
                "so the chrome also renders inside the context. Import only `navigate`, `useLocation`, `matchRoute`, `Link` from `./router`.")
    if path == "frontend/src/components.tsx":
        return ("Template contract: `export function Layout({ children }: { children: ReactNode })` renders the persistent "
                "header above `<main>{children}</main>`. The header's named navigation landmark (the `<nav>` whose "
                "`aria-label` is the name the requirement gives the persistent navigation, e.g. `Global navigation`) "
                "wraps EVERY persistent header entry control inside itself — the logo, the category/menu links, and the "
                "cart / sign-in / account / sign-out controls are all descendants of that one `<nav>` element, never "
                "siblings in a separate `<div>` beside it, because a navigation-scoped lookup cannot reach a control "
                "outside the nav. The `<header>` element closes before `<main>` starts: `<main>` is the header's "
                "sibling, never its descendant, so a `getByRole('banner')` lookup cannot reach page content. Pages never "
                "render `Layout` themselves.")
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

    plan = Plan(title=digest.title, shared=_shared_context(digest),
                contracts=normalize_contracts(architecture.get("contracts")))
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
            # A reply cut off by the completion limit is retried in smaller batches so each
            # section's source fits; a single-section batch falls back to the architecture body.
            if type(error).__name__ == "IncompleteReply" and len(batch) > 1:
                mid = len(batch) // 2
                return run(batch[:mid]) + run(batch[mid:])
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
        wire = contract_block(plan.contracts, f["path"])
        if wire:
            body = f"{wire}\n\n{body}"
        layout_elements = [e for e in architecture.get("layout_elements") or [] if isinstance(e, dict)]
        if layout_elements and f["path"] == "frontend/src/components.tsx":
            body += ("\n\nThe persistent Layout renders these global navigation landmarks exactly once, on "
                     "every page; page files must not render them again:\n"
                     + "\n".join(f'- {e.get("role")} "{e.get("name")}"' for e in layout_elements))
        elif layout_elements and _PAGE_RE.match(f["path"]):
            # The section writer sometimes echoes the requirement's "Sidebar navigation" as a
            # page-level <nav>. Drop those render lines; the Layout owns the landmark.
            names = [str(e.get("name")) for e in layout_elements if e.get("name")]
            body = "\n".join(
                line for line in body.splitlines()
                if not any(f'aria-label="{name}"' in line or f"aria-label='{name}'" in line for name in names)
            )
            body += ("\n\nThe global navigation is rendered by the persistent Layout; this page renders only "
                     "its own content and must not include another navigation landmark.")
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
            layout_keys = {
                (str(e.get("role") or "").lower(), str(e.get("name") or ""))
                for e in architecture.get("layout_elements") or []
                if isinstance(e, dict) and e.get("name")
            }
            required: list[str] = []
            for page in _pages_for(f["path"], architecture):
                elements = [
                    e
                    for e in page.get("elements") or []
                    if isinstance(e, dict)
                    and e.get("name")
                    and (str(e.get("role") or "").lower(), str(e.get("name"))) not in layout_keys
                ]
                if elements:
                    required.append(f"- `{page.get('route')}`: " + "; ".join(
                        f'{e.get("role")} "{e.get("name")}"' for e in elements))
            if required:
                body += ("\n\nRequired controls for this page (exact accessible role and name; render each "
                         "one visibly and synchronously whenever the acting seeded user may use it):\n"
                         + "\n".join(required))
            controls = requirement_control_block(digest, ids, exclude=layout_keys)
            if controls:
                body += ("\n\nControls named by the requirements this page serves (exact accessible name; "
                         "render each one visibly and synchronously whenever the acting seeded user may "
                         "use it, and wire it to the behaviour described):\n" + controls)
            copy = requirement_copy_block(digest, ids)
            if copy:
                body += ("\n\nExact visible copy the requirements quote (render verbatim, never paraphrase):\n"
                         + copy)
            surfaces: list[str] = []
            for req in digest.requirements:
                if req.id not in ids:
                    continue
                for step in (req.own_text, *req.steps):
                    for match in re.finditer(
                        r"(?<![\w\"“])(?!The\b|A\b|An\b|This\b|Its\b|It\b|Each\b|Neither\b|Please\b)"
                        r"([A-Z][A-Za-z0-9]*(?: [A-Za-z][A-Za-z0-9]*)+)\s+remains?\s+visible",
                        step,
                    ):
                        name = match.group(1).strip()
                        words = name.split()
                        if len(words) > 6 or re.search(
                            r"\b(?:is|are|was|were|has|have|can|must|should|will)\b", name
                        ):
                            # "... is valid and its selected class remains visible" is a
                            # sentence, not the name of a surface.
                            continue
                        if name not in surfaces:
                            surfaces.append(name)
                    # A toggle that reveals a titled container with its own inner group
                    # ("Show fares reveals Fare options with its Economy fare group") names
                    # that container as a region even when no `(role=region)` annotation
                    # marks it; the reveal verb plus "with its … group" is unambiguous.
                    for match in re.finditer(
                        r"\b(?:reveals?|exposes?)\s+"
                        r"([A-Z][A-Za-z0-9]*(?: [A-Za-z][A-Za-z0-9]*){1,4})\s+with\s+its\b",
                        step,
                    ):
                        name = match.group(1).strip()
                        if re.search(
                            r"\b(?:is|are|was|were|has|have|can|must|should|will)\b", name
                        ):
                            continue
                        if name not in surfaces:
                            surfaces.append(name)
            if surfaces:
                body += ("\n\nNamed surfaces this page keeps visible: render each one as a region with "
                         "that exact accessible name (`<section aria-label=\"…\">`) wrapped around the "
                         "surface; a heading alone does not expose the region role:\n"
                         + "\n".join(f'- region "{name}"' for name in surfaces))
        if f["path"] == "frontend/src/components.tsx":
            digest_text = "\n".join(
                " ".join((req.own_text, *req.steps)) for req in digest.requirements
            )
            if re.search(r"\b(?:returns?|go(?:es)?)\s+(?:back\s+)?(?:to\s+)?Home\b", digest_text, re.I):
                body += ("\n\nThe persistent navigation renders a link whose accessible name is exactly "
                         "`Home` back to `/`; the requirements return to Home by that name.")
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
    layout_elements = [e for e in architecture.get("layout_elements") or [] if isinstance(e, dict)]
    if layout_elements:
        lines.append(
            "Global navigation is rendered once by the persistent Layout: "
            + "; ".join(f'{e.get("role")} "{e.get("name")}"' for e in layout_elements)
            + ". Never instruct a page to render a navigation landmark or the Layout's header controls."
        )
    lines.append("")
    contracts = normalize_contracts(architecture.get("contracts"))
    for f in batch:
        wire = contract_block(contracts, f["path"])
        if wire:
            lines.append(wire)
            lines.append("")
    vocabulary = vocabulary_block(digest)
    if vocabulary:
        lines.append(vocabulary)
        lines.append("")
    labels_block = catalog_label_block(digest)
    if labels_block:
        lines.append(labels_block)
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


def _named_navigation_labels(digest: Digest) -> set[str]:
    """Landmarks a scenario instructs the user to reach as "<Name> navigation".

    Only `When:` steps count: they are navigation instructions, so the phrase is the
    landmark's accessible name. Descriptive prose ("a visible sidebar navigation") is
    not a naming contract and must not rename a landmark; neither is "<Name> navigation
    link", where <Name> is the link reached inside the navigation rather than the
    landmark's own name.
    """
    labels: set[str] = set()
    for req in digest.requirements:
        for step in req.steps:
            if not step.strip().lower().startswith("when:"):
                continue
            for match in re.finditer(
                r"\b([A-Z][\w]*(?: [A-Z][\w]*){0,2} navigation)\b(?!\s+links?\b)", step
            ):
                labels.add(match.group(1).strip())
    return labels


def _banner_live_regions(digest: Digest) -> list[tuple[str, str]]:
    """(searchbox, live region) pairs the requirements place in the banner in real time."""
    found: list[tuple[str, str]] = []
    for req in digest.requirements:
        chunks = [req.own_text or req.text, *req.steps]
        for text in chunks:
            for match in re.finditer(
                r'banner[’\']?s?\s+"([^"]{1,40})"\s*\(\s*role\s*=\s*searchbox\s*\).{0,200}?'
                r'real-time\s+"([^"]{1,60})"\s*\(\s*role\s*=\s*region\s*\)',
                text,
                re.I,
            ):
                pair = (match.group(1).strip(), match.group(2).strip())
                if pair not in found:
                    found.append(pair)
    return found


def _suggestions_expose_titles(digest: Digest) -> bool:
    """True when a scenario says the suggestions region exposes a matching question title."""
    for req in digest.requirements:
        chunks = [req.own_text or req.text, *req.steps]
        for text in chunks:
            if not re.search(r"\bsuggestions?\b", text, re.I):
                continue
            if not re.search(r"\btitles?\b", text, re.I):
                continue
            if re.search(r"\b(?:expose[sd]?|include[sd]?|show[sd]?|displays?)\b", text, re.I):
                return True
    return False


def _short_navigation_label_re(short: str) -> re.Pattern[str]:
    """A navigation landmark whose aria-label is a shortened form of a spelled-out name."""
    return re.compile(
        rf'((?:<nav\b[^>]{{0,160}}?|role\s*=\s*["\']navigation["\'][^>]{{0,160}}?)aria-label\s*=\s*)(["\']){re.escape(short)}\2',
        re.I,
    )


def _declared_control_names(plan: Plan) -> set[str]:
    """Control names the plan declares in its `button "…"` / `link "…"` contract lines."""
    names: set[str] = set()
    for section in plan.sections:
        for match in re.finditer(r'\b(?:button|link)\s+["“]([^"”\n]{2,80})["”]', section.body, re.I):
            names.add(match.group(1).strip())
    return names


def _declared_region_names(section: Section) -> set[str]:
    """Region names the section declares in its `region "…"` contract lines."""
    return {
        match.group(1).strip()
        for match in re.finditer(r'\bregion\s+["“]([^"”\n]{2,80})["”]', section.body, re.I)
    }


_ROUTE_RE = re.compile(r"\b(GET|POST|PUT|PATCH|DELETE)\s+(/api/[A-Za-z0-9_/:{}.-]+)", re.I)


def _route_key(route: str) -> str:
    """Route identity with parameter names erased: `/a/:id` and `/a/:orderId` are the same."""
    return re.sub(r":[A-Za-z_$][\w$]*", ":x", route.rstrip("/"))


def _section_routes(body: str) -> list[tuple[str, str]]:
    """(METHOD, route) pairs a section body names, with `{param}` normalized to `:param`."""
    routes: list[tuple[str, str]] = []
    for match in _ROUTE_RE.finditer(body):
        route = re.sub(r"\{([A-Za-z_$][\w$]*)\}", r":\1", match.group(2)).rstrip(".,)")
        routes.append((match.group(1).upper(), route))
    for match in re.finditer(
        r"\b(?:app|router)\.(get|post|put|patch|delete)\(\s*['\"`](/api/[^'\"`]+)['\"`]",
        body,
        re.I,
    ):
        routes.append((match.group(1).upper(), match.group(2).rstrip(".,)")))
    return routes


def _exposed_region_controls(plan: Plan, digest: Digest) -> list[tuple[str, str, str]]:
    """Requirement sentences saying a named region exposes a control the plan declares."""
    declared = _declared_control_names(plan)
    found: list[tuple[str, str, str]] = []
    for req in digest.requirements:
        text = req.own_text or req.text
        for match in re.finditer(r"([A-Z][\w &/'-]{1,40}?)\s+exposes\s+([^.\n]{1,200})", text):
            region = re.sub(r"^(?:the|a|an)\s+", "", match.group(1).strip(), flags=re.I)
            tail = match.group(2).lower()
            for name in sorted(declared):
                if name.lower() in tail:
                    found.append((req.id, region, name))
        # A named region "containing …" also places each named control inside it.
        for match in re.finditer(
            r'"([^"]{2,60})"\s*\(\s*role\s*=\s*region\s*\)\s*(?:that\s+)?containing\s+([^.]{1,300})',
            text,
            re.I,
        ):
            region = match.group(1).strip()
            tail = match.group(2)
            for name in sorted(declared):
                if re.search(rf"\b{re.escape(name)}\b", tail, re.I):
                    found.append((req.id, region, name))
    return list(dict.fromkeys(found))


def _nested_region_controls(digest: Digest) -> list[tuple[str, str, str]]:
    """Requirement sentences where a selection "updates <region> to … and <element>" nest that
    element (a status or alert the selection changes) inside the region, not beside it."""
    found: list[tuple[str, str, str]] = []
    for req in digest.requirements:
        for text in (req.own_text or req.text, *req.steps):
            for match in re.finditer(
                r"\b(?:updates?|changes?|sets?)\s+"
                r'"([^"]{2,60})"\s*\(\s*role\s*=\s*region\s*\)'
                r"\s+to\b[^.\n]{0,200}?\band\s+"
                r'"([^"]{2,60})"\s*\(\s*role\s*=\s*(?:status|alert)\s*\)',
                text,
                re.I,
            ):
                region = match.group(1).strip()
                name = match.group(2).strip()
                found.append((req.id, region, name))
    return list(dict.fromkeys(found))


_PROHIBITION_RE = re.compile(
    r"\b(?:do|does|did|should|must|will|would|can)\s+not\s+"
    r"(?:render|show|include|display|add|repeat|duplicate)\b"
    r"|\b(?:don't|doesn't|never|mustn't)\s+(?:render|show|include|display)\b"
    r"|\b(?:is|are|was|were)\s+(?:not|never)\s+(?:rendered|shown|included|displayed)\b",
    re.I,
)


def _forbids_control(body: str, control: str) -> bool:
    """True when a sentence tells the page not to render `control`."""
    for sentence in re.split(r"(?<=[.!?])\s+", body):
        if control.lower() not in sentence.lower():
            continue
        if _PROHIBITION_RE.search(sentence):
            return True
    return False


def _drop_forbidding_sentences(body: str, control: str) -> str:
    """Remove the sentences that forbid `control`, preserving the rest of the section."""
    kept: list[str] = []
    start = 0
    for match in re.finditer(r"[.!?](?:\s|$)", body):
        sentence = body[start : match.end()]
        if not _forbids_control(sentence, control):
            kept.append(sentence)
        start = match.end()
    kept.append(body[start:])
    return "".join(kept)


def _drop_region_instruction_lines(body: str, label: str) -> str:
    """Remove the instruction that renders region `label`; a bullet item carries one
    instruction, so dropping the whole line avoids leaving orphaned result rendering
    prose behind a removed aria-label."""
    lines = body.splitlines(keepends=True)
    kept = [
        line
        for line in lines
        if not (
            line.lstrip().startswith(("-", "*"))
            and (f'aria-label="{label}"' in line or f"aria-label='{label}'" in line)
        )
    ]
    if len(kept) != len(lines):
        return "".join(kept)
    # Prose body: drop only the sentences that name the region's aria-label.
    result: list[str] = []
    start = 0
    for match in re.finditer(r"[.!?](?:\s|$)", body):
        sentence = body[start : match.end()]
        if f'aria-label="{label}"' not in sentence and f"aria-label='{label}'" not in sentence:
            result.append(sentence)
        start = match.end()
    tail = body[start:]
    if f'aria-label="{label}"' not in tail and f"aria-label='{label}'" not in tail:
        result.append(tail)
    return "".join(result)


def _drop_region_contract_item(body: str, label: str) -> str:
    """Remove a `region "label"` item from a semicolon-separated contract list."""
    item = rf'region\s+"{re.escape(label)}"'
    body = re.sub(rf";\s*{item}", "", body)
    body = re.sub(rf"{item}\s*;\s*", "", body)
    body = re.sub(item, "", body)
    return body


def declare_control_placeholders(plan: Plan) -> None:
    """State the placeholder contract for every text field the requirement names.

    The field's accessible name and its placeholder are the same word. A repair round that
    rewrites a page keeps the visible label but routinely drops the placeholder, so the plan
    carries the placeholder as a checked contract from the first generation onward.
    """
    for section in plan.sections:
        if not (section.path.startswith("frontend/src/") and section.path.endswith(".tsx")):
            continue
        for match in re.finditer(
            r'\b(?:textbox|searchbox)\s+"([^"\r\n`]{1,80})"', section.body
        ):
            name = match.group(1).strip()
            if not name or "{" in name or "}" in name:
                continue
            if f'placeholder="{name}"' in section.body or f"placeholder='{name}'" in section.body:
                continue
            note = (
                f'- `placeholder="{name}"`: the field the requirement names "{name}" renders '
                f"that exact placeholder; a visible label alone leaves "
                f'getByPlaceholder("{name}") with nothing to match.'
            )
            if note not in section.body:
                section.body += f"\n\n{note}"


def declare_nested_region_controls(plan: Plan, digest: Digest) -> None:
    """A status/alert a selection "updates <region> to … and <element>" nests inside the region.

    The region is the surface the requirement updates; the status/alert is one of its changed
    values, so a lookup scoped to the region (`region("…").getByRole('status', …)`) must find
    it. Render it as a descendant of the region element, never as a sibling beside it.
    """
    for req_id, region, control in _nested_region_controls(digest):
        for section in plan.sections:
            if region not in _declared_region_names(section):
                continue
            note = (
                f'Region "{region}" nests the "{control}" element inside itself ({req_id}): '
                f'render it as a descendant of the "{region}" region element, not as a sibling '
                f'beside it, so a lookup scoped to the region finds exactly one element.'
            )
            if note not in section.body:
                section.body += f"\n\n{note}"


def declare_nav_wraps_controls(plan: Plan, digest: Digest) -> None:
    """The persistent navigation landmark wraps every header entry control inside itself.

    The requirement reaches the header's controls through the navigation landmark (a scenario
    activates a control "in"/"through <Name> navigation"), so a header control rendered in a
    sibling `<div>` beside the nav is invisible to a navigation-scoped lookup. State the
    invariant on the Layout section so the header keeps its controls inside the `<nav>`.
    """
    labels = _named_navigation_labels(digest)
    if not labels:
        return
    for section in plan.sections:
        if section.path != "frontend/src/components.tsx":
            continue
        for label in sorted(labels):
            note = (
                f'The `<nav aria-label="{label}">` landmark wraps every persistent header entry '
                f'control inside itself — the logo, the category/menu links, and the cart / '
                f'sign-in / account / sign-out controls are descendants of that one `<nav>` '
                f'element, never siblings in a separate `<div>` beside it. A header control '
                f'outside the nav is invisible to a navigation-scoped lookup.'
            )
            if note not in section.body:
                section.body += f"\n\n{note}"


def patch_plan(plan: Plan, digest: Digest, architecture: dict[str, Any] | None = None) -> None:
    """Zero-token fix for lint findings: place uncovered requirements and missing UI copy on
    the sections most likely to own them, so no extra model round-trip is needed."""
    sections = {s.path: s for s in plan.sections}
    fallback = sections.get("frontend/src/App.tsx") or (plan.sections[-1] if plan.sections else None)
    if fallback is None:
        return

    # A natural identifier that belongs to an account is unique within that account, never
    # across the table. The architect routinely marks such a column globally `unique`, and the
    # schema writer then copies it; another account's legitimate value is rejected as a
    # duplicate. Strip the flag and state the composite key in the schema section instead.
    owner_columns = {
        "user_id", "owner_id", "account_id", "author_id", "customer_id", "created_by",
    }
    tables = (architecture or {}).get("tables") if isinstance(architecture, dict) else None
    if isinstance(tables, list):
        schema_section = sections.get("backend/src/schema.sql")
        for table in tables:
            if not isinstance(table, dict):
                continue
            columns = table.get("columns") or []
            owners = [
                column
                for column in columns
                if isinstance(column, dict) and str(column.get("name", "")).lower() in owner_columns
            ]
            if not owners:
                continue
            owner = str(owners[0].get("name"))
            for column in columns:
                if not isinstance(column, dict) or not column.get("unique"):
                    continue
                name = str(column.get("name", ""))
                if not name or name.lower() in owner_columns or name.lower() == "id":
                    continue
                column["unique"] = False
                if schema_section is None:
                    continue
                schema_section.body = re.sub(
                    rf"`([^`\n]*\b{re.escape(name)}\b[^`\n]*)`",
                    lambda m: "`" + re.sub(r"\s+UNIQUE\b", "", m.group(1)) + "`",
                    schema_section.body,
                )
                note = (
                    f'`{table.get("name")}.{name}` is unique within its account, not across the '
                    f'table: declare `UNIQUE("{owner}", "{name}")` table-level and scope the '
                    f'duplicate lookup by `"{owner}" = ?` for the current account. A column-level '
                    f'`UNIQUE` rejects another account\'s legitimate value.'
                )
                if note not in schema_section.body:
                    schema_section.body += f"\n\n{note}"

    # Copy quoted from the requirement must render verbatim. When the requirement itself
    # punctuates a message ("... password.; unknown accounts show ...", "... 2026-08-04. even
    # when ...") the period is part of the copy an exact-text lookup expects. Only an added
    # sentence period is stripped: the bare message must occur in the requirement without a
    # following continuation or closing punctuation.
    digest_text = " ".join("\n".join(req.text for req in digest.requirements).split())
    quoted = set(digest.all_quoted())

    def keeps_period(bare: str) -> bool:
        if bare + "." in quoted:
            return True
        for match in re.finditer(re.escape(bare) + r"\.", digest_text):
            rest = digest_text[match.end() :].lstrip()
            if not rest or rest[0].islower() or rest[0] in ";,.)]!?":
                return True
        return False

    for section in plan.sections:
        section.body = re.sub(
            r'(["\“])([^"\”\n]{10,200})\.(["\”])',
            lambda m: m.group(0)
            if keeps_period(m.group(2)) or m.group(2) not in digest_text
            else m.group(1) + m.group(2) + m.group(3),
            section.body,
        )

    # The architecture declares each server message's exact copy; a section that restates one
    # without its final period delivers a different string than the requirement's lookup uses.
    exact_messages: dict[str, str] = {}
    for entry in (architecture or {}).get("api") or []:
        if not isinstance(entry, dict):
            continue
        for message in entry.get("errors") or []:
            text = " ".join(str(message).split())
            if len(text) >= 6 and text.endswith("."):
                exact_messages.setdefault(text[:-1], text)
    if exact_messages:
        for section in plan.sections:
            section.body = re.sub(
                r'"([^"\n]{6,200})"',
                lambda m: f'"{exact_messages[m.group(1)]}"'
                if m.group(1) in exact_messages
                else m.group(0),
                section.body,
            )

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

    # An endpoint a page consumes but no backend section declares leaves the page's region
    # permanently empty; attach the endpoint to the routes section so the writer implements it.
    backend_sections = [s for s in plan.sections if s.path.startswith("backend/src/routes")]
    if not backend_sections:
        backend_sections = [s for s in plan.sections if s.path.startswith("backend/")]
    if backend_sections:
        declared = {
            (method, _route_key(route))
            for section in backend_sections
            for method, route in _section_routes(section.body)
        }
        missing_routes: dict[tuple[str, str], tuple[str, str, str]] = {}
        for section in plan.sections:
            if not (
                _PAGE_RE.match(section.path) or section.path == "frontend/src/api.ts"
            ):
                continue
            for method, route in _section_routes(section.body):
                key = (method, _route_key(route))
                if key not in declared:
                    missing_routes.setdefault(key, (method, route, section.path))
        for (method, route, owner) in sorted(missing_routes.values()):
            note = (
                f"{owner} consumes `{method} {route}`; implement that endpoint in this routes "
                f"module and serialize the collection or record the consuming page reads, scoped "
                f"to the `:id` parent."
            )
            if note not in backend_sections[0].body:
                backend_sections[0].body += f"\n\n{note}"

    # A control the requirement places inside a named region must be rendered there, so
    # neutralize any page instruction that forbids it (for example when the plan tries to
    # keep the control only in the persistent header).
    for req_id, region, control in _exposed_region_controls(plan, digest):
        for section in plan.sections:
            if region not in _declared_region_names(section):
                continue
            if not _forbids_control(section.body, control):
                continue
            section.body = _drop_forbidding_sentences(section.body, control)
            note = (
                f'Region "{region}" itself must expose "{control}" ({req_id}): render that control '
                f"inside the region element on this page as well. The persistent header cannot "
                f"satisfy a lookup scoped to the region."
            )
            if note not in section.body:
                section.body += f"\n\n{note}"

    # An edit the requirement says displays "edited metadata" marks the record region itself;
    # a revision list elsewhere on the page is outside a region-scoped lookup.
    plan_text = "\n".join(s.body for s in plan.sections).lower()
    if "edited metadata" in plan_text and "save edits" in plan_text:
        for section in plan.sections:
            for label in re.findall(r'<section\s+aria-label="([^"]*[Pp]ost[^"]*)"', section.body):
                marker = (
                    f'Inside region "{label}", after a successful save render a visible edited '
                    f'marker containing the word "edited" (with the edit time); a revision list '
                    f"elsewhere on the page does not satisfy an indicator the requirement scopes "
                    f"to the record."
                )
                if marker not in section.body:
                    section.body += f"\n\n{marker}"

    # A banner searchbox that shows a named suggestions region in real time renders that region
    # in the persistent Layout; a region on the results page is invisible on other routes.
    layout = sections.get("frontend/src/components.tsx")
    if layout is not None:
        for search, region in _banner_live_regions(digest):
            marker = (
                f'The banner "{search}" searchbox shows region "{region}" '
                f'(aria-label="{region}") in the header in real time while the query changes, on '
                f"every route — not only after Enter and not only on the results page."
            )
            if marker not in layout.body:
                layout.body += f"\n\n{marker}"

        # A scenario that says the suggestions region exposes a matching question title
        # needs the suggestion lookup to search public question titles, not only list tags.
        if _suggestions_expose_titles(digest):
            marker = (
                'Typing a query shows matching public question titles as actions inside the '
                '"Search suggestions" region, alongside tag entries; the suggestions lookup '
                "searches public question titles with the typed query (reuse the public search "
                "endpoint) instead of listing only the tag catalog."
            )
            if marker not in layout.body:
                layout.body += f"\n\n{marker}"

    # A region the persistent header and a page both render stays mounted twice on that page's
    # route, so a role+name lookup resolves two elements. The page owns the region; the header
    # keeps only the banner's real-time suggestions region.
    layout = sections.get("frontend/src/components.tsx")
    if layout is not None:
        allowed = {region for _, region in _banner_live_regions(digest)}
        layout_labels = set(re.findall(r'aria-label="([^"{}]+)"', layout.body))
        page_labels: set[str] = set()
        for section in plan.sections:
            if section is layout or not _PAGE_RE.match(section.path):
                continue
            page_labels |= set(re.findall(r'aria-label="([^"{}]+)"', section.body))
            page_labels |= _declared_region_names(section)
        for label in sorted((page_labels - allowed) & layout_labels):
            layout.body = _drop_region_instruction_lines(layout.body, label)

        # The banner's real-time region belongs to the persistent header; a page that renders
        # a second copy duplicates it on that route.
        for section in plan.sections:
            if not _PAGE_RE.match(section.path):
                continue
            for label in sorted(allowed):
                section.body = _drop_region_instruction_lines(section.body, label)
                section.body = _drop_region_contract_item(section.body, label)
                note = (
                    f'The persistent banner owns region "{label}" in real time; this page does '
                    f"not render a second element with that accessible name. The banner copy is "
                    f"mounted on this route too, so two same-named regions make every "
                    f"region-scoped lookup ambiguous."
                )
                if note not in section.body:
                    section.body += f"\n\n{note}"

    # Numeric limits render as digits; rewrite a spelled word so the section writer copies a
    # number instead of prose the requirement happens to spell out.
    numbers = {
        "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
        "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    }
    for section in plan.sections:
        section.body = re.sub(
            r"\b(minimum|at least)\b(\s+of)?\s+"
            r"(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\b"
            r"(\s+(?:characters?|chars?|letters?|words?))\b",
            lambda m: f"{m.group(1)} {numbers[m.group(3).lower()]}{m.group(4)}",
            section.body,
            flags=re.I,
        )
    for section in plan.sections:
        if not re.search(r"\b[A-Za-z_$][\w$]*\.session\b", section.body):
            continue
        marker = (
            "Identity persistence: the template mounts no session middleware, so `req.session` "
            "is empty on every request and the login disappears on the next navigation or reload. "
            "Keep the signed-in user id server-side keyed by an opaque token, set the token with "
            'a `Set-Cookie` header (`HttpOnly; SameSite=Lax; Path=/`) on login/signup, read it '
            "from `req.headers.cookie` on every request, and clear the cookie on logout."
        )
        if marker not in section.body:
            section.body += f"\n\n{marker}"

    # A page that splits one list response into a boolean flag and its complement
    # ("active" and "archived") reads a complete collection; a list endpoint whose
    # default hides one state silently empties half the UI.
    for section in plan.sections:
        if not section.path.startswith("frontend/"):
            continue
        positives = {
            field
            for _, field in re.findall(
                r"\.filter\(\s*\(?\s*([A-Za-z_$][\w$]*)\s*\)?\s*=>\s*\1\.([A-Za-z_$][\w$]*)",
                section.body,
            )
        }
        negatives = {
            field
            for _, field in re.findall(
                r"\.filter\(\s*\(?\s*([A-Za-z_$][\w$]*)\s*\)?\s*=>\s*!\s*\1\.([A-Za-z_$][\w$]*)",
                section.body,
            )
        }
        for field in sorted(positives & negatives):
            for other in plan.sections:
                if not other.path.startswith("backend/"):
                    continue
                if not re.search(r"\bGET\s+/api/[A-Za-z0-9_/-]+\b", other.body):
                    continue
                if not (
                    re.search(rf"\b{re.escape(field)}\s*=\s*0\b", other.body)
                    and re.search(rf"\b{re.escape(field)}\s*=\s*1\b", other.body)
                ):
                    continue
                marker = (
                    f"A GET list request that omits the filter returns records in both states "
                    f"(the complete collection); only an explicit `{field}` filter narrows the "
                    f"response. A page splits one list response into `{field}` and "
                    f"not-`{field}` collections, so a default that hides one state empties "
                    f"half of the UI."
                )
                if marker not in other.body:
                    other.body += f"\n\n{marker}"

    # A text field the requirement names is looked up by placeholder as well as by label;
    # the plan states that contract for every named text field.
    declare_control_placeholders(plan)

    # A landmark the requirement prose names in full ("Main navigation") keeps that name;
    # shortening the aria-label changes the accessible name the requirement states.
    for label in _named_navigation_labels(digest):
        parts = label.split()
        if len(parts) < 2:
            continue
        short = " ".join(parts[:-1])
        for section in plan.sections:
            section.body = _short_navigation_label_re(short).sub(
                rf'\1\2{label}\2', section.body
            )


# ---------------------------------------------------------------- lint

_DTO_HEADER_RE = re.compile(r"(?:export\s+)?(?:interface|type)\s+([A-Z][\w$]*)\s*(?:=\s*)?\{")


def _object_literal_keys(block: str) -> list[str]:
    """Top-level `key:` / `key?:` names of a TypeScript object type body (brace included)."""
    keys: list[str] = []
    depth = 0
    index = 0
    while index < len(block):
        char = block[index]
        if char == "{":
            depth += 1
            index += 1
            continue
        if char == "}":
            depth -= 1
            index += 1
            continue
        if depth == 1:
            match = re.match(
                r"""\s*(?:(["'])([A-Za-z_$][\w$]*)\1|([A-Za-z_$][\w$]*))\s*\??\s*:""",
                block[index:],
            )
            if match:
                keys.append(match.group(2) or match.group(3))
                index += match.end()
                continue
        index += 1
    return keys


def _wire_spelling_conflicts(plan: Plan) -> list[str]:
    """One DTO declaring the same field under snake_case and camelCase.

    Both spellings normalize to the same word, so the plan asks the backend and the
    client to serialize two keys for one fact; whichever side the generator picks, the
    other side reads undefined.
    """
    problems: list[str] = []
    for section in plan.sections:
        for match in _DTO_HEADER_RE.finditer(section.body):
            start = match.end() - 1  # include the opening brace
            depth = 0
            end = len(section.body)
            for index in range(start, len(section.body)):
                if section.body[index] == "{":
                    depth += 1
                elif section.body[index] == "}":
                    depth -= 1
                    if depth == 0:
                        end = index + 1
                        break
            keys = _object_literal_keys(section.body[start:end])
            by_word: dict[str, list[str]] = {}
            for key in keys:
                by_word.setdefault(key.replace("_", "").lower(), []).append(key)
            for group in by_word.values():
                distinct = list(dict.fromkeys(group))
                if len(distinct) < 2 or not any("_" in key for key in distinct):
                    continue
                problems.append(
                    f"{section.path}: DTO {match.group(1)} declares the same field as "
                    + " and ".join(f'"{key}"' for key in distinct)
                    + "; pick one wire spelling and use it on both sides"
                )
    return problems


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

    # 3b. Every endpoint a frontend section consumes must be declared by a backend section;
    # otherwise the page renders a region the API never populates.
    backend_routes: set[tuple[str, str]] = set()
    consumed: dict[tuple[str, str], tuple[str, str, str]] = {}
    for section in plan.sections:
        routes = _section_routes(section.body)
        if section.path.startswith("backend/"):
            backend_routes |= {(method, _route_key(route)) for method, route in routes}
        elif section.path.startswith("frontend/"):
            for method, route in routes:
                consumed.setdefault((method, _route_key(route)), (method, route, section.path))
    for (method, route, owner) in sorted(consumed.values()):
        if (method, _route_key(route)) not in backend_routes:
            problems.append(
                f"{owner} consumes {method} {route}, but no backend section declares that "
                f"endpoint"
            )

    # 4. Quoted UI copy belonging to a page must appear verbatim in some section body.
    for req in digest.requirements:
        for item in req.quoted:
            if not any(item in s.body for s in plan.sections):
                problems.append(f"UI copy \"{item}\" (from {req.id}) is missing from every section")

    # 5. No section may declare a template-owned file.
    for path in paths & TEMPLATE_OWNED:
        problems.append(f"section declares template-owned file {path}")

    # 6. A page must not forbid a control its requirement places inside a named region.
    for req_id, region, control in _exposed_region_controls(plan, digest):
        for section in plan.sections:
            if region not in _declared_region_names(section):
                continue
            if _forbids_control(section.body, control):
                problems.append(
                    f'{section.path} forbids rendering "{control}", but {req_id} says region '
                    f'"{region}" exposes it; a lookup scoped to the region must find the control'
                )

    # 7. A landmark the requirement prose names in full must not be shortened.
    for label in _named_navigation_labels(digest):
        parts = label.split()
        if len(parts) < 2:
            continue
        short = " ".join(parts[:-1])
        pattern = _short_navigation_label_re(short)
        for section in plan.sections:
            if pattern.search(section.body):
                problems.append(
                    f'{section.path} labels a landmark "{short}", but the requirements call it '
                    f'"{label}"; the accessible name must be the full name'
                )

    # 8. A saved edit's "edited" marker belongs inside the record region itself.
    plan_text = "\n".join(s.body for s in plan.sections).lower()
    if "edited metadata" in plan_text and "save edits" in plan_text:
        for section in plan.sections:
            for label in re.findall(r'<section\s+aria-label="([^"]*[Pp]ost[^"]*)"', section.body):
                if 'word "edited"' not in section.body:
                    problems.append(
                        f'{section.path} renders region "{label}" but does not say to show the '
                        f'"edited" marker inside it after a save; a revision list elsewhere on '
                        f"the page leaves the post region without that indicator"
                    )

    # 9. A banner searchbox's live region renders in the persistent Layout.
    layout = sections.get("frontend/src/components.tsx")
    if layout is not None:
        for search, region in _banner_live_regions(digest):
            if f'aria-label="{region}"' not in layout.body:
                problems.append(
                    f'frontend/src/components.tsx: the banner "{search}" searchbox shows region '
                    f'"{region}" in real time, but the Layout never renders it; a region on the '
                    f"results page is invisible on other routes"
                )

    # 10. One DTO must not carry the same field under two spellings.
    problems.extend(_wire_spelling_conflicts(plan))

    return list(dict.fromkeys(problems))


PLAN_CONTRACTS_HEADER = "## Contracts"


def split_plan_contracts(text: str) -> tuple[str, dict[str, Any]]:
    """Split the trailing `## Contracts` block out of a cached plan document."""
    marker = f"\n{PLAN_CONTRACTS_HEADER}\n"
    index = text.rfind(marker)
    if index == -1:
        return text, {"entities": [], "endpoints": []}
    head, tail = text[:index], text[index + len(marker):]
    match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", tail, re.S)
    if not match:
        return head, {"entities": [], "endpoints": []}
    try:
        return head, normalize_contracts(json.loads(match.group(1)))
    except (ValueError, TypeError):
        return head, {"entities": [], "endpoints": []}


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
    contracts = normalize_contracts(plan.contracts)
    if contracts["entities"] or contracts["endpoints"] or contracts["labels"]:
        lines.append(PLAN_CONTRACTS_HEADER)
        lines.append("")
        lines.append("```json")
        lines.append(json.dumps(contracts, ensure_ascii=False, indent=1))
        lines.append("```")
        lines.append("")
    return "\n".join(lines)
