from collections.abc import Iterable

from tala.nlg.v2.errors import NLGMoveValidationError


def normalize_moves(moves: Iterable[str]) -> tuple[str, ...]:
    if moves.__class__ is str:
        raise NLGMoveValidationError("moves must be an array of strings, not one string")
    try:
        normalized_moves = tuple(moves)
    except TypeError as exception:
        raise NLGMoveValidationError("moves must be an iterable of strings") from exception
    if not normalized_moves:
        raise NLGMoveValidationError("at least one move is required")
    for index, move in enumerate(normalized_moves):
        if move.__class__ is not str or not move.strip():
            raise NLGMoveValidationError(f"moves[{index}] must be a non-empty string")
    return normalized_moves
