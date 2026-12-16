# Loading a V2 XML DDD package

The ordinary and extended DDD package loaders support explicit selection of a
unified V2 XML document through the `ddd_xml` package setting. V2 is not selected
automatically; the source-selection behavior is described below.

Put the unified document in the package directory and select it in
`ddd.config.json`:

```json
{
  "ddd_xml": "domain-v2.xml"
}
```

The selected document must have a `<domain version="2" id="…">` root. Its
ontology, named plans, question settings, and service contracts are compiled
together using the V2 front end, ontology synthesizer, named-plan compiler, and
service-interface compiler.

## Source selection

- `ddd_xml` must be a non-empty filename. Relative paths are resolved from the
  DDD package directory, just like V1 component paths. Absolute paths also work.
- `ddd_xml` absent or `null` leaves V1 loading unchanged, including existing
  V1 XML and JSON configuration.
- Selecting both `ddd_xml` and a non-empty `ddd_bundle` is an error.
- With `ddd_xml` selected, `ddd_files` is not read. Stale V1 components do not
  contribute ontology, plans, or bindings to the V2 document.
- Missing, invalid, or unsupported selected documents fail loading. There is
  no fallback to V1 files and no JSON V2 authoring format.

## Python loaders

```python
from tala.ddd.loading.ddd_set_loader import DDDSetLoader

ddd, = DDDSetLoader().ddds_as_list(["reception"], path="path/to/packages")
goal = ddd.domain.get_goal_for_plan_id("collect-name")
```

The directory layout for this example is:

```text
path/to/packages/
  reception/
    ddd.config.json
    domain-v2.xml
```

Use the normal extended loader when a parser and service-parameter retriever
are needed:

```python
from tala.ddd.ddd_manager import DDDManager
from tala.ddd.loading.extended_ddd_set_loader import ExtendedDDDSetLoader

manager = DDDManager()
loader = ExtendedDDDSetLoader(manager)
loader.ensure_ddds_loaded(["reception"], path="path/to/packages", rerank_amount=0.0)
ddd = manager.get_ddd("reception")
```

The package name supplied to the loader remains the DDD name. Domain and
ontology names come from the selected document; named candidates, policies,
explicit declarations, service bindings, and synthesized `once` markers are
retained. Loading builds metadata and executable plans but **does not invoke
services or execute dialogue**.

## Diagnostics

Loading errors raise `DDDLoaderException` with a `.diagnostics` tuple. V2
diagnostics retain their code, severity, original XML path/line/column, and
related locations. Unsupported named-plan content blocks loading even when
front-end parsing succeeds.

Nonfatal compiler diagnostics, such as an empty inferred static sort, are
reported as `XMLV2LoadingWarning`; the warning's `.diagnostic` carries the
structured diagnostic. Review these warnings rather than treating successful
loading as proof of dialogue equivalence.

## After migration

The [V1 XML migration tool](ddd-migration.md) writes a separate document. Review
its output, then explicitly select that file in the DDD configuration. The tool
does not change the configuration for you. Keep the original V1 sources and
run the application's unchanged dialogue tests before adoption.

Normal loading does not extend the bounded V2 compiler profile, add new dialogue
policies, or guarantee that a remote runtime supports selected named plans.
Use a compatible runtime and validate application behavior separately.
