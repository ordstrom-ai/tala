from dataclasses import dataclass
import re
from xml.etree import ElementTree as ET

from tala.ddd.migration.model import MigrationFailure, PlanMigration
from tala.ddd.xml_v2_model import Diagnostic
from tala.ddd.xml_v2_reader import read_xml_source

QUESTION_TYPES = {
    "wh_question": "wh-question",
    "yn_question": "yn-question",
    "alt_question": "alt-question",
    "goal": "goal",
    "kpq": "kpq"
}
ATTRIBUTE_NAMES = {"reraise_on_resume": "resume-feedback", "alts_predicate": "alternatives-predicate"}
GOAL_CHILDREN = {"plan", "preferred", "postplan", "on_completion", "downdate_condition", "superaction", "proposition"}
GOAL_ATTRIBUTES = {"type", "action", "question_type", "predicate", "accommodate_without_feedback"}


@dataclass(frozen=True)
class ConvertedSource:
    xml: str
    origins: dict
    plans: tuple[PlanMigration, ...]
    diagnostics: tuple[Diagnostic, ...] = ()


class XMLConverter:
    def __init__(self):
        self.origins = {}
        self.plan_ids = set()
        self.plans = []
        self.diagnostics = []

    def create_element(self, name, source, attributes=None):
        element = ET.Element(name, attributes or {})
        self.origins[element] = source.location
        return element

    def convert_attributes(self, source, *, excluded=()):
        attributes = {}
        for name, value in source.attributes.items():
            if name in excluded:
                continue
            if name in {"type", "question_type"} and value in QUESTION_TYPES:
                attributes["question-type"] = QUESTION_TYPES[value]
            else:
                attributes[ATTRIBUTE_NAMES.get(name, name.replace("_", "-"))] = value
        return attributes

    def convert_element(self, source):
        if source.name in {"jumpto", "replace_goal"} and source.attributes.get("type") == "perform":
            return self.create_element(
                source.name.replace("_", "-"), source, self.convert_attributes(source, excluded={"type"})
            )
        element = self.create_element(source.name.replace("_", "-"), source, self.convert_attributes(source))
        element.text = source.text
        self.append_converted_children(element, source.children)
        self.normalize_question(element)
        if source.name == "invoke_service_query" and "predicate" not in element.attrib:
            predicate = self.service_query_predicate(source)
            if predicate is not None:
                element.set("predicate", predicate)
        if source.name == "findout":
            element.attrib.pop("force", None)
            if element.attrib.get("allow-answer-from-pcom") in {"false", "0"}:
                element.attrib.pop("allow-answer-from-pcom")
        return element

    def append_converted_children(self, element, sources):
        for child in sources:
            if child.name == "findout" and child.attributes.get("force") in {"true", "1"}:
                element.append(
                    self.create_element("forget", child, {"predicate": self.forced_question_predicate(child)})
                )
            element.append(self.convert_element(child))

    @staticmethod
    def forced_question_predicate(source):
        propositions = source.children_named("proposition")
        if source.attributes.get("type") == "yn_question" and len(propositions) == 1:
            return propositions[0].attributes["predicate"]
        if "predicate" in source.attributes:
            return source.attributes["predicate"]
        proposition, = source.children_named("proposition")
        return proposition.attributes["predicate"]

    def normalize_question(self, element):
        if element.attrib.get("question-type") == "yn-question" and "predicate" in element.attrib:
            self.normalize_yes_no_question(element)
        if element.attrib.get("question-type") == "kpq" and len(element) == 1:
            embedded, = element
            if embedded.tag == "embedded-question" and embedded.attrib.get(
                "question-type", "wh-question"
            ) == "wh-question":
                element.set("predicate", embedded.attrib["predicate"])
                element.remove(embedded)

    def normalize_yes_no_question(self, element):
        predicate = element.attrib["predicate"]
        if element.tag != "invoke-service-query":
            del element.attrib["predicate"]
        if any(child.tag in {"proposition", "perform", "resolve"} for child in element):
            return
        proposition = ET.Element("proposition", {"predicate": predicate})
        self.origins[proposition] = self.origins[element]
        element.append(proposition)

    @staticmethod
    def normalize_question_settings(element):
        element.tag = "question"
        for child in tuple(element):
            if child.tag == "always-relevant" and not child.attrib and not len(child) and not child.text.strip():
                element.set("always-relevant", "true")
                element.remove(child)

    def allocate_plan_id(self, goal):
        goal_type = goal.attributes["type"]
        name = goal.attributes["action"] if goal_type == "perform" else goal.attributes.get("predicate", "question")
        identifier = re.sub(r"[^\w.-]", "-", f"{goal_type}-{name}")
        candidate = identifier
        suffix = 2
        while candidate in self.plan_ids:
            candidate = f"{identifier}-{suffix}"
            suffix += 1
        self.plan_ids.add(candidate)
        return candidate

    def convert_goal(self, source):
        if source.attributes.get("type") not in {"perform", "resolve"}:
            raise MigrationFailure("MIGRATION_UNSUPPORTED_GOAL", "Expected a perform or resolve goal", source.location)
        for child in source.children:
            if child.name not in GOAL_CHILDREN:
                raise MigrationFailure(
                    "MIGRATION_UNSUPPORTED_ELEMENT", f"Unsupported goal child {child.name}", child.location
                )
        identifier = self.allocate_plan_id(source)
        attributes = self.convert_attributes(source, excluded=GOAL_ATTRIBUTES)
        attributes["id"] = identifier
        plan = self.create_element("plan", source, attributes)
        goal = self.create_element("goal", source)
        goal.append(self.convert_goal_descriptor(source))
        plan.append(goal)
        plan.append(self.convert_plan_content(source))
        self.append_plan_metadata(plan, source)
        self.plans.append(PlanMigration(identifier, source.location))
        return plan

    def convert_plan_content(self, source):
        content_sources = source.children_named("plan")
        content = self.create_element("content", content_sources[0] if content_sources else source)
        for block in content_sources:
            self.append_converted_children(content, block.children)
        return content

    def append_plan_metadata(self, plan, source):
        if "accommodate_without_feedback" in source.attributes:
            feedbackless = source.attributes["accommodate_without_feedback"] in {"true", "1"}
            plan.append(self.create_element("accommodation", source, {"feedback": "false" if feedbackless else "true"}))
        for block in source.children:
            if block.name in {"plan", "proposition"}:
                continue
            if block.name == "preferred" and not block.children and not block.attributes:
                plan.set("preferred", "true")
            elif block.name == "postplan":
                cleanup = self.convert_element(block)
                cleanup.tag = "on-downdate"
                plan.append(cleanup)
            elif block.name == "superaction":
                plan.append(self.create_element("superaction", block, {"action": block.attributes["name"]}))
            else:
                plan.append(self.convert_element(block))

    def convert_goal_descriptor(self, source):
        goal_type = source.attributes["type"]
        if goal_type == "perform":
            return self.create_element("perform", source, {"action": source.attributes["action"]})
        descriptor = self.create_element(
            "resolve", source,
            self.convert_attributes(source, excluded=set(source.attributes) - {"question_type", "predicate"})
        )
        for child in source.children_named("proposition"):
            descriptor.append(self.convert_element(child))
        self.normalize_question(descriptor)
        return descriptor

    def convert(self, sources, domain_id):
        self.check_source_text(sources)
        root = self.convert_domain(sources, domain_id)
        return self.serialize_domain(root)

    @staticmethod
    def check_source_text(sources):
        for section in (sources.domain, sources.ontology, sources.service_interface):
            for element in section.root.walk():
                if element.text.strip():
                    raise MigrationFailure(
                        "MIGRATION_UNSUPPORTED_TEXT", f"Unexpected text in {element.name}", element.location
                    )

    def convert_domain(self, sources, domain_id):
        self.check_domain_attributes(sources.domain.root)
        self.report_removed_domain_metadata(sources.domain.root)
        root = self.create_domain_root(sources.domain.root, domain_id)
        root.append(self.convert_element(sources.ontology.root))
        root.append(self.convert_service_interface(sources.service_interface.root))
        self.append_domain_definitions(root, sources.domain.root)
        self.append_unbound_service_operations(root, sources)
        return root

    def create_domain_root(self, source, domain_id):
        return self.create_element(
            "domain", source, {
                "version": "2",
                "id": domain_id,
                "name": source.attributes["name"]
            }
        )

    @staticmethod
    def check_domain_attributes(source):
        unsupported = set(source.attributes) - {"name", "is_super_domain"}
        if unsupported:
            raise MigrationFailure(
                "MIGRATION_UNSUPPORTED_ATTRIBUTE", f"Unsupported domain attributes: {sorted(unsupported)}",
                source.location
            )

    def report_removed_domain_metadata(self, source):
        if "is_super_domain" in source.attributes:
            self.diagnostics.append(
                Diagnostic(
                    "MIGRATION_REMOVED_METADATA", "warning",
                    "Removed is_super_domain: it has no effect in V1 compilation and has no V2 replacement",
                    source.location
                )
            )

    def append_domain_definitions(self, root, source):
        for element in source.children:
            if element.name == "goal":
                root.append(self.convert_goal(element))
            elif element.name == "parameters":
                root.append(self.convert_question_settings(element))
            elif element.name == "query":
                root.append(self.convert_domain_query(element))
            else:
                root.append(self.convert_element(element))

    def convert_service_interface(self, source):
        element = self.create_element("service-interface", source, self.convert_attributes(source))
        for child in source.children:
            if child.name == "entity_recognizer":
                self.diagnostics.append(
                    Diagnostic(
                        "MIGRATION_EXCLUDED_LINGUISTIC_DATA", "warning",
                        "Entity recognizers are linguistic data outside the V2 DDD migration; retain the original NLU configuration",
                        child.location
                    )
                )
            else:
                element.append(self.convert_element(child))
        return element

    def append_unbound_service_operations(self, root, sources):
        declared = {(element.name, element.attributes["name"]) for element in sources.service_interface.root.children}
        for element in sources.domain.root.walk():
            if element.name == "invoke_service_action":
                operation = "action", element.attributes["name"]
            elif element.name in {"invoke_service_query", "service_query"}:
                predicate = self.service_query_predicate(element)
                if predicate is None:
                    continue
                operation = "query", predicate
            else:
                continue
            if operation in declared:
                continue
            kind, name = operation
            root.append(self.create_element("unbound-service-operation", element, {"kind": kind, "name": name}))
            declared.add(operation)
            self.diagnostics.append(
                Diagnostic(
                    "MIGRATION_UNBOUND_SERVICE", "warning",
                    f"Service {kind} {name!r} has no V1 binding; preserved as explicitly unbound, without inventing a target",
                    element.location
                )
            )

    @staticmethod
    def service_query_predicate(source):
        propositions = source.children_named("proposition")
        if source.attributes.get("type") == "yn_question" and len(propositions) == 1:
            return propositions[0].attributes.get("predicate")
        return source.attributes.get("predicate")

    def convert_domain_query(self, source):
        element = self.convert_element(source)
        if element.attrib.get("question-type") == "wh-question":
            del element.attrib["question-type"]
        return element

    def convert_question_settings(self, source):
        element = self.convert_element(source)
        self.normalize_question_settings(element)
        return element

    def serialize_domain(self, root):
        ET.indent(root, space="  ")
        xml = ET.tostring(root, encoding="unicode", xml_declaration=True) + "\n"
        generated = read_xml_source(xml, "generated-v2.xml")
        origins = {
            generated_element.location: self.origins[element]
            for element, generated_element in zip(root.iter(), generated.walk(), strict=True)
        }
        return ConvertedSource(xml, origins, tuple(self.plans), tuple(self.diagnostics))
