from dataclasses import dataclass
from math import isfinite

from tala.ddd.xml_v2_model import Diagnostic, ParsedDomain, goal_signature
from tala.model import speaker
from tala.model.accommodation_policy import AccommodationPolicy
from tala.model.action import has_valid_action_name_prefix
from tala.model.domain import Domain
from tala.model.goal import PerformGoal, ResolveGoal
from tala.model.ontology import Ontology
from tala.model.plan import Plan
from tala.model.plan_item import EndTurn, Findout, JumpTo, Log, ReplaceGoal
from tala.model.polarity import Polarity
from tala.model.proposition import PredicateProposition

UNSUPPORTED = "DDD2_UNSUPPORTED_NAMED_PLAN_COMPILATION"
TRUE_VALUES = {"true", "1"}
BOOLEAN_VALUES = TRUE_VALUES | {"false", "0"}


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


def _check_question(element):
    _check_shape(element, attributes={"predicate", "sort", "question-type"})
    if element.attributes.get("question-type",
                              "wh-question") != "wh-question" or not element.attributes.get("predicate"):
        raise _UnsupportedSource(element, f"Expected a WH predicate question in {element.name}")


class _PlanBuilder:
    def __init__(self, domain, ontology):
        self.domain = domain
        self.ontology = ontology
        self.plans_by_id = {plan.id: plan for plan in domain.plans}

    def build_plan(self, plan, source):
        _check_shape(
            source,
            attributes={"id", "preferred", "resume-feedback"},
            children={"goal", "content", "preferred", "on-downdate", "accommodation"}
        )
        goal, = source.children_named("goal")
        content, = source.children_named("content")
        _check_shape(goal, children={"perform", "resolve"})
        definition = {
            "plan_id": plan.id,
            "goal": self.build_goal(plan.goal),
            "plan": Plan(reversed(self.build_items(content))),
            "preferred": self.build_preference(source),
            "reraise_on_resume": plan.attributes.get("resume-feedback", "true") in TRUE_VALUES,
            "postplan": [item for block in source.children_named("on-downdate") for item in self.build_items(block)],
        }
        policy_blocks = source.children_named("accommodation")
        if policy_blocks:
            definition["accommodation_policy"] = self.build_accommodation_policy(policy_blocks[0])
        return definition

    def build_goal(self, descriptor, selected_plan_id=None, *, allow_implicit=False):
        if descriptor.name == "resolve":
            _check_question(descriptor)
            predicate = descriptor.attributes["predicate"]
            if predicate not in self.ontology.predicates:
                raise _UnsupportedSource(descriptor, f"Unknown accommodation or plan goal predicate {predicate!r}")
            return ResolveGoal(self.ontology.create_wh_question(predicate), speaker.SYS, selected_plan_id)
        _check_shape(descriptor, attributes={"action"})
        name = descriptor.attributes.get("action", "")
        if not has_valid_action_name_prefix(name):
            raise _UnsupportedSource(descriptor, f"Invalid action name {name!r}")
        if name in {"top", "up"} and not allow_implicit:
            raise _UnsupportedSource(descriptor, "The recovery profile does not support authored top or up plans")
        return PerformGoal(self.ontology.create_action(name), selected_plan_id=selected_plan_id)

    def build_accommodation_policy(self, block):
        _check_shape(block, attributes={"feedback"}, children={"blocked", "from-plan", "from-goal"})
        blockers = block.children_named("blocked")
        for blocker in blockers:
            _check_shape(blocker)
        return AccommodationPolicy(
            blocked=bool(blockers),
            feedback=block.attributes.get("feedback", "true") in TRUE_VALUES,
            from_plans=tuple(self.build_accommodation_source_plan(source) for source in block.children_named("from-plan")),
            from_goals=tuple(self.build_accommodation_source_goal(source) for source in block.children_named("from-goal")),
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
            raise _UnsupportedSource(source, "Accommodation from-goal requires exactly one perform or resolve descriptor")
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
        predicate_name = proposition.attributes.get("predicate", "")
        if predicate_name not in self.ontology.predicates:
            raise _UnsupportedSource(proposition, "Preference requires a declared Boolean predicate")
        predicate = self.ontology.get_predicate(predicate_name)
        value = proposition.attributes.get("value", "true")
        if not predicate.sort.is_boolean_sort() or value not in BOOLEAN_VALUES:
            raise _UnsupportedSource(proposition, "The recovery profile supports only Boolean preference propositions")
        polarity = Polarity.POS if value in TRUE_VALUES else Polarity.NEG
        return PredicateProposition(predicate, polarity=polarity)

    def build_items(self, block):
        if block.name == "content":
            allowed = {"end-turn", "findout", "jumpto", "log", "replace-goal"}
        else:
            allowed = {"end-turn", "findout", "log"}
        _check_shape(block, children=allowed)
        return [self.build_item(item) for item in block.children]

    def build_item(self, item):
        if item.name == "findout":
            _check_question(item)
            return Findout(self.domain.name, self.ontology.create_wh_question(item.attributes["predicate"]))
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
        _check_shape(item, attributes={"plan"})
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


class XMLV2NamedPlanCompiler:
    """Compile the bounded recovery profile, rejecting unsupported executable source."""
    def compile(self, domain: ParsedDomain, ontology: Ontology, *, ddd_name: str) -> NamedPlanCompilationResult:
        builder = _PlanBuilder(domain, ontology)
        definitions = []
        diagnostics = []
        try:
            _check_shape(
                domain.source,
                attributes={"version", "id", "name"},
                children={"ontology", "question", "plan", "service-interface"}
            )
            for question in domain.questions:
                _check_question(question)
        except _UnsupportedSource as error:
            diagnostics.append(error.diagnostic)
        for plan, source in zip(domain.plans, domain.source.children_named("plan"), strict=True):
            try:
                definitions.append(builder.build_plan(plan, source))
            except _UnsupportedSource as error:
                diagnostics.append(error.diagnostic)
        if diagnostics:
            return NamedPlanCompilationResult(None, tuple(diagnostics))
        return NamedPlanCompilationResult(Domain(ddd_name, domain.name, ontology, definitions))
