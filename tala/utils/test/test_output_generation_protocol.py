from copy import deepcopy

import pytest

from tala.utils.output_generation_protocol import (
    GenerationControlProtocolError,
    normalize_control_request,
    validate_control_result,
)


class TestOutputGenerationProtocol:
    def given_a_proposal_scope(self):
        self.scope = {
            "schema_version": 1, "offer_id": "offer-1", "session_id": "session-1", "turn_id": "turn-1",
            "turn_generation": 1, "proposal_id": "proposal-1",
        }

    @pytest.mark.parametrize("cancellation", [False, True])
    def test_normalization_preserves_identity_but_removes_transport_correlation(self, cancellation):
        self.given_a_proposal_scope()
        self.given_a_status_or_cancellation_request(cancellation)
        self.when_the_control_request_is_normalized(cancellation)
        self.then_only_semantic_control_fields_remain()

    def given_a_status_or_cancellation_request(self, cancellation):
        self.request = {**self.scope, "request_id": "correlation-1"}
        if cancellation:
            self.request.update({"operation_id": "cancel-1", "expected_context_version": "context-1"})

    def when_the_control_request_is_normalized(self, cancellation):
        self.normalized = normalize_control_request(self.request, cancellation=cancellation)

    def then_only_semantic_control_fields_remain(self):
        assert self.normalized == {name: value for name, value in self.request.items() if name != "request_id"}
        assert self.request["request_id"] == "correlation-1"

    @pytest.mark.parametrize("field,value", [
        ("schema_version", 2), ("schema_version", 1.0), ("turn_generation", True), ("turn_generation", 1.0),
        ("proposal_id", "\ninvalid"), ("proposal_id", "å" * 200), ("session_snapshot", {"tis": "injected"}),
    ])
    def test_malformed_status_requests_cannot_become_control_identity(self, field, value):
        self.given_a_proposal_scope()
        self.given_a_malformed_request(field, value)
        self.when_the_invalid_request_is_normalized()
        self.then_the_invalid_request_is_rejected()

    def given_a_malformed_request(self, field, value):
        self.request = {**self.scope, field: value}

    def when_the_invalid_request_is_normalized(self):
        try:
            normalize_control_request(self.request)
        except GenerationControlProtocolError as error:
            self.error = error
        else:
            self.error = None

    def then_the_invalid_request_is_rejected(self):
        assert self.error is not None

    @pytest.mark.parametrize("status", ["permitted", "cancelled", "playback_closed"])
    def test_results_identify_the_requested_proposal_and_distinguish_stop_intent(self, status):
        self.given_a_proposal_scope()
        self.given_a_control_result(status)
        self.when_the_control_result_is_validated()
        self.then_the_validated_result_preserves_the_authoritative_status()

    def given_a_control_result(self, status):
        self.result = {
            **self.scope, "context_version": "context-1", "status": status,
            "cancellation_operation_id": "cancel-1" if status == "cancelled" else None, "replayed": False,
        }

    def when_the_control_result_is_validated(self):
        try:
            self.validated = validate_control_result(self.result, self.scope)
        except GenerationControlProtocolError as error:
            self.error = error
        else:
            self.error = None

    def then_the_validated_result_preserves_the_authoritative_status(self):
        assert self.error is None
        assert self.validated == self.result
        assert self.validated is not self.result

    @pytest.mark.parametrize("field,value", [
        ("proposal_id", "old-proposal"), ("offer_id", "other-offer"), ("turn_generation", 2),
        ("status", "cancelled"), ("cancellation_operation_id", "unexpected"), ("replayed", "yes"),
        ("context_version", "\ninvalid"), ("tis", "must-not-be-a-control-result"),
    ])
    def test_stale_or_inconsistent_results_cannot_grant_generation_permission(self, field, value):
        self.given_a_proposal_scope()
        self.given_a_control_result("permitted")
        self.given_a_stale_or_inconsistent_result(field, value)
        self.when_the_control_result_is_validated()
        self.then_no_generation_permission_is_accepted()

    def given_a_stale_or_inconsistent_result(self, field, value):
        self.result = deepcopy(self.result)
        self.result[field] = value

    def then_no_generation_permission_is_accepted(self):
        assert self.error is not None
