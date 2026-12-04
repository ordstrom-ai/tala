import pytest

from tala.nlg import v2


class TestNativeMoveMatching:
    def setup_method(self):
        self._match = None
        self._error = None

    def test_first_declared_rule_wins_when_move_patterns_overlap(self):
        self.given_a_model_with_rules([
            {
                "id": "capture-city",
                "moves": ["answer(city({value}))"],
                "responses": [{
                    "silence": True
                }]
            },
            {
                "id": "exact-city",
                "moves": ["answer(city(Paris))"],
                "responses": [{
                    "silence": True
                }]
            },
        ])
        self.given_a_move("answer(city(Paris))")
        self.when_matching_one_move()
        self.then_rule_and_move_content_are("capture-city", "value", "Paris")

    def test_move_content_captures_nested_move_values(self):
        self.given_a_model_with_rules([{
            "id": "capture",
            "moves": ["answer(city({value}))"],
            "responses": [{
                "silence": True
            }],
        }])
        self.given_a_move("answer(city(location(Paris)))")
        self.when_matching_one_move()
        self.then_rule_and_move_content_are("capture", "value", "location(Paris)")

    def test_argument_capture_respects_nested_commas(self):
        self.given_a_model_with_rules([{
            "id": "pair-values",
            "moves": ["pair({first},{second})"],
            "responses": [{
                "silence": True
            }],
        }])
        self.given_a_move("pair(nested(a,b),tail)")
        self.when_matching_one_move()
        self.then_two_move_content_values_are("first", "nested(a,b)", "second", "tail")

    def test_argument_capture_keeps_commas_inside_quoted_values(self):
        self.given_a_model_with_rules([{
            "id": "pair-values",
            "moves": ["pair({first},{second})"],
            "responses": [{
                "silence": True
            }],
        }])
        self.given_a_move('pair("New York, NY",tail)')
        self.when_matching_one_move()
        self.then_two_move_content_values_are("first", "New York, NY", "second", "tail")

    def test_move_content_can_capture_a_quoted_value(self):
        self.given_a_model_with_rules([{
            "id": "capture-name",
            "moves": ['answer(name("{value}"))'],
            "responses": [{
                "silence": True
            }],
        }])
        self.given_a_move('answer(name("Alice"))')
        self.when_matching_one_move()
        self.then_rule_and_move_content_are("capture-name", "value", "Alice")

    def test_rule_can_capture_any_predicate_name_and_its_quoted_string_value(self):
        self.given_a_model_with_rules([{
            "id": "echo-answer",
            "moves": ['answer({predicate}("{text}"))'],
            "responses": [{
                "wording": "{move_content.predicate}: {move_content.text}"
            }],
        }])
        self.given_a_move('answer(user_name("Fred"))')
        self.when_matching_one_move()
        self.then_move_content_values_are("predicate", "user_name", "text", "Fred")

    def test_move_content_can_capture_a_predicate_name_and_validity_value(self):
        self.given_a_model_with_rules([{
            "id": "validity-feedback",
            "moves": ["confirm({predicate}(item),{validity})"],
            "responses": [{
                "silence": True
            }],
        }])
        self.given_a_move("confirm(city(item),known)")
        self.when_matching_one_move()
        self.then_move_content_values_are("predicate", "city", "validity", "known")

    def test_move_content_can_capture_a_complete_nested_proposition_set(self):
        self.given_a_model_with_rules([{
            "id": "rejected-proposition-set",
            "moves": ["reject({propositions},invalid)"],
            "responses": [{
                "silence": True
            }],
        }])
        self.given_a_move("reject(set([selected_task(item)]),invalid)")
        self.when_matching_one_move()
        self.then_rule_and_move_content_are("rejected-proposition-set", "propositions", "set([selected_task(item)])")

    def test_question_content_can_be_named_after_the_question_marker(self):
        self.given_a_model_with_rules([{
            "id": "question-content",
            "moves": ["ask(?{question})"],
            "responses": [{
                "wording": "{move_content.question}"
            }],
        }])
        self.given_a_move("ask(?X.goal(X))")
        self.when_matching_one_move()
        self.then_rule_and_move_content_are("question-content", "question", "X.goal(X)")

    def test_icm_proposition_content_can_be_named_after_the_polarity_marker(self):
        self.given_a_model_with_rules([{
            "id": "understanding-content",
            "moves": ["icm:und*pos:USR*{proposition}"],
            "responses": [{
                "wording": "{move_content.proposition}"
            }],
        }])
        self.given_a_move("icm:und*pos:USR*goal(value)")
        self.when_matching_one_move()
        self.then_rule_and_move_content_are("understanding-content", "proposition", "goal(value)")

    def test_icm_content_can_capture_a_quoted_utterance(self):
        self.given_a_model_with_rules([{
            "id": "heard-utterance",
            "moves": ['icm:per*pos:"{utterance}"'],
            "responses": [{
                "wording": "I heard {move_content.utterance}."
            }],
        }])
        self.given_a_move('icm:per*pos:"hello there"')
        self.when_matching_one_move()
        self.then_rule_and_move_content_are("heard-utterance", "utterance", "hello there")

    def test_quoted_move_content_decodes_escaped_quotes(self):
        self.given_a_model_with_rules([{
            "id": "capture-quote",
            "moves": ['answer(name("{value}"))'],
            "responses": [{
                "silence": True
            }],
        }])
        self.given_a_move('answer(name("He said \\\"hello\\\""))')
        self.when_matching_one_move()
        self.then_rule_and_move_content_are("capture-quote", "value", 'He said "hello"')

    def test_quoted_move_content_preserves_newlines_and_empty_strings(self):
        self.given_a_model_with_rules([{
            "id": "capture-text",
            "moves": ['answer(text("{value}"))'],
            "responses": [{
                "silence": True
            }],
        }])
        self.given_a_move('answer(text("line one\nline two"))')
        self.when_matching_one_move()
        self.then_rule_and_move_content_are("capture-text", "value", "line one\nline two")

        self.given_a_move('answer(text(""))')
        self.when_matching_one_move()
        self.then_rule_and_move_content_are("capture-text", "value", "")

    def test_rule_match_requires_the_complete_move(self):
        self.given_a_model_with_rules([{"id": "greet", "moves": ["greet"], "responses": [{"silence": True}]}])
        self.given_a_move("greet(unexpected)")
        self.when_matching_one_move()
        self.then_no_rule_matches()

    def test_move_match_content_is_immutable(self):
        self.given_a_model_with_rules([{
            "id": "capture",
            "moves": ["answer(city({value}))"],
            "responses": [{
                "silence": True
            }],
        }])
        self.given_a_move("answer(city(Paris))")
        self.when_matching_one_move()
        self.then_move_content_cannot_be_changed()

    def test_complete_move_list_matches_one_declared_rule(self):
        self.given_a_model_with_rules([{
            "id": "acknowledge-and-ask",
            "moves": ["ack", "ask({goal})"],
            "responses": [{
                "silence": True
            }],
        }])
        self.given_moves(["ack", "ask(destination)"])
        self.when_matching_all_moves()
        self.then_rule_and_move_content_are("acknowledge-and-ask", "goal", "destination")

    def test_complete_move_list_does_not_ignore_an_extra_prefix(self):
        self.given_a_model_with_rules([{
            "id": "acknowledge-and-ask",
            "moves": ["ack", "ask"],
            "responses": [{
                "silence": True
            }],
        }])
        self.given_moves(["prefix", "ack", "ask"])
        self.when_matching_all_moves()
        self.then_no_rule_matches()

    def test_captured_move_content_must_agree_across_covered_moves(self):
        self.given_a_model_with_rules([{
            "id": "same-city-twice",
            "moves": ["ask({city})", "confirm({city})"],
            "responses": [{
                "silence": True
            }],
        }])
        self.given_moves(["ask(Paris)", "confirm(London)"])
        self.when_matching_all_moves()
        self.then_no_rule_matches()

    @pytest.mark.parametrize("invalid_move", ["", None, 1])
    def test_invalid_move_values_are_rejected(self, invalid_move):
        self.given_a_model_with_rules([])
        self.given_a_move(invalid_move)
        self.when_matching_one_move()
        self.then_move_validation_fails()

    def given_a_model_with_rules(self, rules):
        self._model = v2.compile_model({"version": 2, "rules": rules})

    def given_a_move(self, move):
        self._move = move

    def given_moves(self, moves):
        self._moves = moves

    def when_matching_one_move(self):
        try:
            self._match = v2.match_move(self._move, self._model)
        except v2.NLGMoveValidationError as error:
            self._error = error

    def when_matching_all_moves(self):
        try:
            self._match = v2.match_moves(self._moves, self._model)
        except v2.NLGMoveValidationError as error:
            self._error = error

    def then_rule_and_move_content_are(self, rule_id, name, value):
        assert self._error is None
        assert self._match.rule.id == rule_id
        assert self._match.move_content[name] == value

    def then_two_move_content_values_are(self, first_name, first_value, second_name, second_value):
        assert self._error is None
        assert self._match.move_content[first_name] == first_value
        assert self._match.move_content[second_name] == second_value

    def then_move_content_values_are(self, first_name, first_value, second_name, second_value):
        assert self._error is None
        assert self._match.move_content[first_name] == first_value
        assert self._match.move_content[second_name] == second_value

    def then_no_rule_matches(self):
        assert self._error is None
        assert self._match is None

    def then_move_content_cannot_be_changed(self):
        assert self._error is None
        with pytest.raises(TypeError):
            self._match.move_content["value"] = "London"

    def then_move_validation_fails(self):
        assert self._match is None
        assert self._error is not None
        assert self._error.__class__ is v2.NLGMoveValidationError
