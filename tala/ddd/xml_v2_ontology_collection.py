from dataclasses import dataclass, field

from tala.ddd.xml_v2_model import Diagnostic, SourceLocation
from tala.model.ontology import DEFAULT_ACTIONS
from tala.model.sort import BUILTIN_SORTS

ACTION_REFERENCES = {
    "perform", "jumpto", "replace-goal", "get-done", "signal-action-completion", "signal-action-failure",
    "forget-instructional-plan", "action-status", "superaction"
}
PREDICATE_REFERENCES = {
    "question", "resolve", "findout", "raise", "bind", "proposition", "parameter", "query", "iterator", "validator",
    "dependency", "consequent", "ask-feature", "service-query", "invoke-service-query", "invoke-domain-query", "forget",
    "forget-shared", "assume-issue", "has-value", "has-shared-value", "has-private-value", "in-shared-commitments",
    "in-private-beliefs", "in-beliefs-or-commitments", "antecedent", "has-more-items", "reset-domain-query", "iterate",
    "question-status", "resolved", "know-answer", "default-question", "embedded-question", "label-question",
    "related-information", "candidate-decision"
}
INLINE_VALUE_REFERENCES = {
    "proposition", "consequent", "antecedent", "in-shared-commitments", "in-private-beliefs",
    "in-beliefs-or-commitments"
}
ONTOLOGY_ATTRIBUTES = {
    "sort": {"name", "dynamic"},
    "predicate": {"name", "sort", "feature-of", "multiple-instances", "search-constraints"},
    "individual": {"name", "sort"},
    "action": {"name"},
}


@dataclass(frozen=True)
class Constraint:
    value: str | bool | tuple[str, ...]
    location: SourceLocation


@dataclass(frozen=True)
class MemberUse:
    name: str
    location: SourceLocation
    predicate: str | None = None
    sort: str | None = None
    explicit: bool = False


@dataclass
class DeclarationEvidence:
    locations: list[SourceLocation] = field(default_factory=list)
    constraints: dict[str, list[Constraint]] = field(default_factory=dict)
    explicit: bool = False
    explicit_attributes: set[str] = field(default_factory=set)

    def constrain(self, attribute, value, location):
        self.constraints.setdefault(attribute, []).append(Constraint(value, location))


def _record(declarations, name, element, explicit=False):
    evidence = declarations.setdefault(name, DeclarationEvidence())
    evidence.locations.append(element.location)
    evidence.explicit |= explicit
    return evidence


def allocate_name(base, reserved):
    candidate = base
    suffix = 2
    while candidate in reserved:
        candidate = f"{base}-{suffix}"
        suffix += 1
    reserved.add(candidate)
    return candidate


