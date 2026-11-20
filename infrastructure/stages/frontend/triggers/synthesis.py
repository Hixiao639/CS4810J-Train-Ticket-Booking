"""Design complete triggers, without frontend obligation or semantic gates."""

import json

from infrastructure.stages.frontend.triggers.prompts import INSTRUCTIONS
from infrastructure.stages.frontend.triggers.design import (
    apply_decomposition, empty_triggers, relevant_pages, trigger_obligations, unloaded_renderings,
    unreachable_controls, missing_navigations)
from infrastructure.utils.files import save_json
from infrastructure.shared.agent.proposals import propose_json


REPAIR = ("Each listed page shows these controls only after the named variable changes, and only "
    "another page's trigger changes it, so opening the page's URL directly never shows them. Make each "
    "page's entry establish that state: add or update a mount trigger whose source is the page's root "
    "element, writing the variable from persisted or server state (for a session, call the API that "
    "reports the current user and write the anonymous or signed-in value). Return only the new or "
    "changed triggers; requirement_triggers is [] and step_triggers is {}.")


def synthesize_triggers(arc_dir, ui, tree, backend, contexts, model, console, max_attempts=10):
    """Design each requirement's triggers and record pages whose values are never reloaded.

    The reload finding is saved beside the design as evidence for later diagnosis. It is
    deliberately not an acceptance gate: see `unloaded_renderings`.
    """
    result = empty_triggers(tree)
    for rid in tree.leaves:
        label = f"Trigger design {rid}"
        if not relevant_pages(ui, rid):
            continue
        request = {"requirement": contexts[rid], "ui": ui,
            "existing_triggers": result["triggers"], "backend_apis": backend["apis"]}
        def accept(proposal):
            updated = apply_decomposition(result, proposal, rid)
            derived = {tid: trigger_obligations(updated["triggers"][tid], backend)
                for tid in updated["requirements"][rid]}
            console.show(label + " | Derived DB effects", json.dumps(derived, ensure_ascii=False, indent=2))
            return updated

        result, _ = propose_json(model, INSTRUCTIONS, request, accept, console, label, max_attempts)
        console.artifact("frontend_triggers", result, label)
        save_json(arc_dir / "frontend_triggers.json", result)
    # Checked on the finished design: an earlier requirement's page can gain its entry
    # trigger from a later requirement, so a per-requirement gate would be order-dependent.
    hidden = unreachable_controls(ui, result["triggers"])
    if hidden:
        console.show("Trigger design | Controls a direct visit never shows", json.dumps(hidden, ensure_ascii=False, indent=2))
        request = {"ui": ui, "existing_triggers": result["triggers"], "backend_apis": backend["apis"],
            "unreachable_controls": hidden, "repair": REPAIR}
        def accept_repair(proposal):
            # Mount triggers of a page in scope are implemented with every requirement on
            # that page, so the repair needs no requirement association of its own.
            updated = {**result, "triggers": {**result["triggers"], **proposal["triggers"]}}
            remaining = unreachable_controls(ui, updated["triggers"])
            if remaining:
                raise ValueError("Controls still hidden on a direct visit: " + json.dumps(remaining))
            return updated
        try:
            result, _ = propose_json(model, INSTRUCTIONS, request, accept_repair, console,
                "Trigger design | Page entry state", max_attempts)
        except Exception as error:  # noqa: BLE001 - keep the design; stage 12 can still repair
            console.show("Trigger design | Page entry repair failed", str(error)[-2000:])
        save_json(arc_dir / "frontend_triggers.json", result)
    navigations = missing_navigations(ui, result["triggers"])
    if navigations:
        console.show("Trigger design | Compiler navigation for designed destinations",
            json.dumps({tid: t["compiler_owned"]["navigate"] for tid, t in navigations.items()}, indent=2))
        result["triggers"].update(navigations)
        save_json(arc_dir / "frontend_triggers.json", result)
    # Recorded after the last requirement so the finding reflects the finished design.
    # Written beside the design rather than into it: the design artifact stays limited to
    # triggers and their requirement associations, and this is evidence for diagnosis.
    findings = unloaded_renderings(ui, result["triggers"])
    if findings:
        console.show("Trigger design | Pages that never reload a displayed value",
            json.dumps(findings, ensure_ascii=False, indent=2))
    save_json(arc_dir / "frontend_triggers.json", result)
    save_json(arc_dir / "trigger_reload_diagnosis.json", findings)
    return result
