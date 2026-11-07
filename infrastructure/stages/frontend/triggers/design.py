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


def page_writes(ui, triggers, pid):
    """Variables written by any trigger that fires on a page's own elements."""
    inside = set(page_elements(ui, pid))
    return {name for trigger in triggers.values() if trigger["source"] in inside
        for name in trigger.get("write", [])}


def unwritten_renderings(ui, triggers):
    """Find pages that display a variable no trigger on that page ever writes.

    A page renders a persisted value that only another page's trigger writes: the
    detail page shows the saved tags that the create form submits. Nothing on the
    detail page re-reads it, so the rendered text stays at its design-time sample and
    no test on the writing requirement can observe the gap. This is the structural
    counterpart to the runtime symptom, so it is reported before implementation.
    Blank results are dropped so an empty design reports nothing.
    """
    written = {name for trigger in triggers.values() for name in trigger.get("write", [])}
    findings = {pid: sorted(rendered_variables(ui, pid) & written - page_writes(ui, triggers, pid))
        for pid in ui["pages"]}
    return {pid: names for pid, names in findings.items() if names}
