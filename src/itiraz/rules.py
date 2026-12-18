"""Eligibility rules. Plain code, no model.

Whether a customer may dispute a charge has to be explainable, repeatable and testable, so a language
model never takes this decision. It only helps to find out *which* transaction and *why*.
"""

from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from enum import StrEnum
from typing import Any

from .textnorm import dates
from .texts import both

MAX_AGE_DAYS = 120
OBJECTION_DAYS_AFTER_DUE = 10  # Law 5464, art. 11
DELIVERY_WAIT_DAYS = 15


class Reason(StrEnum):
    UNAUTHORIZED = "unauthorized"
    DUPLICATE = "duplicate"
    NOT_RECEIVED = "not_received"
    WRONG_AMOUNT = "wrong_amount"
    SUBSCRIPTION = "subscription"


REASON_LABELS = {reason: both(f"reason.{reason.value}") for reason in Reason}


class Outcome(StrEnum):
    ELIGIBLE = "eligible"  # ready for officer approval
    REVIEW = "review"  # officer has to investigate first
    TOO_EARLY = "too_early"
    NOT_ELIGIBLE = "not_eligible"


@dataclass(frozen=True)
class Decision:
    outcome: Outcome
    rule: str
    explanation: dict[str, str]  # in every language: the officer may read another one than the customer
    citations: tuple[str, ...]
    block_card: bool = False
    evidence: dict[str, str] | None = None

    @property
    def opens_case(self) -> bool:
        return self.outcome in (Outcome.ELIGIBLE, Outcome.REVIEW)

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "outcome": self.outcome.value, "citations": list(self.citations)}


def decide(tx: dict[str, Any], reason: Reason, today: date) -> Decision:
    """`tx` is the payload of the `get_transaction` tool. First matching rule wins."""
    occurred = datetime.fromisoformat(tx["occurred_at"]).date()
    age = (today - occurred).days
    unauthorized = reason is Reason.UNAUTHORIZED

    if tx.get("dispute_id"):
        return Decision(Outcome.NOT_ELIGIBLE, "R1-acik-kayit", both("rule.R1", dispute=tx["dispute_id"]), ("PRS-01.6",))
    if tx["status"] == "pending":
        return Decision(Outcome.TOO_EARLY, "R2-provizyon", both("rule.R2.unknown" if unauthorized else "rule.R2"),
                        ("PRS-01.5",), block_card=unauthorized)
    if age > MAX_AGE_DAYS:
        return Decision(Outcome.NOT_ELIGIBLE, "R3-sure-asimi", both("rule.R3", age=age, limit=MAX_AGE_DAYS),
                        ("PRS-01.2", "MVZ-5464.11"))

    if reason is Reason.NOT_RECEIVED:
        if tx["channel"] != "ecommerce":
            return Decision(Outcome.NOT_ELIGIBLE, "R4-magaza", both("rule.R4"), ("PRS-04.3",))
        if age < DELIVERY_WAIT_DAYS:
            ready = occurred + timedelta(days=DELIVERY_WAIT_DAYS)
            return Decision(Outcome.TOO_EARLY, "R5-teslim-bekleme",
                            both("rule.R5", age=age, wait=DELIVERY_WAIT_DAYS, ready=dates(ready)), ("PRS-04.1",))

    # From here on a case is opened; the question is only how much an officer has to look at.
    if today > date.fromisoformat(tx["statement_due"]) + timedelta(days=OBJECTION_DAYS_AFTER_DUE):
        return Decision(Outcome.REVIEW, "R6-ozet-kesinlesmis", both("rule.R6", limit=MAX_AGE_DAYS),
                        ("PRS-01.2", "MVZ-5464.11"), block_card=unauthorized)
    if unauthorized:
        if tx["auth_method"] in ("3ds", "pin"):
            return Decision(Outcome.REVIEW, "R7-dogrulanmis-islem",
                            both("rule.R7", how=both(f"verified.{tx['auth_method']}")), ("PRS-02.3",), block_card=True)
        return Decision(Outcome.ELIGIBLE, "R8-yetkisiz", both("rule.R8"), ("PRS-02.1", "MVZ-5464.15"), block_card=True)
    if reason is Reason.DUPLICATE:
        if tx.get("duplicate_of"):
            return Decision(Outcome.ELIGIBLE, "R9-mukerrer", both("rule.R9"), ("PRS-03.1",))
        return Decision(Outcome.REVIEW, "R10-es-islem-yok", both("rule.R10"), ("PRS-03.2",), evidence=both("evidence.R10"))
    if reason is Reason.NOT_RECEIVED:
        return Decision(Outcome.ELIGIBLE, "R11-teslim-edilmedi", both("rule.R11", age=age),
                        ("PRS-04.1", "PRS-04.2"), evidence=both("evidence.R11"))
    if reason is Reason.SUBSCRIPTION:
        return Decision(Outcome.REVIEW, "R12-abonelik", both("rule.R12"), ("PRS-05.1",), evidence=both("evidence.R12"))
    return Decision(Outcome.REVIEW, "R13-hatali-tutar", both("rule.R13"), ("PRS-05.2",), evidence=both("evidence.R13"))
