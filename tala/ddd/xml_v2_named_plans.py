from dataclasses import dataclass
from math import isfinite
from typing import Mapping

from tala.ddd.xml_v2_model import Diagnostic, ParsedDomain, SourceLocation, goal_signature
from tala.model import condition, speaker
from tala.model.accommodation_policy import AccommodationPolicy
from tala.model.action import has_valid_action_name_prefix
from tala.model.action_status import Aborted, Done
from tala.model.ask_feature import AskFeature
from tala.model.domain import Domain
from tala.model.goal import PerformGoal, ResolveGoal
from tala.model.hint import Hint
from tala.model.lambda_abstraction import LambdaAbstractedGoalProposition
from tala.model.ontology import Ontology
from tala.model.plan import Plan
from tala.model.plan_item import (
    Assume, AssumeIssue, AssumeShared, Bind, CandidateDecision, ChangeDDD, EndTurn, Findout, Forget, ForgetAll,
    ForgetInstructionalPlan, ForgetShared, GoalPerformed, Greet, IfThenElse, GetDone, GoalAborted, InvokeDomainQuery,
    InvokeServiceAction, InvokeServiceQuery, Iterate, JumpTo, Log, Raise, ReplaceGoal, ResetDomainQuery
)
from tala.model.polarity import Polarity
from tala.model.proposition import (
    ActionStatusProposition, GoalProposition, ImplicationProposition, PredicateProposition, PropositionSet,
    ServiceActionTerminatedProposition
)
from tala.model.query import EnumerationQuery, ImplicationQuery, IteratorQuery
from tala.model.question import AltQuestion, KnowledgePreconditionQuestion, WhQuestion, YesNoQuestion

UNSUPPORTED = "DDD2_UNSUPPORTED_NAMED_PLAN_COMPILATION"
TRUE_VALUES = {"true", "1"}
BOOLEAN_VALUES = TRUE_VALUES | {"false", "0"}
VALUE_CONDITIONS = {
    "has-more-items": None,
    "has-value": condition.HasValue,
    "has-shared-value": condition.HasSharedValue,
    "has-private-value": condition.HasPrivateValue,
}
PROPOSITION_CONDITIONS = {
    "in-beliefs-or-commitments": condition.InBeliefsOrCommitments,
    "in-private-beliefs": condition.InPrivateBeliefs,
    "in-shared-commitments": condition.InSharedCommitments,
}
COMPOUND_CONDITIONS = {"and": condition.AndCondition, "or": condition.OrCondition}
CONDITIONS = VALUE_CONDITIONS.keys() | PROPOSITION_CONDITIONS.keys() | COMPOUND_CONDITIONS.keys() | {"not"}


@dataclass(frozen=True)
class NamedPlanCompilationResult:
    domain: Domain | None
    diagnostics: tuple[Diagnostic, ...] = ()


class _UnsupportedSource(ValueError):
    def __init__(self, element, message):
        super().__init__(message)
        self.diagnostic = Diagnostic(UNSUPPORTED, "error", message, element.location)


def _check_shape(element, *, attributes=(), children=()):
    for child in element.children:
        if child.name not in children:
            raise _UnsupportedSource(
                child, f"{child.name} is not supported inside {element.name} by named plan compilation"
            )
    unexpected = sorted(set(element.attributes) - set(attributes))
    if unexpected:
        raise _UnsupportedSource(element, f"Unsupported attributes on {element.name}: {', '.join(unexpected)}")
    if element.text.strip():
        raise _UnsupportedSource(element, f"Unexpected text in {element.name}")


def _check_question(element, *, additional_attributes=(), children=()):
    _check_shape(
        element, attributes={"predicate", "sort", "question-type"}.union(additional_attributes), children=children
    )
    if element.attributes.get("question-type",
                              "wh-question") != "wh-question" or not element.attributes.get("predicate"):
        raise _UnsupportedSource(element, f"Expected a WH predicate question in {element.name}")


