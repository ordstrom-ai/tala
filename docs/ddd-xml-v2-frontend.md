# Experimental DDD XML V2 front end

`DDDXMLV2Frontend` reads the initial V2 source profile into immutable source
definitions. It does **not** construct an executable DDD or change V1 loading.

```python
from tala.ddd.ddd_xml_v2_frontend import DDDXMLV2Frontend

source = '''<domain version="2" id="reception">
  <plan id="ask-name" preferred="true">
    <goal><perform action="collect-name"/></goal>
    <content/>
  </plan>
  <plan id="badge-name">
    <goal><perform action="collect-name"/></goal>
    <content/>
  </plan>
</domain>'''

result = DDDXMLV2Frontend().parse(source, source_path="reception.xml")
assert result.diagnostics == ()
assert result.domain.goal_candidates[("perform", "collect-name")] == ("ask-name", "badge-name")
```

## Source data

- `result.domain` contains the domain ID, defaulted or explicit domain/ontology
  names, parsed plans, and the original source-element tree.
- A parsed plan preserves its ID, goal descriptor, content, metadata, and source
  location. Distinct plan IDs may describe the same goal.
- `goal_candidates` groups source goal signatures without selecting or adopting
  a plan. Candidate order follows declaration order.
- `plan_references` records named references with their owning plan, referenced
  plan ID, operation, and source location. Forward references are supported.
- `questions` exposes shared source question declarations. Their signatures are
  structural, not fully type-normalized. Full semantic question canonicalization
  remains a later compiler step.

Element attributes and child sequences are read-only. XML data and semantic
identifiers are not case-folded or underscore/dash-normalized.

## Diagnostics

An error returns `domain=None` and structured `Diagnostic` values containing a
stable code, severity, message, primary location, and related locations. Lines
and columns are one-based. Malformed XML and DTD declarations are rejected;
external definitions are not loaded.

The current checks cover root/version/ID shape, plan and metadata cardinalities,
duplicate IDs/questions/service names, named and goal references, target-kind
constraints, explicit service inputs/bindings, and selected lifecycle conflicts.
Independent errors are collected without emitting a partial domain.

### Legacy metadata

V2 rejects `is-super-domain` on the domain with `DDD2_REMOVED_METADATA`.
Remove it without replacement; the old flag had no effect on the compiled
domain.

The legacy V1 `<superaction name="…"/>` attached to a goal is represented in V2
as an explicit relationship on its named plan:

```xml
<plan id="child"><goal><perform action="child-task"/></goal><content/>
  <superaction action="parent-task"/>
</plan>
```

This compiles into Tala's existing `Domain.get_superactions()` relationship; it
is not a plan transition.

These changes do not affect V1 source.

## Ontology synthesis

`XMLV2OntologySynthesizer` consumes a successfully parsed domain and produces a
real Tala `Ontology`. This is a separate, non-executing step:

```python
from tala.ddd.xml_v2_ontology import XMLV2OntologySynthesizer

synthesized = XMLV2OntologySynthesizer().synthesize(result.domain)
assert synthesized.ontology is not None
assert synthesized.ontology.create_action("collect-name").name == "collect-name"
```

The result contains:

- `ontology`: the ordinary Tala model, or `None` if synthesis reports errors.
- `diagnostics`: source-located errors and warnings using the same `Diagnostic`
  contract as parsing. Warnings do not prevent ontology construction.
- `inferred_declarations`: immutable records with `kind`, `name`,
  `source_locations`, and `reason`. Kinds are `sort`, `predicate`, `individual`,
  `action`, and structurally inferred `feature` metadata. Explicit declarations
  are not reported as inferred. On error, these records describe collected
  inference evidence, not a valid partial ontology.
- `marker_names`: a read-only mapping from each `once` source location to its
  Boolean predicate name, for use by later plan compilation. Explicit IDs share
  the same marker. Unnamed markers use document traversal order; names are
  deterministic for an unchanged source and avoid authored symbols.

Synthesis collects constraints across the whole source before assigning defaults.
Consistent sort annotations on predicate uses, service input parameters, service
query results, and enumeration members are preserved. A service query's `name`
identifies its result predicate; service action names and endpoint strings do not
declare ontology actions. Only explicitly listed service inputs are collected.

An untyped predicate receives its own nominal static sort, normally
`<predicate>-sort`, with a numeric suffix when needed to avoid collisions. No
built-in sort is guessed from a name or value: untyped `00123` and `true` remain
named individuals. Shared sorts require explicit sort annotations; matching text
alone does not equate predicate sorts. Declaration/use order does not change the
resolved ontology declarations.

