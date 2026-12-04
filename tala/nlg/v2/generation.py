from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
import random

from tala.nlg.v2.errors import (
    NLGCompositionError,
    NLGContextResolutionError,
    NLGNoRuleMatchedError,
    NLGWordingResolutionError,
)
from tala.nlg.v2.matching import match_move, match_moves
from tala.nlg.v2.models import CompiledNLGModel, ResponseOption, RuleMatch
from tala.nlg.v2.moves import normalize_moves
from tala.nlg.v2.results import GeneratedUtterance

ResponseSelector = Callable[[tuple[ResponseOption, ...]], int]
Context = Mapping[str, object] | None


def generate(
    moves: Iterable[str],
    context: Context,
    model: CompiledNLGModel,
    *,
    response_selector: ResponseSelector | None = None,
) -> GeneratedUtterance:
    """Generate one response from native V2 rules and flat caller context."""
    normalized_moves = normalize_moves(moves)
    matches = _matches_for_request(normalized_moves, model)
    rendered_segments = _render_matches(matches, context, model, response_selector)
    return _compose_response(rendered_segments, model)


def generate_responses(moves: Iterable[str], context: Context,
                       model: CompiledNLGModel) -> tuple[GeneratedUtterance, ...]:
    """Return declared wording or silence responses for one move."""
    normalized_moves = normalize_moves(moves)
    if len(normalized_moves) != 1:
        raise NLGCompositionError("generate_responses accepts exactly one move")
    match = match_move(normalized_moves[0], model)
    if match is None:
        raise NLGNoRuleMatchedError(f"no V2 rule matched move {normalized_moves[0]!r}")
    rule = match.rule
    wording_realizer = _WordingRealizer(context, None)
    return tuple(
        _generated_utterance_from(wording_realizer.realize(match, response), model) for response in rule.responses
    )


def _matches_for_request(moves, model):
    complete_match = match_moves(moves, model)
    if complete_match is not None:
        return (complete_match, )

    matches = []
    for move_index, move in enumerate(moves):
        match = match_move(move, model)
        if match is None:
            raise NLGNoRuleMatchedError(f"no V2 rule matched move {move!r} at index {move_index}")
        matches.append(RuleMatch(match.rule, match.move_content, (move_index, )))
    return tuple(matches)


def _render_matches(matches, context, model, response_selector):
    wording_realizer = _WordingRealizer(context, response_selector)
    return tuple(wording_realizer.realize(match) for match in matches)


def _compose_response(segments, model):
    spoken_segments = [segment for segment in segments if not segment.silent]
    if not spoken_segments:
        return GeneratedUtterance(text="", persona=None, silent=True)

    for segment in spoken_segments:
        if not segment.text or not segment.text.strip():
            raise NLGCompositionError("a non-silence rule realized to empty speech")

    utterance = " ".join(segment.text.strip() for segment in spoken_segments)
    personas = {segment.persona for segment in spoken_segments if segment.persona is not None}
    if len(personas) > 1:
        raise NLGCompositionError(f"one response cannot use multiple personas: {sorted(personas)}")
    persona_name = next(iter(personas), None)
    return GeneratedUtterance(text=utterance, persona=_persona_for(persona_name, model), silent=False)


def _persona_for(persona_name, model):
    if persona_name is None:
        return None
    return model.personas[persona_name]


def _generated_utterance_from(segment, model):
    if segment.silent:
        return GeneratedUtterance(text="", persona=None, silent=True)
    return GeneratedUtterance(
        text=segment.text,
        persona=_persona_for(segment.persona, model),
        silent=False,
    )


class _WordingRealizer:
    def __init__(self, context, response_selector):
        self._context = _copy_context(context)
        self._response_selector = response_selector

    def realize(self, match: RuleMatch, response: ResponseOption | None = None):
        rule = match.rule
        selected_response = response or self._select_response(rule.responses)
        if selected_response.silent:
            return _RenderedSegment(text=None, persona=rule.persona, silent=True)
        text = self._realize_wording_parts(selected_response.wording.parts, match.move_content)
        return _RenderedSegment(text=text, persona=rule.persona, silent=False)

    def _select_response(self, responses):
        if self._response_selector is None:
            selected_index = random.SystemRandom().randrange(len(responses))
        else:
            selected_index = self._response_selector(tuple(responses))
        if selected_index.__class__ is not int or not 0 <= selected_index < len(responses):
            raise NLGCompositionError("response_selector must return a valid response index")
        return responses[selected_index]

    def _realize_wording_parts(self, parts, move_content):
        wording_parts = []
        for part in parts:
            if part.namespace is None:
                wording_parts.append(part.literal or "")
            elif part.namespace == "move_content":
                wording_parts.append(self._move_content_value(part.name, move_content))
            else:
                wording_parts.append(self._context_value(part.name))
        return "".join(wording_parts)

    def _move_content_value(self, name, move_content):
        try:
            return move_content[name]
        except KeyError as exception:
            raise NLGWordingResolutionError(f"wording requires unavailable move content {name!r}") from exception

    def _context_value(self, name):
        try:
            value = self._context[name]
        except KeyError as exception:
            raise NLGContextResolutionError(f"wording requires caller context value {name!r}") from exception
        if value is None or value.__class__ not in (str, int, float, bool):
            raise NLGContextResolutionError(f"context value {name!r} must be a string, number, or boolean")
        return str(value)


@dataclass(frozen=True)
class _RenderedSegment:
    text: str | None
    persona: str | None
    silent: bool


def _copy_context(context):
    if context is None:
        return {}
    try:
        context_items = tuple(context.items())
    except AttributeError as exception:
        raise NLGContextResolutionError("context must be a flat mapping of names to scalar values") from exception
    context_copy = {}
    for name, value in context_items:
        if name.__class__ is not str or not name.isidentifier():
            raise NLGContextResolutionError(f"context key {name!r} must be a simple name")
        context_copy[name] = value
    return context_copy
