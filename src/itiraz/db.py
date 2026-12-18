"""Storage: customers, cards, transactions, disputes, cases and a hash-chained audit log."""

import hashlib
import json
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, String, Text, create_engine, event, func, select
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, sessionmaker

GENESIS = "0" * 64
AUDIT_LOCK_ID = 5464


class Base(DeclarativeBase):
    pass


class Customer(Base):
    __tablename__ = "customers"
    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    full_name: Mapped[str] = mapped_column(String(80))


class Card(Base):
    __tablename__ = "cards"
    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"), index=True)
    product: Mapped[str] = mapped_column(String(40))
    last4: Mapped[str] = mapped_column(String(4))  # the full card number is never stored
    status: Mapped[str] = mapped_column(String(10), default="active")
    statement_day: Mapped[int]


class Transaction(Base):
    __tablename__ = "transactions"
    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"), index=True)
    card_id: Mapped[str] = mapped_column(ForeignKey("cards.id"))
    merchant: Mapped[str] = mapped_column(String(80))
    category: Mapped[str] = mapped_column(String(30))
    amount_kurus: Mapped[int]
    occurred_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    status: Mapped[str] = mapped_column(String(10))  # settled | pending
    channel: Mapped[str] = mapped_column(String(12))  # ecommerce | pos
    auth_method: Mapped[str] = mapped_column(String(8))  # 3ds | pin | none
    country: Mapped[str] = mapped_column(String(2), default="TR")
    card: Mapped[Card] = relationship(lazy="joined")


class Dispute(Base):
    """The bank's official record. Only the MCP server writes here, and only with a human approval."""

    __tablename__ = "disputes"
    id: Mapped[str] = mapped_column(String(20), primary_key=True)
    transaction_id: Mapped[str] = mapped_column(ForeignKey("transactions.id"), unique=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"), index=True)
    reason: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(12), default="open")
    approved_by: Mapped[str] = mapped_column(String(40))
    opened_at: Mapped[datetime] = mapped_column(DateTime)


class Case(Base):
    """A proposal prepared by the agents, waiting for (or decided by) a dispute officer."""

    __tablename__ = "cases"
    id: Mapped[str] = mapped_column(String(20), primary_key=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"), index=True)
    transaction_id: Mapped[str] = mapped_column(ForeignKey("transactions.id"))
    reason: Mapped[str] = mapped_column(String(20))
    outcome: Mapped[str] = mapped_column(String(16))
    decision: Mapped[dict[str, Any]] = mapped_column(JSON)
    customer_note: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(12), default="pending")  # pending|approved|rejected|failed
    officer: Mapped[str | None] = mapped_column(String(40))
    officer_note: Mapped[str] = mapped_column(Text, default="")
    dispute_id: Mapped[str | None] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime)


class UsedApproval(Base):
    """Approval tokens are single use."""

    __tablename__ = "used_approvals"
    jti: Mapped[str] = mapped_column(String(32), primary_key=True)


class AuditEntry(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    at: Mapped[str] = mapped_column(String(32))
    actor: Mapped[str] = mapped_column(String(40))
    customer_id: Mapped[str] = mapped_column(String(16))
    action: Mapped[str] = mapped_column(String(40))
    result: Mapped[str] = mapped_column(String(24))
    detail: Mapped[str] = mapped_column(Text)
    prev_hash: Mapped[str] = mapped_column(String(64), unique=True)  # unique: the chain cannot fork
    hash: Mapped[str] = mapped_column(String(64))

    def digest(self) -> str:
        body = "|".join([self.prev_hash, self.at, self.actor, self.customer_id, self.action, self.result, self.detail])
        return hashlib.sha256(body.encode()).hexdigest()


class Database:
    def __init__(self, url: str):
        parsed = make_url(url)
        kwargs: dict[str, Any] = {}
        if parsed.get_backend_name() == "sqlite":
            kwargs["connect_args"] = {"check_same_thread": False, "timeout": 15}
            if parsed.database and parsed.database != ":memory:":
                Path(parsed.database).parent.mkdir(parents=True, exist_ok=True)
        self.engine = create_engine(url, **kwargs)
        if parsed.get_backend_name() == "sqlite":
            event.listen(self.engine, "connect", lambda conn, _: conn.execute("PRAGMA foreign_keys=ON"))
        self.session = sessionmaker(self.engine, expire_on_commit=False)
        self._audit_lock = threading.Lock()

    def create_all(self) -> None:
        Base.metadata.create_all(self.engine)

    def drop_all(self) -> None:
        Base.metadata.drop_all(self.engine)

    def is_seeded(self) -> bool:
        with self.session() as s:
            return s.scalar(select(Customer.id).limit(1)) is not None

    def audit(self, *, actor: str, customer_id: str, action: str, result: str, detail: dict[str, Any]) -> None:
        """Append one entry whose hash covers the previous entry's hash.

        Writers queue up: a lock inside this process, an advisory lock across processes on PostgreSQL.
        The unique `prev_hash` is the safety net, so the chain can never fork.
        """
        payload = json.dumps(detail, ensure_ascii=False, sort_keys=True, default=str)
        for attempt in range(5):
            try:
                with self._audit_lock, self.session.begin() as s:
                    if self.engine.dialect.name == "postgresql":
                        s.execute(select(func.pg_advisory_xact_lock(AUDIT_LOCK_ID)))
                    last = s.scalar(select(AuditEntry.hash).order_by(AuditEntry.id.desc()).limit(1))
                    entry = AuditEntry(
                        at=datetime.now(UTC).isoformat(timespec="milliseconds"),
                        actor=actor,
                        customer_id=customer_id,
                        action=action,
                        result=result,
                        detail=payload,
                        prev_hash=last or GENESIS,
                    )
                    entry.hash = entry.digest()
                    s.add(entry)
                return
            except IntegrityError:  # another writer extended the chain first
                if attempt == 4:
                    raise

    def audit_entries(self, limit: int = 50) -> list[AuditEntry]:
        with self.session() as s:
            return list(s.scalars(select(AuditEntry).order_by(AuditEntry.id.desc()).limit(limit)))

    def verify_audit_chain(self) -> tuple[bool, int | None]:
        """Return (intact, id of the first broken entry)."""
        prev = GENESIS
        with self.session() as s:
            for entry in s.scalars(select(AuditEntry).order_by(AuditEntry.id)):
                if entry.prev_hash != prev or entry.hash != entry.digest():
                    return False, entry.id
                prev = entry.hash
        return True, None


def lock_rows(session: Session, stmt):
    """SELECT ... FOR UPDATE where the database supports it (SQLite serialises writers anyway)."""
    return session.scalars(stmt.with_for_update())
