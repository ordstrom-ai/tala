# NLG V2 expressivity audit

This audit maps NLG capabilities visible in Tala's tracked test models to the
native V2 format. It is a capability checklist, not proof that every downstream
model or caller requirement is known. The tracked examples are test fixtures,
not a production-consumer inventory.

## Tracked capability coverage

| Capability in tracked models | Native V2 representation | Status and boundary |
|---|---|---|
| Exact single-move wording | `"moves": ["greet"]` | Covered by native compile, match, and generation tests. |
| Generalized answer arguments | `"moves": ["answer(temperature({value}))"]` | Captures one complete move value, including nested and quoted values. |
| Legacy predicate, validity, proposition-set, individual, propositional, and ICM patterns | Explicit move patterns with named `{name}` captures | Expressible as ordinary rules; function-name captures and complete nested argument captures are supported. The six legacy groups and their precedence do not exist in V2. |
| Context placeholders | `{context.city}` | Caller supplies one flat mapping of presentation-ready values. V2 does not merge fact collections or recursively lexicalize values. |
| Move-derived wording slots | `{move_content.value}` | Captured values are source content; rules or callers decide how that content is worded. |
| Pipe-separated wording strings, including optional silence | `"responses": [{"wording": "Hello!"}, {"silence": true}]` | Spoken and silent outcomes are explicit response options; wording equivalence remains an authoring responsibility. |
| Persona and voice selection | Keyed `personas` object and a rule's `persona` name | Covered for one persona per composed response. Conflicting explicit personas raise an error. |
| Combined multi-move wording | `"moves": ["ack", "ask"]` | Matches the complete ordered input list. V2 never applies a suffix rule while discarding a prefix. |
| Deliberate silence | `"responses": [{"silence": true}]` | Distinct from a missing rule or empty wording; can also be one choice among spoken responses in the same rule. |
| Arbitrary predicate with a quoted-string answer | An explicit rule such as `"moves": ["answer({predicate}(\"{text}\"))"]` | Predicate and decoded string content are captured; no implicit catch-all exists, so declare it after more specific rules. |

Representative source fixtures include `tala/nlg/test/nlg.json`,
`tala/nlg/test/nlg_data.json`, `tala/nlg/test/nlg_en.json`,
`tala/nlg/test/nlg_iod_sv.json`, and
`tala/utils/test/styrstall_buddy_generator.json`.

## Caller-owned differences

The following are intentional V2 boundary changes. Check them against a caller's
actual requirements before that caller adopts V2:

- Callers load/convert V1 model data into the native version-2 object before
  calling `compile_model`; V2 does not decode compressed payloads or import V1
  rule groups.
- Callers provide flat presentation context, including choosing precedence
  between former context sources and preparing any grammar/lexicalization values.
- Callers update suffix sequence rules to cover the complete intended move list
  or change the submitted move list. V2 does not suppress unmatched prefixes.
- Callers replace language-specific casing or other post-processing with
  authored responses or explicit move rules.
- Callers add explicit rules for behavior that previously came from implicit
  fallbacks, and handle unmatched moves and persona conflicts as V2 errors.
- Malformed V1 patterns must be corrected when authored as native move patterns;
  V2 rejects unbalanced delimiters instead of repairing or prefix-matching them.

## Caller adoption checks

Before a caller switches to V2, compare that caller's producer model and real
move/context inputs against this matrix. For each requirement, record a native
V2 model and moves, then verify the resulting `GeneratedUtterance`, including
move content, caller context, persona, response selection, and silence where
applicable. Include negative cases for unsupported moves, missing values,
malformed patterns, and incomplete move lists. Keep compatibility claims scoped
to the caller/model combinations actually verified; hand-authored tests and
synthetic fixtures alone do not establish caller compatibility.
