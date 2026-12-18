"""Bounded deterministic serialization of JSON-compatible FHIR resources."""

import json
from decimal import Decimal

from . import MappingError

MAX_BYTES = 8 * 1024 * 1024


def fhir_json(resource: dict) -> bytes:
    """Encode exact decimal fractions without accepting arbitrary Python objects."""
    output = bytearray()

    def emit(token: str) -> None:
        try:
            encoded = token.encode("utf-8")
        except UnicodeError:
            raise MappingError("invalid_fhir_unicode") from None
        if len(output) + len(encoded) > MAX_BYTES:
            raise MappingError("fhir_payload_limit")
        output.extend(encoded)

    def visit(value: object, depth: int) -> None:
        if depth > 32:
            raise MappingError("fhir_nesting_limit")
        if type(value) is dict:
            emit("{")
            for index, (key, child) in enumerate(value.items()):
                if type(key) is not str:
                    raise MappingError("invalid_fhir_json_key")
                if index:
                    emit(",")
                visit(key, depth + 1)
                emit(":")
                visit(child, depth + 1)
            emit("}")
        elif type(value) is list:
            emit("[")
            for index, child in enumerate(value):
                if index:
                    emit(",")
                visit(child, depth + 1)
            emit("]")
        elif type(value) is Decimal:
            if not value.is_finite() or abs(value.adjusted()) > 1024 or len(value.as_tuple().digits) > 1024 or (
                abs(value.as_tuple().exponent) > 1024
            ):
                raise MappingError("invalid_fhir_decimal")
            emit(format(value, "f"))
        elif value is None or type(value) in (str, bool, int):
            if (type(value) is str and len(value) > MAX_BYTES) or (type(value) is int and value.bit_length() > 1024):
                raise MappingError("fhir_payload_limit")
            emit(json.dumps(value, ensure_ascii=False))
        else:
            raise MappingError("unsupported_fhir_json_value")

    if type(resource) is not dict:
        raise MappingError("invalid_fhir_resource")
    visit(resource, 0)
    return bytes(output)
