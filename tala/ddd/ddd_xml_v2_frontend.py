from xml.parsers import expat

from tala.ddd.xml_v2_model import Diagnostic, ParsedDomain, ParsedPlan, ParseResult, SourceLocation
from tala.ddd.xml_v2_reader import read_xml_source, UnsupportedXmlError
from tala.ddd.xml_v2_validation import validate_source


def _child(element, name):
    return next(child for child in element.children if child.name == name)


def _read_plan(element):
    return ParsedPlan(
        element.attributes["id"],
        _child(element, "goal").children[0],
        _child(element, "content").children, element.attributes, element.location
    )


def _ontology_name(root, domain_id):
    ontologies = [child for child in root.children if child.name == "ontology"]
    return ontologies[0].attributes.get("name", domain_id) if ontologies else domain_id


def _read_domain(root):
    domain_id = root.attributes["id"]
    return ParsedDomain(
        domain_id, root.attributes.get("name", domain_id), _ontology_name(root, domain_id),
        tuple(_read_plan(child) for child in root.children if child.name == "plan"), root
    )


def _read_source(source, source_path):
    try:
        return read_xml_source(source, source_path), ()
    except expat.ExpatError as error:
        location = SourceLocation(source_path, error.lineno, error.offset + 1)
        return None, (Diagnostic("DDD2_INVALID_XML", "error", str(error), location), )
    except UnsupportedXmlError as error:
        return None, (Diagnostic("DDD2_UNSUPPORTED_XML", "error", str(error), error.location), )


class DDDXMLV2Frontend:
    """Read source definitions without constructing an executable DDD."""
    def parse(self, source: str | bytes, source_path: str = "<memory>") -> ParseResult:
        root, diagnostics = _read_source(source, source_path)
        if root is None:
            return ParseResult(None, diagnostics)
        diagnostics = validate_source(root)
        if any(diagnostic.severity == "error" for diagnostic in diagnostics):
            return ParseResult(None, diagnostics)
        return ParseResult(_read_domain(root), diagnostics)
