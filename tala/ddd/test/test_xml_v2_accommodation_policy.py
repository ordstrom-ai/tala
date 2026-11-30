from pathlib import Path

import pytest

from tala.ddd.ddd_xml_v2_frontend import DDDXMLV2Frontend
from tala.ddd.xml_v2_named_plans import XMLV2NamedPlanCompiler
from tala.ddd.xml_v2_ontology import XMLV2OntologySynthesizer
from tala.model.domain import Domain
from tala.utils.json_api import IncludedObject

POLICY_FIXTURE = Path(__file__).parent / "fixtures" / "xml_v2" / "accommodation_policy.xml"


class TestXMLV2AccommodationPolicy:
    def test_compiles_policies_per_named_plan_and_restores_them_through_json_api(self):
        self.given_the_accommodation_policy_file()

        self.when_the_named_plans_are_compiled()
        self.when_the_domain_is_restored_from_json_api()

        self.then_the_allowlist_and_feedback_survive_the_round_trip()
        self.then_the_alternative_named_plan_is_explicitly_blocked()
        self.then_omitted_policy_and_feedback_only_policy_keep_their_context_defaults()
        self.then_resolve_goals_work_as_targets_and_sources_after_restore()

    def given_the_accommodation_policy_file(self):
        self.source = POLICY_FIXTURE.read_text(encoding="utf-8")
        self.source_path = str(POLICY_FIXTURE)

    def when_the_named_plans_are_compiled(self):
        parsed = DDDXMLV2Frontend().parse(self.source, source_path=self.source_path)
        self.ontology = XMLV2OntologySynthesizer().synthesize(parsed.domain).ontology
        self.result = XMLV2NamedPlanCompiler().compile(parsed.domain, self.ontology, ddd_name="reception")

    def when_the_domain_is_restored_from_json_api(self):
        if self.result.domain is None:
            self.restored = None
            return
        data = self.result.domain.as_json_api_dict()
        self.restored = Domain.create_from_json_api_data(data["data"], IncludedObject(data["included"]), self.ontology)

    def then_the_allowlist_and_feedback_survive_the_round_trip(self):
        assert self.result.diagnostics == ()
        target = self.restored.get_goal_for_plan_id("collect-name")
        policy = self.restored.get_accommodation_policy(target)
        original = self.result.domain.get_accommodation_policy(target)
        assert policy == original
        assert not policy.feedback
        assert not policy.blocked
        source, = policy.from_plans
        assert source.action.name == "open_door"
        assert source.selected_plan_id == "open-door"
        goal, = policy.from_goals
        assert goal.action.name == "greet_visitor"

    def then_the_alternative_named_plan_is_explicitly_blocked(self):
        alternate = self.restored.get_goal_for_plan_id("collect-badge")
        policy = self.restored.get_accommodation_policy(alternate)
        assert policy.blocked

    def then_omitted_policy_and_feedback_only_policy_keep_their_context_defaults(self):
        omitted = self.restored.get_goal_for_plan_id("open-door")
        assert self.restored.get_accommodation_policy(omitted) is None
        silent = self.restored.get_goal_for_plan_id("silent-default")
        policy = self.restored.get_accommodation_policy(silent)
        assert not policy.feedback
        assert not policy.blocked and not policy.from_plans and not policy.from_goals

    def then_resolve_goals_work_as_targets_and_sources_after_restore(self):
        resolve_target = self.restored.get_goal_for_plan_id("resolve-location")
        assert resolve_target.is_resolve_goal()
        policy = self.restored.get_accommodation_policy(resolve_target)
        assert not policy.feedback
        source_plan, = policy.from_plans
        assert source_plan.is_resolve_goal()
        assert source_plan.selected_plan_id == "resolve-price"
        assert source_plan.question == self.ontology.create_wh_question("price")
        blocked_target = self.restored.get_goal_for_plan_id("resolve-price-alternate")
        assert self.restored.get_accommodation_policy(blocked_target).blocked
        perform_target = self.restored.get_goal_for_plan_id("collect-from-resolve")
        source_goal, = self.restored.get_accommodation_policy(perform_target).from_goals
        assert source_goal.is_resolve_goal()
        assert source_goal.question == self.ontology.create_wh_question("price")
        assert source_goal.selected_plan_id is None

    @pytest.mark.parametrize(
        "target_id,top_id,default_context_allowed,expected", [
            ("collect-name", "open-door", False, True),
            ("collect-name", "open-door-alternate", True, False),
            ("collect-name", "greet", False, True),
            ("collect-name", None, True, False),
            ("collect-badge", "open-door", True, False),
            ("silent-default", "open-door", False, False),
            ("silent-default", None, True, True),
            ("resolve-location", "resolve-price", False, True),
            ("resolve-location", "resolve-price-alternate", True, False),
            ("resolve-location", "greet", False, True),
            ("resolve-price-alternate", "greet", True, False),
            ("collect-from-resolve", "resolve-price", False, True),
            ("collect-from-resolve", "resolve-price-alternate", False, True),
            ("collect-from-resolve", "greet", True, False),
        ]
    )
    def test_uses_the_supplied_top_goal_and_exact_plan_id_for_the_context_gate(
        self, target_id, top_id, default_context_allowed, expected
    ):
        self.given_the_accommodation_policy_file()

        self.when_the_named_plans_are_compiled()
        self.when_the_policy_checks_the_top_goal(target_id, top_id, default_context_allowed)

        self.then_the_context_gate_has_the_expected_result(expected)

    def when_the_policy_checks_the_top_goal(self, target_id, top_id, default_context_allowed):
        domain = self.result.domain
        policy = domain.get_accommodation_policy(domain.get_goal_for_plan_id(target_id))
        top_goal = domain.get_goal_for_plan_id(top_id) if top_id is not None else None
        self.allowed = policy.allows_context(top_goal, default_context_allowed=default_context_allowed)

    def then_the_context_gate_has_the_expected_result(self, expected):
        assert self.allowed is expected

    @pytest.mark.parametrize("source_goal", ["", '<perform action="unknown"/>', '<resolve predicate="unknown"/>'])
    def test_reports_an_incomplete_or_unknown_source_goal_without_emitting_a_domain(self, source_goal):
        self.given_a_plan_with_an_invalid_accommodation_goal(source_goal)

        self.when_the_named_plans_are_compiled()

        self.then_the_source_goal_error_has_a_location()

    def given_a_plan_with_an_invalid_accommodation_goal(self, source_goal):
        self.source_path = "invalid-accommodation.xml"
        self.source = f'''<domain version="2" id="reception">
  <plan id="collect-name"><goal><perform action="collect_name"/></goal>
    <accommodation><from-goal>{source_goal}</from-goal></accommodation>
    <content/>
  </plan>
</domain>'''

    def then_the_source_goal_error_has_a_location(self):
        assert self.result.domain is None
        diagnostic, = self.result.diagnostics
        assert diagnostic.code == "DDD2_UNSUPPORTED_NAMED_PLAN_COMPILATION"
        assert diagnostic.severity == "error"
        assert diagnostic.location.source_path == self.source_path
        assert diagnostic.location.line == 3

    def test_resolve_support_does_not_enable_an_unimplemented_runtime_jump(self):
        self.given_a_named_jump_to_a_resolve_plan()

        self.when_the_named_plans_are_compiled()

        self.then_the_jump_target_has_a_source_diagnostic()

    def given_a_named_jump_to_a_resolve_plan(self):
        self.source_path = "resolve-jump.xml"
        self.source = '''<domain version="2" id="reception">
  <plan id="start"><goal><perform action="start"/></goal>
    <content><jumpto plan="price"/></content>
  </plan>
  <plan id="price"><goal><resolve predicate="price" sort="string"/></goal><content/></plan>
</domain>'''

    def then_the_jump_target_has_a_source_diagnostic(self):
        assert self.result.domain is None
        diagnostic, = self.result.diagnostics
        assert "jumpto" in diagnostic.message and "perform" in diagnostic.message
        assert diagnostic.location.source_path == self.source_path
        assert diagnostic.location.line == 3


class TestV2AccommodationFeedbackContract:
    def test_v2_rejects_the_competing_v1_feedback_attribute(self):
        self.given_v1_feedback_syntax_inside_a_v2_plan()

        self.when_the_document_is_parsed()

        self.then_the_attribute_is_rejected_with_policy_guidance()

    def given_v1_feedback_syntax_inside_a_v2_plan(self):
        self.source = '''<domain version="2" id="reception">
  <plan id="collect" accommodate-without-feedback="true">
    <goal><perform action="collect_name"/></goal><content/>
  </plan>
</domain>'''

    def when_the_document_is_parsed(self):
        self.parsed = DDDXMLV2Frontend().parse(self.source, source_path="reception-v2.xml")

    def then_the_attribute_is_rejected_with_policy_guidance(self):
        assert self.parsed.domain is None
        diagnostic, = self.parsed.diagnostics
        assert diagnostic.code == "DDD2_REMOVED_ACCOMMODATION_ATTRIBUTE"
        assert diagnostic.location.source_path == "reception-v2.xml"
        assert diagnostic.location.line == 2
        assert '<accommodation feedback="false"/>' in diagnostic.message
