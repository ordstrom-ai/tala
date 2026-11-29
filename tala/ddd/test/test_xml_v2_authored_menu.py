from pathlib import Path

import pytest

from tala.ddd.ddd_xml_v2_frontend import DDDXMLV2Frontend
from tala.ddd.xml_v2_named_plans import XMLV2NamedPlanCompiler
from tala.ddd.xml_v2_ontology import XMLV2OntologySynthesizer
from tala.model.domain import Domain
from tala.model.goal import PerformGoal
from tala.model.plan_item import TYPE_FORGET_ALL, TYPE_FINDOUT
from tala.utils.json_api import IncludedObject

MENU_FIXTURE = Path(__file__).parent / "fixtures" / "xml_v2" / "authored_menu.xml"


class TestXMLV2AuthoredMenu:
    def test_compiles_and_restores_the_authored_reset_and_goal_question(self):
        self.given_the_authored_menu_source()

        self.when_the_source_is_compiled()
        self.when_the_compiled_domain_is_restored_from_json_api()

        self.then_the_named_top_plan_resets_before_asking_what_to_do()

    def given_the_authored_menu_source(self):
        self.source = MENU_FIXTURE.read_text(encoding="utf-8")

    def when_the_source_is_compiled(self):
        parsed = DDDXMLV2Frontend().parse(self.source, source_path=str(MENU_FIXTURE))
        self.ontology = XMLV2OntologySynthesizer().synthesize(parsed.domain).ontology
        self.compilation = XMLV2NamedPlanCompiler().compile(parsed.domain, self.ontology, ddd_name="menu_fixture")

    def when_the_compiled_domain_is_restored_from_json_api(self):
        if self.compilation.domain is not None:
            data = self.compilation.domain.as_json_api_dict()
            self.domain = Domain.create_from_json_api_data(
                data["data"], IncludedObject(data["included"]), self.ontology
            )

    def then_the_named_top_plan_resets_before_asking_what_to_do(self):
        assert self.compilation.diagnostics == ()
        top = PerformGoal(self.ontology.create_action("top"))
        assert top.is_top_goal()
        reset, question = self.domain.get_plan(top)
        assert reset.type_ == TYPE_FORGET_ALL
        assert question.type_ == TYPE_FINDOUT
        assert question.question.is_action_question()
        assert "goal" not in self.ontology.predicates

    @pytest.mark.parametrize(
        "original,replacement,expected_line", [
            ("<forget-all/>", '<forget-all silent="true"/>', 6),
            ('<findout question-type="goal"/>', '<findout question-type="goal" predicate="other"/>', 7),
        ]
    )
    def test_reports_unsupported_menu_item_attributes_at_their_source(self, original, replacement, expected_line):
        self.given_an_authored_menu_with_an_unsupported_item_attribute(original, replacement)

        self.when_the_source_is_compiled()

        self.then_the_menu_item_attribute_has_a_source_diagnostic(expected_line)

    def given_an_authored_menu_with_an_unsupported_item_attribute(self, original, replacement):
        self.given_the_authored_menu_source()
        self.source = self.source.replace(original, replacement)

    def then_the_menu_item_attribute_has_a_source_diagnostic(self, expected_line):
        assert self.compilation.domain is None
        diagnostic, = self.compilation.diagnostics
        assert "Unsupported attributes" in diagnostic.message
        assert diagnostic.location.line == expected_line
