import json
import operator

from jsonschema import Draft7Validator, ValidationError

SCHEMA_VERSION = 1
IDENTIFIER_SCHEMA = {"type": "string", "minLength": 1, "maxLength": 256}
SCOPE_PROPERTIES = {
    "schema_version": {"type": "integer", "const": SCHEMA_VERSION},
    "offer_id": IDENTIFIER_SCHEMA,
    "session_id": IDENTIFIER_SCHEMA,
    "turn_id": IDENTIFIER_SCHEMA,
    "turn_generation": {"type": "integer", "minimum": 1},
    "proposal_id": IDENTIFIER_SCHEMA,
}
SCOPE_FIELDS = tuple(SCOPE_PROPERTIES)
STATUS_REQUEST_VALIDATOR = Draft7Validator({
    "type": "object",
    "required": list(SCOPE_FIELDS),
    "properties": {**SCOPE_PROPERTIES, "request_id": IDENTIFIER_SCHEMA},
    "additionalProperties": False,
})
CANCELLATION_REQUEST_VALIDATOR = Draft7Validator({
    "type": "object",
    "required": [*SCOPE_FIELDS, "operation_id", "expected_context_version"],
    "properties": {
        **SCOPE_PROPERTIES,
        "operation_id": IDENTIFIER_SCHEMA,
        "expected_context_version": IDENTIFIER_SCHEMA,
        "request_id": IDENTIFIER_SCHEMA,
    },
    "additionalProperties": False,
})
CONTROL_RESULT_VALIDATOR = Draft7Validator({
    "type": "object",
    "required": [*SCOPE_FIELDS, "context_version", "status", "cancellation_operation_id", "replayed"],
    "properties": {
        **SCOPE_PROPERTIES,
        "context_version": IDENTIFIER_SCHEMA,
        "status": {"enum": ["permitted", "cancelled", "playback_closed"]},
        "cancellation_operation_id": {**IDENTIFIER_SCHEMA, "type": ["string", "null"]},
        "replayed": {"type": "boolean"},
    },
    "additionalProperties": False,
    "allOf": [{
        "if": {"properties": {"status": {"const": "cancelled"}}},
        "then": {"properties": {"cancellation_operation_id": IDENTIFIER_SCHEMA}},
        "else": {"properties": {"cancellation_operation_id": {"type": "null"}}},
    }],
})


class GenerationControlProtocolError(ValueError):
    pass


def normalize_control_request(request, *, cancellation=False):
    validator = CANCELLATION_REQUEST_VALIDATOR if cancellation else STATUS_REQUEST_VALIDATOR
    request = _validated_payload(request, validator)
    return {name: value for name, value in request.items() if name != "request_id"}


def validate_control_result(result, scope):
    result = _validated_payload(result, CONTROL_RESULT_VALIDATOR)
    scope = normalize_control_request(scope)
    if any(result[name] != scope[name] for name in SCOPE_FIELDS):
        raise GenerationControlProtocolError("The result does not identify the requested proposal generation.")
    return result


def _validated_payload(payload, validator):
    try:
        payload = json.loads(json.dumps(payload, ensure_ascii=False, allow_nan=False))
        validator.validate(payload)
        _validate_integer_fields(payload)
        _validate_identifiers(payload)
    except (TypeError, ValueError, AttributeError, ValidationError) as error:
        raise GenerationControlProtocolError("Unsupported generation-control payload.") from error
    return payload


def _validate_integer_fields(payload):
    for name in ("schema_version", "turn_generation"):
        if payload[name] is True or payload[name] is False or operator.index(payload[name]) < 1:
            raise ValueError("Generation-control versions and generations must be positive integers.")


def _validate_identifiers(payload):
    for name in ("offer_id", "session_id", "turn_id", "proposal_id", "operation_id", "expected_context_version",
                 "request_id", "context_version", "cancellation_operation_id"):
        if name not in payload or payload[name] is None:
            continue
        value = payload[name]
        if not value.strip() or len(value.encode("utf-8")) > 256 or any(ord(character) < 32 for character in value):
            raise ValueError("Generation-control identifiers must be nonempty and at most 256 UTF-8 bytes.")
