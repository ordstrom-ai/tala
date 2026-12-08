import json
from pathlib import Path

import pytest

from tala.ddd.ddd_xml_v2_frontend import DDDXMLV2Frontend
from tala.ddd.xml_v2_named_plans import XMLV2NamedPlanCompiler
from tala.ddd.xml_v2_ontology import XMLV2OntologySynthesizer
from tala.model.action_status import Done
from tala.model.goal import PerformGoal
from tala.model.lambda_abstraction import LambdaAbstractedGoalProposition
from tala.model.domain import Domain
from tala.model.plan import Plan
from tala.model import plan_item
from tala.model.proposition import ActionStatusProposition, PredicateProposition
from tala.model.question import WhQuestion, YesNoQuestion
from tala.utils.json_api import IncludedObject

RECOVERY_FIXTURE = Path(__file__).parent / "fixtures" / "xml_v2" / "named_plan_recovery.xml"


class TestXMLV2NamedPlanCompiler:
    def test_compiles_abort_cleanup_predicate_declarations(self):
        self.given_a_plan_with_abort_cleanup_predicates()

        self.when_abort_cleanup_is_compiled()

        self.then_the_abort_cleanup_predicates_are_retained_for_the_plan()

    def given_a_plan_with_abort_cleanup_predicates(self):
        self.source_path = "abort-cleanup.xml"
        self.source = '''<domain version="2" id="abort-cleanup">
  <ontology>
    <predicate name="city" sort="string"/>
    <predicate name="note" sort="string"/>
  </ontology>
  <plan id="navigate">
    <goal><perform action="navigate"/></goal>
    <content><findout predicate="city"/></content>
    <abort-cleanup>
      <predicate name="city"/>
      <predicate name="note"/>
    </abort-cleanup>
  </plan>
</domain>'''

    def when_abort_cleanup_is_compiled(self):
        self.parsed = DDDXMLV2Frontend().parse(self.source, source_path=self.source_path)
        if self.parsed.domain is None:
            self.result = None
            return
        self.synthesized = XMLV2OntologySynthesizer().synthesize(self.parsed.domain)
        if self.synthesized.ontology is None:
            self.result = None
            return
        self.ontology = self.synthesized.ontology
        self.result = XMLV2NamedPlanCompiler().compile(
            self.parsed.domain, self.ontology, ddd_name="fixture", marker_names=self.synthesized.marker_names
        )
        if self.result.domain is not None:
            serialized = self.result.domain.as_json_api_dict()
            self.restored_domain = Domain.create_from_json_api_data(
                serialized["data"], IncludedObject(serialized["included"]), self.ontology
            )

    def then_the_abort_cleanup_predicates_are_retained_for_the_plan(self):
        self.then_compilation_stages_completed()
        assert self.result.diagnostics == ()
        goal = self.result.domain.get_goal_for_plan_id("navigate")
        assert self.restored_domain.get_abort_cleanup_predicates(goal) == (
            self.ontology.get_predicate("city"), self.ontology.get_predicate("note")
        )

    def test_rejects_abort_cleanup_predicate_that_is_not_single_valued(self):
        self.given_a_plan_with_multi_instance_abort_cleanup_predicate()

        self.when_abort_cleanup_is_compiled()

        self.then_abort_cleanup_rejects_a_multi_instance_predicate()

    def then_abort_cleanup_rejects_a_multi_instance_predicate(self):
        self.then_compilation_stages_completed()
        assert self.result.domain is None
        assert any("single-valued" in diagnostic.message for diagnostic in self.result.diagnostics)

    def given_a_plan_with_multi_instance_abort_cleanup_predicate(self):
        self.given_a_plan_with_abort_cleanup_predicates()
        self.source = self.source.replace(
            '<predicate name="city" sort="string"/>', '<predicate name="city" sort="string" multiple-instances="true"/>'
        )

    def then_compilation_stages_completed(self):
        assert self.parsed.domain is not None, self.parsed.diagnostics
        assert self.synthesized.ontology is not None, self.synthesized.diagnostics
        assert self.result is not None

    def test_compiles_goal_named_jump_and_replacement_targets(self):
        self.given_goal_named_transitions()

        self.when_the_named_plans_are_compiled()

        self.then_goal_named_transitions_target_their_runtime_goals()

    def given_goal_named_transitions(self):
        self.source_path = "goal-transitions.xml"
        self.source = '''<domain version="2" id="transitions">
  <plan id="source"><goal><perform action="source"/></goal>
    <content><jumpto action="destination"/><replace-goal action="replacement"/></content>
  </plan>
  <plan id="destination"><goal><perform action="destination"/></goal><content/></plan>
  <plan id="replacement"><goal><perform action="replacement"/></goal><content/></plan>
</domain>'''

    def then_goal_named_transitions_target_their_runtime_goals(self):
        assert self.result.diagnostics == ()
        source = self.result.domain.get_goal_for_plan_id("source")
        jump, replacement = self.result.domain.get_plan(source)
        assert jump.type_ == plan_item.TYPE_JUMPTO
        assert jump.goal == PerformGoal(self.ontology.create_action("destination"))
        assert replacement.type_ == plan_item.TYPE_REPLACE_GOAL
        assert replacement.goal == PerformGoal(self.ontology.create_action("replacement"))

    def test_compiles_forget_shared_action_status_without_dropping_status_identity(self):
        self.given_a_plan_that_forgets_a_completed_action_status()

        self.when_the_named_plans_are_compiled()

        self.then_the_completed_action_status_is_the_forgotten_item()

    def given_a_plan_that_forgets_a_completed_action_status(self):
        self.source_path = "forget-action-status.xml"
        self.source = '''<domain version="2" id="forget-status">
  <plan id="remove"><goal><perform action="remove_status"/></goal>
    <content><forget-shared><action-status action="finish_task" status="done"/></forget-shared></content>
  </plan>
  <plan id="finish"><goal><perform action="finish_task"/></goal><content/></plan>
</domain>'''

    def then_the_completed_action_status_is_the_forgotten_item(self):
        assert self.result.diagnostics == ()
        removal = self.result.domain.get_goal_for_plan_id("remove")
        forget_item, = self.result.domain.get_plan(removal)
        assert forget_item.type_ == plan_item.TYPE_FORGET_SHARED
        expected = ActionStatusProposition(self.ontology.create_action("finish_task"), Done())
        assert forget_item.content == expected

    @pytest.mark.parametrize(
        "operation, forget_item_class", [("forget", plan_item.Forget), ("forget-shared", plan_item.ForgetShared)]
    )
    def test_compiles_forgetting_one_predicate_value(self, operation, forget_item_class):
        self.given_a_plan_that_forgets_one_label(operation)

        self.when_the_named_plans_are_compiled()

        self.then_only_the_named_label_is_the_forget_target(forget_item_class)

    def given_a_plan_that_forgets_one_label(self, operation):
        self.given_a_plan_with_memory_operation(
            f'<{operation}><proposition predicate="label" value="red"/></{operation}>'
        )

    def given_a_plan_with_memory_operation(self, operation):
        self.source_path = "plan-memory.xml"
        self.source = f'''<domain version="2" id="plan-memory">
  <ontology><predicate name="label" sort="string"/><predicate name="ready" sort="boolean"/></ontology>
  <plan id="task"><goal><perform action="task"/></goal><content>{operation}</content></plan>
</domain>'''

    def then_only_the_named_label_is_the_forget_target(self, forget_item_class):
        assert self.result.diagnostics == ()
        domain = self.result.domain
        forget, = domain.get_plan(domain.get_goal_for_plan_id("task")).iter_stack()
        predicate = self.ontology.get_predicate("label")
        red = self.ontology.create_individual("red", sort=predicate.sort)
        assert forget == forget_item_class(PredicateProposition(predicate, red))

    @pytest.mark.parametrize(
        "attributes, descriptor, predicate", [
            ('predicate="label"', '', 'label'),
            ('question-type="yn-question"', '<proposition predicate="ready"/>', 'ready'),
        ]
    )
    @pytest.mark.parametrize("force, should_forget", [("true", True), ("false", False)])
    def test_forced_findout_forgets_the_predicate_before_asking(
        self, attributes, descriptor, predicate, force, should_forget
    ):
        self.given_a_plan_with_memory_operation(f'<findout {attributes} force="{force}">{descriptor}</findout>')

        self.when_the_named_plans_are_compiled()

        self.then_the_findout_only_forgets_when_forced(predicate, should_forget)

    def then_the_findout_only_forgets_when_forced(self, predicate_name, should_forget):
        assert self.result.diagnostics == ()
        domain = self.result.domain
        *preceding, findout = domain.get_plan(domain.get_goal_for_plan_id("task")).iter_stack()
        predicate = self.ontology.get_predicate(predicate_name)
        assert findout.type_ == plan_item.TYPE_FINDOUT
        assert findout.question.predicate == predicate
        assert preceding == ([plan_item.Forget(predicate)] if should_forget else [])

    @pytest.mark.parametrize(
        "question", [
            '<findout question-type="goal" force="true"/>',
            '<findout question-type="yn-question" force="true"><perform action="task"/></findout>',
        ]
    )
    def test_rejects_forcing_a_non_predicate_question(self, question):
        self.given_a_plan_with_memory_operation(question)

        self.when_the_named_plans_are_compiled()

        self.then_the_unsupported_item_is_reported()

    def test_compiles_frontend_service_action_preconfirmation_and_confirmation_options(self):
        self.given_a_frontend_service_action_in_a_named_plan()

        self.when_the_named_plans_are_compiled()

        self.then_the_service_action_preserves_its_preconfirmation_and_confirmation_options()

    def given_a_frontend_service_action_in_a_named_plan(self):
        self.source_path = "frontend-service-action.xml"
        self.source = '''<domain version="2" id="navigation">
  <service-interface><action name="Navigate"><parameters/><target><frontend/></target></action></service-interface>
  <plan id="navigate"><goal><perform action="navigate"/></goal>
    <content><invoke-service-action name="Navigate" preconfirm="interrogative" postconfirm="true"/></content>
  </plan>
</domain>'''

    def then_the_service_action_preserves_its_preconfirmation_and_confirmation_options(self):
        assert self.result.diagnostics == ()
        goal = self.result.domain.get_goal_for_plan_id("navigate")
        invoke, = self.result.domain.get_plan(goal).iter_stack()
        assert invoke.type_ == plan_item.TYPE_INVOKE_SERVICE_ACTION
        assert invoke.service_action == "Navigate"
        assert invoke.preconfirm == plan_item.InvokeServiceAction.INTERROGATIVE
        assert invoke.postconfirm

    def test_compiles_a_local_implication_query_and_its_plan_call(self):
        self.given_a_domain_query_with_one_implication()

        self.when_the_named_plans_are_compiled()

        self.then_the_plan_and_local_query_share_the_same_question()

    def test_compiles_yes_no_and_alternative_questions_about_perform_goals(self):
        self.given_a_plan_that_asks_about_perform_goals()

        self.when_the_named_plans_are_compiled()

        self.then_both_question_forms_preserve_their_goal_content()

    def test_compiles_a_bind_question_in_named_plan_content(self):
        self.given_a_named_plan_with_a_wh_bind_item()

        self.when_the_named_plans_are_compiled()

        self.then_the_bind_item_retains_its_question_identity()

    def test_compiles_feedbackless_accommodation_from_the_v2_policy(self):
        self.given_a_named_plan_with_silent_goal_accommodation()

        self.when_the_named_plans_are_compiled()

        self.then_the_goal_retains_its_silent_accommodation_policy()

    def test_compiles_a_failure_signal_with_its_authored_reason(self):
        self.given_a_named_plan_that_signals_failure()

        self.when_the_named_plans_are_compiled()

        self.then_the_failure_signal_preserves_its_reason()

    def test_compiles_findout_with_its_alternatives_predicate(self):
        self.given_a_findout_item_with_a_distinct_alternatives_predicate()

        self.when_the_named_plans_are_compiled()

        self.then_the_findout_keeps_the_alternatives_predicate()

    def test_compiles_a_yes_no_bind_that_accepts_boolean_answers(self):
        self.given_a_plan_with_a_yes_no_bind_item()

        self.when_the_named_plans_are_compiled()

        self.then_the_bind_preserves_its_question_and_answer_policy()

    def test_compiles_a_knowledge_precondition_question(self):
        self.given_a_plan_with_a_knowledge_precondition_question()

        self.when_the_named_plans_are_compiled()

        self.then_the_question_retains_its_embedded_wh_question()

    def test_compiles_answer_limit_and_alternatives_on_a_resolve_plan(self):
        self.given_a_resolve_plan_with_answer_policy()

        self.when_the_named_plans_are_compiled()

        self.then_the_resolve_plan_retains_its_answer_policy()

    def test_compiles_forget_instructional_plan_with_child_scope(self):
        self.given_a_plan_that_forgets_an_instructional_subtree()

        self.when_the_named_plans_are_compiled()

        self.then_the_forget_item_preserves_its_action_and_child_scope()

    def given_a_plan_that_forgets_an_instructional_subtree(self):
        self.source_path = "forget-instructional-plan.xml"
        self.source = '''<domain version="2" id="forget-instructional-plan">
  <plan id="restart"><goal><perform action="restart_instruction"/></goal>
    <content><forget-instructional-plan action="fold_paper" include-children="true"/></content>
  </plan>
</domain>'''

    def then_the_forget_item_preserves_its_action_and_child_scope(self):
        assert self.result.diagnostics == ()
        goal = self.result.domain.get_goal_for_plan_id("restart")
        forget_item, = tuple(self.result.domain.get_plan(goal).iter_stack())
        assert forget_item.type_ == plan_item.TYPE_FORGET_INSTRUCTIONAL_PLAN
        assert forget_item.action.name == "fold_paper"
        assert forget_item.include_children

    def test_compiles_get_done_step_positions(self):
        self.given_a_named_plan_with_numbered_get_done_items()

        self.when_the_named_plans_are_compiled()

        self.then_each_get_done_item_preserves_its_step_position()

    def test_compiles_a_jump_in_named_plan_cleanup(self):
        self.given_a_named_plan_with_a_cleanup_jump()

        self.when_the_named_plans_are_compiled()

        self.then_the_cleanup_jump_targets_its_authored_goal()

    def test_compiles_domain_validator_configurations(self):
        self.given_a_domain_with_a_configured_validator()

        self.when_the_named_plans_are_compiled()

        self.then_all_validator_configurations_are_preserved()

    def given_a_domain_with_a_configured_validator(self):
        self.source_path = "domain-validator.xml"
        self.source = '''<domain version="2" id="domain-validator">
  <ontology><predicate name="value" sort="string"/></ontology>
  <validator name="AllowedValue">
    <configuration><proposition predicate="value" value="first"/></configuration>
    <configuration><proposition predicate="value" value="second"/></configuration>
  </validator>
  <plan id="answer"><goal><perform action="answer"/></goal><content/></plan>
</domain>'''

    def then_all_validator_configurations_are_preserved(self):
        assert self.result.diagnostics == ()
        validator, = self.result.domain.validators
        assert validator["validator"] == "AllowedValue"
        assert [[proposition.individual.value for proposition in configuration]
                for configuration in validator["valid_configurations"]] == [["first"], ["second"]]

    def given_a_named_plan_with_a_cleanup_jump(self):
        self.source_path = "cleanup-jump.xml"
        self.source = '''<domain version="2" id="cleanup-jump">
  <plan id="source"><goal><perform action="source"/></goal><content/>
    <on-downdate><jumpto action="destination"/></on-downdate>
  </plan>
  <plan id="destination"><goal><perform action="destination"/></goal><content/></plan>
</domain>'''

    def then_the_cleanup_jump_targets_its_authored_goal(self):
        assert self.result.diagnostics == ()
        source = self.result.domain.get_goal_for_plan_id("source")
        jump, = self.result.domain.get_postplan(source)
        assert jump.type_ == plan_item.TYPE_JUMPTO
        assert jump.goal == PerformGoal(self.ontology.create_action("destination"))

    def test_compiles_forget_shared_in_named_plan_cleanup(self):
        self.given_a_named_plan_with_shared_cleanup()

        self.when_the_named_plans_are_compiled()

        self.then_cleanup_preserves_the_shared_predicate_to_forget()

    def test_compiles_a_change_ddd_plan_item(self):
        self.given_a_named_plan_that_changes_ddd()

        self.when_the_named_plans_are_compiled()

        self.then_the_change_ddd_item_retains_its_target_name()

    def test_compiles_ordered_wh_question_alternatives(self):
        self.given_a_wh_question_with_authored_alternatives()

        self.when_the_named_plans_are_compiled()

        self.then_the_question_alternatives_keep_their_authored_order()

    def test_compiles_an_explicit_superaction_relationship(self):
        self.given_a_named_plan_with_a_superaction_relationship()

        self.when_the_superaction_relationship_is_compiled()

        self.then_the_superaction_relationship_is_preserved()

    def given_a_named_plan_with_a_superaction_relationship(self):
        self.source_path = "superaction-relationship.xml"
        self.source = '''<domain version="2" id="superaction-relationship">
  <plan id="child"><goal><perform action="child_task"/></goal><content/>
    <superaction action="parent_task"/>
  </plan>
  <plan id="parent"><goal><perform action="parent_task"/></goal><content/>
    <superaction action="grandparent_task"/>
  </plan>
  <plan id="grandparent"><goal><perform action="grandparent_task"/></goal><content/></plan>
</domain>'''

    def when_the_superaction_relationship_is_compiled(self):
        parsed = DDDXMLV2Frontend().parse(self.source, source_path=self.source_path)
        self.diagnostics = parsed.diagnostics
        self.result = None
        self.ontology = None
        if parsed.domain is None:
            return
        synthesis = XMLV2OntologySynthesizer().synthesize(parsed.domain)
        self.ontology = synthesis.ontology
        self.result = XMLV2NamedPlanCompiler().compile(
            parsed.domain, self.ontology, ddd_name="superaction-relationship"
        )

    def then_the_superaction_relationship_is_preserved(self):
        assert self.diagnostics == ()
        assert self.result.diagnostics == ()
        child = self.result.domain.get_goal_for_plan_id("child")
        parent = self.result.domain.get_goal_for_plan_id("parent")
        assert self.result.domain.get_superactions(child) == [self.ontology.create_action("parent_task")]
        assert self.result.domain.get_superactions(parent) == [self.ontology.create_action("grandparent_task")]

    def test_compiles_a_yes_no_resolve_goal(self):
        self.given_a_plan_with_a_yes_no_resolve_goal()

        self.when_the_named_plans_are_compiled()

        self.then_the_resolve_goal_keeps_its_yes_no_question()

    def given_a_plan_with_a_yes_no_resolve_goal(self):
        self.source_path = "yes-no-resolve-goal.xml"
        self.source = '''<domain version="2" id="yes-no-resolve-goal">
  <plan id="need-visa"><goal><resolve question-type="yn-question">
    <proposition predicate="need_visa"/>
  </resolve></goal><content/></plan>
</domain>'''

    def then_the_resolve_goal_keeps_its_yes_no_question(self):
        assert self.result.diagnostics == ()
        goal = self.result.domain.get_goal_for_plan_id("need-visa")
        expected = YesNoQuestion(PredicateProposition(self.ontology.get_predicate("need_visa")))
        assert goal.is_resolve_goal()
        assert goal.question == expected

    def test_compiles_restart_on_completion_plan_metadata(self):
        self.given_a_named_plan_that_restarts_on_completion()

        self.when_the_named_plans_are_compiled()

        self.then_the_plan_restarts_on_completion()

    def given_a_named_plan_that_restarts_on_completion(self):
        self.source_path = "restart-on-completion.xml"
        self.source = '''<domain version="2" id="restart-on-completion">
  <plan id="retry" restart-on-completion="true">
    <goal><perform action="retry_task"/></goal><content/>
  </plan>
</domain>'''

    def then_the_plan_restarts_on_completion(self):
        assert self.result.diagnostics == ()
        goal = self.result.domain.get_goal_for_plan_id("retry")
        assert self.result.domain.restart_on_completion(goal)

    def test_compiles_a_yes_no_service_query(self):
        self.given_a_plan_that_invokes_a_yes_no_service_query()

        self.when_the_named_plans_are_compiled()

        self.then_the_service_query_keeps_its_yes_no_question()

    def given_a_plan_that_invokes_a_yes_no_service_query(self):
        self.source_path = "yes-no-service-query.xml"
        self.source = '''<domain version="2" id="yes-no-service-query">
  <service-interface><query name="need_visa"><parameters/>
    <target><http endpoint="https://example.invalid/need_visa"/></target>
  </query></service-interface>
  <plan id="check-visa"><goal><perform action="check_visa"/></goal>
    <content><invoke-service-query predicate="need_visa" question-type="yn-question">
      <proposition predicate="need_visa"/>
    </invoke-service-query></content>
  </plan>
</domain>'''

    def then_the_service_query_keeps_its_yes_no_question(self):
        assert self.result.diagnostics == ()
        goal = self.result.domain.get_goal_for_plan_id("check-visa")
        query, = self.result.domain.get_plan(goal)
        expected = YesNoQuestion(PredicateProposition(self.ontology.get_predicate("need_visa")))
        assert query.type_ == plan_item.TYPE_INVOKE_SERVICE_QUERY
        assert query.question == expected

    def given_a_wh_question_with_authored_alternatives(self):
        self.source_path = "wh-question-alternatives.xml"
        self.source = '''<domain version="2" id="wh-question-alternatives">
  <ontology><predicate name="minute" sort="string"/></ontology>
  <question predicate="minute">
    <alt><proposition predicate="minute" value="first"/></alt>
    <alt><proposition predicate="minute" value="second"/></alt>
  </question>
  <plan id="ask"><goal><perform action="ask"/></goal><content><findout predicate="minute"/></content></plan>
</domain>'''

    def then_the_question_alternatives_keep_their_authored_order(self):
        assert self.result.diagnostics == ()
        question = self.ontology.create_wh_question("minute")
        alternatives = self.result.domain.parameters[question]["alts_value"]
        assert [alternative.individual.value for alternative in alternatives] == ["first", "second"]

    def test_compiles_goal_question_alternatives(self):
        self.given_a_goal_question_with_authored_goal_alternatives()

        self.when_the_named_plans_are_compiled()

        self.then_the_goal_question_retains_its_authored_alternatives()

    def given_a_goal_question_with_authored_goal_alternatives(self):
        self.source_path = "goal-question-alternatives.xml"
        self.source = '''<domain version="2" id="goal-question-alternatives">
  <question question-type="goal" verbalize="false">
    <alt><perform action="first_task"/></alt>
    <alt><perform action="second_task"/></alt>
  </question>
  <plan id="first"><goal><perform action="first_task"/></goal><content/></plan>
  <plan id="second"><goal><perform action="second_task"/></goal><content/></plan>
</domain>'''

    def then_the_goal_question_retains_its_authored_alternatives(self):
        assert self.result.diagnostics == ()
        question = WhQuestion(LambdaAbstractedGoalProposition())
        parameters = self.result.domain.parameters[question]
        assert parameters["verbalize"] is False
        alternatives = parameters["alts_value"]
        assert [alternative.goal.action.name for alternative in alternatives] == ["first_task", "second_task"]

    def test_compiles_a_literal_preferred_proposition(self):
        self.given_a_plan_with_a_literal_preference()

        self.when_the_named_plans_are_compiled()

        self.then_the_preferred_literal_is_preserved()

    def given_a_plan_with_a_literal_preference(self):
        self.source_path = "literal-preference.xml"
        self.source = '''<domain version="2" id="literal-preference">
  <ontology><sort name="city"/><predicate name="destination" sort="city"/>
    <individual name="gothenburg" sort="city"/></ontology>
  <plan id="travel"><goal><perform action="travel"/></goal><content/>
    <preferred><proposition predicate="destination" value="gothenburg"/></preferred>
  </plan>
</domain>'''

    def then_the_preferred_literal_is_preserved(self):
        assert self.result.diagnostics == ()
        goal = self.result.domain.get_goal_for_plan_id("travel")
        preferred = self.result.domain.get_preferred(goal)
        expected = PredicateProposition(
            self.ontology.get_predicate("destination"), self.ontology.create_individual("gothenburg")
        )
        assert preferred == expected

    def given_a_named_plan_that_changes_ddd(self):
        self.source_path = "change-ddd.xml"
        self.source = '''<domain version="2" id="change-ddd">
  <plan id="change"><goal><perform action="switch_domain"/></goal>
    <content><change-ddd name="music_player"/></content>
  </plan>
</domain>'''

    def then_the_change_ddd_item_retains_its_target_name(self):
        assert self.result.diagnostics == ()
        goal = self.result.domain.get_goal_for_plan_id("change")
        change, = tuple(self.result.domain.get_plan(goal).iter_stack())
        assert change.type_ == plan_item.TYPE_CHANGE_DDD
        assert change.ddd == "music_player"

    def given_a_named_plan_with_shared_cleanup(self):
        self.source_path = "shared-cleanup.xml"
        self.source = '''<domain version="2" id="shared-cleanup">
  <ontology><predicate name="selected_contact" sort="string"/></ontology>
  <plan id="contact"><goal><perform action="contact"/></goal><content/>
    <on-downdate><forget-shared predicate="selected_contact"/></on-downdate>
  </plan>
</domain>'''

    def then_cleanup_preserves_the_shared_predicate_to_forget(self):
        assert self.result.diagnostics == ()
        goal = self.result.domain.get_goal_for_plan_id("contact")
        forget_item, = self.result.domain.get_postplan(goal)
        assert forget_item.type_ == plan_item.TYPE_FORGET_SHARED
        assert forget_item.content.name == "selected_contact"

    def given_a_named_plan_with_numbered_get_done_items(self):
        self.source_path = "get-done-steps.xml"
        self.source = '''<domain version="2" id="get-done-steps">
  <plan id="fold"><goal><perform action="fold_paper"/></goal><content>
    <get-done action="crease_paper" step="2"/>
    <get-done action="set_paper_aside" step="-1"/>
  </content></plan>
</domain>'''

    def then_each_get_done_item_preserves_its_step_position(self):
        assert self.result.diagnostics == ()
        goal = self.result.domain.get_goal_for_plan_id("fold")
        crease, set_aside = tuple(self.result.domain.get_plan(goal).iter_stack())
        assert (crease.type_, crease.action.name, crease.step) == (plan_item.TYPE_GET_DONE, "crease_paper", "2")
        assert (set_aside.type_, set_aside.action.name,
                set_aside.step) == (plan_item.TYPE_GET_DONE, "set_paper_aside", "-1")

    def given_a_resolve_plan_with_answer_policy(self):
        self.source_path = "resolve-answer-policy.xml"
        self.source = '''<domain version="2" id="resolve-answer-policy">
  <ontology><predicate name="answer" sort="string"/><predicate name="answer-source" sort="string" multiple-instances="true"/></ontology>
  <plan id="answer" max-answers="3" alternatives-predicate="answer-source">
    <goal><resolve predicate="answer"/></goal><content/>
  </plan>
</domain>'''

    def then_the_resolve_plan_retains_its_answer_policy(self):
        assert self.result.diagnostics == ()
        goal = self.result.domain.get_goal_for_plan_id("answer")
        assert self.result.domain.get_max_answers(goal) == 3
        assert self.result.domain.get_alternatives_predicate(goal) == "answer-source"

    def given_a_plan_with_a_knowledge_precondition_question(self):
        self.source_path = "knowledge-precondition.xml"
        self.source = '''<domain version="2" id="knowledge-precondition">
  <ontology><predicate name="destination_code" sort="string"/></ontology>
  <plan id="ask"><goal><perform action="talk_about_trip"/></goal>
    <content><findout question-type="kpq" predicate="destination_code"/></content>
  </plan>
</domain>'''

    def then_the_question_retains_its_embedded_wh_question(self):
        assert self.result.diagnostics == ()
        goal = self.result.domain.get_goal_for_plan_id("ask")
        findout, = tuple(self.result.domain.get_plan(goal).iter_stack())
        assert findout.question.is_knowledge_precondition_question()
        assert findout.question.content == self.ontology.create_wh_question("destination_code")

    def given_a_plan_with_a_yes_no_bind_item(self):
        self.source_path = "yes-no-bind.xml"
        self.source = '''<domain version="2" id="yes-no-bind">
  <ontology><sort name="animal"/><predicate name="filthy_animal" sort="animal"/><individual name="dog" sort="animal"/></ontology>
  <plan id="talk"><goal><perform action="talk_about_dogs"/></goal><content>
    <bind question-type="yn-question" allow-binding-yn-answers="true">
      <proposition predicate="filthy_animal" value="dog"/>
    </bind>
  </content></plan>
</domain>'''

    def then_the_bind_preserves_its_question_and_answer_policy(self):
        assert self.result.diagnostics == ()
        goal = self.result.domain.get_goal_for_plan_id("talk")
        bind, = tuple(self.result.domain.get_plan(goal).iter_stack())
        assert bind.type_ == plan_item.TYPE_BIND
        assert bind.question.is_yes_no_question()
        assert bind.question.content.individual.value == "dog"
        assert bind.allow_binding_yn_answers

    def given_a_findout_item_with_a_distinct_alternatives_predicate(self):
        self.source_path = "alternatives-predicate.xml"
        self.source = '''<domain version="2" id="alternatives-predicate">
  <ontology>
    <sort name="animal"/><predicate name="filthy_animal" sort="animal"/>
    <predicate name="available_animal" sort="animal" multiple-instances="true"/>
    <individual name="dog" sort="animal"/>
  </ontology>
  <plan id="choose"><goal><perform action="choose"/></goal>
    <content><findout predicate="filthy_animal" alternatives-predicate="available_animal"/></content>
  </plan>
</domain>'''

    def then_the_findout_keeps_the_alternatives_predicate(self):
        assert self.result.diagnostics == ()
        goal = self.result.domain.get_goal_for_plan_id("choose")
        findout, = tuple(self.result.domain.get_plan(goal).iter_stack())
        assert findout.type_ == plan_item.TYPE_FINDOUT
        assert findout.alts_predicate == "available_animal"

    def given_a_named_plan_that_signals_failure(self):
        self.source_path = "failure-signal.xml"
        self.source = '''<domain version="2" id="failure-signal">
  <plan id="fail"><goal><perform action="fail_task"/></goal>
    <content><signal-action-failure reason="phone_not_available"/></content>
  </plan>
</domain>'''

    def then_the_failure_signal_preserves_its_reason(self):
        assert self.result.diagnostics == ()
        goal = self.result.domain.get_goal_for_plan_id("fail")
        failure, = tuple(self.result.domain.get_plan(goal).iter_stack())
        assert failure.type_ == plan_item.TYPE_ACTION_ABORTED
        assert failure.reason == "phone_not_available"

    def given_a_named_plan_with_silent_goal_accommodation(self):
        self.source_path = "silent-accommodation.xml"
        self.source = '''<domain version="2" id="silent-accommodation">
  <plan id="collect">
    <goal><perform action="collect_ingredients"/></goal><content/>
    <accommodation feedback="false"/>
  </plan>
</domain>'''

    def then_the_goal_retains_its_silent_accommodation_policy(self):
        assert self.result.diagnostics == ()
        goal = self.result.domain.get_goal_for_plan_id("collect")
        assert self.result.domain.accommodation_feedback_enabled(goal) is False

    def given_a_named_plan_with_a_wh_bind_item(self):
        self.source_path = "bind-question.xml"
        self.source = '''<domain version="2" id="bind-question">
  <plan id="collect"><goal><perform action="collect_ingredients"/></goal>
    <content><bind predicate="selected_ingredient"/></content>
  </plan>
</domain>'''

    def then_the_bind_item_retains_its_question_identity(self):
        assert self.result.diagnostics == ()
        goal = self.result.domain.get_goal_for_plan_id("collect")
        bind, = tuple(self.result.domain.get_plan(goal).iter_stack())
        assert bind.type_ == plan_item.TYPE_BIND
        assert bind.question == self.ontology.create_wh_question("selected_ingredient")

    def given_a_plan_that_asks_about_perform_goals(self):
        self.source_path = "goal-questions.xml"
        self.source = '''<domain version="2" id="goal-questions">
  <ontology><predicate name="membership-eligible" sort="boolean"/></ontology>
  <question question-type="yn-question">
    <perform action="apply_membership"/><related-information predicate="membership-eligible"/>
  </question>
  <plan id="ask"><goal><perform action="ask"/></goal><content>
    <findout question-type="yn-question"><perform action="apply_membership"/></findout>
    <findout question-type="alt-question">
      <alt><perform action="book_hotel"/></alt><alt><perform action="book_hostel"/></alt>
    </findout>
  </content></plan>
</domain>'''

    def then_both_question_forms_preserve_their_goal_content(self):
        assert self.result.diagnostics == ()
        goal = self.result.domain.get_goal_for_plan_id("ask")
        yes_no, alternatives = tuple(self.result.domain.get_plan(goal).iter_stack())
        assert yes_no.question.is_yes_no_question()
        assert yes_no.question.content.goal.action.name == "apply_membership"
        assert alternatives.question.is_alt_question()
        assert [alternative.goal.action.name
                for alternative in alternatives.question.content] == ["book_hotel", "book_hostel"]
        configured_question, = [question for question in self.result.domain.parameters if question.is_yes_no_question()]
        assert self.result.domain.parameters[configured_question]["related_information"] == [
            self.ontology.create_wh_question("membership-eligible")
        ]

    def given_a_domain_query_with_one_implication(self):
        self.source_path = "domain-query.xml"
        self.source = '''<domain version="2" id="temperature">
  <ontology name="Temperature"><predicate name="city" sort="string"/><predicate name="temperature" sort="string"/></ontology>
  <plan id="temperature"><goal><resolve predicate="temperature"/></goal>
    <content><findout predicate="city"/><invoke-domain-query predicate="temperature"/></content>
  </plan>
  <query predicate="temperature"><implication>
    <antecedent predicate="city" value="Gothenburg"/>
    <consequent predicate="temperature" value="20 degrees"/>
  </implication></query>
</domain>'''

    def then_the_plan_and_local_query_share_the_same_question(self):
        assert self.result.diagnostics == ()
        question = self.ontology.create_wh_question("temperature")
        query = self.result.domain.queries[question]
        assert query.query == question
        assert query.implications[0].antecedent.individual.value == "Gothenburg"
        assert query.implications[0].consequent.individual.value == "20 degrees"
        goal = self.result.domain.get_goal_for_plan_id("temperature")
        assert list(self.result.domain.get_plan(goal).iter_stack())[-1].type_ == plan_item.TYPE_INVOKE_DOMAIN_QUERY

    def test_reports_unknown_goal_named_transitions_without_a_partial_domain(self):
        self.given_a_transition_to_an_undeclared_goal()

        self.when_the_transition_source_is_validated()

        self.then_the_transition_target_error_points_to_the_action_reference()

    def given_a_transition_to_an_undeclared_goal(self):
        self.source_path = "unknown-goal-transition.xml"
        self.source = '''<domain version="2" id="transitions">
  <plan id="source"><goal><perform action="source"/></goal>
    <content><jumpto action="missing"/></content>
  </plan>
</domain>'''

    def when_the_transition_source_is_validated(self):
        self.result = DDDXMLV2Frontend().parse(self.source, source_path=self.source_path)

    def then_the_transition_target_error_points_to_the_action_reference(self):
        assert self.result.domain is None
        diagnostic, = self.result.diagnostics
        assert "Unknown perform target" in diagnostic.message
        assert diagnostic.location.source_path == self.source_path
        assert diagnostic.location.line == 3

    def test_compiles_recovery_and_replacement_plans_from_one_xml_file(self):
        self.given_the_named_plan_recovery_file()

        self.when_the_named_plans_are_compiled()

        self.then_the_two_name_collection_candidates_are_retained()
        self.then_the_replacement_targets_a_distinct_named_plan_for_the_same_goal()

    def test_compiles_decision_scoped_candidate_operations(self):
        self.given_a_plan_with_candidate_decision_operations()

        self.when_the_named_plans_are_compiled()

        self.then_candidate_operations_preserve_their_scope_and_predicates()

    def given_a_plan_with_candidate_decision_operations(self):
        self.source_path = "candidate-decisions.xml"
        self.source = '''<domain version="2" id="candidate-decisions">
  <ontology name="CandidateDecisionOntology">
    <sort name="person_id" dynamic="true"/>
    <sort name="city"/>
    <predicate name="retained_candidate" sort="person_id"/>
    <predicate name="current_candidate" sort="person_id"/>
    <predicate name="person_age" sort="integer"/>
    <predicate name="age_difference" sort="integer"/>
    <predicate name="comparison_status" sort="string"/>
    <action name="manage_shortlist"/>
  </ontology>
  <plan id="manage"><goal><perform action="manage_shortlist"/></goal>
    <content>
      <candidate-decision operation="open" name="people-choice"/>
      <candidate-decision operation="open-or-resume" name="people-choice"/>
      <candidate-decision operation="resume" name="people-choice" owner-plan="manage"/>
      <candidate-decision operation="capture" name="people-choice" query="retained_option" predicate="retained_option" namespace="phone_directory/person" source-role="retained" empty-predicate="comparison_status"/>
      <candidate-decision operation="retain" name="people-choice" namespace="phone_directory/person" predicate="retained_candidate"/>
      <candidate-decision operation="reference" name="people-choice" namespace="phone_directory/person" predicate="current_candidate"/>
      <candidate-decision operation="compare" name="people-choice" namespace="phone_directory/person" left-source="retained" right-source="current" left-predicate="retained_candidate" right-predicate="current_candidate" attribute-predicate="person_age" result-predicate="age_difference" unavailable-predicate="comparison_status"/>
      <candidate-decision operation="finish-comparison" name="people-choice" result-predicate="age_difference" unavailable-predicate="comparison_status"/>
      <candidate-decision operation="select" name="people-choice" namespace="phone_directory/person" predicate="retained_candidate"/>
      <candidate-decision operation="reset" name="people-choice"/>
      <candidate-decision operation="offer-retained" name="people-choice" namespace="phone_directory/person" predicate="current_candidate"/>
      <candidate-decision operation="close" name="people-choice"/>
    </content>
  </plan>
</domain>'''

    def then_candidate_operations_preserve_their_scope_and_predicates(self):
        assert self.result.diagnostics == ()
        goal = self.result.domain.get_goal_for_plan_id("manage")
        operations = list(self.result.domain.get_plan(goal))

        assert [operation.operation for operation in operations] == [
            "open", "open-or-resume", "resume", "capture", "retain", "reference", "compare", "finish-comparison",
            "select", "reset", "offer-retained", "close"
        ]
        assert all(operation.decision_name == "people-choice" for operation in operations)
        assert operations[2].owner_plan_id == "manage"
        assert operations[3].query_name == "retained_option"
        assert operations[3].predicate == self.ontology.get_predicate("retained_option")
        assert operations[3].source_role == "retained"
        assert operations[3].empty_predicate == self.ontology.get_predicate("comparison_status")
        assert operations[4].predicate == self.ontology.get_predicate("retained_candidate")
        assert operations[5].predicate == self.ontology.get_predicate("current_candidate")
        assert operations[6].left_predicate == self.ontology.get_predicate("retained_candidate")
        assert operations[6].right_predicate == self.ontology.get_predicate("current_candidate")
        assert operations[6].attribute_predicate == self.ontology.get_predicate("person_age")
        assert operations[6].result_predicate == self.ontology.get_predicate("age_difference")
        assert operations[6].unavailable_predicate == self.ontology.get_predicate("comparison_status")
        assert operations[6].namespace == "phone_directory/person"
        assert operations[6].left_source == "retained"
        assert operations[6].right_source == "current"
        assert operations[7].result_predicate == self.ontology.get_predicate("age_difference")
        assert operations[7].unavailable_predicate == self.ontology.get_predicate("comparison_status")
        assert operations[10].operation == "offer-retained"
        assert operations[10].predicate == self.ontology.get_predicate("current_candidate")
        assert operations[10].namespace == "phone_directory/person"

    def test_decision_scoped_candidate_operations_survive_plan_serialization(self):
        self.given_a_plan_with_candidate_decision_operations()

        self.when_the_named_plans_are_compiled()
        self.when_candidate_decision_plan_is_serialized_and_restored()

        self.then_restored_candidate_operations_match_the_compiled_plan()

    def when_candidate_decision_plan_is_serialized_and_restored(self):
        goal = self.result.domain.get_goal_for_plan_id("manage")
        self.compiled_plan = self.result.domain.get_plan(goal)
        serialized_plan = json.loads(json.dumps(self.compiled_plan.as_json_api_dict()))
        self.restored_plan = Plan.create_from_json_api_data(
            serialized_plan["data"], IncludedObject(serialized_plan["included"])
        )

    def then_restored_candidate_operations_match_the_compiled_plan(self):
        compiled_operations = {item.operation: item for item in self.compiled_plan}
        restored_operations = {item.operation: item for item in self.restored_plan}

        assert restored_operations == compiled_operations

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
    <content/><on-downdate><greet/></on-downdate>
  </plan>
