from lxml import etree

from tala.ddd.xml_v2_model import Diagnostic, goal_signature, named_plan_target, question_signature

ROOT_CHILDREN = {
    "plan", "question", "ontology", "service-interface", "query", "iterator", "validator", "default-question",
    "dependency", "unbound-service-operation"
}
PLAN_CHILDREN = {
    "goal", "content", "preferred", "accommodation", "on-downdate", "on-completion", "downdate-condition",
    "superaction", "abort-cleanup"
}
PLAN_ITEMS = {
    "forget", "forget-shared", "forget-all", "forget-instructional-plan", "log", "greet", "invoke-service-query",
    "invoke-domain-query", "findout", "raise", "bind", "invoke-service-action", "get-done", "assume-issue",
    "assume-shared", "assume-system-belief", "inform", "if", "once", "jumpto", "replace-goal",
    "signal-action-completion", "signal-action-failure", "end-turn", "reset-domain-query", "iterate", "change-ddd",
    "candidate-decision"
}
BOOLEAN_ATTRIBUTES = {
    "preferred", "resume-feedback", "restart-on-completion", "feedback", "always-ground", "incremental", "verbalize",
    "allow-goal-accommodation", "optional", "insist", "allow-answer-from-pcom", "allow-binding-yn-answers", "force",
    "generate-end-turn", "postconfirm", "dynamic", "multiple-instances", "kpq", "include-children"
}
QUESTION_TYPES = {"wh-question", "yn-question", "alt-question", "kpq", "goal"}
IMPLICIT_GOAL_ACTIONS = {"top", "up"}
ROOT_ATTRIBUTES = {"version", "id", "name"}
PLAN_ATTRIBUTES = {
    "id", "preferred", "resume-feedback", "restart-on-completion", "max-answers", "alternatives-predicate"
}
GOAL_TRANSITIONS = {"jumpto", "replace-goal", "signal-action-completion", "signal-action-failure", "change-ddd"}


def _is_ncname(value):
    try:
        name = etree.QName(value)
    except ValueError:
        return False
    return name.namespace is None


def _goal(plan):
    goals = plan.children_named("goal")
    if len(goals) != 1 or len(goals[0].children) != 1:
        return None
    descriptor = goals[0].children[0]
    return descriptor if descriptor.name in {"perform", "resolve"} else None


