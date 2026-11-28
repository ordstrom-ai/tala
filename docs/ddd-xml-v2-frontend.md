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
  structural; type-aware canonicalization belongs to the later synthesis phase.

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

## Limits

This is a compiler **front end**, not complete V2 support:

- No ontology synthesis, individual creation, or inferred-sort warnings yet.
- No `Domain`, runtime `Goal`, or executable `Plan` construction.
- No loader routing, compiled JSON/API compatibility, or DME integration.
- No plan selection, accommodation, resumption, replacement, or service execution.
- No automatic alternative-plan retry or answer-availability ranking.
- Not every nested statement/type constraint has semantic validation yet.

Successful parsing must not be advertised as proof that a dialogue is executable
or compatible with a deployed DME. The existing resolve-target `jumpto` runtime
inconsistency must be addressed separately before runtime support is claimed.
