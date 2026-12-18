"""Banking tools over MCP.

This process is the trust boundary. It never believes an identity that arrives as a tool argument:

* the customer comes from a signed session token in the request's `_meta`, which is added by our own
  gateway and is not part of any tool schema, so a model can neither see it nor forge it;
* writes also need a signed, single-use approval token that a human produced for exactly that action;
* every call, including refused ones, is written to a hash-chained audit log.
"""

import difflib
from datetime import date, datetime, time, timedelta
from typing import Any, Literal

from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.types import ToolAnnotations
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from .config import Settings, get_settings
from .db import Card, Database, Dispute, Transaction, UsedApproval, lock_rows
from .security import Session, TokenError, TokenService
from .textnorm import fold, tokens

SESSION_META = "itiraz/session"
APPROVAL_META = "itiraz/approval"
MAX_RESULTS = 60

READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=False)
WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=True, idempotent_hint=False, open_world_hint=False)

DisputeReason = Literal["unauthorized", "duplicate", "not_received", "wrong_amount", "subscription"]


class ToolRefused(Exception):
    """An expected refusal. The code is stable, the message is safe to show."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def merchant_similarity(query: str, merchant: str) -> float:
    """1.0 for a full match, fuzzy below that, so 'tekno depo' and 'teknodpo' still find 'TeknoDepo'."""
    q, m = "".join(tokens(query)), "".join(tokens(merchant))
    if not q or not m:
        return 0.0
    if q in m or m in q:
        return 1.0
    best = difflib.SequenceMatcher(None, q, m).ratio()
    for word in tokens(merchant):
        if len(word) >= 4:
            best = max(best, difflib.SequenceMatcher(None, q, word).ratio())
    return best


def serialize(tx: Transaction) -> dict[str, Any]:
    return {
        "transaction_id": tx.id,
        "merchant": tx.merchant,
        "category": tx.category,
        "amount_tl": tx.amount_kurus / 100,
        "occurred_at": tx.occurred_at.isoformat(timespec="minutes"),
        "status": tx.status,
        "channel": tx.channel,
        "auth_method": tx.auth_method,
        "country": tx.country,
        "card_id": tx.card_id,
        "card_last4": tx.card.last4,
    }


def statement_due(occurred: date, statement_day: int) -> date:
    """Last payment date of the statement this transaction falls on (10 days after the cut-off)."""
    if occurred.day <= statement_day:
        cut = occurred.replace(day=statement_day)
    else:
        cut = (occurred.replace(day=1) + timedelta(days=32)).replace(day=statement_day)
    return cut + timedelta(days=10)


def build_server(db: Database, tokens_: TokenService, settings: Settings) -> MCPServer:
    server = MCPServer(
        "itiraz-banking",
        version="0.1.0",
        instructions="Card transactions and disputes of the signed-in customer. Writes need a human approval.",
    )

    def guarded(ctx: Context, action: str, detail: dict[str, Any], work) -> dict[str, Any]:
        """Authenticate, run, audit. Refusals become data the caller can read, not stack traces."""
        meta = ctx.request_context.meta or {}
        session = Session("-", "unauthenticated")
        try:
            try:
                session = tokens_.verify_session(meta.get(SESSION_META))
            except TokenError as exc:
                raise ToolRefused("unauthenticated", "Geçerli bir müşteri oturumu yok.") from exc
            result = work(session, meta.get(APPROVAL_META))
            db.audit(actor=session.actor, customer_id=session.customer_id, action=action, result="ok", detail=detail)
            return {"ok": True, **result}
        except ToolRefused as exc:
            db.audit(actor=session.actor, customer_id=session.customer_id, action=action, result=exc.code, detail=detail)
            return {"ok": False, "error": {"code": exc.code, "message": exc.message}}

    def own_transaction(s, session: Session, transaction_id: str) -> Transaction:
        tx = s.get(Transaction, transaction_id)
        if tx is None or tx.customer_id != session.customer_id:
            # Same answer for "does not exist" and "belongs to someone else": do not leak which.
            raise ToolRefused("not_found", "Bu numarayla size ait bir işlem bulunamadı.")
        return tx

    def consume_approval(s, token: str | None, session: Session, action: str, resource: str):
        try:
            approval = tokens_.verify_approval(
                token, customer_id=session.customer_id, action=action, resource=resource)
        except TokenError as exc:
            raise ToolRefused("approval_required", "Bu işlem için geçerli bir insan onayı gerekiyor.") from exc
        s.add(UsedApproval(jti=approval.jti))
        try:
            s.flush()
        except IntegrityError as exc:
            raise ToolRefused("approval_reused", "Bu onay daha önce kullanılmış.") from exc
        return approval

    @server.tool(annotations=READ_ONLY)
    def search_transactions(
        ctx: Context,
        merchant: str | None = None,
        min_amount: float | None = None,
        max_amount: float | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        limit: int = 20,
    ) -> dict[str, Any]:
        """Search the signed-in customer's card transactions, newest first.

        All filters are optional and combined with AND. `merchant` is matched fuzzily. Amounts are in
        TL. Dates are inclusive (YYYY-MM-DD). If nothing is found, retry with fewer or wider filters.
        """
        detail = {"merchant": merchant, "min": min_amount, "max": max_amount, "from": date_from, "to": date_to}

        def work(session: Session, _):
            stmt = select(Transaction).where(Transaction.customer_id == session.customer_id)
            if min_amount is not None:
                stmt = stmt.where(Transaction.amount_kurus >= round(min_amount * 100))
            if max_amount is not None:
                stmt = stmt.where(Transaction.amount_kurus <= round(max_amount * 100))
            if date_from:
                stmt = stmt.where(Transaction.occurred_at >= datetime.combine(date_from, time.min))
            if date_to:
                stmt = stmt.where(Transaction.occurred_at < datetime.combine(date_to + timedelta(days=1), time.min))
            with db.session() as s:
                rows = list(s.scalars(stmt.order_by(Transaction.occurred_at.desc())))
            if merchant and fold(merchant).strip():
                rows = [r for r in rows if merchant_similarity(merchant, r.merchant) >= 0.72]
            shown = rows[: max(1, min(limit, MAX_RESULTS))]
            return {"total": len(rows), "transactions": [serialize(r) for r in shown]}

        return guarded(ctx, "search_transactions", detail, work)

    @server.tool(annotations=READ_ONLY)
    def get_transaction(ctx: Context, transaction_id: str) -> dict[str, Any]:
        """Full facts about one transaction: dispute status, a possible duplicate charge, statement due date."""

        def work(session: Session, _):
            with db.session() as s:
                tx = own_transaction(s, session, transaction_id)
                day = timedelta(hours=24)
                twin = s.scalar(select(Transaction).where(
                    Transaction.card_id == tx.card_id, Transaction.id != tx.id,
                    Transaction.merchant == tx.merchant, Transaction.amount_kurus == tx.amount_kurus,
                    Transaction.occurred_at.between(tx.occurred_at - day, tx.occurred_at + day)))
                dispute = s.scalar(select(Dispute).where(Dispute.transaction_id == tx.id))
                return {"transaction": {
                    **serialize(tx),
                    "duplicate_of": twin.id if twin else None,
                    "dispute_id": dispute.id if dispute else None,
                    "card_status": tx.card.status,
                    "statement_due": statement_due(tx.occurred_at.date(), tx.card.statement_day).isoformat(),
                }}

        return guarded(ctx, "get_transaction", {"transaction_id": transaction_id}, work)

    @server.tool(annotations=READ_ONLY)
    def list_cards(ctx: Context) -> dict[str, Any]:
        """List the signed-in customer's cards. Only the last four digits are available."""

        def work(session: Session, _):
            with db.session() as s:
                cards = s.scalars(select(Card).where(Card.customer_id == session.customer_id).order_by(Card.id))
                return {"cards": [{"card_id": c.id, "product": c.product, "last4": c.last4, "status": c.status} for c in cards]}

        return guarded(ctx, "list_cards", {}, work)

    @server.tool(annotations=READ_ONLY)
    def list_disputes(ctx: Context) -> dict[str, Any]:
        """List the signed-in customer's dispute records and their status."""

        def work(session: Session, _):
            with db.session() as s:
                rows = s.execute(
                    select(Dispute, Transaction).join(Transaction, Transaction.id == Dispute.transaction_id)
                    .where(Dispute.customer_id == session.customer_id).order_by(Dispute.opened_at.desc())).all()
                return {"disputes": [{
                    "dispute_id": d.id, "transaction_id": d.transaction_id, "merchant": t.merchant,
                    "amount_tl": t.amount_kurus / 100, "reason": d.reason, "status": d.status,
                    "opened_at": d.opened_at.date().isoformat()} for d, t in rows]}

        return guarded(ctx, "list_disputes", {}, work)

    @server.tool(annotations=WRITE)
    def open_dispute(ctx: Context, transaction_id: str, reason: DisputeReason) -> dict[str, Any]:
        """Open an official dispute record. Needs an approval token issued by a dispute officer."""

        def work(session: Session, approval_token: str | None):
            with db.session.begin() as s:
                tx = own_transaction(s, session, transaction_id)
                approval = consume_approval(s, approval_token, session, "open_dispute", transaction_id)
                if not approval.approver.startswith("officer:"):
                    raise ToolRefused("approval_required", "İtiraz kaydını yalnızca bir itiraz uzmanı onaylayabilir.")
                # The agents already checked these; the system of record checks again.
                if tx.status != "settled":
                    raise ToolRefused("not_settled", "Provizyondaki işleme itiraz kaydı açılamaz.")
                if s.scalar(select(Dispute.id).where(Dispute.transaction_id == tx.id)):
                    raise ToolRefused("already_disputed", "Bu işlem için açık bir itiraz kaydı var.")
                today = settings.current_date()
                number = s.scalar(select(func.count()).select_from(Dispute)) + 1
                dispute = Dispute(
                    id=f"ITZ-{today.year}-{number:05d}", transaction_id=tx.id, customer_id=tx.customer_id,
                    reason=reason, approved_by=approval.approver,
                    opened_at=datetime.combine(today, datetime.now().time()))
                s.add(dispute)
                return {"dispute_id": dispute.id, "approved_by": approval.approver}

        return guarded(ctx, "open_dispute", {"transaction_id": transaction_id, "reason": reason}, work)

    @server.tool(annotations=WRITE)
    def block_card(ctx: Context, card_id: str) -> dict[str, Any]:
        """Permanently block a card. Needs an approval token from the cardholder or a dispute officer."""

        def work(session: Session, approval_token: str | None):
            with db.session.begin() as s:
                card = lock_rows(s, select(Card).where(Card.id == card_id)).one_or_none()
                if card is None or card.customer_id != session.customer_id:
                    raise ToolRefused("not_found", "Bu numarayla size ait bir kart bulunamadı.")
                approval = consume_approval(s, approval_token, session, "block_card", card_id)
                already = card.status == "blocked"
                card.status = "blocked"
                return {"card_id": card.id, "last4": card.last4, "already_blocked": already, "approved_by": approval.approver}

        return guarded(ctx, "block_card", {"card_id": card_id}, work)

    return server


def main() -> None:
    from .seed import seed

    settings = get_settings()
    db = Database(settings.database_url)
    db.create_all()
    if not db.is_seeded():
        seed(db, settings.current_date())
    server = build_server(db, TokenService(settings), settings)
    server.run("streamable-http", host=settings.mcp_host, port=settings.mcp_port, stateless_http=True)


if __name__ == "__main__":
    main()
