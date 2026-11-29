from pathlib import Path

from tala.ddd.ddd_xml_v2_frontend import DDDXMLV2Frontend
from tala.ddd.xml_v2_named_plans import XMLV2NamedPlanCompiler
from tala.ddd.xml_v2_ontology import XMLV2OntologySynthesizer
from tala.model import plan_item
from tala.model.condition import HasSharedValue, InPrivateBeliefs
from tala.model.domain import Domain
from tala.model.proposition import PredicateProposition
from tala.utils.json_api import IncludedObject

ANNOUNCEMENT_FIXTURE = Path(__file__).parent / "fixtures" / "xml_v2" / "once_announcement.xml"


class TestXMLV2OnceAnnouncement:
    def test_compiles_a_one_time_announcement_followed_by_normal_feedback_and_completion(self):
        self.given_a_plan_with_a_one_time_announcement()

        self.when_the_plan_is_compiled_with_its_synthesized_markers()
        self.when_the_compiled_plan_is_restored_from_json_api()

        self.then_the_announcement_uses_the_synthesized_marker_before_emitting_feedback()
        self.then_the_ordinary_announcement_checks_for_a_shared_value_and_completion_is_silent()

    def given_a_plan_with_a_one_time_announcement(self):
        parsed = DDDXMLV2Frontend().parse(
            ANNOUNCEMENT_FIXTURE.read_text(encoding="utf-8"), source_path=str(ANNOUNCEMENT_FIXTURE)
        )
        self.source_domain = parsed.domain
        self.synthesis = XMLV2OntologySynthesizer().synthesize(self.source_domain)

    def when_the_plan_is_compiled_with_its_synthesized_markers(self):
        self.compilation = XMLV2NamedPlanCompiler().compile(
            self.source_domain, self.synthesis.ontology, ddd_name="fixture", marker_names=self.synthesis.marker_names
        )

    def when_the_compiled_plan_is_restored_from_json_api(self):
        if self.compilation.domain is None:
            self.restored_items = ()
            return
        serialized = self.compilation.domain.as_json_api_dict()
        domain = Domain.create_from_json_api_data(
            serialized["data"], IncludedObject(serialized["included"]), self.synthesis.ontology
        )
        plan = domain.get_plan(domain.get_goal_for_plan_id("announcement"))
        self.restored_items = tuple(plan.iter_stack())

    def then_the_announcement_uses_the_synthesized_marker_before_emitting_feedback(self):
        assert self.compilation.diagnostics == ()
        once, _, _ = self.restored_items
        marker_name, = self.synthesis.marker_names.values()
        marker = PredicateProposition(self.synthesis.ontology.get_predicate(marker_name))
        assert once.condition == InPrivateBeliefs(marker)
        assert once.consequent == []
        remember, forget, inform, issue, pause = once.alternative
        assert remember == plan_item.Assume(marker)
        notice = self.synthesis.ontology.get_predicate("notice")
        assert forget == plan_item.Forget(notice)
        assert inform.content.individual.value == "Welcome"
        assert issue.issue == self.synthesis.ontology.create_wh_question("notice")
        assert pause == plan_item.EndTurn(0.0)

    def then_the_ordinary_announcement_checks_for_a_shared_value_and_completion_is_silent(self):
        _, inform, completion = self.restored_items
        assert inform.condition == HasSharedValue(self.synthesis.ontology.get_predicate("status"))
        assert [item.type_ for item in inform.alternative] == [plan_item.TYPE_ASSUME, plan_item.TYPE_ASSUME_ISSUE]
        assert completion == plan_item.GoalPerformed(False)

    def test_missing_marker_mapping_reports_an_error_at_the_once_block(self):
        self.given_a_plan_with_a_one_time_announcement()

        self.when_the_plan_is_compiled_without_its_synthesized_markers()

        self.then_the_missing_marker_is_reported_at_the_once_block()

    def when_the_plan_is_compiled_without_its_synthesized_markers(self):
        self.compilation = XMLV2NamedPlanCompiler().compile(
            self.source_domain, self.synthesis.ontology, ddd_name="fixture"
        )

    def then_the_missing_marker_is_reported_at_the_once_block(self):
        assert self.compilation.domain is None
        diagnostic, = self.compilation.diagnostics
        assert "synthesized Boolean marker" in diagnostic.message
        assert diagnostic.location.line == 5
