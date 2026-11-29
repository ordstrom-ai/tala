from pathlib import Path

from tala.ddd.ddd_xml_v2_frontend import DDDXMLV2Frontend
from tala.ddd.xml_v2_named_plans import XMLV2NamedPlanCompiler
from tala.ddd.xml_v2_ontology import XMLV2OntologySynthesizer
from tala.model.action_status import Done
from tala.model import condition, plan_item
from tala.model.domain import Domain
from tala.model.proposition import ActionStatusProposition
from tala.utils.json_api import IncludedObject

FIXTURE = Path(__file__).parent / "fixtures" / "xml_v2" / "forget_action_status.xml"


class TestXMLV2ForgetActionStatus:
    def test_compiles_and_restores_get_done_and_action_status_forgotten_from_shared_state(self):
        self.given_a_domain_that_completes_and_forgets_an_action()

        self.when_the_domain_is_compiled_and_restored_from_json_api()

        self.then_the_checkpoint_and_completion_steps_are_retained()
        self.then_only_the_requested_completed_action_status_is_forgotten()
        self.then_the_shared_status_condition_compares_the_same_action_and_result()

    def given_a_domain_that_completes_and_forgets_an_action(self):
        parsed = DDDXMLV2Frontend().parse(FIXTURE.read_text(encoding="utf-8"), source_path=str(FIXTURE))
        self.source_domain = parsed.domain
        self.synthesis = XMLV2OntologySynthesizer().synthesize(self.source_domain)

    def when_the_domain_is_compiled_and_restored_from_json_api(self):
        self.compilation = XMLV2NamedPlanCompiler().compile(
            self.source_domain, self.synthesis.ontology, ddd_name="fixture", marker_names=self.synthesis.marker_names
        )
        if self.compilation.domain is not None:
            serialized = self.compilation.domain.as_json_api_dict()
            self.domain = Domain.create_from_json_api_data(
                serialized["data"], IncludedObject(serialized["included"]), self.synthesis.ontology
            )

    def then_the_checkpoint_and_completion_steps_are_retained(self):
        assert self.compilation.diagnostics == ()
        goal = self.domain.get_goal_for_plan_id("check-power-button")
        get_done, forget_checkpoint, findout = self.domain.get_plan(goal).iter_stack()
        assert get_done.type_ == plan_item.TYPE_GET_DONE
        assert get_done.action.name == "press_power_button"
        assert forget_checkpoint == plan_item.Forget(
            self.synthesis.ontology.get_predicate("checkpoint_press_power_button")
        )
        assert findout.question.is_yes_no_question()
        completion = tuple(self.domain.get_plan(self.domain.get_goal_for_plan_id("complete-action")))[0]
        assert completion == plan_item.GoalPerformed(True)

    def then_only_the_requested_completed_action_status_is_forgotten(self):
        goal = self.domain.get_goal_for_plan_id("forget-action-status")
        forget_item, completion = tuple(self.domain.get_plan(goal).iter_stack())
        expected = ActionStatusProposition(self.synthesis.ontology.create_action("complete_action"), Done())
        assert forget_item.type_ == plan_item.TYPE_FORGET_SHARED
        assert forget_item.content == expected
        assert completion == plan_item.GoalPerformed(True)

    def then_the_shared_status_condition_compares_the_same_action_and_result(self):
        goal = self.domain.get_goal_for_plan_id("check-action-status")
        branch, _completion = tuple(self.domain.get_plan(goal).iter_stack())
        expected = ActionStatusProposition(self.synthesis.ontology.create_action("complete_action"), Done())
        assert branch.condition.condition_type == condition.IN_SHARED_COMMITMENTS
        assert branch.condition.proposition == expected
        then_inform = branch.consequent[0]
        else_inform = branch.alternative[0]
        assert then_inform.type_ == plan_item.TYPE_IF_THEN_ELSE
        assert else_inform.type_ == plan_item.TYPE_IF_THEN_ELSE
        then_result = then_inform.alternative[0].content
        else_result = else_inform.alternative[0].content
        assert (then_result.predicate.name, then_result.individual.value) == ("status_still_present", "yes")
        assert (else_result.predicate.name, else_result.individual.value) == ("status_forgotten", "yes")