</domain>'''

    def then_the_unsupported_item_is_reported(self):
        assert self.result.domain is None
        diagnostic, = self.result.diagnostics
        assert diagnostic.code == "DDD2_UNSUPPORTED_NAMED_PLAN_COMPILATION"
        assert diagnostic.location.source_path == self.source_path
        assert diagnostic.location.line == 3

    @pytest.mark.parametrize("value", ["true", "1", "false", "0", None])
    def test_findout_preserves_its_remembered_answer_policy(self, value):
        self.given_a_findout_with_a_remembered_answer_policy(value)

        self.when_the_named_plans_are_compiled()

        self.then_the_findout_has_the_requested_remembered_answer_policy(value in {"true", "1"})

    def given_a_findout_with_a_remembered_answer_policy(self, value):
        policy = f' allow-answer-from-pcom="{value}"' if value is not None else ''
        self.source_path = "remembered-answer.xml"
        self.source = f'''<domain version="2" id="remembered-answer">
  <ontology><predicate name="visitor_name" sort="string"/></ontology>
  <plan id="collect"><goal><perform action="collect"/></goal>
    <content><findout predicate="visitor_name"{policy}/></content>
  </plan>
</domain>'''

    def then_the_findout_has_the_requested_remembered_answer_policy(self, expected_policy):
        assert self.result.diagnostics == ()
        goal = self.result.domain.get_goal_for_plan_id("collect")
        findout, = self.result.domain.get_plan(goal)
        assert findout.allow_answer_from_pcom is expected_policy

    def test_findout_rejects_an_invalid_remembered_answer_policy(self):
        self.given_a_findout_with_a_remembered_answer_policy("sometimes")

        self.when_the_findout_source_is_parsed()

        self.then_the_invalid_remembered_answer_policy_is_reported()

    def when_the_findout_source_is_parsed(self):
        self.parsed_policy_source = DDDXMLV2Frontend().parse(self.source, source_path=self.source_path)

    def then_the_invalid_remembered_answer_policy_is_reported(self):
        assert self.parsed_policy_source.domain is None
        diagnostic, = self.parsed_policy_source.diagnostics
        assert diagnostic.code == "DDD2_INVALID_BOOLEAN"
        assert diagnostic.location.source_path == self.source_path
        assert diagnostic.location.line == 4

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