class _PlanBuilder:
    def __init__(self, domain, ontology, marker_names):
        self.domain = domain
        self.ontology = ontology
        self.marker_names = marker_names
        self.plans_by_id = {plan.id: plan for plan in domain.plans}

    def build_plan(self, plan, source):
        _check_shape(
            source,
            attributes={
                "id", "preferred", "resume-feedback", "restart-on-completion", "max-answers", "alternatives-predicate"
            },
            children={
                "goal", "content", "preferred", "on-downdate", "accommodation", "downdate-condition", "superaction",
                "abort-cleanup"
            }
        )
        goal, = source.children_named("goal")
        content, = source.children_named("content")
        _check_shape(goal, children={"perform", "resolve"})
        is_authored_top_menu = plan.goal.name == "perform" and plan.goal.attributes.get("action") == "top"
        abort_cleanup_predicates = self.build_abort_cleanup_predicates(source)
        definition = {
            "plan_id": None if is_authored_top_menu else plan.id,
            "goal": self.build_goal(plan.goal),
            "plan": Plan(reversed(self.build_items(content)), abort_cleanup_predicates=abort_cleanup_predicates),
            "preferred": self.build_preference(source),
            "reraise_on_resume": plan.attributes.get("resume-feedback", "true") in TRUE_VALUES,
            "restart_on_completion": plan.attributes.get("restart-on-completion", "false") in TRUE_VALUES,
            "postplan": [
                item for block in source.children_named("on-downdate") for item in self.build_cleanup_items(block)
            ],
            "abort_cleanup_predicates": abort_cleanup_predicates,
            "postconds": [
                self.build_downdate_condition(block) for block in source.children_named("downdate-condition")
            ],
            "superactions": [
                self.build_superaction(relationship) for relationship in source.children_named("superaction")
            ],
        }
        if "max-answers" in source.attributes:
            try:
                max_answers = int(source.attributes["max-answers"])
            except ValueError as error:
                raise _UnsupportedSource(source, "Plan max-answers must be an integer") from error
            if max_answers < 0:
                raise _UnsupportedSource(source, "Plan max-answers must not be negative")
            definition["max_answers"] = max_answers
        if "alternatives-predicate" in source.attributes:
            alternatives_predicate = source.attributes["alternatives-predicate"]
            if alternatives_predicate not in self.ontology.predicates:
                raise _UnsupportedSource(source, f"Unknown plan alternatives predicate {alternatives_predicate!r}")
            definition["alternatives_predicate"] = alternatives_predicate
        policy_blocks = source.children_named("accommodation")
        if policy_blocks:
            definition["accommodation_policy"] = self.build_accommodation_policy(policy_blocks[0])
        return definition

    def build_abort_cleanup_predicates(self, source):
        blocks = source.children_named("abort-cleanup")
        if not blocks:
            return ()
        block, = blocks
        _check_shape(block, children={"predicate"})
        predicate_names = []
        for declaration in block.children:
            _check_shape(declaration, attributes={"name"})
            name = declaration.attributes.get("name", "").strip()
            predicate = self.ontology.predicates.get(name)
            if predicate is None:
                raise _UnsupportedSource(declaration, f"Unknown abort-cleanup predicate {name!r}")
            if predicate.allows_multiple_instances():
                raise _UnsupportedSource(declaration, f"Abort-cleanup predicate {name!r} must be single-valued")
            if name in predicate_names:
                raise _UnsupportedSource(declaration, f"Duplicate abort-cleanup predicate {name!r}")
            predicate_names.append(name)
        return tuple(predicate_names)

    def build_superaction(self, source):
        _check_shape(source, attributes={"action"})
        action_name = source.attributes.get("action", "")
        if not has_valid_action_name_prefix(action_name):
            raise _UnsupportedSource(source, f"Invalid superaction name {action_name!r}")
        return self.ontology.create_action(action_name)

    def build_goal(self, descriptor, selected_plan_id=None, *, allow_implicit=False):
        if descriptor.name == "resolve":
            question_type = descriptor.attributes.get("question-type", "wh-question")
            if question_type == "wh-question":
                _check_question(descriptor)
                predicate = descriptor.attributes["predicate"]
                if predicate not in self.ontology.predicates:
                    raise _UnsupportedSource(descriptor, f"Unknown accommodation or plan goal predicate {predicate!r}")
                question = self.ontology.create_wh_question(predicate)
            elif question_type == "yn-question":
                _check_shape(descriptor, attributes={"question-type"}, children={"proposition"})
                proposition = self.build_proposition(self.single_child(descriptor, "yes-no proposition"))
                question = YesNoQuestion(proposition)
            else:
                raise _UnsupportedSource(descriptor, f"Unsupported resolve goal question type {question_type!r}")
            return ResolveGoal(question, speaker.SYS, selected_plan_id)
        _check_shape(descriptor, attributes={"action"})
        name = descriptor.attributes.get("action", "")
        if not has_valid_action_name_prefix(name):
            raise _UnsupportedSource(descriptor, f"Invalid action name {name!r}")
        if name == "up" and not allow_implicit:
            raise _UnsupportedSource(descriptor, "The recovery profile does not support authored up plans")
        return PerformGoal(self.ontology.create_action(name), selected_plan_id=selected_plan_id)

    def build_accommodation_policy(self, block):
        _check_shape(block, attributes={"feedback"}, children={"blocked", "from-plan", "from-goal"})
        blockers = block.children_named("blocked")
        for blocker in blockers:
            _check_shape(blocker)
        return AccommodationPolicy(
            blocked=bool(blockers),
            feedback=block.attributes.get("feedback", "true") in TRUE_VALUES,
            from_plans=tuple(
                self.build_accommodation_source_plan(source) for source in block.children_named("from-plan")
            ),
            from_goals=tuple(
                self.build_accommodation_source_goal(source) for source in block.children_named("from-goal")
            ),
        )

    def build_accommodation_source_plan(self, source):
        _check_shape(source, attributes={"ref"})
        plan_id = source.attributes.get("ref")
        plan = self.plans_by_id.get(plan_id)
        if plan is None:
            raise _UnsupportedSource(source, f"Unknown accommodation source plan {plan_id!r}")
        return self.build_goal(plan.goal, selected_plan_id=plan_id)

    def build_accommodation_source_goal(self, source):
        _check_shape(source, children={"perform", "resolve"})
        if len(source.children) != 1:
            raise _UnsupportedSource(
                source, "Accommodation from-goal requires exactly one perform or resolve descriptor"
            )
        descriptor, = source.children
        if descriptor.name == "perform":
            _check_shape(descriptor, attributes={"action"})
            if not descriptor.attributes.get("action"):
                raise _UnsupportedSource(descriptor, "Accommodation perform source requires an action")
        else:
            _check_question(descriptor)
        signature = goal_signature(descriptor)
        implicit = signature in {("perform", "top"), ("perform", "up")}
        if not implicit and signature not in self.domain.goal_candidates:
            raise _UnsupportedSource(descriptor, f"Unknown accommodation source goal {signature!r}")
        return self.build_goal(descriptor, allow_implicit=implicit)

    def build_preference(self, source):
        conditional = source.children_named("preferred")
        if not conditional:
            return source.attributes.get("preferred") in TRUE_VALUES
        preference, = conditional
        _check_shape(preference, children={"proposition"})
        proposition, = preference.children
        _check_shape(proposition, attributes={"predicate", "sort", "value"})
        return self.build_proposition(proposition)

    def build_items(self, block):
        if block.name in {"content", "once", "then", "else"}:
            allowed = {
                "assume-issue",
                "assume-shared",
                "assume-system-belief",
                "bind",
                "change-ddd",
                "candidate-decision",
                "end-turn",
                "findout",
                "forget",
                "forget-all",
                "forget-instructional-plan",
                "forget-shared",
                "get-done",
                "greet",
                "if",
                "inform",
                "jumpto",
                "log",
                "once",
                "raise",
                "replace-goal",
                "invoke-domain-query",
                "invoke-service-action",
                "invoke-service-query",
                "iterate",
                "reset-domain-query",
                "signal-action-completion",
                "signal-action-failure",
            }
        else:
            allowed = {"end-turn", "findout", "forget", "forget-shared", "inform", "jumpto", "log"}
        _check_shape(block, attributes={"id"} if block.name == "once" else (), children=allowed)
        items = []
        for item in block.children:
            if item.name == "inform":
                items.extend(self.build_inform(item))
            elif item.name == "findout":
                items.extend(self.build_findout(item))
            else:
                items.append(self.build_item(item))
        return items

    def build_cleanup_items(self, block):
        cleanup_plan = Plan(reversed(self.build_items(block)))
        # V1 postplan serialization emits an unconditional, flattened item sequence.
        return list(cleanup_plan)

    def build_item(self, item):
        if item.name == "greet":
            _check_shape(item)
            return Greet()
        if item.name == "raise":
            return Raise(self.domain.name, self.build_raising_question(item))
        if item.name == "bind":
            _check_shape(
                item,
                attributes={"predicate", "sort", "question-type", "allow-binding-yn-answers"},
                children={"proposition", "perform", "resolve"}
            )
            question_type = item.attributes.get("question-type", "wh-question")
            if question_type not in {"wh-question", "yn-question"}:
                raise _UnsupportedSource(item, f"Bind does not support question type {question_type!r}")
            question = self.build_question_identity(item, additional_attributes={"allow-binding-yn-answers"})
            allow_binding_yn_answers = item.attributes.get("allow-binding-yn-answers", "false") in TRUE_VALUES
            return Bind(question, allow_binding_yn_answers=allow_binding_yn_answers)
        if item.name == "change-ddd":
            _check_shape(item, attributes={"name"})
            ddd_name = item.attributes.get("name", "")
            if not ddd_name:
                raise _UnsupportedSource(item, "Change DDD requires a target name")
            return ChangeDDD(ddd_name)
        if item.name == "candidate-decision":
            _check_shape(
                item,
                attributes={
                    "operation", "name", "namespace", "predicate", "left-predicate", "right-predicate",
                    "attribute-predicate", "result-predicate", "unavailable-predicate", "source-role", "left-source",
                    "right-source", "query", "owner-plan", "empty-predicate"
                },
            )
            operation = item.attributes.get("operation", "")
            decision_name = item.attributes.get("name", "")

            def get_predicate(attribute_name):
                predicate_name = item.attributes.get(attribute_name)
                if predicate_name is None:
                    return None
                if predicate_name not in self.ontology.predicates:
                    raise _UnsupportedSource(item, f"Unknown candidate decision predicate {predicate_name!r}")
                return self.ontology.get_predicate(predicate_name)

            return CandidateDecision(
                operation=operation,
                decision_name=decision_name,
                owner_plan_id=item.attributes.get("owner-plan"),
                query_name=item.attributes.get("query"),
                namespace=item.attributes.get("namespace"),
                source_role=item.attributes.get("source-role"),
                left_source=item.attributes.get("left-source"),
                right_source=item.attributes.get("right-source"),
                predicate=get_predicate("predicate"),
                left_predicate=get_predicate("left-predicate"),
                right_predicate=get_predicate("right-predicate"),
                attribute_predicate=get_predicate("attribute-predicate"),
                result_predicate=get_predicate("result-predicate"),
                unavailable_predicate=get_predicate("unavailable-predicate"),
                empty_predicate=get_predicate("empty-predicate"),
            )
        if item.name in {"forget", "forget-shared"}:
            forget_operation = Forget if item.name == "forget" else ForgetShared
            return forget_operation(self.build_forget_target(item))
        if item.name == "forget-all":
            _check_shape(item)
            return ForgetAll()
        if item.name == "forget-instructional-plan":
            _check_shape(item, attributes={"action", "include-children"})
            action_name = item.attributes.get("action", "")
            if not has_valid_action_name_prefix(action_name) or not self.ontology.is_action(action_name):
                raise _UnsupportedSource(item, f"Unknown instructional plan action {action_name!r}")
            include_children = item.attributes.get("include-children")
            if include_children not in BOOLEAN_VALUES:
                raise _UnsupportedSource(item, "Forget instructional plan requires include-children Boolean")
            return ForgetInstructionalPlan(self.ontology.create_action(action_name), include_children in TRUE_VALUES)
        if item.name == "once":
            return self.build_once(item)
        if item.name == "signal-action-completion":
            return self.build_completion(item)
        if item.name == "signal-action-failure":
            _check_shape(item, attributes={"action", "reason"})
            reason = item.attributes.get("reason")
            if not reason:
                raise _UnsupportedSource(item, "Signal action failure requires a reason")
            action_name = item.attributes.get("action")
            if action_name is not None and (
                not has_valid_action_name_prefix(action_name) or not self.ontology.is_action(action_name)
            ):
                raise _UnsupportedSource(item, f"Unknown failure action {action_name!r}")
            action = self.ontology.create_action(action_name) if action_name is not None else None
            return GoalAborted(reason, action)
        if item.name == "invoke-service-query":
            question = self.build_service_query_question(item)
            try:
                minimum = int(item.attributes.get("min-results", "1"))
                maximum = int(item.attributes.get("max-results", "1"))
            except ValueError as error:
                raise _UnsupportedSource(item, "Service query result limits must be integers") from error
            if minimum < 0 or maximum < 1:
                raise _UnsupportedSource(item, "Service query result limits must be nonnegative and nonzero")
            return InvokeServiceQuery(question, min_results=minimum, max_results=maximum)
        if item.name == "invoke-domain-query":
            _check_question(item)
            question = self.ontology.create_wh_question(self.get_source_predicate(item).name)
            return InvokeDomainQuery(question, min_results=1, max_results=1)
        if item.name == "reset-domain-query":
            _check_question(item)
            question = self.ontology.create_wh_question(self.get_source_predicate(item).name)
            return ResetDomainQuery(question)
        if item.name == "iterate":
            _check_shape(item, attributes={"iterator"})
            name = item.attributes.get("iterator", "")
            if not name:
                raise _UnsupportedSource(item, "Iterate requires an iterator name")
            return Iterate(name)
        if item.name == "invoke-service-action":
            _check_shape(item, attributes={"name", "preconfirm", "postconfirm", "downdate-plan"})
            name = item.attributes.get("name", "")
            preconfirm_value = item.attributes.get("preconfirm")
            preconfirm = {
                "interrogative": InvokeServiceAction.INTERROGATIVE,
                "assertive": InvokeServiceAction.ASSERTIVE,
            }.get(preconfirm_value)
            if preconfirm_value is not None and preconfirm is None:
                raise _UnsupportedSource(item, f"Unsupported service action preconfirm mode {preconfirm_value!r}")
            if not name:
                raise _UnsupportedSource(item, "Invoke service action requires a declared action name")
            return InvokeServiceAction(
                self.ontology.name,
                name,
                preconfirm=preconfirm,
                postconfirm=item.attributes.get("postconfirm", "false") in TRUE_VALUES,
                downdate_plan=item.attributes.get("downdate-plan", "false") in TRUE_VALUES,
            )
        if item.name == "get-done":
            _check_shape(item, attributes={"action", "step"})
            action_name = item.attributes.get("action", "")
            if not has_valid_action_name_prefix(action_name) or not self.ontology.is_action(action_name):
                raise _UnsupportedSource(item, f"Unknown get-done action {action_name!r}")
            return GetDone(self.ontology.create_action(action_name), step=item.attributes.get("step"))
        if item.name == "if":
            return self.build_if(item)
        if item.name == "assume-issue":
            _check_question(item, additional_attributes={"insist"})
            question = self.ontology.create_wh_question(self.get_source_predicate(item).name)
            return AssumeIssue(question, insist=item.attributes.get("insist") in TRUE_VALUES)
        if item.name in {"assume-shared", "assume-system-belief"}:
            _check_shape(item, children={"proposition"})
            proposition = self.build_proposition(self.single_child(item, "predicate proposition"))
            return AssumeShared(proposition) if item.name == "assume-shared" else Assume(proposition)
        if item.name == "log":
            _check_shape(item, attributes={"message", "level"})
            level = item.attributes.get("level", "debug")
            if "message" not in item.attributes or level not in Log.LOG_LEVELS:
                raise _UnsupportedSource(item, "Log requires a message and a supported level")
            return Log(item.attributes["message"], level)
        if item.name == "end-turn":
            _check_shape(item, attributes={"expected-passivity"})
            try:
                timeout = float(item.attributes["expected-passivity"])
            except (KeyError, ValueError) as error:
                raise _UnsupportedSource(item, "End-turn requires a numeric expected-passivity value") from error
            if not isfinite(timeout) or timeout < 0:
                raise _UnsupportedSource(item, "End-turn expected-passivity must be finite and nonnegative")
            return EndTurn(timeout)
        _check_shape(item, attributes={"plan", "action"})
        if ("plan" in item.attributes) == ("action" in item.attributes):
            raise _UnsupportedSource(item, "Transition requires exactly one named plan or action target")
        if "action" in item.attributes:
            action = item.attributes["action"]
            if not has_valid_action_name_prefix(action):
                raise _UnsupportedSource(item, f"Invalid transition action {action!r}")
            if ("perform", action) not in self.domain.goal_candidates and action not in {"top", "up"}:
                raise _UnsupportedSource(item, f"Unknown perform target {action!r}")
            target = PerformGoal(self.ontology.create_action(action))
            return JumpTo(target) if item.name == "jumpto" else ReplaceGoal(target)
        target_id = item.attributes.get("plan")
        target_plan = self.plans_by_id.get(target_id)
        if target_plan is None:
            raise _UnsupportedSource(item, f"Unknown named plan target {target_id!r}")
        if item.name == "replace-goal" and target_plan.goal.name != "perform":
            raise _UnsupportedSource(item, "Replacement requires a named perform plan in the recovery profile")
        if item.name == "jumpto" and target_plan.goal.name != "perform":
            raise _UnsupportedSource(item, "Named jumpto currently requires a perform target in the recovery profile")
        target = self.build_goal(target_plan.goal, selected_plan_id=target_id)
        return JumpTo(target) if item.name == "jumpto" else ReplaceGoal(target)

    def build_service_query_question(self, item):
        if item.attributes.get("question-type", "wh-question") != "yn-question":
            _check_question(item, additional_attributes={"min-results", "max-results"})
            return self.ontology.create_wh_question(self.get_source_predicate(item).name)
        _check_shape(
            item, attributes={"predicate", "question-type", "min-results", "max-results"}, children={"proposition"}
        )
        query_predicate = self.get_source_predicate(item)
        proposition = self.build_proposition(self.single_child(item, "yes-no service query proposition"))
        if proposition.predicate != query_predicate:
            raise _UnsupportedSource(item, "Yes-no service query predicate must match its proposition")
        return YesNoQuestion(proposition)

    def build_forget_target(self, item):
        if not item.children:
            _check_shape(item, attributes={"predicate", "sort"})
            return self.get_source_predicate(item)
        _check_shape(item, children={"proposition", "action-status"})
        return self.build_proposition(self.single_child(item, "proposition or action status"))

    def build_findout(self, item):
        question = self.build_raising_question(
            item, additional_attributes={"alternatives-predicate", "allow-answer-from-pcom", "force"}
        )
        findout = Findout(
            self.domain.name,
            question,
            allow_answer_from_pcom=self.build_remembered_answer_policy(item),
            alts_predicate=self.build_alternatives_predicate(item),
        )
        if item.attributes.get("force", "false") not in TRUE_VALUES:
            return [findout]
        question_type = item.attributes.get("question-type", "wh-question")
        if question_type != "wh-question" and not (
            question_type == "yn-question" and question.content.is_predicate_proposition()
        ):
            raise _UnsupportedSource(item, "force requires a predicate-backed WH or yes/no question")
        return [Forget(question.predicate), findout]

    def build_raising_question(self, item, *, additional_attributes=()):
        question_type = item.attributes.get("question-type")
        if question_type == "goal":
            self.validate_inline_goal_alternatives(item, additional_attributes=additional_attributes)
            # V1 inline options do not constrain the open-ended goal question.
            return WhQuestion(LambdaAbstractedGoalProposition())
        if question_type == "kpq":
            _check_shape(item, attributes={"predicate", "sort", "question-type"} | set(additional_attributes))
            embedded_question = self.ontology.create_wh_question(self.get_source_predicate(item).name)
            return KnowledgePreconditionQuestion(embedded_question)
        if question_type in {"yn-question", "alt-question"}:
            return self.build_question_identity(item, additional_attributes=additional_attributes)
        _check_question(item, additional_attributes=additional_attributes)
        return self.ontology.create_wh_question(self.get_source_predicate(item).name)

    def validate_inline_goal_alternatives(self, item, *, additional_attributes=()):
        _check_shape(item, attributes={"question-type"} | set(additional_attributes), children={"alt"})
        for alternative in item.children:
            self.build_alternative(alternative)

    @staticmethod
    def build_remembered_answer_policy(item):
        value = item.attributes.get("allow-answer-from-pcom", "false")
        if value not in BOOLEAN_VALUES:
            raise _UnsupportedSource(item, "allow-answer-from-pcom must be a Boolean")
        return value in TRUE_VALUES

    def build_alternatives_predicate(self, item):
        name = item.attributes.get("alternatives-predicate")
        if name is None:
            return None
        if not name:
            raise _UnsupportedSource(item, "Alternatives predicate must not be empty")
        if name not in self.ontology.predicates:
            raise _UnsupportedSource(item, f"Unknown alternatives predicate {name!r}")
        alternatives_predicate = self.ontology.get_predicate(name)
        question_predicate = self.get_source_predicate(item)
        if alternatives_predicate.sort != question_predicate.sort:
            raise _UnsupportedSource(item, "Alternatives predicate must have the same sort as its WH question")
        return name

    def build_question_parameters(self, item):
        question_type = item.attributes.get("question-type", "wh-question")
        configuration_attributes = {
            "always-ground", "always-relevant", "allow-goal-accommodation", "verbalize", "incremental",
            "max-spoken-alts", "max-reported-hit-count", "on-zero-hits-action", "on-too-many-hits-action", "source"
        }
        if question_type == "yn-question":
            allowed_children = {
                "alt", "ask-feature", "hint", "proposition", "perform", "resolve", "service-query",
                "related-information"
            }
        elif question_type == "goal":
            allowed_children = {"alt"}
        else:
            allowed_children = {"alt", "ask-feature", "hint", "service-query", "related-information"}
        _check_shape(
            item,
            attributes={"predicate", "sort", "question-type"} | configuration_attributes,
            children=allowed_children
        )
        question = self.build_question_identity(item)
        parameters = self.build_question_parameter_attributes(item)
        hints = item.children_named("hint")
        if hints:
            parameters["hints"] = [self.build_hint(hint) for hint in hints]
        ask_features = item.children_named("ask-feature")
        if ask_features:
            parameters["ask_features"] = [self.build_ask_feature(feature) for feature in ask_features]
        service_queries = item.children_named("service-query")
        if service_queries:
            service_query, = service_queries
            parameters["service_query"] = self.build_question_identity(service_query)
        related_information = item.children_named("related-information")
        if related_information:
            parameters["related_information"] = [
                self.build_question_identity(question) for question in related_information
            ]
        alternatives = item.children_named("alt")
        if alternatives:
            alternatives_value = [
                self.build_alternative(alternative)
                if question_type == "goal" else self.build_question_alternative(alternative)
                for alternative in alternatives
            ]
            parameters["alts_value"] = PropositionSet(alternatives_value)
        return question, parameters

    def build_question_alternative(self, source):
        _check_shape(source, children={"proposition"})
        return self.build_proposition(self.single_child(source, "alternative proposition"))

    def build_question_parameter_attributes(self, item):
        parameters = {}
        for xml_name, model_name in (("always-ground", "always_ground"), ("always-relevant", "always_relevant"),
                                     ("allow-goal-accommodation", "allow_goal_accommodation"),
                                     ("verbalize", "verbalize"), ("incremental", "incremental")):
            if xml_name in item.attributes:
                parameters[model_name] = item.attributes[xml_name] in TRUE_VALUES
        for xml_name, model_name in (("max-spoken-alts", "max_spoken_alts"),
                                     ("max-reported-hit-count", "max_reported_hit_count")):
            if xml_name not in item.attributes:
                continue
            try:
                parameters[model_name] = int(item.attributes[xml_name])
            except ValueError as error:
                raise _UnsupportedSource(item, f"{xml_name} must be an integer") from error
        if "source" in item.attributes:
            parameters["source"] = item.attributes["source"]
        for xml_name, model_name in (("on-zero-hits-action", "on_zero_hits_action"),
                                     ("on-too-many-hits-action", "on_too_many_hits_action")):
            if xml_name not in item.attributes:
                continue
            action_name = item.attributes[xml_name]
            if not self.ontology.is_action(action_name):
                raise _UnsupportedSource(item, f"Unknown {xml_name} action {action_name!r}")
            parameters[model_name] = self.ontology.create_action(action_name)
        return parameters

    def build_question_identity(self, item, *, additional_attributes=()):
        question_type = item.attributes.get("question-type", "wh-question")
        if question_type == "wh-question":
            _check_question(
                item,
                additional_attributes={
                    "source", "always-ground", "always-relevant", "allow-goal-accommodation", "verbalize",
                    "incremental", "max-spoken-alts", "max-reported-hit-count", "on-zero-hits-action",
                    "on-too-many-hits-action"
                } | set(additional_attributes),
                children={"alt", "ask-feature", "hint", "service-query", "related-information"}
            )
            return self.ontology.create_wh_question(self.get_source_predicate(item).name)
        if question_type == "yn-question":
            descriptor_types = {"proposition", "perform", "resolve"}
            _check_shape(
                item,
                attributes={"question-type"} | set(additional_attributes),
                children=descriptor_types | {"alt", "ask-feature", "hint", "related-information", "service-query"}
            )
            descriptors = [child for child in item.children if child.name in descriptor_types]
            if len(descriptors) != 1:
                raise _UnsupportedSource(item, "Yes-no question requires exactly one proposition or goal descriptor")
            descriptor, = descriptors
            if descriptor.name == "proposition":
                return YesNoQuestion(self.build_proposition(descriptor))
            return YesNoQuestion(GoalProposition(self.build_goal(descriptor, allow_implicit=True)))
        if question_type == "goal":
            _check_shape(
                item,
                attributes={
                    "question-type", "source", "always-ground", "always-relevant", "allow-goal-accommodation",
                    "verbalize", "incremental", "max-spoken-alts", "max-reported-hit-count", "on-zero-hits-action",
                    "on-too-many-hits-action"
                } | set(additional_attributes),
                children={"alt"}
            )
            return WhQuestion(LambdaAbstractedGoalProposition())
        if question_type == "alt-question":
            _check_shape(item, attributes={"question-type"} | set(additional_attributes), children={"alt"})
            alternatives = [self.build_alternative(item) for item in item.children]
            if len(alternatives) < 2:
                raise _UnsupportedSource(item, "Alternative question requires at least two alternatives")
            return AltQuestion(PropositionSet(alternatives))
        raise _UnsupportedSource(item, f"Question type {question_type!r} is not supported in question settings")

    def build_alternative(self, source):
        _check_shape(source, children={"proposition", "perform", "resolve"})
        descriptor, = source.children
        if descriptor.name == "proposition":
            return self.build_proposition(descriptor)
        return GoalProposition(self.build_goal(descriptor, allow_implicit=True))

    def build_ask_feature(self, item):
        _check_shape(item, attributes={"predicate", "kpq"})
        predicate = self.get_source_predicate(item)
        kpq = item.attributes.get("kpq", "false") in TRUE_VALUES
        return AskFeature(predicate.name, kpq)

    def build_hint(self, item):
        _check_shape(item, children={"inform"})
        return Hint(self.build_inform(self.single_child(item, "inform item")))

    def build_dependency(self, item):
        _check_question(item, children={"question"})
        question = self.ontology.create_wh_question(self.get_source_predicate(item).name)
        prerequisites = set()
        for descriptor in item.children:
            _check_question(descriptor)
            prerequisites.add(self.ontology.create_wh_question(self.get_source_predicate(descriptor).name))
        if not prerequisites:
            raise _UnsupportedSource(item, "A dependency requires at least one prerequisite question")
        return question, prerequisites

    def build_once(self, item):
        name = self.marker_names.get(item.location)
        if name not in self.ontology.predicates or not self.ontology.get_predicate(name).sort.is_boolean_sort():
            raise _UnsupportedSource(item, "Once requires its synthesized Boolean marker")
        marker = PredicateProposition(self.ontology.get_predicate(name))
        return IfThenElse(condition.InPrivateBeliefs(marker), [], [Assume(marker), *self.build_items(item)])

    def build_if(self, item):
        _check_shape(item, children=CONDITIONS | {"then", "else"})
        checks = [child for child in item.children if child.name in CONDITIONS]
        if len(checks) != 1:
            raise _UnsupportedSource(item, "If requires exactly one condition")
        return IfThenElse(
            self.build_condition(checks[0]), self.build_branch(item, "then"), self.build_branch(item, "else")
        )

    def build_branch(self, item, name):
        branches = item.children_named(name)
        if len(branches) > 1:
            raise _UnsupportedSource(branches[1], f"If allows at most one {name} branch")
        return self.build_items(branches[0]) if branches else []

    def build_downdate_condition(self, item):
        _check_shape(item, children=CONDITIONS)
        return self.build_condition(self.single_child(item, "condition"))

    def build_condition(self, item):
        if item.name == "has-more-items":
            _check_shape(item, attributes={"iterator", "predicate"})
            query = item.attributes.get("iterator")
            if query is None:
                query = self.ontology.create_wh_question(self.get_source_predicate(item).name)
            return condition.QueryHasMoreItems(query)
        if item.name in VALUE_CONDITIONS:
            _check_shape(item, attributes={"predicate", "sort"})
            return VALUE_CONDITIONS[item.name](self.get_source_predicate(item))
        if item.name in PROPOSITION_CONDITIONS:
            if item.children:
                _check_shape(item, children={"action-status", "proposition", "service-action-terminated"})
                return PROPOSITION_CONDITIONS[item.name](self.build_proposition(self.single_child(item, "proposition")))
            return PROPOSITION_CONDITIONS[item.name](self.build_proposition(item))
        _check_shape(item, children=CONDITIONS)
        if item.name == "not":
            return condition.NotCondition(self.build_condition(self.single_child(item, "condition")))
        return COMPOUND_CONDITIONS[item.name]([self.build_condition(child) for child in item.children])

    def build_inform(self, item):
        _check_shape(item, attributes={"insist", "generate-end-turn", "expected-passivity"}, children={"proposition"})
        proposition = self.build_proposition(self.single_child(item, "predicate proposition"))
        predicate = proposition.predicate
        question = self.ontology.create_wh_question(predicate.name)
        body = [Assume(proposition), AssumeIssue(question)]
        if item.attributes.get("generate-end-turn") in TRUE_VALUES:
            body.append(self.build_inform_pause(item))
        if item.attributes.get("insist") in TRUE_VALUES:
            return [Forget(predicate), *body]
        return [IfThenElse(condition.HasSharedValue(predicate), [], body)]

    @staticmethod
    def single_child(item, description):
        if len(item.children) != 1:
            raise _UnsupportedSource(item, f"{item.name} requires exactly one {description}")
        return item.children[0]

    def get_source_predicate(self, source):
        name = source.attributes.get("predicate")
        if name not in self.ontology.predicates:
            raise _UnsupportedSource(source, f"{source.name} requires a declared or synthesized predicate")
        return self.ontology.get_predicate(name)

    def build_proposition(self, source):
        if source.name == "action-status":
            return self.build_action_status(source)
        if source.name == "service-action-terminated":
            _check_shape(source, attributes={"name"})
            name = source.attributes.get("name", "")
            if not name:
                raise _UnsupportedSource(source, "Service action termination requires an operation name")
            return ServiceActionTerminatedProposition(self.ontology.name, name)
        _check_shape(source, attributes={"predicate", "sort", "value"})
        predicate = self.get_source_predicate(source)
        value = source.attributes.get("value")
        if predicate.sort.is_boolean_sort():
            if value is not None and value not in BOOLEAN_VALUES:
                raise _UnsupportedSource(source, f"{source.name} requires a valid Boolean value")
            polarity = Polarity.NEG if value in BOOLEAN_VALUES - TRUE_VALUES else Polarity.POS
            return PredicateProposition(predicate, polarity=polarity)
        individual = self.ontology.create_individual(value, sort=predicate.sort) if value is not None else None
        return PredicateProposition(predicate, individual)

    def build_action_status(self, source):
        _check_shape(source, attributes={"action", "status", "reason"})
        action_name = source.attributes.get("action", "")
        if not has_valid_action_name_prefix(action_name) or not self.ontology.is_action(action_name):
            raise _UnsupportedSource(source, f"Unknown action-status action {action_name!r}")
        status_name = source.attributes.get("status")
        if status_name == "done":
            status = Done()
        elif status_name == "aborted":
            status = Aborted(source.attributes.get("reason", ""))
        else:
            raise _UnsupportedSource(source, f"Unknown action status {status_name!r}")
        return ActionStatusProposition(self.ontology.create_action(action_name), status)

    @staticmethod
    def build_inform_pause(item):
        try:
            timeout = float(item.attributes.get("expected-passivity", 0.0))
        except ValueError as error:
            raise _UnsupportedSource(item, "Inform expected-passivity must be numeric") from error
        if not isfinite(timeout) or timeout < 0:
            raise _UnsupportedSource(item, "Inform expected-passivity must be finite and nonnegative")
        return EndTurn(timeout)

    def build_completion(self, item):
        _check_shape(item, attributes={"postconfirm", "action"})
        name = item.attributes.get("action")
        if name is not None and (not has_valid_action_name_prefix(name) or not self.ontology.is_action(name)):
            raise _UnsupportedSource(item, f"Unknown completion action {name!r}")
        action = self.ontology.create_action(name) if name is not None else None
        return GoalPerformed(item.attributes.get("postconfirm", "true") in TRUE_VALUES, action)

    def build_query(self, source):
        if source.name == "iterator":
            return self.build_iterator_query(source)
        _check_shape(source, attributes={"predicate"}, children={"implication", "enumerate", "select-at-random"})
        question = self.ontology.create_wh_question(self.get_source_predicate(source).name)
        implications = source.children_named("implication")
        enumerations = source.children_named("enumerate")
        random_selections = source.children_named("select-at-random")
        if implications and not enumerations and not random_selections:
            return ImplicationQuery(question, [self.build_implication(item) for item in implications])
        if not implications and len(enumerations) == 1 and not random_selections:
            enumeration, = enumerations
            _check_shape(enumeration, attributes={"randomize"}, children={"individual"})
            propositions = [self.build_query_individual(source, question) for source in enumeration.children]
            kind = "for_random_enumeration" if enumeration.attributes.get(
                "randomize"
            ) in TRUE_VALUES else "for_enumeration"
            return EnumerationQuery(question, kind, propositions)
        if not implications and not enumerations and len(random_selections) == 1:
            selection, = random_selections
            _check_shape(selection, children={"individual"})
            propositions = [self.build_query_individual(source, question) for source in selection.children]
            return EnumerationQuery(question, "for_random_selection", propositions)
        raise _UnsupportedSource(source, "Query requires implications, one enumeration, or one random selection")

    def build_domain_validator(self, source):
        _check_shape(source, attributes={"name"}, children={"configuration"})
        name = source.attributes.get("name", "")
        if not name:
            raise _UnsupportedSource(source, "Domain validator requires a name")
        configurations = []
        for configuration in source.children:
            _check_shape(configuration, children={"proposition"})
            configurations.append([self.build_proposition(item) for item in configuration.children])
        return {"validator": name, "valid_configurations": configurations}

    def build_iterator_query(self, source):
        _check_shape(source, attributes={"name"}, children={"enumerate"})
        name = source.attributes.get("name", "")
        if not name:
            raise _UnsupportedSource(source, "Iterator requires a name")
        enumeration, = source.children_named("enumerate")
        _check_shape(enumeration, attributes={"limit", "randomize"}, children={"proposition"})
        try:
            limit = int(enumeration.attributes.get("limit", "-1"))
        except ValueError as error:
            raise _UnsupportedSource(enumeration, "Iterator limit must be an integer") from error
        if limit < -1:
            raise _UnsupportedSource(enumeration, "Iterator limit must be -1 or nonnegative")
        randomize = enumeration.attributes.get("randomize", "false") in TRUE_VALUES
        propositions = [self.build_proposition(item) for item in enumeration.children]
        kind = "for_random_enumeration" if randomize else "for_enumeration"
        return IteratorQuery(name, limit, kind, propositions)

    def build_implication(self, source):
        _check_shape(source, children={"antecedent", "consequent"})
        antecedent, = source.children_named("antecedent")
        consequent, = source.children_named("consequent")
        _check_shape(antecedent, attributes={"predicate", "sort", "value"}, children={"proposition"})
        if antecedent.children:
            conditions = PropositionSet([self.build_proposition(item) for item in antecedent.children])
        else:
            conditions = self.build_proposition(antecedent)
        result = self.build_proposition(consequent)
        return ImplicationProposition(conditions, result)

    def build_query_individual(self, query, question):
        _check_shape(query, attributes={"value", "sort"})
        value = query.attributes.get("value")
        if value is None:
            raise _UnsupportedSource(query, "Query result individual requires a value")
        predicate = self.ontology.get_predicate(question.predicate.name)
        individual = self.ontology.create_individual(value, sort=predicate.sort)
        return PredicateProposition(predicate, individual)


