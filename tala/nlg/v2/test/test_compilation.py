import json

import pytest

from tala.nlg import v2


class TestNativeModelCompilation:
    def setup_method(self):
        self._compiled_model = None
        self._error = None

    def test_compiles_move_coverage_responses_and_personas(self):
        self.given_a_native_model({
            "version": 2,
            "personas": {
                "coach": {
                    "voice": "en-US-AriaNeural"
                }
            },
            "rules": [
                {
                    "id": "temperature-answer",
                    "moves": ["answer(temperature({value}))"],
                    "responses": [
                        {
                            "wording": "It is {move_content.value} in {context.city}."
                        },
                        {
                            "wording": "In {context.city}, it is {move_content.value}."
                        },
                    ],
                    "persona": "coach",
                },
                {
                    "id": "acknowledge-and-ask",
                    "moves": ["icm:acc*pos", "ask(?X.goal(X))"],
                    "responses": [{
                        "wording": "Yes. What would you like to do?"
                    }],
                },
            ],
        })
        self.when_compiling_the_model()
        self.then_native_rules_are_compiled_in_order()

    def test_compilation_detaches_and_freezes_model_data(self):
        self.given_a_native_model({
            "version": 2,
            "personas": {
                "coach": {}
            },
            "rules": [{
                "id": "hello",
                "moves": ["greet"],
                "responses": [{
                    "wording": "Hello!"
                }]
            }],
        })
        self.when_compiling_the_model()
        self.then_compiled_model_is_immutable()

    def test_rejects_a_legacy_model_without_native_version_and_rules(self):
        self.given_a_native_model({"greet": {"utterance": "Hello!"}})
        self.when_compiling_the_model()
        self.then_validation_reports_native_schema_requirements()

    def test_compiles_explicit_move_content_and_context_fields(self):
        self.given_a_native_model({
            "version": 2,
            "rules": [{
                "id": "temperature",
                "moves": ["answer(temp({value}))"],
                "responses": [{
                    "wording": "{move_content.value} in {context.city}"
                }],
            }],
        })
        self.when_compiling_the_model()
        self.then_wording_namespaces_are_explicit()

    def test_rejects_unbalanced_move_patterns(self):
        self.given_a_native_model({
            "version": 2,
            "rules": [{
                "id": "bad-pattern",
                "moves": ["answer(city({city})"],
                "responses": [{
                    "wording": "Hello"
                }]
            }],
        })
        self.when_compiling_the_model()
        self.then_validation_reports_unbalanced_move()

    def test_rejects_unqualified_response_wording_fields(self):
        self.given_a_native_model({
            "version": 2,
            "rules": [{
                "id": "bad-wording",
                "moves": ["greet"],
                "responses": [{
                    "wording": "Hello {name}"
                }]
            }],
        })
        self.when_compiling_the_model()
        self.then_validation_reports_wording_namespace()

    def test_rejects_wording_that_uses_uncaptured_move_content(self):
        self.given_a_native_model({
            "version": 2,
            "rules": [{
                "id": "missing-capture",
                "moves": ["greet"],
                "responses": [{
                    "wording": "Hello {move_content.name}"
                }],
            }],
        })
        self.when_compiling_the_model()
        self.then_validation_reports_missing_move_content()

    def test_compiles_explicit_silence_response(self):
        self.given_a_native_model({
            "version": 2,
            "rules": [{
                "id": "silent",
                "moves": ["no-output"],
                "responses": [{
                    "silence": True
                }]
            }],
        })
        self.when_compiling_the_model()
        self.then_rule_is_explicitly_silent()

    def test_compiles_wording_and_silence_as_alternative_responses(self):
        self.given_a_native_model({
            "version": 2,
            "rules": [{
                "id": "optional-acknowledgment",
                "moves": ["ack"],
                "responses": [{
                    "wording": "Okay."
                }, {
                    "silence": True
                }],
            }],
        })
        self.when_compiling_the_model()
        self.then_wording_and_silence_are_distinct_responses()

    def test_rejects_a_response_that_is_both_wording_and_silence(self):
        self.given_a_native_model({
            "version": 2,
            "rules": [{
                "id": "contradictory-response",
                "moves": ["ack"],
                "responses": [{
                    "wording": "Okay.",
                    "silence": True
                }],
            }],
        })
        self.when_compiling_the_model()
        self.then_validation_reports_ambiguous_response()

    def given_a_native_model(self, model_data):
        self._model_data = model_data
        self._original_data = json.loads(json.dumps(model_data))

    def when_compiling_the_model(self):
        try:
            self._compiled_model = v2.compile_model(self._model_data)
        except v2.NLGModelValidationError as error:
            self._error = error

    def then_native_rules_are_compiled_in_order(self):
        assert self._error is None
        assert [rule.id for rule in self._compiled_model.rules] == ["temperature-answer", "acknowledge-and-ask"]
        assert self._compiled_model.rules[0].responses[
            1].wording.text == "In {context.city}, it is {move_content.value}."
        assert self._compiled_model.personas["coach"].voice == "en-US-AriaNeural"

    def then_compiled_model_is_immutable(self):
        assert self._error is None
        assert self._model_data == self._original_data
        assert self._compiled_model.rules[0].id == "hello"
        with pytest.raises(AttributeError):
            self._compiled_model.rules.append(self._compiled_model.rules[0])
        with pytest.raises(TypeError):
            self._compiled_model.personas["coach"] = self._compiled_model.personas["coach"]

    def then_validation_reports_native_schema_requirements(self):
        assert self._compiled_model is None
        assert self._error is not None
        assert any("model.version must be 2" in diagnostic for diagnostic in self._error.diagnostics)
        assert any("model.rules must be an array" in diagnostic for diagnostic in self._error.diagnostics)
        assert any("unsupported key 'greet'" in diagnostic for diagnostic in self._error.diagnostics)

    def then_wording_namespaces_are_explicit(self):
        assert self._error is None
        wording = self._compiled_model.rules[0].responses[0].wording
        assert [(part.namespace, part.name) for part in wording.parts if part.namespace is not None] == [
            ("move_content", "value"),
            ("context", "city"),
        ]

    def then_validation_reports_unbalanced_move(self):
        assert self._compiled_model is None
        assert self._error is not None
        assert any("unclosed move delimiters" in diagnostic for diagnostic in self._error.diagnostics)

    def then_validation_reports_wording_namespace(self):
        assert self._compiled_model is None
        assert self._error is not None
        assert any("move_content.name or context.name" in diagnostic for diagnostic in self._error.diagnostics)

    def then_validation_reports_missing_move_content(self):
        assert self._compiled_model is None
        assert self._error is not None
        assert any("uncaptured move content 'name'" in diagnostic for diagnostic in self._error.diagnostics)

    def then_rule_is_explicitly_silent(self):
        assert self._error is None
        assert self._compiled_model.rules[0].responses[0].silent
        assert self._compiled_model.rules[0].responses[0].wording is None

    def then_wording_and_silence_are_distinct_responses(self):
        assert self._error is None
        responses = self._compiled_model.rules[0].responses
        assert responses[0].wording.text == "Okay."
        assert not responses[0].silent
        assert responses[1].wording is None
        assert responses[1].silent

    def then_validation_reports_ambiguous_response(self):
        assert self._compiled_model is None
        assert self._error is not None
        assert any("exactly one wording or an explicit silence" in diagnostic for diagnostic in self._error.diagnostics)
