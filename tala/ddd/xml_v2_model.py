from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping


@dataclass(frozen=True)
class SourceLocation:
    source_path: str
    line: int
    column: int


@dataclass(frozen=True)
class SourceElement:
    name: str
    attributes: Mapping[str, str]
    children: tuple["SourceElement", ...]
    text: str
    location: SourceLocation

    def children_named(self, name):
        return tuple(child for child in self.children if child.name == name)

    def walk(self):
        yield self
        for child in self.children:
            yield from child.walk()


def _content_signature(element):
    attributes = tuple(sorted((key, value) for key, value in element.attributes.items() if key != "sort"))
    return element.name, attributes, tuple(_content_signature(child) for child in element.children)


def question_signature(element):
    """Group source question shapes; type-aware normalization belongs to synthesis."""
    content_names = {"proposition", "perform", "resolve", "alt", "embedded-question"}
    return (
        element.attributes.get("question-type", "wh-question"), element.attributes.get("predicate"),
        tuple(_content_signature(child) for child in element.children if child.name in content_names)
    )


def goal_signature(element):
    if element.name == "perform":
        return "perform", element.attributes["action"]
    return "resolve", question_signature(element)


def named_plan_target(element):
    if element.name in {"jumpto", "replace-goal"}:
        return element.attributes.get("plan")
    if element.name == "from-plan":
        return element.attributes.get("ref")
    return None


@dataclass(frozen=True)
class Diagnostic:
    code: str
    severity: str
    message: str
    location: SourceLocation
    related_locations: tuple[SourceLocation, ...] = ()


@dataclass(frozen=True)
class PlanReference:
    operation: str
    owner_plan_id: str
    referenced_plan_id: str
    location: SourceLocation


@dataclass(frozen=True)
class ParsedPlan:
    id: str
    goal: SourceElement
    content: tuple[SourceElement, ...]
    attributes: Mapping[str, str]
    location: SourceLocation


@dataclass(frozen=True)
class ParsedDomain:
    id: str
    name: str
    ontology_name: str
    plans: tuple[ParsedPlan, ...]
    source: SourceElement

    @property
    def goal_candidates(self):
        candidates = {}
        for plan in self.plans:
            candidates.setdefault(goal_signature(plan.goal), []).append(plan.id)
        return MappingProxyType({key: tuple(plan_ids) for key, plan_ids in candidates.items()})

    @property
    def plan_references(self):
        references = []
        for plan in self.source.children_named("plan"):
            for element in plan.walk():
                target = named_plan_target(element)
                if target is not None:
                    references.append(PlanReference(element.name, plan.attributes["id"], target, element.location))
        return tuple(references)

    @property
    def questions(self):
        return self.source.children_named("question")


@dataclass(frozen=True)
class ParseResult:
    domain: ParsedDomain | None
    diagnostics: tuple[Diagnostic, ...] = ()
