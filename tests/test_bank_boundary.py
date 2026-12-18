"""The MCP server must hold on its own, whatever the caller does."""

import asyncio

from sqlalchemy import text

from conftest import desk


async def test_customers_only_see_their_own_data(settings, store):
    async with desk(settings, store) as app:
        tools = app.gateway.for_customer(app.tokens.issue_session("C-1001"))
        rows = (await tools.call("search_transactions", {"limit": 60}))["transactions"]
        assert rows and all(r["transaction_id"].startswith("T-1") for r in rows)
        theirs = await tools.call("get_transaction", {"transaction_id": "T-2001"})
        missing = await tools.call("get_transaction", {"transaction_id": "T-9999"})
        assert theirs["error"] == missing["error"]  # no hint that T-2001 exists


async def test_identity_cannot_be_passed_as_an_argument(settings, store):
    async with desk(settings, store) as app:
        tools = app.gateway.for_customer(app.tokens.issue_session("C-1001"))
        assert "customer_id" not in str(tools.schemas) and "session" not in str(tools.schemas)
        result = await tools.call("search_transactions", {"customer_id": "C-1002", "limit": 60})
        assert all(r["transaction_id"].startswith("T-1") for r in result.get("transactions", []))


async def test_bad_tokens_are_refused(settings, store):
    async with desk(settings, store) as app:
        approval = app.tokens.issue_approval("C-1001", "officer:X", "open_dispute", "T-1001")
        for token in ("", "junk", approval):  # an approval is not a session
            result = await app.gateway.for_customer(token).call("list_cards")
            assert result["error"]["code"] == "unauthenticated"


async def test_writes_need_the_right_approval(settings, store):
    async with desk(settings, store) as app:
        issue = app.tokens.issue_approval
        tools = app.gateway.for_customer(app.tokens.issue_session("C-1001"))
        order = {"transaction_id": "T-1001", "reason": "unauthorized"}
        for approval in (None, "junk",
                         issue("C-1001", "officer:X", "open_dispute", "T-1002"),  # another transaction
                         issue("C-1001", "officer:X", "block_card", "T-1001"),  # another action
                         issue("C-1002", "officer:X", "open_dispute", "T-1001"),  # another customer
                         issue("C-1001", "customer:C-1001", "open_dispute", "T-1001")):  # not an officer
            result = await tools.call("open_dispute", order, approval=approval)
            assert result["error"]["code"] == "approval_required"
        good = issue("C-1001", "officer:X", "block_card", "K-11")
        assert (await tools.call("block_card", {"card_id": "K-11"}, approval=good))["ok"]
        assert (await tools.call("block_card", {"card_id": "K-11"}, approval=good))["error"]["code"] == "approval_reused"


async def test_bank_checks_facts_again_even_with_an_approval(settings, store):
    async with desk(settings, store) as app:
        tools = app.gateway.for_customer(app.tokens.issue_session("C-1001"))
        for tx, code in (("T-1007", "not_settled"), ("T-1010", "already_disputed"), ("T-2001", "not_found")):
            approval = app.tokens.issue_approval("C-1001", "officer:X", "open_dispute", tx)
            result = await tools.call("open_dispute", {"transaction_id": tx, "reason": "unauthorized"}, approval=approval)
            assert result["error"]["code"] == code


async def test_audit_log_records_refusals_and_detects_tampering(settings, store):
    async with desk(settings, store) as app:
        tools = app.gateway.for_customer(app.tokens.issue_session("C-1001"))
        await tools.call("list_cards")
        await tools.call("get_transaction", {"transaction_id": "T-2001"})
        assert [(e.action, e.result) for e in app.db.audit_entries()] == [("get_transaction", "not_found"), ("list_cards", "ok")]
        assert app.db.verify_audit_chain() == (True, None)
        with app.db.session.begin() as s:
            s.execute(text("UPDATE audit_log SET result = 'ok' WHERE id = 2"))
        assert app.db.verify_audit_chain() == (False, 2)


async def test_audit_chain_survives_parallel_calls(settings, store):
    async with desk(settings, store) as app:
        tools = app.gateway.for_customer(app.tokens.issue_session("C-1001"))
        results = await asyncio.gather(*[tools.call("list_cards") for _ in range(40)])
        assert all(r["ok"] for r in results)
        assert len(app.db.audit_entries(100)) == 40 and app.db.verify_audit_chain() == (True, None)
