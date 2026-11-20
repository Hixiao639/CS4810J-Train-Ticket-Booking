"""Frontend triggers and database effects derived from their API actions."""

from copy import deepcopy

from infrastructure.stages.frontend.ui.design import page_context, page_elements, visible
from infrastructure.stages.database.obligations.rules import union


def empty_triggers(tree):
    return {"triggers": {}, "requirements": {rid: [] for rid in tree.requirements},
        "steps": {sid: [] for sid in tree.steps}}


def relevant_pages(ui, rid):
    selected = set(ui["requirements"].get(rid, []))
    return {pid: page_context(ui, pid) for pid in ui["pages"] if selected.intersection(page_elements(ui, pid))}


def api_ids(trigger):
    return {action["api"] for action in trigger["action"] if action["kind"] == "api"}


def trigger_obligations(trigger, backend):
    """Compute DB R/W for implementation context, without frontend coverage gates."""
    return union(backend["apis"][aid] for aid in api_ids(trigger))


def apply_decomposition(current, proposal, rid):
    updated = deepcopy(current)
    updated["triggers"].update(deepcopy(proposal["triggers"]))
    updated["requirements"][rid] = proposal["requirement_triggers"]
    updated["steps"].update(deepcopy(proposal.get("step_triggers", {})))
    return updated


def rendered_variables(ui, pid):
    """Variables one page's subtree reads, including visibility conditions."""
    names = set()
    for node in page_elements(ui, pid).values():
        names.update(node.get("data", []))
        rule = node.get("prop", {}).get("visible")
        if isinstance(rule, dict) and rule.get("var"):
            names.add(rule["var"])
    return names


def entry_writes(ui, triggers, pid):
    """Variables written by the trigger that runs when this page is entered."""
    root = ui["pages"][pid]["root"]
    return {name for trigger in triggers.values()
        if trigger["source"] == root and trigger["event"] == "mount"
        for name in trigger.get("write", [])}


def user_written_variables(ui):
    """Variables a native editable element owns, so their value is current user input."""
    return {name for node in ui["elements"].values() if "user_write" in node.get("mode", [])
        for name in node.get("data", [])}


def unloaded_renderings(ui, triggers):
    """Diagnose pages that display a persisted value their page entry never reloads.

    Reported as evidence, not as an acceptance gate. The shape it looks for is real:
    the detail page displays saved tags that only the create form writes, its mount
    trigger re-reads the name and description but not the tags, and no test on the
    requirement that writes the value can observe the gap.

    It stays diagnostic because the same shape also covers values that are correctly
    page-local: a submit result written by the page's own click trigger, or a value a
    native input owns, also has no `write` on the entry trigger and is not persisted
    data that must be reloaded. Nothing in the design artifact separates those two
    cases, so treating the finding as a failure would reject valid designs, and
    reporting it while a requirement is still being designed would be order-dependent.
    """
    written = {name for trigger in triggers.values() for name in trigger.get("write", [])}
    exempt = user_written_variables(ui)
    findings = {}
    for pid in ui["pages"]:
        missing = rendered_variables(ui, pid) & written - entry_writes(ui, triggers, pid) - exempt
        if missing:
            findings[pid] = sorted(missing)
    return findings


CONTROL_TYPES = {"button", "link", "input", "checkbox", "select", "form"}


def unreachable_controls(ui, triggers):
    """Controls a direct visit can never show, because only another page writes their state.

    A test opens a page with page.goto and expects its controls. A control hidden by a
    rule on variable V, where V's initial value hides it, appears only once V changes.
    If neither the page's entry trigger nor any trigger on the page writes V, nothing
    on a fresh load ever changes it: a Stack Overflow Lite run showed Log in and Sign up
    only when session.state equals "anonymous", started it at "unknown", and wrote it
    only from the login page, so all 27 official tests stopped at the header.

    Only controls are reported. A message hidden until something happens is normal;
    a control that never appears on a page's own URL is not.
    """
    defaults = {name: binding.get("initial") for name, binding in ui["bindings"].items()}
    findings = {}
    for pid in ui["pages"]:
        elements = page_elements(ui, pid)
        local = {name for trigger in triggers.values() if trigger["source"] in elements
            for name in trigger.get("write", [])}
        missing = {}
        for uid, node in elements.items():
            rule = node.get("prop", {}).get("visible")
            if node.get("type") not in CONTROL_TYPES or not isinstance(rule, dict):
                continue
            name = rule.get("var")
            if name in local or name not in defaults or visible(ui, uid, defaults):
                continue
            if any(name in trigger.get("write", []) for trigger in triggers.values()):
                missing.setdefault(name, []).append(uid)
        if missing:
            findings[pid] = missing
    return findings


def missing_navigations(ui, triggers):
    """Designed navigation controls that no trigger implements.

    The UI design records where a control leads in prop.destination (a page root). The
    trigger design is free text written per requirement, and a control used by every
    requirement but owned by none is easily left out: a Stack Overflow Lite run had a
    Log in button with destination=login page and no click trigger, so the header's
    Log in did nothing and every official test that signs in stopped there.

    Returns {trigger id: record} for controls with a destination root and no click or
    submit trigger. A link with an href is left alone: the browser follows it.
    """
    roots = {page["root"]: pid for pid, page in ui["pages"].items()}
    handled = {trigger["source"] for trigger in triggers.values() if trigger["event"] in ("click", "submit")}

    def in_form(uid):
        current, seen = ui["elements"].get(uid, {}).get("parent"), set()
        while current in ui["elements"] and current not in seen:
            seen.add(current)
            if ui["elements"][current].get("type") == "form":
                return True
            current = ui["elements"][current].get("parent")
        return False

    created = {}
    for uid, node in ui["elements"].items():
        prop = node.get("prop", {})
        target = prop.get("destination")
        # A control inside a form submits it; its destination is where a successful
        # submission leads, which the form's own trigger decides after the API call.
        if target not in roots or uid in handled or node.get("type") not in ("button", "link") or in_form(uid):
            continue
        if node.get("type") == "link" and prop.get("href"):
            continue
        created["TR-nav-" + uid] = {"source": uid, "event": "click", "guard": None, "read": [], "write": [],
            "action": [{"kind": "ui", "ui": target, "description": f"Navigate to page {roots[target]}."}],
            "compiler_owned": {"navigate": roots[target]}}
    return created
