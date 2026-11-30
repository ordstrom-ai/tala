# Migrating V1 XML DDDs to V2 XML

`tala-migrate-ddd` converts the domain, ontology, and service-interface XML files
selected by a V1 DDD configuration into one reviewable V2 XML document. It is a
conservative converter, not a dialogue redesign tool.

## Command line

```bash
tala-migrate-ddd path/to/reception/ddd.config.json --output domain-v2.xml
```

The configuration remains JSON; the **DDD sources and generated document are
XML**. Configurations selecting JSON DDD components or a JSON bundle are refused.
The converter does not fall back to XML alternatives.

Relative source paths are resolved from the configuration's directory. Without
`ddd_files`, the sources are `domain.xml`, `ontology.xml`, and
`service_interface.xml`. Configuration inheritance (`overrides`) is currently
refused; supply a separate explicit configuration when needed.

Without `--output`, XML is written to stdout. Diagnostics go to stderr. Prefer
`--output` when writing a file: it refuses existing files, including input files
and symbolic links. Shell redirection does not provide this protection.

Optional arguments:

- `--ddd-name NAME`: override the default DDD name (the configuration directory
  name).
- `--domain-id ID`: override the V2 domain ID (otherwise the DDD name). IDs must
  be XML NCNames.

Exit codes are `0` for successful conversion (possibly with warnings), `1` for
input or conversion errors, and `2` for command usage or output errors. A
conversion error produces no XML and does not create the requested output file.

The module entry point uses the same CLI:

```bash
python -m tala.cli.migrate path/to/reception/ddd.config.json -o domain-v2.xml
```

## Python API

```python
from tala.ddd.migration import migrate_ddd

result = migrate_ddd("path/to/reception/ddd.config.json")
for diagnostic in result.diagnostics:
    print(diagnostic.severity, diagnostic.code, diagnostic.location, diagnostic.message)

if result.xml is not None:
    for mapping in result.plans:
        print(mapping.plan_id, mapping.source_location)
```

`MigrationResult` contains `xml`, a tuple of diagnostics, and a tuple of
`PlanMigration` records mapping generated plan IDs to original goal locations.
On errors, `xml` is `None`. The API does not write files, change the working
directory, invoke services, or update/back up the configuration. Output
diagnostics from V2 validation are mapped back to the original XML sources.
V1 schema errors include their original line; V1 semantic compiler errors may
identify the component root when the legacy compiler does not provide a location.

## Preservation and notices

- Semantic action, predicate, sort, individual, and service names are unchanged.
  Only generated plan IDs are normalized, with deterministic collision suffixes.
- Explicit ontology declarations and declared empty plans are retained. No
  methods are invented for undeclared goals.
- Supported plans, perform transitions, conditions, preferences, cleanup,
  instructional items, question settings, domain queries, and service contracts
  retain their V1 meaning. A forced `findout` becomes explicit forgetting followed
  by the question, matching V1 compilation.
- V1 `accommodate_without_feedback` becomes an explicit
  `<accommodation feedback="…"/>` policy. That policy also carries the
  feedbackless-accommodation interpretation-ranking preference in a supporting
  runtime; it is not only an output-wording option.
- Unconfigured service references become explicit `unbound-service-operation`
  declarations with warnings. No endpoint or binding is invented.
- `is_super_domain` is removed with a warning: the V1 compiler does not use it,
  and V2 has no replacement.
- NLU/NLG data and ODB structure are not migrated. Entity-recognizer entries in
  the V1 service interface are excluded with warnings and remain in their
  original source; retain the existing linguistic configuration separately.

## Compatibility limits

After reviewing the generated XML, the current development version can select it
through ordinary package loaders with the explicit `ddd_xml` configuration
setting. This loading support is newer than published Tala 31.19.0; see
[V2 package loading](ddd-v2-loading.md). The migrator never changes source
selection automatically.

Generated documents are checked using the V2 front end, ontology synthesizer,
named-plan compiler, and service-interface compiler in the installed Tala
version. Unsupported or conflicting constructs block output rather than being
silently dropped. Current examples include `on_completion`, resolve-target
jumps, and question options outside the bounded V2 compiler profile.

Successful compilation is not proof of dialogue equivalence. Run the generated
document through the application's unchanged dialogue tests before adoption.
Preserve V1 sources for comparison and rollback. The converter does not change
V1 loading or update the package configuration; `ddd_xml` selection is an
explicit adoption step. It also does not verify a remote runtime version. Use a
runtime with matching V2 compilation and execution capabilities.

The policy consolidation and migration command are introduced in Tala 31.19.0;
they are not included in 31.18.0. The V2 compiler rejects
`accommodate-without-feedback`. Use the updated compiler/model with a runtime
that reads the effective policy for both
feedback and interpretation ranking; replacing the attribute while retaining an
older runtime is not sufficient to preserve behavior.
