"""Case book: the proposals that wait for a dispute officer."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select

from .db import Case, Customer, Database, Transaction
from .textnorm import amounts


class CaseBook:
    def __init__(self, db: Database, year: int):
        self._db = db
        self._year = year

    def pending_for(self, transaction_id: str) -> str | None:
        with self._db.session() as s:
            return s.scalar(select(Case.id).where(Case.transaction_id == transaction_id, Case.status == "pending"))

    def create(self, *, customer_id: str, transaction_id: str, reason: str, decision: dict[str, Any], note: str) -> str:
        with self._db.session.begin() as s:
            number = s.scalar(select(func.count()).select_from(Case)) + 1
            case = Case(
                id=f"BSV-{self._year}-{number:04d}", customer_id=customer_id, transaction_id=transaction_id,
                reason=reason, outcome=decision["outcome"], decision=decision, customer_note=note,
                created_at=datetime.now(UTC).replace(tzinfo=None))
            s.add(case)
            return case.id

    def get(self, case_id: str) -> Case | None:
        with self._db.session() as s:
            return s.get(Case, case_id)

    def close(self, case_id: str, *, status: str, officer: str, note: str, dispute_id: str | None) -> None:
        with self._db.session.begin() as s:
            case = s.get(Case, case_id)
            case.status, case.officer, case.officer_note, case.dispute_id = status, officer, note, dispute_id
            case.decided_at = datetime.now(UTC).replace(tzinfo=None)

    def overview(self) -> list[dict[str, Any]]:
        """What an officer sees: pending first, then newest first."""
        with self._db.session() as s:
            rows = s.execute(
                select(Case, Transaction, Customer)
                .join(Transaction, Transaction.id == Case.transaction_id)
                .join(Customer, Customer.id == Case.customer_id)
                .order_by(Case.status != "pending", Case.created_at.desc())).all()
            return [{
                "case_id": c.id, "status": c.status, "outcome": c.outcome, "reason": c.reason, "decision": c.decision,
                "customer": {"id": k.id, "name": k.full_name}, "customer_note": c.customer_note,
                "transaction": {
                    "id": t.id, "merchant": t.merchant, "amount": amounts(t.amount_kurus),
                    "occurred_at": t.occurred_at.isoformat(timespec="minutes"), "channel": t.channel,
                    "auth_method": t.auth_method, "country": t.country, "card_last4": t.card.last4},
                "officer": c.officer, "officer_note": c.officer_note, "dispute_id": c.dispute_id,
                "created_at": c.created_at.isoformat(timespec="seconds") + "Z",
                "decided_at": c.decided_at.isoformat(timespec="seconds") + "Z" if c.decided_at else None,
            } for c, t, k in rows]