class _SourceValidator:
    def __init__(self):
        self.diagnostics = []

    def report(self, code, message, element, related=()):
        self.diagnostics.append(Diagnostic(code, "error", message, element.location, tuple(related)))

    def validate(self, root):
        if root.name != "domain":
            self.report("DDD2_INVALID_ROOT", "Expected a domain root", root)
            return tuple(self.diagnostics)
        self.validate_root(root)
        self.validate_booleans(root)
        self.validate_plans(root)
        self.validate_questions(root)
        self.validate_services(root)
        self.validate_references(root)
        return tuple(self.diagnostics)

    def validate_root(self, root):
        self.validate_attributes(root, ROOT_ATTRIBUTES)
        if root.attributes.get("version") != "2":
            self.report("DDD2_UNSUPPORTED_VERSION", "Expected explicit V2 version 2", root)
        self.validate_id(root)
        self.validate_children(root, ROOT_CHILDREN)
        for name in ("ontology", "service-interface"):
            if len(root.children_named(name)) > 1:
                self.report("DDD2_INVALID_STRUCTURE", f"Expected at most one {name}", root)
        self.validate_unbound_service_operations(root)

    def validate_unbound_service_operations(self, root):
        declared_operations = {(operation.name, operation.attributes.get("name"))
                               for interface in root.children_named("service-interface")
                               for operation in interface.children}
        unbound_operations = {}
        for element in root.children_named("unbound-service-operation"):
            self.validate_attributes(element, {"kind", "name"})
            self.validate_children(element, set())
            kind = element.attributes.get("kind", "")
            name = element.attributes.get("name", "").strip()
            if kind not in {"action", "query"} or not name:
                self.report(
                    "DDD2_INVALID_UNBOUND_SERVICE_OPERATION",
                    "Unbound service operation requires kind action or query and a non-empty name", element
                )
                continue
            key = kind, name
            if key in unbound_operations:
                self.report(
                    "DDD2_INVALID_UNBOUND_SERVICE_OPERATION", f"Duplicate unbound service operation {name!r}", element,
                    (unbound_operations[key].location, )
                )
            elif key in declared_operations:
                self.report(
                    "DDD2_INVALID_UNBOUND_SERVICE_OPERATION", f"Service operation {name!r} is both bound and unbound",
                    element
                )
            else:
                unbound_operations[key] = element

    def validate_id(self, element):
        value = element.attributes.get("id", "")
        if not _is_ncname(value):
            self.report("DDD2_INVALID_ID", "Expected a non-empty XML NCName id", element)

    def validate_children(self, element, allowed):
        for child in element.children:
            if child.name not in allowed:
                self.report("DDD2_UNSUPPORTED_ELEMENT", f"Unexpected {child.name} inside {element.name}", child)

    def validate_attributes(self, element, allowed):
        for name in element.attributes:
            if element.name == "plan" and name == "accommodate-without-feedback":
                self.report(
                    "DDD2_REMOVED_ACCOMMODATION_ATTRIBUTE",
                    'V2 uses an accommodation policy, not accommodate-without-feedback; '
                    'use <accommodation feedback="false"/> to disable feedback or feedback="true" to enable it', element
                )
            elif element.name == "domain" and name == "is-super-domain":
                self.report(
                    "DDD2_REMOVED_METADATA",
                    "V2 no longer supports is-super-domain. Remove it; there is no replacement.", element
                )
            elif name not in allowed:
                self.report("DDD2_UNKNOWN_ATTRIBUTE", f"Unexpected attribute {name} on {element.name}", element)

    def validate_booleans(self, root):
        for element in root.walk():
            for name in element.attributes:
                if name not in BOOLEAN_ATTRIBUTES:
                    continue
                if element.attributes[name] not in {"true", "false", "1", "0"}:
                    self.report("DDD2_INVALID_BOOLEAN", f"Invalid Boolean value for {name}", element)

    def validate_plans(self, root):
        identifiers = {}
        for plan in root.children_named("plan"):
            self.validate_plan_structure(plan)
            self.validate_unique_plan_id(plan, identifiers)
            self.validate_plan_policy(plan)
            self.validate_plan_content(plan)

    def validate_unique_plan_id(self, plan, identifiers):
        identifier = plan.attributes.get("id")
        if not identifier or not _is_ncname(identifier):
            return
        if identifier in identifiers:
            self.report(
                "DDD2_DUPLICATE_PLAN_ID", f"Duplicate plan id {identifier}", plan, (identifiers[identifier].location, )
            )
        else:
            identifiers[identifier] = plan

    def validate_plan_content(self, plan):
        for block_name in ("content", "on-downdate", "on-completion"):
            for block in plan.children_named(block_name):
                self.validate_content(block)

    def validate_plan_structure(self, plan):
        self.validate_attributes(plan, PLAN_ATTRIBUTES)
        if "id" not in plan.attributes:
            self.report("DDD2_INVALID_PLAN_STRUCTURE", "Plan id is required", plan)
        else:
            self.validate_id(plan)
        self.validate_children(plan, PLAN_CHILDREN)
        for name in ("goal", "content"):
            if len(plan.children_named(name)) != 1:
                self.report("DDD2_INVALID_PLAN_STRUCTURE", f"Expected exactly one {name}", plan)
        descriptor = _goal(plan)
        if len(plan.children_named("goal")) == 1:
            if descriptor is None:
                self.report("DDD2_INVALID_PLAN_STRUCTURE", "Expected one perform or resolve goal", plan)
            else:
                self.validate_goal_descriptor(descriptor)
        abort_cleanup_blocks = plan.children_named("abort-cleanup")
        if len(abort_cleanup_blocks) > 1:
            self.report("DDD2_INVALID_ABORT_CLEANUP", "Plan accepts at most one abort-cleanup block", plan)
        for block in abort_cleanup_blocks:
            self.validate_abort_cleanup(block)

    def validate_abort_cleanup(self, block):
        if block.attributes or block.text.strip():
            self.report("DDD2_INVALID_ABORT_CLEANUP", "Abort cleanup accepts predicate children only", block)
        if not block.children:
            self.report("DDD2_INVALID_ABORT_CLEANUP", "Abort cleanup requires at least one predicate", block)
        for child in block.children:
            if child.name != "predicate" or child.children or child.text.strip():
                self.report("DDD2_INVALID_ABORT_CLEANUP", "Abort cleanup accepts predicate children only", child)
            if not child.attributes.get("name", "").strip():
                self.report("DDD2_INVALID_ABORT_CLEANUP", "Abort cleanup predicate requires a name", child)

    def validate_goal_descriptor(self, descriptor):
        if descriptor.name == "perform":
            if not descriptor.attributes.get("action", "").strip():
                self.report("DDD2_INVALID_GOAL", "Perform goal requires an action", descriptor)
                return False
            return True
        else:
            return self.validate_question_shape(descriptor)

    def validate_question_shape(self, element):
        question_type = element.attributes.get("question-type", "wh-question")
        if question_type not in QUESTION_TYPES:
            self.report("DDD2_INVALID_QUESTION", "Unsupported question type", element)
            return False
        elif question_type == "wh-question" and not element.attributes.get("predicate", "").strip():
            self.report("DDD2_INVALID_QUESTION", "WH question requires a predicate", element)
            return False
        return True

    def validate_plan_policy(self, plan):
        self.validate_completion_hook(plan)
        self.validate_metadata_cardinality(plan)
        self.validate_preference(plan)
        self.validate_accommodation(plan)
        self.validate_cleanup_conflicts(plan)

    def validate_metadata_cardinality(self, plan):
        for name in ("preferred", "accommodation", "on-downdate", "on-completion"):
            if len(plan.children_named(name)) > 1:
                self.report("DDD2_INVALID_PLAN_STRUCTURE", f"Expected at most one {name}", plan)

    def validate_preference(self, plan):
        preferences = plan.children_named("preferred")
        if preferences and "preferred" in plan.attributes:
            self.report("DDD2_CONFLICTING_PREFERENCE", "Use preference attribute or conditional child, not both", plan)
        for preference in preferences:
            if len(preference.children) != 1 or preference.children[0].name != "proposition":
                self.report("DDD2_INVALID_PREFERENCE", "Conditional preference requires one proposition", preference)

    def validate_accommodation(self, plan):
        for policy in plan.children_named("accommodation"):
            self.validate_children(policy, {"blocked", "from-plan", "from-goal"})
            if policy.children_named("blocked") and any(
                child.name in {"from-plan", "from-goal"} for child in policy.children
            ):
                self.report(
                    "DDD2_CONFLICTING_ACCOMMODATION", "Blocking cannot be combined with source allowances", policy
                )

    def validate_cleanup_conflicts(self, plan):
        replacement = any(
            element.name == "replace-goal" for block in plan.children_named("content") for element in block.walk()
        )
        if not replacement and not plan.children_named("on-completion"):
            return
        for block in plan.children_named("on-downdate"):
            for element in block.walk():
                if element.name in GOAL_TRANSITIONS:
                    self.report(
                        "DDD2_INVALID_LIFECYCLE", "Cleanup must not compete with the declared goal transition", element
                    )

    def validate_completion_hook(self, plan):
        if not plan.children_named("on-completion"):
            return
        descriptor = _goal(plan)
        if descriptor is None:
            return
        restarting = plan.attributes.get("restart-on-completion") in {"true", "1"}
        if descriptor.name != "perform" or descriptor.attributes.get("action") in IMPLICIT_GOAL_ACTIONS or restarting:
            self.report(
                "DDD2_INVALID_LIFECYCLE", "Completion hook requires a non-restarting ordinary perform goal", plan
            )

    def validate_content(self, block):
        self.validate_children(block, PLAN_ITEMS)
        for item in block.children:
            if item.name == "once":
                self.validate_content(item)
            elif item.name == "if":
                for name in ("then", "else"):
                    for branch in item.children_named(name):
                        self.validate_content(branch)

    def validate_questions(self, root):
        declarations = {}
        for question in root.children_named("question"):
            if not self.validate_question_shape(question):
                continue
            signature = question_signature(question)
            if signature in declarations:
                self.report(
                    "DDD2_DUPLICATE_QUESTION", "Duplicate semantic question configuration", question,
                    (declarations[signature].location, )
                )
            else:
                declarations[signature] = question

    def validate_services(self, root):
        for interface in root.children_named("service-interface"):
            self.validate_children(interface, {"action", "query", "validator"})
            identifiers = {}
            for operation in interface.children:
                if operation.name not in {"action", "query", "validator"}:
                    continue
                self.validate_service_name(operation, identifiers)
                self.validate_service_contract(operation)

    def validate_service_name(self, operation, identifiers):
        name = operation.attributes.get("name", "")
        if not name.strip():
            self.report("DDD2_MISSING_SERVICE_CONTRACT", "Service operation requires an explicit name", operation)
            return
        key = operation.name, name
        if key in identifiers:
            self.report(
                "DDD2_DUPLICATE_SERVICE", f"Duplicate {operation.name} operation {name}", operation,
                (identifiers[key].location, )
            )
        else:
            identifiers[key] = operation

    def validate_service_contract(self, operation):
        if any(len(operation.children_named(name)) != 1 for name in ("parameters", "target")):
            self.report("DDD2_MISSING_SERVICE_CONTRACT", "Service requires explicit parameters and target", operation)
            return
        self.validate_service_parameters(operation)
        self.validate_service_target(operation)

    def validate_service_parameters(self, operation):
        parameters, = operation.children_named("parameters")
        self.validate_children(parameters, {"parameter"})
        for parameter in parameters.children_named("parameter"):
            if not parameter.attributes.get("predicate", "").strip():
                self.report(
                    "DDD2_MISSING_SERVICE_CONTRACT", "Service parameter requires an explicit predicate", parameter
                )

    def validate_service_target(self, operation):
        target, = operation.children_named("target")
        if len(target.children) != 1 or target.children[0].name not in {"http", "frontend"}:
            self.report("DDD2_MISSING_SERVICE_CONTRACT", "Expected one explicit HTTP or frontend binding", target)
            return
        binding = target.children[0]
        if binding.name == "frontend" and operation.name != "action":
            self.report("DDD2_INCOMPATIBLE_TARGET", "Queries and validators require HTTP targets", binding)
        elif binding.name == "http" and not binding.attributes.get("endpoint", "").strip():
            self.report("DDD2_MISSING_SERVICE_CONTRACT", "HTTP target requires an endpoint", binding)

    def validate_service_references(self, root):
        operations = {(operation.name, operation.attributes.get("name"))
                      for interface in root.children_named("service-interface")
                      for operation in interface.children}
        unbound_operations = {(element.attributes.get("kind"), element.attributes.get("name"))
                              for element in root.children_named("unbound-service-operation")}
        for element in root.walk():
            if element.name == "invoke-service-action":
                reference = "action", element.attributes.get("name")
            elif element.name in {"invoke-service-query", "service-query"}:
                reference = "query", element.attributes.get("predicate")
            else:
                continue
            if reference not in operations and reference not in unbound_operations:
                self.report("DDD2_UNKNOWN_SERVICE_TARGET", "Service operation has no explicit declaration", element)

    def validate_references(self, root):
        self.validate_service_references(root)
        plans = {}
        for plan in root.children_named("plan"):
            if "id" in plan.attributes:
                plans.setdefault(plan.attributes["id"], []).append(plan)
        goals = {
            goal_signature(descriptor)
            for plan in root.children_named("plan")
            if (descriptor := _goal(plan)) is not None and self.usable_goal(descriptor)
        }
        for plan in root.children_named("plan"):
            for block in plan.children:
                for element in block.walk():
                    self.validate_reference(element, plan, block.name, plans, goals)

    @staticmethod
    def usable_goal(descriptor):
        if descriptor.name == "perform":
            return "action" in descriptor.attributes
        return True

    def validate_reference(self, element, owner, scope, plans, goals):
        if element.name == "assume-issue" and "plan" in element.attributes:
            self.report("DDD2_INCOMPATIBLE_TARGET", "Assume issue cannot target a plan", element)
            return
        if element.name in {"jumpto", "replace-goal"}:
            self.validate_transition(element, owner, scope, plans, goals)
        elif element.name == "from-plan":
            self.validate_named_target(element, owner, plans)

    def validate_transition(self, element, owner, scope, plans, goals):
        if not self.validate_transition_form(element):
            return
        if not self.validate_replacement_context(element, owner, scope):
            return
        self.validate_transition_definition(element, owner, plans, goals)

    def validate_transition_form(self, element):
        descriptors = element.children_named("resolve")
        forms = int("action" in element.attributes) + int("plan" in element.attributes) + len(descriptors)
        if forms != 1:
            code = "DDD2_AMBIGUOUS_TARGET" if forms > 1 else "DDD2_INVALID_TARGET"
            self.report(code, "Expected exactly one goal or named-plan target", element)
            return False
        for name in ("action", "plan"):
            if name in element.attributes and not element.attributes[name].strip():
                self.report("DDD2_INVALID_TARGET", "Transition target must not be empty", element)
                return False
        return True

    def validate_replacement_context(self, element, owner, scope):
        if element.name != "replace-goal":
            return True
        source_goal = _goal(owner)
        if scope != "content" or (source_goal is not None and source_goal.name != "perform"):
            self.report("DDD2_INCOMPATIBLE_TARGET", "Replacement belongs to a perform main plan", element)
            return False
        return True

    def validate_transition_definition(self, element, owner, plans, goals):
        if "plan" in element.attributes:
            self.validate_named_target(element, owner, plans)
        elif "action" in element.attributes:
            self.validate_action_target(element, owner, goals)
        elif element.name == "replace-goal":
            self.report("DDD2_INCOMPATIBLE_TARGET", "Replacement requires a perform target", element)
        else:
            self.validate_resolve_target(element, goals)

    def validate_resolve_target(self, element, goals):
        descriptor, = element.children_named("resolve")
        if not self.validate_goal_descriptor(descriptor):
            return
        if goal_signature(descriptor) not in goals:
            self.report("DDD2_UNKNOWN_GOAL_TARGET", "Resolve target has no plan", element)

    def validate_named_target(self, element, owner, plans):
        target_id = named_plan_target(element)
        if target_id not in plans:
            self.report("DDD2_UNKNOWN_PLAN_TARGET", f"Unknown plan target {target_id}", element)
            return
        if element.name != "replace-goal" or len(plans[target_id]) != 1:
            return
        target = plans[target_id][0]
        if target_id == owner.attributes.get("id"):
            self.report("DDD2_SELF_REPLACEMENT", "Replacement cannot target the source plan", element)
            return
        target_goal = _goal(target)
        if target_goal is not None and target_goal.name != "perform":
            self.report(
                "DDD2_INCOMPATIBLE_TARGET", "Replacement requires a perform target", element, (target_goal.location, )
            )

    def validate_action_target(self, element, owner, goals):
        action = element.attributes["action"]
        source_goal = _goal(owner)
        if element.name == "replace-goal" and source_goal is not None and (
            source_goal.attributes.get("action") == action
        ):
            self.report("DDD2_SELF_REPLACEMENT", "Same-goal replacement requires a different named plan", element)
        elif ("perform", action) not in goals and action not in IMPLICIT_GOAL_ACTIONS:
            self.report("DDD2_UNKNOWN_GOAL_TARGET", f"Unknown perform target {action}", element)


def validate_source(root):
    return _SourceValidator().validate(root)
