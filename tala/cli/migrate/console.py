import argparse
import sys

from tala.ddd.migration import migrate_ddd


def create_argument_parser():
    parser = argparse.ArgumentParser(description="Convert configured V1 DDD sources to one V2 XML document.")
    parser.add_argument("config", help="Path to the V1 DDD configuration file")
    parser.add_argument("-o", "--output", help="Write to a new file instead of stdout; existing paths are refused")
    parser.add_argument("--ddd-name", help="DDD name (defaults to the configuration directory name)")
    parser.add_argument("--domain-id", help="V2 domain ID (defaults to the DDD name)")
    return parser


def report_diagnostics(diagnostics):
    for diagnostic in diagnostics:
        location = diagnostic.location
        print(
            f"{location.source_path}:{location.line}:{location.column}: "
            f"{diagnostic.severity} {diagnostic.code}: {diagnostic.message}",
            file=sys.stderr
        )


def write_output(xml, output_path):
    if output_path is None:
        sys.stdout.write(xml)
    else:
        with open(output_path, "x", encoding="utf-8") as output:
            output.write(xml)


def main(argv=None):
    arguments = create_argument_parser().parse_args(argv)
    result = migrate_ddd(arguments.config, ddd_name=arguments.ddd_name, domain_id=arguments.domain_id)
    report_diagnostics(result.diagnostics)
    if result.xml is None:
        return 1
    try:
        write_output(result.xml, arguments.output)
    except (OSError, UnicodeError) as error:
        print(f"error MIGRATION_OUTPUT_ERROR: {error}", file=sys.stderr)
        return 2
    return 0
