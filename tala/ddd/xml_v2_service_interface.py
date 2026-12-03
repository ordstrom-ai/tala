from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping

from tala.ddd.services.service_interface import (
    ActionFailureReason, FrontendTarget, HttpTarget, ServiceActionInterface, ServiceInterface, ServiceParameter,
    ServiceQueryInterface, ServiceValidatorInterface
)
from tala.ddd.xml_v2_model import Diagnostic, ParsedDomain, SourceLocation
from tala.model.ontology import Ontology

INVALID_CONTRACT = "DDD2_INVALID_SERVICE_CONTRACT"
INTERVAL_SORTS = {"integer", "real", "datetime"}


@dataclass(frozen=True)
class ServiceInterfaceCompilationResult:
    service_interface: ServiceInterface | None
    operation_locations: Mapping[tuple[str, str], SourceLocation]
    diagnostics: tuple[Diagnostic, ...] = ()


def _build_target(operation):
    target, = operation.children_named("target")
    binding, = target.children
    return FrontendTarget() if binding.name == "frontend" else HttpTarget(binding.attributes["endpoint"])


def _build_parameters(operation):
    parameters, = operation.children_named("parameters")
    return [
        ServiceParameter(
            parameter.attributes["predicate"],
            parameter.attributes.get("format"),
            parameter.attributes.get("optional") in {"true", "1"},
            tuple(
                constraint.replace("-", "_")
                for constraint in parameter.attributes.get("search-constraints", "").split()
            ),
            parameter.attributes.get("unit"),
        ) for parameter in parameters.children
    ]


def _build_operation(operation):
    name = operation.attributes["name"]
    target = _build_target(operation)
    parameters = _build_parameters(operation)
    if operation.name == "query":
        return ServiceQueryInterface(name, target, parameters)
    if operation.name == "validator":
        return ServiceValidatorInterface(name, target, parameters)
    reasons = [
        ActionFailureReason(reason.attributes["name"]) for block in operation.children_named("failure-reasons")
        for reason in block.children
    ]
    return ServiceActionInterface(name, target, parameters, reasons)


def _build_interface(operations):
    compiled = {kind: [] for kind in ("action", "query", "validator")}
    for operation in operations:
        compiled[operation.name].append(_build_operation(operation))
    return ServiceInterface(compiled["action"], compiled["query"], compiled["validator"])


