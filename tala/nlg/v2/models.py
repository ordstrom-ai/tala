from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping


@dataclass(frozen=True)
class MovePatternPart:
    literal: str | None
    move_content_name: str | None = None
    capture_mode: str | None = None


@dataclass(frozen=True)
class MovePattern:
    source: str
    parts: tuple[MovePatternPart, ...]


@dataclass(frozen=True)
class WordingPart:
    literal: str | None
    namespace: str | None = None
    name: str | None = None


@dataclass(frozen=True)
class Wording:
    text: str
    parts: tuple[WordingPart, ...]


@dataclass(frozen=True)
class ResponseOption:
    wording: Wording | None
    silent: bool


@dataclass(frozen=True)
class NLGRule:
    id: str
    moves: tuple[MovePattern, ...]
    responses: tuple[ResponseOption, ...]
    persona: str | None


@dataclass(frozen=True)
class Persona:
    name: str
    voice: str | None


@dataclass(frozen=True)
class RuleMatch:
    rule: NLGRule
    move_content: Mapping[str, str]
    move_indices: tuple[int, ...]

    def __post_init__(self):
        object.__setattr__(self, "move_content", MappingProxyType(dict(self.move_content)))
        object.__setattr__(self, "move_indices", tuple(self.move_indices))


@dataclass(frozen=True)
class CompiledNLGModel:
    version: int
    rules: tuple[NLGRule, ...]
    personas: Mapping[str, Persona]

    def __post_init__(self):
        object.__setattr__(self, "rules", tuple(self.rules))
        object.__setattr__(self, "personas", MappingProxyType(dict(self.personas)))