Inline nominal values declare individuals, including in branches that have never
executed, query conditions, enumerations, and random-selection lists. They do
not assert runtime facts. Explicitly typed built-in values remain literals rather
than nominal members. Scalar literals are checked locally; Boolean values accept
XML Boolean forms `true`, `false`, `1`, and `0`. Media URLs are never fetched or
inspected; media and domain-value validation belongs to later compilation.

Optional inline ontology declarations use the V2 dash-separated vocabulary:

```xml
<ontology name="ReceptionOntology">
  <sort name="visitor" dynamic="true"/>
  <sort name="colour-sort"/>
  <predicate name="goods" sort="visitor"/>
  <predicate name="colour" sort="colour-sort"
             feature-of="goods" multiple-instances="true"/>
  <individual name="red" sort="colour-sort"/>
  <action name="collect-name"/>
</ontology>
```

Omitted ontology names default to the root ID. Explicit sorts preserve their
dynamic flag; predicates preserve feature parents and multiplicity. A predicate
declaration may omit its sort and use the ordinary document-wide inference rule;
an explicit individual requires both a name and a sort. Direct `ask-feature`
references within a shared question can infer that question's feature parent
when the referenced predicate has no explicit `feature-of` declaration. An
explicit feature parent remains authoritative when a feature is used by several
question configurations. There is no inference from naming conventions.

Important synthesis diagnostics include:

| Code | Meaning |
| --- | --- |
| `DDD2_CONFLICTING_SORTS` | A predicate has incompatible sort constraints. |
| `DDD2_INDIVIDUAL_SORT_CONFLICT` | One nominal individual name has incompatible sorts. |
| `DDD2_CONFLICTING_SORT_DECLARATIONS` | Explicit dynamic/static declarations disagree. |
| `DDD2_CONFLICTING_FEATURES` / `DDD2_CONFLICTING_MULTIPLICITY` | Predicate metadata constraints disagree. |
| `DDD2_AMBIGUOUS_ONTOLOGY_NAME` | A predicate collides with a sort or action. |
| `DDD2_INCOMPLETE_DECLARATION` | Required declaration information is missing or empty. |
| `DDD2_INVALID_DECLARATION` | An explicit declaration has unsupported structure or attributes. |
| `DDD2_INVALID_INDIVIDUAL_NAME` / `DDD2_INVALID_LITERAL` | A nominal name or typed scalar value is invalid. |
| `DDD2_BUILTIN_SORT_REDECLARATION` | A custom declaration attempts to redefine a built-in sort. |
| `DDD2_INVALID_FEATURE` | A predicate is declared as its own feature parent. |
| `DDD2_EMPTY_GENERATED_SORT` | Warning: a generated static sort has no members. |

Conflicts include related source locations. Empty-sort warnings cover generated
nominal sorts and custom sorts named by annotations without an explicit sort
declaration. Explicit empty sorts do not produce this warning. Empty-sort warnings
are suppressed when errors already prevent ontology construction.

The file-backed tests use `tala/ddd/test/fixtures/xml_v2/visitor_reception.xml` and
`tala/ddd/test/fixtures/xml_v2/implicit_ontology.xml` with network access forbidden.

## Service-interface compilation

Domain-level validators are separate from service-interface `validator`
operations. A root `<validator name="…">` contains one or more
`<configuration>` blocks, each holding propositions accepted together. The
named-plan compiler preserves these configurations in `Domain.validators`.

After parsing and successfully synthesizing the ontology, compile the service
contracts from the same document:

```python
from tala.ddd.xml_v2_service_interface import XMLV2ServiceInterfaceCompiler

contracts = XMLV2ServiceInterfaceCompiler().compile(result.domain, synthesized.ontology)
assert contracts.service_interface is not None, contracts.diagnostics
```

An optional `<service-interface>` section declares `action`, `query`, and
`validator` operations. Each operation needs exactly one explicit `<target>`
and one `<parameters>` block. Use `<parameters/>` for zero inputs. For example:

```xml
<service-interface>
  <query name="visitor-name" sort="person_name">
    <parameters><parameter predicate="badge-id" sort="string"/></parameters>
    <target><http endpoint="https://example.invalid/visitor-name"/></target>
  </query>
</service-interface>
```

- Queries name their result predicate. Inputs name predicates explicitly and
  retain their declared order. An optional `sort` annotation on a query or
  parameter must agree with the synthesized ontology. Predicate multiplicity
  remains in the ontology.
- Parameters default to required and `format="value"`. XML Boolean `optional`
  and the existing `format="grammar_entry"` value are supported. HTTP payload
  and fact-context behavior are unchanged.
- Actions can use HTTP or frontend targets. Queries and validators require HTTP.
  HTTP actions can declare `<failure-reasons>` containing named
  `<failure-reason>` elements. Frontend actions cannot declare failure reasons.

