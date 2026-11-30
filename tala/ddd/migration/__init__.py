from pathlib import Path

from tala.ddd.migration.model import MigrationFailure, MigrationResult, PlanMigration
from tala.ddd.migration.sources import load_v1_sources
from tala.ddd.migration.validation import validate_converted_source, validate_v1_sources
from tala.ddd.migration.xml_conversion import XMLConverter

__all__ = ["MigrationResult", "PlanMigration", "migrate_ddd"]


def migrate_ddd(
    config_path: str | Path, *, ddd_name: str | None = None, domain_id: str | None = None
) -> MigrationResult:
    """Convert the configured V1 sources without writing files or invoking services."""
    try:
        sources = load_v1_sources(config_path, ddd_name)
        validate_v1_sources(sources)
        converted = XMLConverter().convert(sources, sources.ddd_name if domain_id is None else domain_id)
        diagnostics = converted.diagnostics + validate_converted_source(converted, sources.ddd_name)
    except MigrationFailure as error:
        return MigrationResult(None, (error.diagnostic, ))
    if any(diagnostic.severity == "error" for diagnostic in diagnostics):
        return MigrationResult(None, diagnostics)
    return MigrationResult(converted.xml, diagnostics, converted.plans)
