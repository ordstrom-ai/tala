from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping

from tala.ddd.xml_v2_model import Diagnostic, ParsedDomain, SourceLocation
from tala.ddd.xml_v2_ontology_collection import OntologyEvidence, allocate_name
from tala.model.ontology import DEFAULT_ACTIONS, Ontology, individual_name_matcher
from tala.model.predicate import Predicate
from tala.model.sort import BuiltinSortRepository, CustomSort, InvalidValueException

CONFLICT_CODES = {
    "sort": "DDD2_CONFLICTING_SORTS",
    "dynamic": "DDD2_CONFLICTING_SORT_DECLARATIONS",
    "feature-of": "DDD2_CONFLICTING_FEATURES",
    "multiple-instances": "DDD2_CONFLICTING_MULTIPLICITY",
    "search-constraints": "DDD2_CONFLICTING_SEARCH_CONSTRAINTS",
}
PURE_LITERAL_SORTS = {"boolean", "integer", "real", "string", "person_name", "datetime"}


@dataclass(frozen=True)
class InferredDeclaration:
    kind: str
    name: str
    source_locations: tuple[SourceLocation, ...]
    reason: str


@dataclass(frozen=True)
class OntologySynthesisResult:
    ontology: Ontology | None
    marker_names: Mapping[SourceLocation, str]
    diagnostics: tuple[Diagnostic, ...] = ()
    inferred_declarations: tuple[InferredDeclaration, ...] = ()


def _unique_locations(locations):
    return tuple(dict.fromkeys(locations))