class OntologyEvidence:
    def __init__(self):
        self.sorts = {}
        self.predicates = {}
        self.actions = {}
        self.members = []
        self.markers = {}
        self.diagnostics = []

    def report(self, code, message, element):
        self.diagnostics.append(Diagnostic(code, "error", message, element.location))

    def collect(self, root):
        self.collect_explicit_declarations(root)
        self.collect_service_results(root)
        self.collect_references(root)
        self.collect_markers(root)
        return self

    def collect_explicit_declarations(self, root):
        for section in root.children_named("ontology"):
            self.validate_ontology_section(section)
            for element in section.children:
                if self.valid_declaration(element):
                    self.collect_declaration(element)

    def validate_ontology_section(self, section):
        if set(section.attributes) - {"name"}:
            self.report("DDD2_INVALID_DECLARATION", "Ontology supports only the name attribute", section)
        if "name" in section.attributes and not section.attributes["name"].strip():
            self.report("DDD2_INCOMPLETE_DECLARATION", "Ontology name must not be empty", section)

    def collect_service_results(self, root):
        for section in root.children_named("service-interface"):
            for query in section.children_named("query"):
                self.collect_predicate(query.attributes["name"], query)

    def valid_declaration(self, element):
        if element.name not in ONTOLOGY_ATTRIBUTES:
            self.report("DDD2_UNSUPPORTED_ELEMENT", f"Unexpected {element.name} in ontology", element)
            return False
        invalid_attributes = set(element.attributes) - ONTOLOGY_ATTRIBUTES[element.name]
        if invalid_attributes or element.children:
            self.report("DDD2_INVALID_DECLARATION", "Unsupported ontology declaration structure or attribute", element)
            return False
        required = {"name", "sort"} if element.name == "individual" else {"name"}
        if any(not element.attributes.get(attribute, "").strip() for attribute in required):
            self.report(
                "DDD2_INCOMPLETE_DECLARATION", f"{element.name} requires {', '.join(sorted(required))}", element
            )
            return False
        if any(not value.strip() for value in element.attributes.values()):
            self.report("DDD2_INCOMPLETE_DECLARATION", "Declaration attributes must not be empty", element)
            return False
        if element.name == "sort" and element.attributes["name"] in BUILTIN_SORTS:
            self.report("DDD2_BUILTIN_SORT_REDECLARATION", "Built-in sorts cannot be redeclared", element)
            return False
        return True

    def collect_declaration(self, element):
        name = element.attributes["name"]
        if element.name == "sort":
            evidence = _record(self.sorts, name, element, explicit=True)
            evidence.constrain("dynamic", element.attributes.get("dynamic", "false") in {"true", "1"}, element.location)
        elif element.name == "predicate":
            self.collect_predicate(name, element, explicit=True)
        elif element.name == "action":
            _record(self.actions, name, element, explicit=True)
        else:
            sort = element.attributes["sort"]
            self.members.append(MemberUse(name, element.location, sort=sort, explicit=True))
            _record(self.sorts, sort, element)

    def collect_predicate(self, name, element, explicit=False):
        evidence = _record(self.predicates, name, element, explicit)
        if explicit:
            evidence.explicit_attributes.update(element.attributes)
        self.collect_predicate_constraints(evidence, element, explicit=explicit)
        self.collect_sort_reference(element)
        self.collect_feature_parent_reference(element)

    def collect_predicate_constraints(self, evidence, element, explicit=False):
        attributes = ["sort", "feature-of", "multiple-instances"]
        if explicit:
            attributes.append("search-constraints")
        for attribute in attributes:
            if attribute not in element.attributes:
                continue
            value = element.attributes[attribute]
            if not value.strip():
                self.report("DDD2_INCOMPLETE_DECLARATION", f"{attribute} must not be empty", element)
                continue
            if attribute == "multiple-instances":
                value = value in {"true", "1"}
            elif attribute == "search-constraints":
                operators = [operator.replace("-", "_") for operator in value.split()]
                if not operators or len(operators) != len(set(operators)):
                    self.report(
                        "DDD2_INVALID_SEARCH_CONSTRAINT",
                        "Search-constraint capabilities must be non-empty and unique",
                        element,
                    )
                    continue
                unsupported = set(operators) - {"one_of", "include", "interval"}
                if unsupported:
                    self.report(
                        "DDD2_INVALID_SEARCH_CONSTRAINT",
                        f"Unsupported search-constraint capabilities {sorted(unsupported)}",
                        element,
                    )
                    continue
                value = tuple(operators)
            evidence.constrain(attribute, value, element.location)

    def collect_sort_reference(self, element):
        if "sort" in element.attributes and element.attributes["sort"].strip():
            _record(self.sorts, element.attributes["sort"], element)

    def collect_feature_parent_reference(self, element):
        if "feature-of" in element.attributes and element.attributes["feature-of"].strip():
            _record(self.predicates, element.attributes["feature-of"], element)

    def collect_references(self, root):
        for element in root.walk():
            self.collect_predicate_reference(element)
            self.collect_action_reference(element)
            self.collect_alternatives_predicate(element)

    def collect_predicate_reference(self, element):
        if element.name not in PREDICATE_REFERENCES:
            return
        predicate_attributes = ["predicate"]
        if element.name == "candidate-decision":
            predicate_attributes.extend([
                "left-predicate", "right-predicate", "attribute-predicate", "result-predicate", "unavailable-predicate",
                "empty-predicate"
            ])
        for attribute_name in predicate_attributes:
            if attribute_name not in element.attributes:
                continue
            name = element.attributes[attribute_name]
            if not name.strip():
                self.report("DDD2_INCOMPLETE_DECLARATION", "Predicate reference must not be empty", element)
                continue
            self.collect_predicate(name, element)
            self.collect_inline_members(name, element)
            self.collect_question_features(name, element)

    def collect_action_reference(self, element):
        if element.name not in ACTION_REFERENCES or "action" not in element.attributes:
            return
        name = element.attributes["action"]
        if name.strip():
            _record(self.actions, name, element)
        else:
            self.report("DDD2_INCOMPLETE_DECLARATION", "Action reference must not be empty", element)

    def collect_alternatives_predicate(self, element):
        if element.name not in {"plan", "findout", "raise"} or "alternatives-predicate" not in element.attributes:
            return
        name = element.attributes["alternatives-predicate"]
        if not name.strip():
            self.report("DDD2_INCOMPLETE_DECLARATION", "Alternatives predicate must not be empty", element)
            return
        self.collect_predicate(name, element)

    def collect_inline_members(self, predicate, element):
        if element.name in INLINE_VALUE_REFERENCES and "value" in element.attributes:
            self.members.append(MemberUse(element.attributes["value"], element.location, predicate=predicate))
        if element.name == "query":
            self.collect_query_members(predicate, element)

    def collect_query_members(self, predicate, query):
        for enumeration in query.children:
            if enumeration.name not in {"enumerate", "select-at-random"}:
                continue
            for member in enumeration.children:
                self.collect_enumeration_member(predicate, member)

    def collect_enumeration_member(self, predicate, member):
        if member.name != "individual" or "value" not in member.attributes:
            self.report("DDD2_INCOMPLETE_DECLARATION", "Enumeration requires individuals with values", member)
            return
        if "sort" in member.attributes and not member.attributes["sort"].strip():
            self.report("DDD2_INCOMPLETE_DECLARATION", "Enumeration member sort must not be empty", member)
            return
        self.members.append(MemberUse(member.attributes["value"], member.location, predicate=predicate))
        if "sort" in member.attributes:
            self.predicates[predicate].constrain("sort", member.attributes["sort"], member.location)
            _record(self.sorts, member.attributes["sort"], member)

    def collect_question_features(self, parent, element):
        if element.name != "question":
            return
        for child in element.children:
            if child.name == "ask-feature" and child.attributes.get("predicate", "").strip():
                evidence = _record(self.predicates, child.attributes["predicate"], child)
                if "feature-of" not in evidence.explicit_attributes:
                    evidence.constrain("feature-of", parent, child.location)

    def collect_markers(self, root):
        reserved = self.reserved_names
        reserved.update(
            element.attributes["id"] for element in root.walk() if element.name == "once" and "id" in element.attributes
        )
        for index, element in enumerate((element for element in root.walk() if element.name == "once"), start=1):
            self.collect_marker(element, index, reserved)

    def collect_marker(self, element, index, reserved):
        name = element.attributes.get("id")
        if name is None:
            name = allocate_name(f"_once_{index}", reserved)
        elif not name.strip():
            self.report("DDD2_INCOMPLETE_DECLARATION", "Once marker id must not be empty", element)
            return
        self.markers[element.location] = name
        evidence = _record(self.predicates, name, element)
        evidence.constrain("sort", "boolean", element.location)

    @property
    def reserved_names(self):
        return set(self.predicates) | set(self.sorts) | set(self.actions) | set(BUILTIN_SORTS) | DEFAULT_ACTIONS | {
            member.name
            for member in self.members
        }
