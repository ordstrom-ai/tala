from string import Formatter

from tala.nlg.v2.errors import NLGModelValidationError
from tala.nlg.v2.models import (
    CompiledNLGModel,
    MovePattern,
    MovePatternPart,
    NLGRule,
    Persona,
    ResponseOption,
    Wording,
    WordingPart,
)

MODEL_VERSION = 2
MODEL_KEYS = frozenset({"version", "personas", "rules"})
PERSONA_KEYS = frozenset({"voice"})
RULE_KEYS = frozenset({"id", "moves", "responses", "persona"})


def compile_model(model_data: object) -> CompiledNLGModel:
    """Validate a native V2 model and compile its ordered rules and responses."""
    diagnostics = []
    model_items = _mapping_items(model_data, "model", diagnostics)
    if model_items is None:
        raise NLGModelValidationError(diagnostics)

    model = dict(model_items)
    _report_unknown_keys(model, MODEL_KEYS, "model", diagnostics)
    _validate_version(model, diagnostics)
    personas = _compile_personas(model.get("personas", {}), diagnostics)
    rules = _compile_rules(model.get("rules"), diagnostics)
    _validate_persona_references(rules, personas, diagnostics)

    if diagnostics:
        raise NLGModelValidationError(diagnostics)
    return CompiledNLGModel(MODEL_VERSION, tuple(rules), personas)


def _validate_version(model, diagnostics):
    version = model.get("version")
    if version.__class__ is not int or version != MODEL_VERSION:
        diagnostics.append(f"model.version must be {MODEL_VERSION}")


def _compile_personas(persona_data, diagnostics):
    persona_items = _mapping_items(persona_data, "model.personas", diagnostics)
    if persona_items is None:
        return {}

    personas = {}
    for name, definition in persona_items:
        source_path = f"model.personas.{name}"
        if not _is_nonempty_text(name):
            diagnostics.append(f"{source_path} name must be a non-empty string")
            continue
        persona_items = _mapping_items(definition, source_path, diagnostics)
        if persona_items is None:
            continue
        persona_data = dict(persona_items)
        _report_unknown_keys(persona_data, PERSONA_KEYS, source_path, diagnostics)
        voice = persona_data.get("voice")
        if voice is not None and not _is_text(voice):
            diagnostics.append(f"{source_path}.voice must be a string or null")
            continue
        personas[name] = Persona(name=name, voice=voice)
    return personas


def _compile_rules(rule_data, diagnostics):
    if rule_data is None or rule_data.__class__ is not list:
        diagnostics.append("model.rules must be an array")
        return []

    rules = []
    rule_ids = set()
    for index, raw_rule in enumerate(rule_data):
        source_path = f"model.rules[{index}]"
        rule = _compile_rule(raw_rule, source_path, diagnostics)
        if rule is None:
            continue
        if rule.id in rule_ids:
            diagnostics.append(f"{source_path}.id {rule.id!r} is duplicated")
            continue
        rule_ids.add(rule.id)
        rules.append(rule)
    return rules


def _compile_rule(raw_rule, source_path, diagnostics):
    rule_items = _mapping_items(raw_rule, source_path, diagnostics)
    if rule_items is None:
        return None
    rule_data = dict(rule_items)
    _report_unknown_keys(rule_data, RULE_KEYS, source_path, diagnostics)

    rule_id = rule_data.get("id")
    if not _is_nonempty_text(rule_id):
        diagnostics.append(f"{source_path}.id must be a non-empty string")
        return None

    moves = _compile_moves(rule_data.get("moves"), f"{source_path}.moves", diagnostics)
    if moves is None:
        return None

    persona = rule_data.get("persona")
    if persona is not None and not _is_nonempty_text(persona):
        diagnostics.append(f"{source_path}.persona must be a non-empty string or null")
        return None

    responses = _compile_responses(rule_data.get("responses"), f"{source_path}.responses", diagnostics)
    if responses is None:
        return None
    _validate_move_content_references(rule_id, moves, responses, diagnostics)

    return NLGRule(id=rule_id, moves=moves, responses=responses, persona=persona)


def _compile_moves(move_data, source_path, diagnostics):
    if move_data is None or move_data.__class__ is not list or not move_data:
        diagnostics.append(f"{source_path} must be a non-empty array of move patterns")
        return None
    compiled_moves = []
    for index, source in enumerate(move_data):
        pattern = _compile_move_pattern(source, f"{source_path}[{index}]", diagnostics)
        if pattern is not None:
            compiled_moves.append(pattern)
    if len(compiled_moves) != len(move_data):
        return None
    return tuple(compiled_moves)


def _compile_move_pattern(source, source_path, diagnostics):
    if not _is_nonempty_text(source):
        diagnostics.append(f"{source_path} must be a non-empty move pattern string")
        return None

    structure = _MoveStructure()
    parts = []
    previous_part_was_move_content = False
    try:
        parsed_pattern = tuple(Formatter().parse(source))
    except ValueError as exception:
        diagnostics.append(f"{source_path} has invalid move-content formatting: {exception}")
        return None

    for part_index, (literal, field_name, format_spec, conversion) in enumerate(parsed_pattern):
        structure_error = structure.consume(literal)
        if structure_error is not None:
            diagnostics.append(f"{source_path} {structure_error}")
            return None
        if literal:
            parts.append(MovePatternPart(literal=literal))
            previous_part_was_move_content = False
        if field_name is None:
            continue
        if not field_name.isidentifier() or format_spec or conversion:
            diagnostics.append(f"{source_path} move-content name {field_name!r} must be a simple name")
            return None
        if previous_part_was_move_content:
            diagnostics.append(f"{source_path} cannot place adjacent move-content fields")
            return None
        following_literal = parsed_pattern[part_index + 1][0] if part_index + 1 < len(parsed_pattern) else ""
        capture_mode = _move_content_capture_mode(
            structure.inside_quote, structure.last_non_whitespace, following_literal
        )
        if capture_mode is None:
            diagnostics.append(f"{source_path} move-content fields must represent a complete move value")
            return None
        parts.append(MovePatternPart(literal=None, move_content_name=field_name, capture_mode=capture_mode))
        previous_part_was_move_content = True

    structure_error = structure.finish()
    if structure_error is not None:
        diagnostics.append(f"{source_path} {structure_error}")
        return None
    return MovePattern(source, tuple(parts))


