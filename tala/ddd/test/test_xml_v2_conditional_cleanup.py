from pathlib import Path

from tala.ddd.ddd_xml_v2_frontend import DDDXMLV2Frontend
from tala.ddd.xml_v2_named_plans import XMLV2NamedPlanCompiler
from tala.ddd.xml_v2_ontology import XMLV2OntologySynthesizer
from tala.model import condition, plan_item
from tala.model.domain import Domain
from tala.model.proposition import PredicateProposition
from tala.utils.json_api import IncludedObject

FIXTURE = Path(__file__).parent / "fixtures" / "xml_v2" / "conditional_cleanup.xml"


class TestXMLV2ConditionalCleanup:
    def test_assumptions_conditional_branches_and_downdate_rules_round_trip(self):
        self.given_the_conditional_notice_plan()

        self.when_the_notice_plan_is_compiled()
        self.when_the_domain_is_restored_from_json_api()

        self.then_shared_assumptions_and_insistence_are_unchanged()
        self.then_the_condition_includes_the_private_belief_check_and_both_branches()
        self.then_downdate_configuration_retains_the_condition_and_forget_item()

    def given_the_conditional_notice_plan(self):
        self.source = FIXTURE.read_text(encoding="utf-8")

    def when_the_notice_plan_is_compiled(self):
        parsed = DDDXMLV2Frontend().parse(self.source, source_path=str(FIXTURE))
        self.ontology = XMLV2OntologySynthesizer().synthesize(parsed.domain).ontology
        self.compiled = XMLV2NamedPlanCompiler().compile(parsed.domain, self.ontology, ddd_name="fixture")

    def when_the_domain_is_restored_from_json_api(self):
        if self.compiled.domain is not None:
            data = self.compiled.domain.as_json_api_dict()
            self.restored = Domain.create_from_json_api_data(
                data["data"], IncludedObject(data["included"]), self.ontology
            )
            self.goal = self.restored.get_goal_for_plan_id("announce")
            self.items = list(self.restored.get_plan(self.goal).iter_stack())
            self.predicate = self.ontology.get_predicate("notice")
            self.ready = PredicateProposition(
                self.predicate, self.ontology.create_individual("Ready", self.predicate.sort)
            )

    def then_shared_assumptions_and_insistence_are_unchanged(self):
        assert self.compiled.diagnostics == ()
        shared, issue, _ = self.items
        assert shared == plan_item.AssumeShared(self.ready)
        assert issue == plan_item.AssumeIssue(self.ontology.create_wh_question("notice"), insist=True)
        assert issue.should_insist

    def then_the_condition_includes_the_private_belief_check_and_both_branches(self):
        branch = self.items[-1]
        assert branch.condition == condition.AndCondition([
            condition.HasSharedValue(self.predicate),
            condition.NotCondition(condition.InPrivateBeliefs(self.ready))
        ])
        assert branch.consequent == [plan_item.Assume(self.ready)]
        assert branch.alternative == [plan_item.Forget(self.predicate)]

    def then_downdate_configuration_retains_the_condition_and_forget_item(self):
        assert list(self.restored.get_downdate_conditions(self.goal)) == [condition.HasSharedValue(self.predicate)]
        assert self.restored.get_postplan(self.goal) == [plan_item.Forget(self.predicate)]

    def test_a_not_condition_cannot_have_two_children(self):
        self.given_the_notice_plan_with_two_conditions_inside_not()

        self.when_the_notice_plan_is_compiled()

        self.then_the_invalid_not_expression_is_reported_at_its_source()

    def given_the_notice_plan_with_two_conditions_inside_not(self):
        self.given_the_conditional_notice_plan()
        self.source = self.source.replace("</not>", '<has-shared-value predicate="notice"/></not>')

    def then_the_invalid_not_expression_is_reported_at_its_source(self):
        assert self.compiled.domain is None
        diagnostic, = self.compiled.diagnostics
        assert "exactly one condition" in diagnostic.message
        assert diagnostic.location.line == 11
