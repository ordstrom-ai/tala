import json
from pathlib import Path
from xml.parsers.expat import ExpatError

from tala.config import DddConfig
from tala.ddd.migration.model import MigrationFailure, SourceSection, V1Sources
from tala.ddd.xml_v2_model import SourceLocation
from tala.ddd.xml_v2_reader import UnsupportedXmlError, read_xml_source


def read_config(path):
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise MigrationFailure(
            "MIGRATION_INVALID_CONFIG", str(error), SourceLocation(str(path), error.lineno, error.colno)
        ) from error
    except (OSError, UnicodeError) as error:
        raise MigrationFailure("MIGRATION_INPUT_ERROR", str(error), SourceLocation(str(path), 1, 1)) from error
    validate_config_fields(config, path)
    return config


def validate_config_fields(config, path):
    try:
        keys = config.keys()
    except AttributeError as error:
        raise MigrationFailure(
            "MIGRATION_INVALID_CONFIG", "Expected a DDD configuration object", SourceLocation(str(path), 1, 1)
        ) from error
    unexpected = set(keys) - DddConfig.fields().keys() - {"overrides"}
    if unexpected:
        raise MigrationFailure(
            "MIGRATION_INVALID_CONFIG", f"Unknown DDD configuration fields: {sorted(unexpected)}",
            SourceLocation(str(path), 1, 1)
        )
    if config.get("overrides"):
        raise MigrationFailure(
            "MIGRATION_UNSUPPORTED_CONFIG", "Configuration inheritance is not yet supported",
            SourceLocation(str(path), 1, 1)
        )


def read_xml_section(path, root_name):
    if path.suffix == ".json":
        raise MigrationFailure(
            "MIGRATION_UNSUPPORTED_SOURCE", "Only V1 XML sources can be migrated; JSON conversion is not supported",
            SourceLocation(str(path), 1, 1)
        )
    try:
        xml = path.read_bytes()
        root = read_xml_source(xml, str(path))
    except OSError as error:
        raise MigrationFailure("MIGRATION_INPUT_ERROR", str(error), SourceLocation(str(path), 1, 1)) from error
    except ExpatError as error:
        raise MigrationFailure(
            "MIGRATION_INVALID_XML", str(error), SourceLocation(str(path), error.lineno, error.offset + 1)
        ) from error
    except UnsupportedXmlError as error:
        raise MigrationFailure("MIGRATION_UNSUPPORTED_XML", str(error), error.location) from error
    if root.name != root_name:
        raise MigrationFailure("MIGRATION_INVALID_SOURCE", f"Expected {root_name} root", root.location)
    return SourceSection(xml, root)


def load_v1_sources(config_path, ddd_name=None):
    path = Path(config_path).resolve()
    config = read_config(path)
    if config.get("ddd_xml") is not None:
        raise MigrationFailure(
            "MIGRATION_UNSUPPORTED_SOURCE", "The configuration selects V2 XML; only V1 XML sources can be migrated",
            SourceLocation(str(path), 1, 1)
        )
    if config.get("ddd_bundle"):
        raise MigrationFailure(
            "MIGRATION_UNSUPPORTED_SOURCE",
            "The configuration selects a JSON bundle; only V1 XML sources can be migrated",
            SourceLocation(str(path), 1, 1)
        )
    defaults = DddConfig.default_config()["ddd_files"]
    files = config.get("ddd_files", defaults)
    try:
        paths = {name: path.parent / files.get(name, default) for name, default in defaults.items()}
    except (AttributeError, TypeError) as error:
        raise MigrationFailure(
            "MIGRATION_INVALID_CONFIG", "ddd_files must map component names to filenames",
            SourceLocation(str(path), 1, 1)
        ) from error
    return V1Sources(
        path.parent.name if ddd_name is None else ddd_name,
        read_xml_section(paths["domain"], "domain"),
        read_xml_section(paths["ontology"], "ontology"),
        read_xml_section(paths["service_interface"], "service_interface"),
    )
