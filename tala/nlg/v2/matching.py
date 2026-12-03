import ast
from collections.abc import Iterable
import json

from tala.nlg.v2.errors import NLGMoveValidationError
from tala.nlg.v2.models import CompiledNLGModel, MovePattern, RuleMatch
from tala.nlg.v2.moves import normalize_moves


def match_move(move: str, model: CompiledNLGModel) -> RuleMatch | None:
    """Return the first declared one-move rule that matches the complete move."""
    normalized_move = normalize_moves((move, ))[0]
    return _match_single_move(normalized_move, model, 0)


def match_moves(moves: Iterable[str], model: CompiledNLGModel) -> RuleMatch | None:
    """Match one rule against the complete ordered move list."""
    normalized_moves = normalize_moves(moves)
    for rule in model.rules:
        if len(rule.moves) != len(normalized_moves):
            continue
        move_content = _match_move_list(rule.moves, normalized_moves)
        if move_content is not None:
            return RuleMatch(rule=rule, move_content=move_content, move_indices=tuple(range(len(normalized_moves))))
    return None


def _match_single_move(move, model, move_index):
    for rule in model.rules:
        if len(rule.moves) != 1:
            continue
        move_content = _match_move_pattern(rule.moves[0], move)
        if move_content is not None:
            return RuleMatch(rule=rule, move_content=move_content, move_indices=(move_index, ))
    return None


def _match_move_list(move_patterns, moves):
    move_content = {}
    for move_pattern, move in zip(move_patterns, moves):
        captured_content = _match_move_pattern(move_pattern, move)
        if captured_content is None:
            return None
        move_content = _merge_move_content(move_content, captured_content)
        if move_content is None:
            return None
    return move_content


def _match_move_pattern(pattern: MovePattern, move: str):
    scanner = _MoveScanner(move)
    move_content = {}
    for part_index, part in enumerate(pattern.parts):
        if part.move_content_name is None:
            if not scanner.consume_literal(part.literal or ""):
                return None
            continue

        following_literal = _following_literal(pattern.parts, part_index)
        captured, value = scanner.capture_move_content(part.capture_mode, following_literal)
        if not captured:
            return None
        merged_content = _merge_move_content(move_content, {part.move_content_name: value})
        if merged_content is None:
            return None
        move_content = merged_content

    if not scanner.finish():
        return None
    return move_content


def _following_literal(pattern_parts, part_index):
    next_part_index = part_index + 1
    if next_part_index == len(pattern_parts):
        return ""
    following_part = pattern_parts[next_part_index]
    if following_part.move_content_name is not None:
        return ""
    return following_part.literal or ""


def _merge_move_content(existing_content, captured_content):
    merged_content = dict(existing_content)
    for name, value in captured_content.items():
        previous_value = merged_content.get(name)
        if previous_value is not None and previous_value != value:
            return None
        merged_content[name] = value
    return merged_content


class _MoveScanner:
    def __init__(self, source):
        self._source = source
        self._index = 0
        self._delimiters = []
        self._quote = None
        self._escaped = False

    def consume_literal(self, literal):
        if not self._source.startswith(literal, self._index):
            return False
        for character in literal:
            if not self._advance(character):
                return False
            self._index += 1
        return True

    def capture_move_content(self, capture_mode, following_literal):
        if capture_mode == "string":
            return self._capture_quoted_content(following_literal)
        if self._quote is not None:
            return False, None
        if capture_mode == "identifier":
            return self._capture_identifier()
        return self._capture_move_value()

    def finish(self):
        return self._index == len(self._source) and self._quote is None and not self._delimiters

    def _capture_quoted_content(self, following_literal):
        if self._quote is None or not following_literal:
            return False, None
        start = self._index
        while self._index < len(self._source):
            if not self._escaped and self._source.startswith(following_literal, self._index):
                raw_content = self._source[start:self._index]
                return True, _decode_quoted_content(raw_content, self._quote)
            if not self._advance(self._source[self._index]):
                return False, None
            self._index += 1
        return False, None

    def _capture_move_value(self):
        delimiter_depth = len(self._delimiters)
        start = self._index
        reached_boundary = False
        while self._index < len(self._source):
            character = self._source[self._index]
            if self._quote is None and len(self._delimiters) == delimiter_depth and character in ",)]":
                reached_boundary = True
                break
            if not self._advance(character):
                return False, None
            self._index += 1

        end = self._index
        if reached_boundary:
            while end > start and self._source[end - 1].isspace():
                end -= 1
            self._index = end
        if len(self._delimiters) != delimiter_depth or self._quote is not None:
            return False, None

        raw_value = self._source[start:end].strip()
        if not raw_value:
            return False, None
        return True, _decode_complete_string_value(raw_value)

    def _capture_identifier(self):
        start = self._index
        while self._index < len(self._source):
            character = self._source[self._index]
            if not (character.isalnum() or character == "_"):
                break
            self._index += 1
        if self._index == start:
            return False, None
        return True, self._source[start:self._index]

    def _advance(self, character):
        if self._quote is not None:
            if self._escaped:
                self._escaped = False
            elif character == "\\":
                self._escaped = True
            elif character == self._quote:
                self._quote = None
            return True

        if character in ('"', "'"):
            self._quote = character
        elif character in "([":
            self._delimiters.append(character)
        elif character in ")]":
            expected_opening = "(" if character == ")" else "["
            if not self._delimiters or self._delimiters[-1] != expected_opening:
                return False
            self._delimiters.pop()
        return True


def _decode_complete_string_value(value):
    if len(value) < 2 or value[0] not in ('"', "'") or value[-1] != value[0]:
        return value
    return _decode_quoted_content(value[1:-1], value[0])


def _decode_quoted_content(content, quote):
    try:
        if quote == '"':
            return json.JSONDecoder(strict=False).decode(f'"{content}"')
        return ast.literal_eval(f"'{content}'")
    except (SyntaxError, ValueError, json.JSONDecodeError) as exception:
        raise NLGMoveValidationError(f"move contains an invalid quoted value: {exception}") from exception