class _ServiceContractValidator:
    def __init__(self, ontology):
        self.ontology = ontology
        self.diagnostics = []

    def report(self, code, message, element, related=()):
        self.diagnostics.append(Diagnostic(code, "error", message, element.location, related))

    def validate_content(self, element, *, attributes=(), children=()):
        for attribute in element.attributes:
            if attribute not in attributes:
                self.report(INVALID_CONTRACT, f"Unexpected attribute {attribute} on {element.name}", element)
        for child in element.children:
            if child.name not in children:
                self.report(INVALID_CONTRACT, f"Unexpected {child.name} inside {element.name}", child)
        if element.text.strip():
            self.report(INVALID_CONTRACT, f"Unexpected text in {element.name}", element)

    def validate_section(self, section):
        self.validate_content(section, children={"action", "query", "validator"})
        for operation in section.children:
            self.validate_operation(operation)

    def validate_operation(self, operation):
        self.validate_operation_fields(operation)
        parameters, = operation.children_named("parameters")
        target, = operation.children_named("target")
        self.validate_parameters(parameters, operation.name)
        binding, = target.children
        self.validate_content(target, children={"http", "frontend"})
        self.validate_content(binding, attributes={"endpoint"} if binding.name == "http" else ())
        if operation.name == "action":
            self.validate_failure_reasons(operation, binding)

    def validate_operation_fields(self, operation):
        attributes = {"name"}
        children = {"parameters", "target"}
        if operation.name == "query":
            attributes.add("sort")
            self.validate_predicate(operation.attributes["name"], operation)
        if operation.name == "action":
            children.add("failure-reasons")
        self.validate_content(operation, attributes=attributes, children=children)

    def validate_parameters(self, parameters, operation_name):
        self.validate_content(parameters, children={"parameter"})
        seen = {}
        for parameter in parameters.children:
            name = parameter.attributes["predicate"]
            self.validate_parameter(name, parameter, operation_name)
            self.validate_unique(name, parameter, seen, "DDD2_DUPLICATE_SERVICE_PARAMETER")

    def validate_parameter(self, name, parameter, operation_name):
        self.validate_content(
            parameter, attributes={"predicate", "format", "optional", "sort", "search-constraints", "unit"}
        )
        self.validate_predicate(name, parameter)
        format_value = parameter.attributes.get("format")
        if format_value is not None and format_value not in ServiceParameter.VALID_FORMATS:
            self.report(
                "DDD2_INVALID_SERVICE_PARAMETER_FORMAT", f"Unsupported parameter format {format_value!r}", parameter
            )
        self.validate_search_constraints(parameter, operation_name)

    def validate_search_constraints(self, parameter, operation_name):
        authored_constraints = parameter.attributes.get("search-constraints")
        unit = parameter.attributes.get("unit")
        if authored_constraints is None:
            if unit is not None:
                self.report(INVALID_CONTRACT, "A unit requires interval search-constraint support", parameter)
            return
        constraints = [constraint.replace("-", "_") for constraint in authored_constraints.split()]
        if not constraints:
            self.report(INVALID_CONTRACT, "Search-constraint support cannot be empty", parameter)
            return
        unit_is_blank = unit is not None and not unit.strip()
        if unit_is_blank:
            self.report(INVALID_CONTRACT, "A search-constraint unit must not be empty", parameter)
        if operation_name != "query":
            self.report(INVALID_CONTRACT, "Search constraints can only be accepted by queries", parameter)
        if len(set(constraints)) != len(constraints):
            self.report(INVALID_CONTRACT, "Search-constraint capabilities must be unique", parameter)
        unsupported = set(constraints) - {"one_of", "include", "interval"}
        if unsupported:
            self.report(INVALID_CONTRACT, f"Unsupported search constraints {sorted(unsupported)}", parameter)
        if unit is not None and not unit_is_blank and "interval" not in constraints:
            self.report(INVALID_CONTRACT, "A unit requires interval search-constraint support", parameter)
        predicate_name = parameter.attributes.get("predicate")
        if predicate_name in self.ontology.predicates:
            predicate = self.ontology.predicates[predicate_name]
            supported = set(predicate.search_constraints)
            undeclared = set(constraints) - supported
            if undeclared:
                self.report(
                    "DDD2_UNDECLARED_SEARCH_CONSTRAINT",
                    f"Predicate {predicate_name!r} does not declare {sorted(undeclared)}",
                    parameter,
                )
            if "interval" in constraints:
                sort_name = predicate.sort.name
                if sort_name not in INTERVAL_SORTS:
                    self.report(
                        INVALID_CONTRACT,
                        f"Interval search constraints require a numeric or datetime sort, not {sort_name!r}",
                        parameter,
                    )
                elif sort_name == "datetime" and unit is not None:
                    self.report(
                        INVALID_CONTRACT, "Datetime interval bounds use ISO 8601 and must not declare a unit", parameter
                    )
                elif sort_name != "datetime" and unit is None:
                    self.report(
                        INVALID_CONTRACT, "Numeric interval search-constraint parameters require a unit", parameter
                    )

    def validate_predicate(self, name, element):
        if name not in self.ontology.predicates:
            self.report("DDD2_UNKNOWN_SERVICE_PREDICATE", f"Service predicate {name!r} is not in the ontology", element)
            return
        expected = self.ontology.predicates[name].sort.name
        annotated = element.attributes.get("sort", expected)
        if annotated != expected:
            self.report(
                "DDD2_SERVICE_SORT_MISMATCH", f"Service predicate {name!r} has sort {expected!r}, not {annotated!r}",
                element
            )

    def validate_unique(self, name, element, seen, code):
        if name in seen:
            self.report(code, f"Duplicate {element.name} {name!r}", element, (seen[name], ))
        else:
            seen[name] = element.location

    def validate_failure_reasons(self, operation, binding):
        blocks = operation.children_named("failure-reasons")
        for extra in blocks[1:]:
            self.report(INVALID_CONTRACT, "Expected at most one failure-reasons block", extra, (blocks[0].location, ))
        for block in blocks:
            self.validate_failure_reason_block(block, binding)

    def validate_failure_reason_block(self, block, binding):
        self.validate_content(block, children={"failure-reason"})
        seen = {}
        for reason in block.children_named("failure-reason"):
            self.validate_content(reason, attributes={"name"})
            name = reason.attributes.get("name", "")
            if not name.strip():
                self.report(INVALID_CONTRACT, "Failure reason requires a name", reason)
            else:
                self.validate_unique(name, reason, seen, "DDD2_DUPLICATE_SERVICE_FAILURE_REASON")
            if binding.name == "frontend":
                self.report(
                    "DDD2_INCOMPATIBLE_TARGET", "Frontend actions cannot declare failure reasons", reason,
                    (binding.location, )
                )


class XMLV2ServiceInterfaceCompiler:
    """Build service metadata from parsed V2 source, without invoking services."""
    def compile(self, domain: ParsedDomain, ontology: Ontology) -> ServiceInterfaceCompilationResult:
        """Compile a successfully parsed domain against its synthesized ontology."""
        sections = domain.source.children_named("service-interface")
        operations = [operation for section in sections for operation in section.children]
        locations = MappingProxyType({(operation.name, operation.attributes["name"]): operation.location
                                      for operation in operations})
        validator = _ServiceContractValidator(ontology)
        for section in sections:
            validator.validate_section(section)
        diagnostics = tuple(validator.diagnostics)
        interface = None if diagnostics else _build_interface(operations)
        return ServiceInterfaceCompilationResult(interface, locations, diagnostics)
