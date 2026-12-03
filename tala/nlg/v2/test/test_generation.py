import random

from tala.nlg import v2


class TestNativeGeneration:
    def setup_method(self):
        self._result = None
        self._error = None

    def test_realizes_move_content_and_caller_context(self):
        self.given_a_temperature_model()
        self.given_context({"city": "Paris"})
        self.given_moves(["answer(temperature(21))"])
        self.when_generating_with_first_response()
        self.then_text_and_persona_are("The temperature is 21 in Paris.", "coach", "coach-voice")

    def test_realizes_escaped_quoted_move_content(self):
        self.given_a_model_with_rules([{
            "id": "repeat-user-text",
            "moves": ['say("{text}")'],
            "responses": [{
                "wording": "You said {move_content.text}."
            }]
        }])
        self.given_empty_context()
        self.given_moves(['say("He said \\\"hello\\\"")'])
        self.when_generating_with_first_response()
        self.then_text_is('You said He said "hello".')

    def test_composes_individual_move_rules_without_dropping_any_move(self):
        self.given_a_model_with_rules([
            {
                "id": "prefix",
                "moves": ["prefix"],
                "responses": [{
                    "wording": "First."
                }]
            },
            {
                "id": "ack",
                "moves": ["ack"],
                "responses": [{
                    "wording": "Acknowledged."
                }]
            },
            {
                "id": "ask",
                "moves": ["ask"],
                "responses": [{
                    "wording": "What next?"
                }]
            },
            {
                "id": "ack-ask",
                "moves": ["ack", "ask"],
                "responses": [{
                    "wording": "Sequence wording."
                }]
            },
        ])
        self.given_empty_context()
        self.given_moves(["prefix", "ack", "ask"])
        self.when_generating_with_first_response()
        self.then_text_is("First. Acknowledged. What next?")

    def test_complete_move_list_rule_is_realized_together(self):
        self.given_a_model_with_rules([
            {
                "id": "ack",
                "moves": ["ack"],
                "responses": [{
                    "wording": "Acknowledged."
                }]
            },
            {
                "id": "ask",
                "moves": ["ask"],
                "responses": [{
                    "wording": "Question."
                }]
            },
            {
                "id": "ack-ask",
                "moves": ["ack", "ask"],
                "responses": [{
                    "wording": "Combined wording."
                }]
            },
        ])
        self.given_empty_context()
        self.given_moves(["ack", "ask"])
        self.when_generating_with_first_response()
        self.then_text_is("Combined wording.")

    def test_enumerates_response_options_without_cartesian_expansion(self):
        self.given_a_model_with_rules([{
            "id": "greeting",
            "moves": ["greet"],
            "responses": [{
                "wording": "Hello!"
            }, {
                "wording": "Hi!"
            }],
        }])
        self.given_empty_context()
        self.given_moves(["greet"])
        self.when_generating_all_responses()
        self.then_responses_are([("Hello!", False), ("Hi!", False)])

    def test_one_rule_can_offer_wording_or_silence(self):
        self.given_a_model_with_rules([{
            "id": "optional-acknowledgment",
            "moves": ["ack"],
            "responses": [{
                "wording": "Okay."
            }, {
                "silence": True
            }],
        }])
        self.given_empty_context()
        self.given_moves(["ack"])
        self.when_generating_with_silent_response()
        self.then_result_is_silent()

    def test_response_enumeration_includes_explicit_silence(self):
        self.given_a_model_with_rules([{
            "id": "optional-acknowledgment",
            "moves": ["ack"],
            "responses": [{
                "wording": "Okay."
            }, {
                "silence": True
            }],
        }])
        self.given_empty_context()
        self.given_moves(["ack"])
        self.when_generating_all_responses()
        self.then_responses_are([("Okay.", False), ("", True)])

    def test_requires_flat_caller_context_not_legacy_fact_collections(self):
        self.given_a_temperature_model()
        self.given_context({"facts": {"city": "Paris"}})
        self.given_moves(["answer(temperature(21))"])
        self.when_generating_with_first_response()
        self.then_context_resolution_fails("city")

    def test_preserves_falsey_caller_context_values(self):
        self.given_a_model_with_rules([{
            "id": "count",
            "moves": ["count"],
            "responses": [{
                "wording": "Count: {context.count}"
            }],
        }])
        self.given_context({"count": 0})
        self.given_moves(["count"])
        self.when_generating_with_first_response()
        self.then_text_is("Count: 0")

    def test_explicit_silence_is_distinct_from_empty_generated_speech(self):
        self.given_a_model_with_rules([{"id": "silent", "moves": ["wait"], "responses": [{"silence": True}]}])
        self.given_empty_context()
        self.given_moves(["wait"])
        self.when_generating_with_first_response()
        self.then_result_is_silent()

    def test_conflicting_personas_cannot_be_composed_into_one_utterance(self):
        self.given_a_model_with_persona_rules()
        self.given_empty_context()
        self.given_moves(["say-a", "say-b"])
        self.when_generating_with_first_response()
        self.then_composition_fails()

    def test_unmatched_move_fails_without_returning_partial_text(self):
        self.given_a_model_with_rules([{"id": "greet", "moves": ["greet"], "responses": [{"wording": "Hello!"}]}])
        self.given_empty_context()
        self.given_moves(["greet", "unknown"])
        self.when_generating_with_first_response()
        self.then_no_rule_matches()

    def test_response_selection_does_not_mutate_global_random_state(self):
        self.given_a_model_with_rules([{
            "id": "greeting",
            "moves": ["greet"],
            "responses": [{
                "wording": "Hello!"
            }, {
                "wording": "Hi!"
            }],
        }])
        self.given_empty_context()
        self.given_moves(["greet"])
        self.given_global_random_state()
        self.when_generating_with_default_selection()
        self.then_global_random_state_is_unchanged()

    def test_response_selector_must_return_a_valid_index(self):
        self.given_a_model_with_rules([{
            "id": "greeting",
            "moves": ["greet"],
            "responses": [{
                "wording": "Hello!"
            }, {
                "wording": "Hi!"
            }],
        }])
        self.given_empty_context()
        self.given_moves(["greet"])
        self.when_generating_with_invalid_selector()
        self.then_generation_fails()

    def given_a_temperature_model(self):
        self.given_a_model_with_rules([{
            "id": "temperature",
            "moves": ["answer(temperature({value}))"],
            "responses": [{
                "wording": "The temperature is {move_content.value} in {context.city}."
            }],
            "persona": "coach",
        }],
                                      personas={"coach": {
                                          "voice": "coach-voice"
                                      }})

    def given_a_model_with_persona_rules(self):
        self.given_a_model_with_rules([
            {
                "id": "say-a",
                "moves": ["say-a"],
                "responses": [{
                    "wording": "A"
                }],
                "persona": "a"
            },
            {
                "id": "say-b",
                "moves": ["say-b"],
                "responses": [{
                    "wording": "B"
                }],
                "persona": "b"
            },
        ],
                                      personas={
                                          "a": {},
                                          "b": {}
                                      })

    def given_a_model_with_rules(self, rules, personas=None):
        self._model = v2.compile_model({"version": 2, "personas": personas or {}, "rules": rules})

    def given_context(self, context):
        self._context = context

    def given_empty_context(self):
        self.given_context({})

    def given_moves(self, moves):
        self._moves = moves

    def given_global_random_state(self):
        self._random_state = random.getstate()

    def when_generating_with_first_response(self):
        self._when_generating(lambda responses: 0)

    def when_generating_with_silent_response(self):
        self._when_generating(lambda responses: 1)

    def when_generating_with_default_selection(self):
        self._when_generating(None)

    def when_generating_with_invalid_selector(self):
        self._when_generating(lambda responses: len(responses))

    def when_generating_all_responses(self):
        try:
            self._result = v2.generate_responses(self._moves, self._context, self._model)
        except v2.NLGGenerationError as error:
            self._error = error

    def _when_generating(self, response_selector):
        try:
            self._result = v2.generate(self._moves, self._context, self._model, response_selector=response_selector)
        except v2.NLGGenerationError as error:
            self._error = error

    def then_text_and_persona_are(self, expected_text, expected_persona, expected_voice):
        assert self._error is None
        assert self._result.text == expected_text
        assert self._result.persona.name == expected_persona
        assert self._result.persona.voice == expected_voice

    def then_text_is(self, expected_text):
        assert self._error is None
        assert self._result.text == expected_text

    def then_responses_are(self, expected_responses):
        assert self._error is None
        assert tuple((response.text, response.silent) for response in self._result) == tuple(expected_responses)

    def then_context_resolution_fails(self, name):
        assert self._result is None
        assert self._error.__class__ is v2.NLGContextResolutionError
        assert name in str(self._error)

    def then_result_is_silent(self):
        assert self._error is None
        assert self._result.text == ""
        assert self._result.persona is None
        assert self._result.silent

    def then_composition_fails(self):
        assert self._result is None
        assert self._error.__class__ is v2.NLGCompositionError

    def then_no_rule_matches(self):
        assert self._result is None
        assert self._error.__class__ is v2.NLGNoRuleMatchedError

    def then_global_random_state_is_unchanged(self):
        assert self._error is None
        assert random.getstate() == self._random_state

    def then_generation_fails(self):
        assert self._result is None
        assert self._error.__class__ is v2.NLGCompositionError
