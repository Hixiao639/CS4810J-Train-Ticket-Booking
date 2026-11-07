"""Design complete triggers, without frontend obligation or semantic gates."""

import json

from infrastructure.stages.frontend.triggers.prompts import INSTRUCTIONS
from infrastructure.stages.frontend.triggers.design import (
    apply_decomposition, empty_triggers, relevant_pages, trigger_obligations, unwritten_renderings)
from infrastructure.utils.files import save_json
from infrastructure.shared.agent.proposals import propose_json


def uncovered_rendering_error(findings):
    """Report pages whose displayed values have no writer, so design can add the missing read."""
    detail = "; ".join(f"{pid} displays {', '.join(names)}" for pid, names in sorted(findings.items()))
    return ValueError(f"Every page that displays a value needs a trigger on that page to load it: {detail}. "
        "Add a mount trigger that reads the persisted value, or extend the existing mount trigger "
        "for that page to write it.")


def synthesize_triggers(arc_dir, ui, tree, backend, contexts, model, console, max_attempts=10):
    result = empty_triggers(tree)
    for rid in tree.leaves:
        label = f"Trigger design {rid}"
        if not relevant_pages(ui, rid):
            continue
        request = {"requirement": contexts[rid], "ui": ui,
            "existing_triggers": result["triggers"], "backend_apis": backend["apis"]}
        def accept(proposal):
            updated = apply_decomposition(result, proposal, rid)
            # Check the whole design, not this requirement's subset: a page that belongs
            # to another requirement can be the one missing its read.
            uncovered = unwritten_renderings(ui, updated["triggers"])
            if uncovered:
                raise uncovered_rendering_error(uncovered)
            derived = {tid: trigger_obligations(updated["triggers"][tid], backend)
                for tid in updated["requirements"][rid]}
            console.show(label + " | Derived DB effects", json.dumps(derived, ensure_ascii=False, indent=2))
            return updated

        result, _ = propose_json(model, INSTRUCTIONS, request, accept, console, label, max_attempts)
        console.artifact("frontend_triggers", result, label)
        save_json(arc_dir / "frontend_triggers.json", result)
    save_json(arc_dir / "frontend_triggers.json", result)
    return result
