"""Requirement-to-API database obligation coverage."""

from copy import deepcopy
from infrastructure.stages.database.obligations.rules import difference, union


class ObligationCoverageError(ValueError):
    def __init__(self, rid, required, combined, gaps):
        self.feedback = {"requirement_id": rid, "required_obligations": required,
            "api_obligation_union": combined, **gaps}
        super().__init__(f"Obligation Propagation failed for {rid}: {self.feedback}")


class ApiProposalFormatError(ValueError):
    def __init__(self, rid, response):
        self.feedback = {"requirement_id": rid,
            "required_top_level_keys": ["apis", "requirement_apis"],
            "received_top_level_keys": list(response) if isinstance(response, dict) else [],
            "received_api_ids": list(response["apis"]) if isinstance(response, dict)
                and isinstance(response.get("apis"), dict) else [],
            "response_shape": {"apis": "object of complete new/updated API definitions",
                "requirement_apis": "array of API IDs for the CURRENT requirement, including reused IDs"}}
        super().__init__("Return both top-level keys: apis (object) and requirement_apis "
            "(array of string API IDs). requirement_apis is a sibling of apis, not an entry "
            "inside it; close the apis object before writing it. API definitions alone are "
            "incomplete; do not infer the current requirement's associations from all "
            "returned API definitions.")


def coverage(required, apis):
    combined = union(apis)
    return {"missing": difference(required, combined), "excess": difference(combined, required)}


def validate_design(design, obligations, complete=True, tree=None):
    """Compare read and write sets independently; no interface or schema policy."""
    expected = obligations["requirements"] if complete else design["requirements"]
    for rid in expected:
        if tree is not None and tree.children.get(rid):
            continue
        apis = [design["apis"][aid] for aid in design["requirements"].get(rid, [])]
        required = obligations["requirements"][rid]
        gaps = coverage(required, apis)
        if any(fields for gap in gaps.values() for fields in gap.values()):
            raise ObligationCoverageError(rid, required, union(apis), gaps)


def hoist_requirement_apis(response):
    """Move a requirement_apis list the model closed inside `apis` back to the top level.

    A misplaced closing brace puts the list under `apis` as if it were an API record;
    models repeat it across all repair rounds (ctrip REQ-2.14 and 12306 REQ-3.2.1 on
    2026-11-17, 10/10 proposals each). The list is moved, never invented: a top-level
    list, when present, wins and the nested copy is dropped.
    """
    if not isinstance(response, dict) or not isinstance(response.get("apis"), dict):
        return response
    nested = response["apis"].get("requirement_apis")
    if not isinstance(nested, list) or any(not isinstance(aid, str) for aid in nested):
        return response
    response = {**response, "apis": {k: v for k, v in response["apis"].items() if k != "requirement_apis"}}
    response.setdefault("requirement_apis", nested)
    return response


CONDITION_KEYS = ("precondition", "postcondition")


def default_conditions(response):
    """Give an API record that omits precondition or postcondition an empty list.

    The prompt defines [] as the value for an unconditional operation. A Lite ctrip
    run omitted both keys on a read-only fare query in all ten proposals and pass 06
    failed on a KeyError; the obligation check still validates reads and writes.
    Returns the response and the (api, key) pairs that were filled.
    """
    filled = []
    if isinstance(response, dict) and isinstance(response.get("apis"), dict):
        apis = {}
        for aid, api in response["apis"].items():
            if isinstance(api, dict) and any(key not in api for key in CONDITION_KEYS):
                api = dict(api)
                for key in CONDITION_KEYS:
                    if key not in api:
                        api[key] = []
                        filled.append((aid, key))
            apis[aid] = api
        response = {**response, "apis": apis}
    return response, filled


def apply_decomposition(design, response, rid, obligations, tree=None):
    response = hoist_requirement_apis(response)
    response, filled = default_conditions(response)
    if filled:
        print(f"API proposal for {rid}: empty conditions filled for {filled}", flush=True)
    if (not isinstance(response, dict) or not isinstance(response.get("apis"), dict)
            or not isinstance(response.get("requirement_apis"), list)
            or any(not isinstance(aid, str) for aid in response["requirement_apis"])):
        raise ApiProposalFormatError(rid, response)
    result = deepcopy(design)
    result["apis"].update(deepcopy(response["apis"]))
    result["requirements"][rid] = response["requirement_apis"]
    validate_design(result, obligations, complete=False, tree=tree)
    return result
