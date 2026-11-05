"""Database field inventory and deterministic read/write normalization."""


def normalize_record(record):
    return {mode: sorted(set(record.get(mode, []))) for mode in ("read", "write")}


def normalize_inference(result, step_ids):
    return {"requirement": normalize_record(result["requirement"]),
        "steps": {sid: normalize_record(result.get("steps", {}).get(sid, {})) for sid in step_ids}}


class StepWriteSupportError(ValueError):
    def __init__(self, rid, unsupported, step_writes):
        self.feedback = {"requirement_id": rid, "requirement_writes_without_step_write": unsupported,
            "own_step_writes": step_writes}
        super().__init__(f"Requirement {rid} writes {unsupported}, but none of its own steps writes "
            "them. Drop writes that describe data created by other flows or fixtures, or add the "
            "write to the step whose When/Then performs it.")


def require_step_write_support(rid, inferred):
    """Reject requirement writes that no own step performs; requirements without steps are unchecked."""
    if not inferred["steps"]:
        return
    supported = {field for record in inferred["steps"].values() for field in record["write"]}
    unsupported = sorted(set(inferred["requirement"]["write"]) - supported)
    if unsupported:
        raise StepWriteSupportError(rid, unsupported,
            {sid: record["write"] for sid, record in inferred["steps"].items()})


def normalize_obligations(value, tree):
    return {kind: {key: normalize_record(value.get(kind, {}).get(key, {})) for key in expected}
        for kind, expected in (("requirements", tree.requirements), ("steps", tree.steps))}
