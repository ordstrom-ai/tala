from pathlib import Path

from tala.ddd.ddd_xml_v2_frontend import DDDXMLV2Frontend
from tala.ddd.xml_v2_named_plans import XMLV2NamedPlanCompiler
from tala.ddd.xml_v2_ontology import XMLV2OntologySynthesizer
from tala.model.domain import Domain
from tala.model.plan_item import TYPE_ASSUME, TYPE_ASSUME_ISSUE, TYPE_FORGET
from tala.utils.json_api import IncludedObject

FIXTURE = Path(__file__).parent / "fixtures" / "xml_v2" / "question_context.xml"


class TestXMLV2QuestionContext:
    def test_compiles_question_dependencies_hints_and_yes_no_findout(self):
        self.given_a_dialogue_with_question_context()

        self.when_the_domain_is_compiled_and_restored_from_json_api()

        self.then_question_behavior_is_preserved_in_the_restored_domain()

    def given_a_dialogue_with_question_context(self):
        self.source = FIXTURE.read_text(encoding="utf-8")

    def when_the_domain_is_compiled_and_restored_from_json_api(self):
        parsed = DDDXMLV2Frontend().parse(self.source, source_path=str(FIXTURE))
        self.ontology = XMLV2OntologySynthesizer().synthesize(parsed.domain).ontology
        self.compiled = XMLV2NamedPlanCompiler().compile(parsed.domain, self.ontology, ddd_name="fixture")
        if self.compiled.domain is not None:
            data = self.compiled.domain.as_json_api_dict()
            self.restored = Domain.create_from_json_api_data(
                data["data"], IncludedObject(data["included"]), self.ontology
            )

    def then_question_behavior_is_preserved_in_the_restored_domain(self):
        assert self.compiled.diagnostics == ()
        name = self.ontology.create_wh_question("name")
        location = self.ontology.create_wh_question("location")
        assert self.restored.dependencies[location] == {name}
        assert self.restored.get_is_always_relevant(name)
        hint, = self.restored.get_hints(name)
        assert [item.type_ for item in hint.plan] == [TYPE_FORGET, TYPE_ASSUME, TYPE_ASSUME_ISSUE]
        goal = self.restored.get_goal_for_plan_id("collect")
        question = self.restored.get_plan(goal).top.question
        assert question.is_yes_no_question()
        assert question.predicate.name == "ready"
