# Shared proposal-generation control protocol

`tala.utils.output_generation_protocol` is the shared version-1 wire definition
used by Pipeline's proposal cancellation/status operations and NDG's observer.
It provides status/cancellation request schemas, a control-result schema, and
normalization/validation that rejects unknown fields, invalid identifiers,
boolean/floating generations, stale scopes, and inconsistent terminal receipts.
Transport request IDs are excluded from semantic cancellation identity.

The scope reuses `offer_id`, `session_id`, `turn_id`, `turn_generation` and
`proposal_id`. Results distinguish `permitted`, `cancelled`, and
`playback_closed`. These are generation-permission states, not model completion,
publisher leases, or playback receipts. Cancellation does not roll back TIS or
permit skipping unplayed selected moves. Private storage receipts remain in
Pipeline, not in Tala.

Consumers must use a Tala release containing this module. Existing released
31.14.0 does not contain it; no release/version pin is fabricated here. The
package now declares its direct JSON Schema dependency. Pipeline/NDG source
worktree tests use this source package without modifying the shared environment.
Publication must follow the approved GitHub/PyPI release path before consumer
pins, CI and deployments are prepared. Mixed old/new Pipeline readers of a
scope are not guaranteed compatible with the private cancellation field.

The Python wire validation and cross-service backend harness are implemented;
TypeScript/client fixtures, real playback, pilot budgets/privacy, and the full
#82 acceptance remain separate. No new authentication, transport infrastructure,
model call, package publication, or deployment is implied.

Local verification on 2026-11-29: all 20 new protocol cases passed; the protocol,
budget and SSE subset passed 79 cases with four existing live-service skips.
Full Tala Flake8 passed. Pipeline passed 524 application cases (18 integration
skips), and the source-configured NDG/TDM cancellation profile passed 133 cases.
Tests use source worktrees and installed shared dependencies, not released
consumer pins or a fresh CI environment. New/modified Given/When/Then bodies,
step responsibilities, assertions, determinism and cleanup were reviewed with
no actionable test-convention findings.

Submission verification: the full Tala package suite passed 1,969 tests with
seven existing skips (three source-configured backend cases and four live SSE
service cases). The repository's freshness checker covered development and
pyproject pins successfully. Full Pylint scored 10.00/10 and CI-equivalent
Flake8 passed. No shared-environment rebuild or live model call was performed.
