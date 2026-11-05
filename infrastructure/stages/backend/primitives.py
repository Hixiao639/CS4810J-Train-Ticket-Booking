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
            "response_shape": {"apis": "object of complete new/updated API definitions",
                "requirement_apis": "array of API IDs for the CURRENT requirement, including reused IDs"}}
        super().__init__("Return both top-level keys: apis (object) and requirement_apis "
            "(array of string API IDs). API definitions alone are incomplete; do not infer "
            "the current requirement's associations from all returned API definitions.")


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


def apply_decomposition(design, response, rid, obligations, tree=None):
    if (not isinstance(response, dict) or not isinstance(response.get("apis"), dict)
            or not isinstance(response.get("requirement_apis"), list)
            or any(not isinstance(aid, str) for aid in response["requirement_apis"])):
        raise ApiProposalFormatError(rid, response)
    result = deepcopy(design)
    result["apis"].update(deepcopy(response["apis"]))
    result["requirements"][rid] = response["requirement_apis"]
    validate_design(result, obligations, complete=False, tree=tree)
    return result
