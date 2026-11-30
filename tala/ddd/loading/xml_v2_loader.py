from pathlib import Path
import warnings

from tala.ddd.ddd_xml_v2_frontend import DDDXMLV2Frontend
from tala.ddd.xml_v2_model import Diagnostic, SourceLocation
from tala.ddd.xml_v2_named_plans import XMLV2NamedPlanCompiler
from tala.ddd.xml_v2_ontology import XMLV2OntologySynthesizer
from tala.ddd.xml_v2_service_interface import XMLV2ServiceInterfaceCompiler
from tala.model.ddd import DDD


def format_diagnostic(diagnostic):
    location = diagnostic.location
    return f"{location.source_path}:{location.line}:{location.column}: {diagnostic.code}: {diagnostic.message}"


class XMLV2LoadingError(ValueError):
    def __init__(self, diagnostics):
        self.diagnostics = tuple(diagnostics)
        super().__init__("\n".join(format_diagnostic(diagnostic) for diagnostic in self.diagnostics))


class XMLV2LoadingWarning(UserWarning):
    def __init__(self, diagnostic):
        self.diagnostic = diagnostic
        super().__init__(format_diagnostic(diagnostic))


def require_success(result):
    if any(diagnostic.severity == "error" for diagnostic in result.diagnostics):
        raise XMLV2LoadingError(result.diagnostics)
    for diagnostic in result.diagnostics:
        warnings.warn(XMLV2LoadingWarning(diagnostic), stacklevel=3)
    return result


def read_source(path):
    try:
        return path.read_bytes()
    except OSError as error:
        diagnostic = Diagnostic("DDD2_INPUT_ERROR", "error", str(error), SourceLocation(str(path), 1, 1))
        raise XMLV2LoadingError((diagnostic, )) from error


def load_xml_v2(name, filename, package_path):
    path = source_path(filename, package_path)
    parsed = require_success(DDDXMLV2Frontend().parse(read_source(path), source_path=str(path)))
    synthesis = require_success(XMLV2OntologySynthesizer().synthesize(parsed.domain))
    domain = require_success(
        XMLV2NamedPlanCompiler().compile(
            parsed.domain, synthesis.ontology, ddd_name=name, marker_names=synthesis.marker_names
        )
    )
    services = require_success(XMLV2ServiceInterfaceCompiler().compile(parsed.domain, synthesis.ontology))
    return DDD(name, synthesis.ontology, domain.domain, services.service_interface, package_path)


def source_path(filename, package_path):
    try:
        filename.strip()
    except (AttributeError, TypeError) as error:
        diagnostic = Diagnostic(
            "DDD2_INVALID_SOURCE_SELECTION", "error", "ddd_xml must be a non-empty XML filename",
            SourceLocation(str(Path(package_path) / "ddd.config.json"), 1, 1)
        )
        raise XMLV2LoadingError((diagnostic, )) from error
    if not filename.strip():
        diagnostic = Diagnostic(
            "DDD2_INVALID_SOURCE_SELECTION", "error", "ddd_xml must be a non-empty XML filename",
            SourceLocation(str(Path(package_path) / "ddd.config.json"), 1, 1)
        )
        raise XMLV2LoadingError((diagnostic, ))
    selected_path = Path(filename)
    if selected_path.suffix.lower() == ".json":
        diagnostic = Diagnostic(
            "DDD2_INVALID_SOURCE_SELECTION", "error",
            "JSON V2 DDD files are not supported; select a unified XML document",
            SourceLocation(str(Path(package_path) / "ddd.config.json"), 1, 1)
        )
        raise XMLV2LoadingError((diagnostic, ))
    return selected_path.resolve()
