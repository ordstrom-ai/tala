# NLG V2

`tala.nlg.v2` is an additive, opt-in API. The existing `tala.nlg.nlg` interface
and its runtime behavior are unchanged. V2 accepts only its native model format;
it does not import, infer, or fall back to V1 model data.

## Native model

```python
from tala.nlg import v2

model = v2.compile_model({
    "version": 2,
    "personas": {"coach": {"voice": "en-US-AriaNeural"}},
    "rules": [
        {
            "id": "temperature-answer",
            "moves": ["answer(temperature({value}))"],
            "responses": [
                {"wording": "It is {move_content.value} degrees in {context.city}."},
                {"wording": "In {context.city}, it is {move_content.value} degrees."},
                {"silence": True},
            ],
            "persona": "coach",
        },
        {
            "id": "acknowledge-and-ask",
            "moves": ["icm:acc*pos", "ask(?X.goal(X))"],
            "responses": [{"wording": "Yes. What would you like to do?"}],
            "persona": "coach",
        },
    ],
})

result = v2.generate(
    ["answer(temperature(21))"],
    {"city": "Paris"},
    model,
    response_selector=lambda response_options: 0,
)
```

The root object requires `version: 2` and an ordered `rules` array. Each rule has
a unique `id`, an ordered non-empty `moves` array, and a non-empty `responses`
array. One move pattern covers an individual move; multiple patterns cover the
complete ordered move list. V2 checks complete-list rules first, then realizes
each move individually if no complete-list rule matches. It never matches only
a suffix or silently drops preceding moves.

Each response is exactly one of:

- `{"wording": "..."}` — one possible wording for the covered moves.
- `{"silence": true}` — a deliberate no-speech response.

The response list expresses possible outcomes, such as several wordings with
occasional silence. It is not concatenated text. Rule declaration order resolves
overlapping rules; response selection chooses among a rule's responses. The
selector receives a tuple of response-option records and returns an index. The
default chooser does not use Python's global random state.

Move-pattern placeholders such as `{value}` capture a complete semantic value,
including nested arguments, or a predicate identifier. Placeholders inside
quoted values capture decoded string content. Response wording fields name their
source: `{move_content.value}` is captured move content, while
`{context.city}` is caller-provided context. Different wordings are not checked
for semantic equivalence by the runtime.

`generate` returns a typed `GeneratedUtterance` with `text`, `persona`, and
`silent` fields. `generate_responses` enumerates a rule's responses for one move,
including explicit silence options, without forming Cartesian combinations.

## Caller boundary

V2 context is one flat mapping of simple names to scalar presentation values.
Callers prepare those values; V2 does not merge legacy fact collections or
choose source precedence. `compile_model` accepts a Python mapping, typically a
JSON object loaded by the caller. It does not decode compressed or legacy model
payloads.

Unsupported model shapes, missing context values, unmatched moves, and
incompatible personas raise documented V2 exceptions rather than silently
falling back to V1. V2 is not automatically selected by existing clients;
consumers update their model data and call sites, validate the new model, and
opt in explicitly. The current V1 interface remains available for callers that
have not migrated. See the [expressivity audit](nlg-v2-expressivity.md) for the
tracked capability matrix and remaining release checks.