def _compile_responses(response_data, source_path, diagnostics):
    if response_data is None or response_data.__class__ is not list or not response_data:
        diagnostics.append(f"{source_path} must be a non-empty array of response options")
        return None

    raw_responses = response_data
    responses = []
    for index, raw_response in enumerate(raw_responses):
        response_path = f"{source_path}[{index}]"
        response_items = _mapping_items(raw_response, response_path, diagnostics)
        if response_items is None:
            continue
        response_object = dict(response_items)
        if set(response_object) == {"wording"}:
            wording = _compile_wording(response_object["wording"], f"{response_path}.wording", diagnostics)
            if wording is not None:
                responses.append(ResponseOption(wording=wording, silent=False))
            continue
        if set(response_object) == {"silence"} and response_object["silence"].__class__ is bool and \
           response_object["silence"]:
            responses.append(ResponseOption(wording=None, silent=True))
            continue
        diagnostics.append(f"{response_path} must contain exactly one wording or an explicit silence")

    if len(responses) != len(raw_responses):
        return None
    return tuple(responses)


def _compile_wording(text, source_path, diagnostics):
    if not _is_nonempty_text(text) or not text.strip():
        diagnostics.append(f"{source_path} must be a non-empty string")
        return None

    parts = []
    try:
        parsed_wording = tuple(Formatter().parse(text))
    except ValueError as exception:
        diagnostics.append(f"{source_path} has invalid wording formatting: {exception}")
        return None

    for literal, field_name, format_spec, conversion in parsed_wording:
        if literal:
            parts.append(WordingPart(literal=literal))
        if field_name is None:
            continue
        namespace, separator, name = field_name.partition(".")
        if not separator or namespace not in ("move_content", "context") or not name.isidentifier() or \
           "." in name or format_spec or conversion:
            diagnostics.append(f"{source_path} field {field_name!r} must use move_content.name or context.name")
            return None
        parts.append(WordingPart(literal=None, namespace=namespace, name=name))
    return Wording(text=text, parts=tuple(parts))


def _validate_move_content_references(rule_id, moves, responses, diagnostics):
    available_names = {
        part.move_content_name
        for move in moves
        for part in move.parts if part.move_content_name is not None
    }
    for response in responses:
        if response.silent:
            continue
        wording = response.wording
        for part in wording.parts:
            if part.namespace == "move_content" and part.name not in available_names:
                diagnostics.append(f"rule {rule_id!r} wording references uncaptured move content {part.name!r}")


def _move_content_capture_mode(inside_quote, previous_character, following_literal):
    if inside_quote:
        return "string"
    if previous_character not in (None, "(", "[", ",", ":", "?", "*"):
        return None
    next_characters = following_literal.lstrip()
    if next_characters.startswith("("):
        return "identifier"
    if not next_characters or next_characters[0] in ",)]":
        return "value"
    return None


def _validate_persona_references(rules, personas, diagnostics):
    for rule in rules:
        if rule.persona is not None and rule.persona not in personas:
            diagnostics.append(f"rule {rule.id!r} references undefined persona {rule.persona!r}")


def _mapping_items(value, source_path, diagnostics):
    try:
        return tuple(value.items())
    except AttributeError:
        diagnostics.append(f"{source_path} must be an object")
        return None


def _report_unknown_keys(data, allowed_keys, source_path, diagnostics):
    for key in data:
        if key not in allowed_keys:
            diagnostics.append(f"{source_path} has unsupported key {key!r}")


def _is_text(value):
    return value is not None and value.__class__ is str


def _is_nonempty_text(value):
    return _is_text(value) and bool(value.strip())


class _MoveStructure:
    def __init__(self):
        self._delimiters = []
        self._quote = None
        self._escaped = False
        self._last_non_whitespace = None

    @property
    def inside_quote(self):
        return self._quote is not None

    @property
    def last_non_whitespace(self):
        return self._last_non_whitespace

    def consume(self, literal):
        for character in literal:
            if not character.isspace():
                self._last_non_whitespace = character
            if self._quote is not None:
                self._consume_quoted_character(character)
            else:
                error = self._consume_unquoted_character(character)
                if error is not None:
                    return error
        return None

    def finish(self):
        if self._quote is not None:
            return "contains an unclosed quoted string"
        if self._delimiters:
            return "contains unclosed move delimiters"
        return None

    def _consume_quoted_character(self, character):
        if self._escaped:
            self._escaped = False
        elif character == "\\":
            self._escaped = True
        elif character == self._quote:
            self._quote = None

    def _consume_unquoted_character(self, character):
        if character in ('"', "'"):
            self._quote = character
            return None
        if character in "([":
            self._delimiters.append(character)
            return None
        if character in ")]":
            expected_opening = "(" if character == ")" else "["
            if not self._delimiters or self._delimiters[-1] != expected_opening:
                return f"has unmatched delimiter {character!r}"
            self._delimiters.pop()
        return None
