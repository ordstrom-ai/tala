# Tala 31.16.0

This release adds compiler stages for a limited subset of experimental DDD XML
V2. Existing V1 documents and loaders are unchanged.

## Ontology and service contracts from one XML document

`XMLV2OntologySynthesizer` produces a Tala ontology from parsed source. It
retains explicit types, declares inline nominal values without asserting runtime
facts, and generates nominal sorts and Boolean `once` markers. Its diagnostics
identify conflicting declarations and report where inferred declarations came
from.

`XMLV2ServiceInterfaceCompiler` checks explicit inputs and targets against the
ontology and builds the existing Tala service-interface model without contacting
endpoints or changing runtime binding behavior.

## Named plans and JSON:API

`XMLV2NamedPlanCompiler` compiles a limited profile covering perform goals, WH
questions, Boolean preferences, and explicit named `jumpto` and `replace-goal`
transitions. Unsupported executable syntax produces source diagnostics. JSON:API
retains distinct plans for one goal and an optional selected plan ID; legacy
goals and unnamed plans keep their existing JSON:API shape.

XML V2 now rejects `superaction` and `is-super-domain` with migration guidance.
These changes do not enable automatic loading of V2 packages, full V2 dialogue
execution, or service execution during compilation. See the
[XML V2 front end guide](ddd-xml-v2-frontend.md) for the supported profile.