Compilation returns the existing Tala `ServiceInterface` model (empty if no
operations are declared), a read-only `operation_locations` map keyed by
`(kind, name)`, and source-located `diagnostics`. Invalid contracts return no
partial interface. Duplicate parameters and failure reasons report both source
locations. No service calls are made, and endpoints are not contacted or
discovered.

## Named-plan recovery profile

`XMLV2NamedPlanCompiler` accepts a successfully parsed source and its synthesized
ontology. Pass the external package name as `ddd_name`; it is independent of the
XML domain name. The compiler returns a Tala `Domain` whose named plans remain
distinct even when they achieve the same goal.

```python
from tala.ddd.xml_v2_named_plans import XMLV2NamedPlanCompiler

compiled = XMLV2NamedPlanCompiler().compile(
    result.domain, synthesized.ontology, ddd_name="reception", marker_names=synthesized.marker_names
)
assert compiled.domain is not None, compiled.diagnostics
```

This profile covers ordinary perform goals, WH and yes/no resolve goals,
`end-turn`, `findout`, `log`, literal or Boolean preferences, `resume-feedback`,
`restart-on-completion`, `accommodate-without-feedback`, explicit superaction
relationships, named `jumpto`, and explicit `replace-goal`. Both transitions
currently require a perform plan ID.
An authored `top` plan can use `<forget-all/>` followed by
`<findout question-type="goal"/>` to clear prior dialogue state and ask what to
do next. This question refers to goals, not an ontology predicate named `goal`.
Main plan content also supports `inform` with a predicate proposition,
`bind` for WH questions and yes/no questions that allow yes/no answer binding,
KPQ `findout` questions, yes/no service queries, and WH `findout` alternatives
named with `alternatives-predicate`. WH and goal-question configurations retain
their authored alternatives. It also supports `signal-action-completion` and
`once` wrapping supported plan items. `signal-action-failure` preserves its
reason and optional action; `change-ddd` preserves its target package name.
`findout force="true"` clears answers for the predicate immediately before
asking a predicate-backed WH or yes/no question. Use `force="false"` (the
default) to leave those answers in place. Goal and alternative questions do
not support forcing. To remove only one value, use
`<forget><proposition predicate="label" value="red"/></forget>`.
`forget-shared` accepts the same child and leaves private beliefs intact.
Using the `predicate` attribute without a child instead forgets all values
of that predicate in the respective stores.
When a plan uses `once`, pass the ontology synthesis result's `marker_names` so
compilation uses the same private Boolean markers already in the ontology.
WH question configurations may include ordered `<alt><proposition …/></alt>`
entries, preserved in the compiled question's `alts_value` parameter.
`on-downdate` supports `findout`, `forget`, `forget-shared`, `jumpto`, `log`, and `end-turn`
so cleanup can ask a question and continue across a saved turn boundary.
Unsupported executable syntax is rejected with source diagnostics rather than
silently dropped. This does not change the package loader. The service
interface, if any, is compiled separately.

For a V1 plan reference that has no corresponding service-interface contract,
`<unbound-service-operation kind="action|query" name="…"/>` explicitly retains
that unresolved reference in V2. It does not add a target: invoking the
operation remains unavailable at runtime, matching the incomplete V1 bundle.

Use `Domain.as_json_api_dict()` and `Domain.create_from_json_api_data()` to
round-trip named plans. The legacy `Domain.as_dict()` and `as_json()` views are
goal-indexed and show only one plan per goal.

### Compiled accommodation policy

The named-plan compiler preserves an optional `<accommodation>` policy for each
named perform or resolve plan. `<blocked/>` disallows accommodation. Otherwise
`<from-plan ref="…"/>` matches the exact selected plan for the top goal, and
`<from-goal>` containing `<perform action="…"/>` or `<resolve predicate="…"/>`
matches its semantic goal regardless of selected plan.
An omitted policy, or a policy that only configures feedback, retains the
legacy context rule. `feedback="false"` suppresses accommodation feedback,
independently of that context rule.

`Domain.get_accommodation_policy(goal, plan_id=None)` reads the compiled policy
and returns `None` if omitted. Policies survive JSON:API round trips. The pure
context check takes the literal top goal and the legacy context result; it
does not inspect suspended goals, select plans, or perform grounding. The
compiler does not perform accommodation. Consumers implementing feedback can
attach optional source/target realization context to the accommodation ICM
without changing its semantic expression.

## Limits

This is a compiler **front end**, not complete V2 support:

- Only the recovery profile above compiles to a `Domain`; other V2 executable
  constructs and source policies are not yet compiled.
- No package loader routing, accommodation, or service execution.
- No automatic alternative-plan retry or answer-availability ranking.
- Not every nested statement/type constraint has semantic validation yet.

Successful parsing, ontology synthesis, and service-interface compilation do not
establish that a dialogue is executable. These steps do not provide runtime execution.