class XMLV2NamedPlanCompiler:
    """Compile the bounded recovery profile, rejecting unsupported executable source."""
    def compile(
        self,
        domain: ParsedDomain,
        ontology: Ontology,
        *,
        ddd_name: str,
        marker_names: Mapping[SourceLocation, str] | None = None,
    ) -> NamedPlanCompilationResult:
        builder = _PlanBuilder(domain, ontology, marker_names or {})
        definitions = []
        diagnostics = []
        parameters = {}
        dependencies = {}
        queries = []
        validators = []
        default_questions = []
        try:
            _check_shape(
                domain.source,
                attributes={"version", "id", "name"},
                children={
                    "ontology", "question", "plan", "service-interface", "dependency", "query", "iterator",
                    "default-question", "validator", "unbound-service-operation"
                }
            )
            for question in domain.questions:
                key, configuration = builder.build_question_parameters(question)
                if configuration:
                    parameters[key] = configuration
            for dependency in domain.source.children_named("dependency"):
                key, prerequisites = builder.build_dependency(dependency)
                if key in dependencies:
                    raise _UnsupportedSource(dependency, "Duplicate question dependency")
                dependencies[key] = prerequisites
            default_questions = [
                builder.build_question_identity(question)
                for question in domain.source.children_named("default-question")
            ]
            query_sources = domain.source.children_named("query") + domain.source.children_named("iterator")
            for query in query_sources:
                queries.append(builder.build_query(query))
            for validator in domain.source.children_named("validator"):
                validators.append(builder.build_domain_validator(validator))
        except _UnsupportedSource as error:
            diagnostics.append(error.diagnostic)
        for plan, source in zip(domain.plans, domain.source.children_named("plan"), strict=True):
            try:
                definitions.append(builder.build_plan(plan, source))
            except _UnsupportedSource as error:
                diagnostics.append(error.diagnostic)
        if diagnostics:
            return NamedPlanCompilationResult(None, tuple(diagnostics))
        compiled_domain = Domain(
            ddd_name,
            domain.name,
            ontology,
            definitions,
            parameters=parameters,
            dependencies=dependencies,
            queries=queries,
            default_questions=default_questions,
            validators=validators
        )
        return NamedPlanCompilationResult(compiled_domain)
