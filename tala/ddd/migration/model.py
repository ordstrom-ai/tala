from dataclasses import dataclass

from tala.ddd.xml_v2_model import Diagnostic, SourceElement, SourceLocation


@dataclass(frozen=True)
class SourceSection:
    xml: bytes
    root: SourceElement


@dataclass(frozen=True)
class V1Sources:
    ddd_name: str
    domain: SourceSection
    ontology: SourceSection
    service_interface: SourceSection


@dataclass(frozen=True)
class PlanMigration:
    plan_id: str
    source_location: SourceLocation


@dataclass(frozen=True)
class MigrationResult:
    xml: str | None
    diagnostics: tuple[Diagnostic, ...] = ()
    plans: tuple[PlanMigration, ...] = ()


class MigrationFailure(ValueError):
    def __init__(self, code, message, location):
        super().__init__(message)
        self.diagnostic = Diagnostic(code, "error", message, location)