class _OntologyResolver:
    def __init__(self, ontology_name, evidence):
        self.ontology_name = ontology_name
        self.evidence = evidence
        self.diagnostics = list(evidence.diagnostics)
        self.sorts = {}
        self.predicate_attributes = {}
        self.individuals = {}
        self.generated_sorts = {}
        self.inferred = []

    def report_conflict(self, code, message, locations):
        locations = _unique_locations(locations)
        self.diagnostics.append(Diagnostic(code, "error", message, locations[-1], locations[:-1]))

    def resolve_constraints(self, name, evidence):
        resolved = {}
        for attribute, constraints in evidence.constraints.items():
            if len({constraint.value for constraint in constraints}) > 1:
                self.report_conflict(
                    CONFLICT_CODES[attribute], f"Conflicting {attribute} constraints for {name}: " +
                    ", ".join(str(constraint.value) for constraint in constraints),
                    (constraint.location for constraint in constraints)
                )
            else:
                resolved[attribute] = constraints[0].value
        return resolved

    def record_inference(self, kind, name, locations, reason):
        self.inferred.append(InferredDeclaration(kind, name, _unique_locations(locations), reason))

    def resolve(self):
        self.resolve_declared_sorts()
        self.resolve_predicates()
        self.resolve_members()
        self.validate_symbol_names()
        self.validate_feature_parents()
        self.record_inferred_actions()
        if self.has_errors:
            return None
        self.warn_about_empty_generated_sorts()
        return self.build_ontology()

    @property
    def has_errors(self):
        return any(diagnostic.severity == "error" for diagnostic in self.diagnostics)

    def resolve_declared_sorts(self):
        for name, evidence in sorted(self.evidence.sorts.items()):
            attributes = self.resolve_constraints(name, evidence)
            if BuiltinSortRepository.has_sort(name):
                self.sorts[name] = BuiltinSortRepository.get_sort(name)
            else:
                self.sorts[name] = CustomSort(self.ontology_name, name, attributes.get("dynamic", False))
                if not evidence.explicit:
                    self.record_inference(
                        "sort", name, evidence.locations, "Static sort named by explicit sort annotations"
                    )
                    self.generated_sorts[name] = evidence.locations

    def resolve_predicates(self):
        reserved = self.evidence.reserved_names
        for name, evidence in sorted(self.evidence.predicates.items()):
            attributes = self.resolve_constraints(name, evidence)
            if "sort" not in attributes:
                if "sort" in evidence.constraints:
                    continue
                attributes["sort"] = self.allocate_predicate_sort(name, evidence, reserved)
            elif attributes["sort"] not in self.sorts:
                self.sorts[attributes["sort"]] = BuiltinSortRepository.get_sort(attributes["sort"])
            self.predicate_attributes[name] = attributes
            self.record_predicate_inference(name, evidence, attributes)

    def allocate_predicate_sort(self, name, evidence, reserved):
        sort_name = allocate_name(f"{name}-sort", reserved)
        self.sorts[sort_name] = CustomSort(self.ontology_name, sort_name)
        self.generated_sorts[sort_name] = evidence.locations
        self.record_inference(
            "sort", sort_name, evidence.locations, f"Nominal static sort for untyped predicate {name}"
        )
        return sort_name

    def record_predicate_inference(self, name, evidence, attributes):
        if not evidence.explicit:
            self.record_inference(
                "predicate", name, evidence.locations, "Predicate referenced by domain definitions or once markers"
            )
        if "feature-of" in attributes and "feature-of" not in evidence.explicit_attributes:
            self.record_inference(
                "feature", name, (constraint.location for constraint in evidence.constraints["feature-of"]),
                f"Feature of {attributes['feature-of']} declared structurally by question configuration"
            )

    def resolve_members(self):
        uses_by_name = {}
        for member in self.evidence.members:
            sort_name = self.member_sort(member)
            if sort_name is None:
                continue
            sort = self.sorts[sort_name]
            if not member.explicit and sort.is_builtin():
                self.validate_literal(member, sort)
                continue
            uses_by_name.setdefault(member.name, []).append((member, sort))
        for name, uses in sorted(uses_by_name.items()):
            self.resolve_named_individual(name, uses)

    def member_sort(self, member):
        if member.sort is not None:
            return member.sort
        try:
            return self.predicate_attributes[member.predicate]["sort"]
        except KeyError:
            return None

    def validate_literal(self, member, sort):
        if sort.name not in PURE_LITERAL_SORTS:
            return
        try:
            self.normalize_literal(member.name, sort)
        except InvalidValueException as error:
            self.diagnostics.append(Diagnostic("DDD2_INVALID_LITERAL", "error", str(error), member.location))

    @staticmethod
    def normalize_literal(value, sort):
        if sort.name == "boolean":
            if value not in {"true", "false", "1", "0"}:
                raise InvalidValueException(f"Expected an XML Boolean value but got {value!r}")
            return value in {"true", "1"}
        return sort.normalize_value(sort.value_from_basic_type(value))

    def resolve_named_individual(self, name, uses):
        sort_names = {sort.name for _, sort in uses}
        if len(sort_names) > 1:
            self.report_conflict(
                "DDD2_INDIVIDUAL_SORT_CONFLICT",
                f"Individual {name} has incompatible sorts: " + ", ".join(sorted(sort_names)),
                (member.location for member, _ in uses)
            )
            return
        if not individual_name_matcher.fullmatch(name):
            self.report_conflict(
                "DDD2_INVALID_INDIVIDUAL_NAME", f"Invalid nominal individual name {name!r}",
                (member.location for member, _ in uses)
            )
            return
        self.individuals[name] = uses[0][1]
        if not any(member.explicit for member, _ in uses):
            self.record_inference(
                "individual", name, (member.location for member, _ in uses),
                "Individual declared by inline values, not a runtime assertion"
            )

    def validate_symbol_names(self):
        for name, evidence in sorted(self.evidence.predicates.items()):
            if name in self.sorts or name == "domain":
                related = self.evidence.sorts[name].locations if name in self.evidence.sorts else ()
                self.report_conflict(
                    "DDD2_AMBIGUOUS_ONTOLOGY_NAME", f"{name} names both a predicate and a sort",
                    (*related, *evidence.locations)
                )
            if name in self.evidence.actions or name in DEFAULT_ACTIONS:
                related = self.evidence.actions[name].locations if name in self.evidence.actions else ()
                self.report_conflict(
                    "DDD2_AMBIGUOUS_ONTOLOGY_NAME", f"{name} names both a predicate and an action",
                    (*related, *evidence.locations)
                )

    def validate_feature_parents(self):
        for name, attributes in self.predicate_attributes.items():
            if attributes.get("feature-of") == name:
                self.report_conflict(
                    "DDD2_INVALID_FEATURE", f"Predicate {name} cannot be its own feature parent",
                    self.evidence.predicates[name].locations
                )

    def record_inferred_actions(self):
        for name, evidence in sorted(self.evidence.actions.items()):
            if not evidence.explicit and name not in DEFAULT_ACTIONS:
                self.record_inference(
                    "action", name, evidence.locations, "Action referenced by a domain goal or action operation"
                )

    def warn_about_empty_generated_sorts(self):
        populated_sorts = {sort.name for sort in self.individuals.values()}
        for name, locations in sorted(self.generated_sorts.items()):
            if name not in populated_sorts:
                locations = _unique_locations(locations)
                self.diagnostics.append(
                    Diagnostic(
                        "DDD2_EMPTY_GENERATED_SORT", "warning",
                        f"Generated static sort {name} has no individuals; supply values or an explicit sort",
                        locations[0], locations[1:]
                    )
                )

    def build_ontology(self):
        predicates = [
            Predicate(
                self.ontology_name, name, self.sorts[attributes["sort"]], attributes.get("feature-of"),
                attributes.get("multiple-instances", False), attributes.get("search-constraints", ())
            ) for name, attributes in self.predicate_attributes.items()
        ]
        return Ontology(self.ontology_name, self.sorts.values(), predicates, self.individuals, self.evidence.actions)


class XMLV2OntologySynthesizer:
    """Synthesize declarations without constructing or executing dialogue plans."""
    def synthesize(self, domain: ParsedDomain) -> OntologySynthesisResult:
        evidence = OntologyEvidence().collect(domain.source)
        resolver = _OntologyResolver(domain.ontology_name, evidence)
        ontology = resolver.resolve()
        return OntologySynthesisResult(
            ontology, MappingProxyType(evidence.markers), tuple(resolver.diagnostics),
            tuple(sorted(resolver.inferred, key=lambda declaration: (declaration.kind, declaration.name)))
        )
