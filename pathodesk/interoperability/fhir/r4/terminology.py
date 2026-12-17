"""Allowlisted R4 terminology datatype representations."""

from decimal import Decimal
import json

from ....terminology.values import CodeableConcept, Coding, Quantity


def coding_fields(coding: Coding) -> dict[str, str | bool]:
    result: dict[str, str | bool] = {"system": coding.system, "code": coding.code}
    for key, value in (("version", coding.version), ("display", coding.display)):
        if value is not None:
            result[key] = value
    if coding.user_selected is True:
        result["userSelected"] = True
    return result


def concept_fields(concept: CodeableConcept) -> dict[str, object]:
    result: dict[str, object] = {}
    if concept.codings:
        result["coding"] = [coding_fields(coding) for coding in concept.codings]
    if concept.text is not None:
        result["text"] = concept.text
    return result


def quantity_fields(quantity: Quantity) -> dict[str, Decimal | str]:
    """Keep the numeric value as Decimal until a Decimal-aware JSON boundary."""
    result: dict[str, Decimal | str] = {"value": quantity.value}
    if quantity.comparator is not None:
        result["comparator"] = quantity.comparator
    if quantity.unit is not None:
        result["unit"] = quantity.unit
    if quantity.coding is not None:
        result["system"] = quantity.coding.system
        result["code"] = quantity.coding.code
    return result


def quantity_json(quantity: Quantity) -> str:
    """Encode the datatype with a decimal JSON number and original fractional precision."""
    fields = quantity_fields(quantity)
    return "{" + ",".join(
        json.dumps(key) + ":" + (format(value, "f") if isinstance(value, Decimal) else json.dumps(value))
        for key, value in fields.items()
    ) + "}"
