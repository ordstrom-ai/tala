from dataclasses import dataclass

from tala.nlg.v2.models import Persona


@dataclass(frozen=True)
class GeneratedUtterance:
    text: str
    persona: Persona | None
    silent: bool
