# Output generation control

`tala.utils.output_generation_protocol` provides versioned JSON schemas and
validation helpers for identifying a proposal generation and checking its
control status. The module performs no network requests or state changes.

## Scope and requests

Version 1 scopes contain `schema_version`, `offer_id`, `session_id`, `turn_id`,
`turn_generation`, and `proposal_id`. Identifiers are opaque, nonempty strings
of at most 256 UTF-8 bytes without control characters. Versions and generations
must be positive integers, not booleans or floating-point values.

Use `normalize_control_request(request)` for status requests. Pass
`cancellation=True` for cancellation requests, which additionally require
`operation_id` and `expected_context_version`. Optional `request_id` metadata
is validated but excluded from the normalized semantic request.

## Results

`validate_control_result(result, scope)` validates a detached copy of the
result and requires it to identify the requested scope. Supported statuses are:

- `permitted`
- `cancelled`
- `playback_closed`

A cancelled result requires `cancellation_operation_id`; the other statuses
require that field to be null. Results also contain `context_version` and a
boolean `replayed` flag. These statuses do not establish model completion,
transport delivery or playback evidence.

Unknown fields, malformed identifiers, unsupported versions, inconsistent
status fields and mismatched scopes raise `GenerationControlProtocolError`.
Input dictionaries are not modified.
