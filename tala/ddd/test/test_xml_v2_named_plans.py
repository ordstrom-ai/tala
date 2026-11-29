from pathlib import Path

from tala.ddd.ddd_xml_v2_frontend import DDDXMLV2Frontend
from tala.ddd.xml_v2_named_plans import XMLV2NamedPlanCompiler
from tala.ddd.xml_v2_ontology import XMLV2OntologySynthesizer
from tala.model.goal import PerformGoal
from tala.model import plan_item
from tala.model.proposition import PredicateProposition

RECOVERY_FIXTURE = Path(__file__).parent / "fixtures" / "xml_v2" / "named_plan_recovery.xml"


class TestXMLV2NamedPlanCompiler:
    def test_compiles_recovery_and_replacement_plans_from_one_xml_file(self):
        self.given_the_named_plan_recovery_file()

        self.when_the_named_plans_are_compiled()

        self.then_the_two_name_collection_candidates_are_retained()
        self.then_the_replacement_targets_a_distinct_named_plan_for_the_same_goal()

    def given_the_named_plan_recovery_file(self):
        self.source = RECOVERY_FIXTURE.read_text(encoding="utf-8")
        self.source_path = str(RECOVERY_FIXTURE)

    def when_the_named_plans_are_compiled(self):
        parsed = DDDXMLV2Frontend().parse(self.source, source_path=self.source_path)
        self.ontology = XMLV2OntologySynthesizer().synthesize(parsed.domain).ontology
        self.result = XMLV2NamedPlanCompiler().compile(parsed.domain, self.ontology, ddd_name="fixture")

    def then_the_two_name_collection_candidates_are_retained(self):
        assert self.result.diagnostics == ()
        domain = self.result.domain
        goal = PerformGoal(self.ontology.create_action("collect-name"))
        badge_ready = PredicateProposition(self.ontology.get_predicate("badge-ready"))
        assert domain.ddd_name == "fixture"
        assert domain.select_plan_id(goal, ()) == "ask-name"
        assert domain.select_plan_id(goal, (badge_ready, )) == "use-badge"
        assert domain.get_plan(goal, "ask-name").top.question == self.ontology.create_wh_question("visitor-name")
        assert domain.get_plan(goal, "use-badge").top.question == self.ontology.create_wh_question("badge-id")

    def test_domain_wide_questions_include_nondefault_named_plans_without_duplicates(self):
        self.given_the_named_plan_recovery_file()

        self.when_the_named_plans_are_compiled()
        self.when_the_domain_is_inspected_for_plan_questions()

        self.then_domain_wide_inspection_finds_the_name_and_badge_questions_once_each()

    def when_the_domain_is_inspected_for_plan_questions(self):
        self.plan_questions = list(self.result.domain.plan_questions)

    def then_domain_wide_inspection_finds_the_name_and_badge_questions_once_each(self):
        assert self.plan_questions == [
            self.ontology.create_wh_question("visitor-name"),
            self.ontology.create_wh_question("badge-id"),
        ]

    def then_the_replacement_targets_a_distinct_named_plan_for_the_same_goal(self):
        domain = self.result.domain
        source = domain.get_goal_for_plan_id("replace-source")
        target = domain.get_plan(source).top.goal
        assert target == source
        assert target.selected_plan_id == "replace-target"
        cleanup, = domain.get_postplan(source)
        assert cleanup.type_ == plan_item.TYPE_END_TURN
        assert cleanup.timeout == 0

    def test_compiles_an_explicit_named_jump_target(self):
        self.given_the_named_plan_recovery_file()

        self.when_the_named_plans_are_compiled()

        self.then_the_jump_retains_its_explicit_target_plan_id()

    def then_the_jump_retains_its_explicit_target_plan_id(self):
        open_door = self.result.domain.get_goal_for_plan_id("open-door")
        jump, = self.result.domain.get_plan(open_door)
        assert jump.type_ == plan_item.TYPE_JUMPTO
        assert jump.goal.selected_plan_id == "use-badge"

    def test_compiles_a_turn_boundary_in_named_plan_cleanup(self):
        self.given_the_named_plan_recovery_file()

        self.when_the_named_plans_are_compiled()

        self.then_the_cleanup_turn_boundary_is_preserved()

    def then_the_cleanup_turn_boundary_is_preserved(self):
        source = self.result.domain.get_goal_for_plan_id("replace-source")
        cleanup, = self.result.domain.get_postplan(source)
        assert cleanup.type_ == plan_item.TYPE_END_TURN
        assert cleanup.timeout == 0

    def test_refuses_items_outside_the_recovery_profile_without_emitting_a_partial_domain(self):
        self.given_a_plan_using_an_unsupported_item()

        self.when_the_named_plans_are_compiled()

        self.then_the_unsupported_item_is_reported()

    def given_a_plan_using_an_unsupported_item(self):
        self.source_path = "unsupported.xml"
        self.source = '''<domain version="2" id="test">
  <plan id="test"><goal><perform action="greet"/></goal>
    <content><greet/></content>
  </plan>
</domain>'''

    def then_the_unsupported_item_is_reported(self):
        assert self.result.domain is None
        diagnostic, = self.result.diagnostics
        assert diagnostic.code == "DDD2_UNSUPPORTED_NAMED_PLAN_COMPILATION"
        assert diagnostic.location.source_path == self.source_path
        assert diagnostic.location.line == 3

    def test_reports_an_invalid_action_name_as_a_source_diagnostic(self):
        self.given_a_plan_whose_action_name_cannot_be_used_by_the_runtime()

        self.when_the_named_plans_are_compiled()

        self.then_the_invalid_action_is_reported_at_the_perform_descriptor()

    def given_a_plan_whose_action_name_cannot_be_used_by_the_runtime(self):
        self.source_path = "invalid-action.xml"
        self.source = '''<domain version="2" id="test">
  <plan id="test">
    <goal><perform action="!invalid"/></goal>
    <content/>
  </plan>
</domain>'''

    def then_the_invalid_action_is_reported_at_the_perform_descriptor(self):
        assert self.result.domain is None
        diagnostic, = self.result.diagnostics
        assert diagnostic.code == "DDD2_UNSUPPORTED_NAMED_PLAN_COMPILATION"
        assert diagnostic.severity == "error"
        assert diagnostic.location.source_path == self.source_path
        assert (diagnostic.location.line, diagnostic.location.column) == (3, 11)
        assert "!invalid" in diagnostic.message
