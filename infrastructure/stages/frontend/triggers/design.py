"""Frontend triggers and database effects derived from their API actions."""

from copy import deepcopy

from infrastructure.stages.frontend.ui.design import page_context, page_elements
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
