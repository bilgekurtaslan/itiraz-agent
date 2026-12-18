from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal, Protocol

from ..gateway import CustomerTools
from ..rag.store import Passage
from ..rules import Reason
from ..texts import Lang

Intent = Literal["dispute", "policy", "card_block", "status", "smalltalk", "out_of_scope"]


@dataclass(frozen=True)
class Route:
    intent: Intent
    reason: Reason | None = None
    by: str = "offline"


@dataclass(frozen=True)
class Found:
    transactions: list[dict[str, Any]] = field(default_factory=list)
    by: str = "offline"


@dataclass(frozen=True)
class PolicyAnswer:
    answer: str
    citations: list[str]
    answerable: bool = True
    by: str = "offline"


class Brain(Protocol):
    """Everything a language model is trusted with. Decisions and writes are deliberately not here."""

    name: str

    async def route(self, text: str, awaiting: str | None, lang: Lang = "tr") -> Route: ...

    async def find_transactions(self, text: str, today: date, tools: CustomerTools, lang: Lang = "tr") -> Found: ...

    async def answer_policy(self, question: str, passages: list[Passage], lang: Lang = "tr") -> PolicyAnswer: ...
