from dataclasses import replace
from pathlib import Path

from lxml import etree

from tala.ddd.ddd_xml_compiler import DDDXMLCompiler, DDDXMLCompilerException, ViolatesSchemaException
from tala.ddd.ddd_xml_v2_frontend import DDDXMLV2Frontend
from tala.ddd.migration.model import MigrationFailure
from tala.ddd.parser import Parser
from tala.ddd.xml_v2_named_plans import XMLV2NamedPlanCompiler
from tala.ddd.xml_v2_ontology import XMLV2OntologySynthesizer
from tala.ddd.xml_v2_service_interface import XMLV2ServiceInterfaceCompiler
from tala.ddd.xml_v2_model import SourceLocation
from tala.model.error import OntologyError
from tala.model.ontology import Ontology

V1_ERRORS = (DDDXMLCompilerException, ViolatesSchemaException, OntologyError, ValueError, KeyError)
SCHEMA_DIRECTORY = Path(__file__).resolve().parents[1] / "schemas"


def validate_v1_schema(section):
    schema = etree.XMLSchema(etree.parse(str(SCHEMA_DIRECTORY / f"{section.root.name}.xsd")))
    document = etree.fromstring(section.xml, parser=etree.XMLParser(resolve_entities=False, no_network=True))
    try:
        schema.assertValid(document)
    except etree.DocumentInvalid as error:
        detail = error.error_log.last_error
        location = SourceLocation(section.root.location.source_path, detail.line, max(1, detail.column))
        raise MigrationFailure("MIGRATION_INVALID_V1", detail.message, location) from error


def validate_v1_sources(sources):
    for section in (sources.ontology, sources.service_interface, sources.domain):
        validate_v1_schema(section)
    ontology = compile_v1_ontology(sources.ontology)
    validate_v1_service_interface(sources.service_interface)
    validate_v1_domain(sources, ontology)


def compile_v1_ontology(section):
    try:
        return Ontology(**DDDXMLCompiler().compile_ontology(section.xml))
    except V1_ERRORS as error:
        raise MigrationFailure("MIGRATION_INVALID_V1", str(error), section.root.location) from error


def validate_v1_service_interface(section):
    try:
        DDDXMLCompiler().compile_service_interface(section.xml)
    except V1_ERRORS as error:
        raise MigrationFailure("MIGRATION_INVALID_V1", str(error), section.root.location) from error


def validate_v1_domain(sources, ontology):
    try:
        parser = Parser(sources.ddd_name, ontology, sources.domain.root.attributes.get("name", ""))
        DDDXMLCompiler().compile_domain(sources.ddd_name, sources.domain.xml, ontology, parser)
    except V1_ERRORS as error:
        raise MigrationFailure("MIGRATION_INVALID_V1", str(error), sources.domain.root.location) from error


def v2_diagnostics(xml, ddd_name):
    parsed = DDDXMLV2Frontend().parse(xml, source_path="generated-v2.xml")
    if parsed.domain is None:
        return parsed.diagnostics
    synthesis = XMLV2OntologySynthesizer().synthesize(parsed.domain)
    if synthesis.ontology is None:
        return parsed.diagnostics + synthesis.diagnostics
    domain = XMLV2NamedPlanCompiler().compile(
        parsed.domain, synthesis.ontology, ddd_name=ddd_name, marker_names=synthesis.marker_names
    )
    services = XMLV2ServiceInterfaceCompiler().compile(parsed.domain, synthesis.ontology)
    return parsed.diagnostics + synthesis.diagnostics + domain.diagnostics + services.diagnostics


def validate_converted_source(converted, ddd_name):
    return tuple(
        replace(
            diagnostic,
            location=converted.origins[diagnostic.location],
            related_locations=tuple(converted.origins[location] for location in diagnostic.related_locations),
        ) for diagnostic in v2_diagnostics(converted.xml, ddd_name)
    )
