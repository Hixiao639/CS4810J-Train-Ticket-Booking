"""Derive browser smoke checks from `requirements.yaml` alone.

The checks are a mechanical reading of each scenario's Given/When/Then text:
navigation targets, quoted controls to click or fill, and quoted names that must
be visible. Steps that cannot be mapped without guessing are marked
`uninterpreted` and never turned into an assertion.

Only the requirement document (and the images it references) is read. Any input
path that mentions an evaluator suite is rejected outright.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

from appgen.planner import Digest, digest_requirements

QUOTED = r"[“\"‘'`]([^”\"’'`\n]{1,80})[”\"’'`]"
CLICK_RE = re.compile(
    r"\b(?:clicks?|presses?|selects?|chooses?)\s+(?:the\s+)?(?:visible\s+)?"
    r"(button|link|tab|menu item|checkbox|option)?\s*(?:named\s+|labeled\s+|labelled\s+)?" + QUOTED,
    re.I,
)
FILL_QUOTED_RE = re.compile(
    r"\b(?:enters?|types?|fills?)\s+" + QUOTED + r"\s+(?:in)?to\s+(?:the\s+)?(?:field\s+)?" + QUOTED,
    re.I,
)
FILL_BARE_RE = re.compile(
    r"\b(?:enters?|types?|fills?)\s+" + QUOTED
    + r"\s+(?:in|into)\s+(?:the\s+)?(?:field\s+)?([A-Z][A-Za-z0-9 _-]{0,40}?)(?=,|\s+and\s+|\.|;|$)",
    re.I,
)
OPENS_RE = re.compile(r"\b(?:opens?|visits?|navigates?\s+to)\s+(?:the\s+)?(.+?)\s+page\b", re.I)
ROUTE_RE = re.compile(r"(?<![\w])(/[A-Za-z0-9_/:?=&%.-]{1,80})(?![\w])")

ROLES = {
    "button": "button",
    "link": "link",
    "tab": "tab",
    "menu item": "menuitem",
    "checkbox": "checkbox",
}


def _reject_evaluator_path(path: Path) -> None:
    if "official" in str(path).lower():
        raise SystemExit(f"refusing to derive checks from an evaluator path: {path}")


def _actions(step: str) -> tuple[list[dict], bool]:
    """Translate one `When:` line into browser actions; second value is 'understood'."""
    text = step[len("When:"):].strip() if step.startswith("When:") else step
    actions: list[dict] = []
    rest = text
    for match in FILL_QUOTED_RE.finditer(text):
        value, name = match.group(1), match.group(2)
        actions.append({"action": "fill", "name": name, "value": value})
        rest = rest.replace(match.group(0), " ")
    for match in FILL_BARE_RE.finditer(text):
        value, name = match.group(1), match.group(2).strip()
        if any(item.get("value") == value for item in actions):
            continue
        actions.append({"action": "fill", "name": name, "value": value})
        rest = rest.replace(match.group(0), " ")
    for match in CLICK_RE.finditer(text):
        role_word = (match.group(1) or "").strip().lower()
        name = match.group(2)
        actions.append({"action": "click", "name": name, "role": ROLES.get(role_word, "")})
        rest = rest.replace(match.group(0), " ")
    route = ROUTE_RE.search(rest)
    if route:
        actions.append({"action": "goto", "path": route.group(1)})
        rest = rest.replace(route.group(0), " ")
    else:
        opens = OPENS_RE.search(rest)
        if opens:
            target = opens.group(1).strip().lower()
            if "home" in target or "entry" in target or target in {"the application", "application"}:
                actions.append({"action": "goto", "path": "/"})
                rest = rest.replace(opens.group(0), " ")
    # Understood means the step produced at least one concrete browser action; the
    # remaining prose is recorded but never guessed at.
    return actions, bool(actions)


def _asserts(step: str) -> list[dict]:
    if not step.startswith("Then:"):
        return []
    text = step[len("Then:"):]
    return [{"action": "visible", "name": name} for name in re.findall(QUOTED, text)]


def derive(requirement_dir: Path) -> dict:
    _reject_evaluator_path(requirement_dir)
    digest: Digest = digest_requirements(requirement_dir)
    checks: list[dict] = []
    for req in digest.requirements:
        for index, step in enumerate(req.steps):
            if not step.startswith("When:"):
                continue
            actions, understood = _actions(step)
            following: list[str] = []
            for later in req.steps[index + 1:]:
                if not later.startswith("Then:"):
                    break
                following.append(later)
            asserts = [item for later in following for item in _asserts(later)]
            uninterpreted = [] if understood else [step]
            checks.append({
                "id": req.id,
                "name": req.name,
                "when": step,
                "actions": actions,
                "asserts": asserts,
                "uninterpreted": uninterpreted,
            })
    return {"requirement": str(requirement_dir), "checks": checks}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("requirement_dir", type=Path)
    parser.add_argument("-o", "--output", type=Path, help="Write the derived checks as JSON")
    args = parser.parse_args(argv)
    payload = derive(args.requirement_dir)
    text = json.dumps(payload, ensure_ascii=False, indent=1)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
    else:
        print(text)
    understood = sum(1 for c in payload["checks"] if not c["uninterpreted"])
    print(f"checks={len(payload['checks'])} interpreted={understood}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
