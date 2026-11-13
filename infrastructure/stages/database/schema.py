"""Incremental entity and field updates."""

from copy import deepcopy


class UndefinedRelatedFieldError(ValueError):
    def __init__(self, undefined, patch):
        self.feedback = {"related_fields_not_in_schema": undefined,
            "response_top_level_keys": sorted(patch)}
        super().__init__(f"related_fields {undefined} are not defined in the resulting schema. Define "
            "each field under entities.<Entity>.fields (check that every entity is nested inside "
            "entities) or remove it from related_fields.")


def require_defined_related_fields(schema, patch):
    defined = {f"{name}.{field}" for name, entity in schema["entities"].items() for field in entity["fields"]}
    undefined = sorted(set(patch["related_fields"]) - defined)
    if undefined:
        raise UndefinedRelatedFieldError(undefined, patch)


def apply_patch(schema, patch):
    result = deepcopy(schema)
    for name, update in patch["entities"].items():
        existing = result["entities"].setdefault(name, {"description": "", "fields": {}})
        if "description" in update:
            existing["description"] = update["description"]
        for field, changes in update.get("fields", {}).items():
            existing["fields"].setdefault(field, {}).update(deepcopy(changes))
    return result
