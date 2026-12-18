"""Assume the language model is fully controlled by an attacker. What can it do? It must be: nothing."""

import json

from sqlalchemy import func, select

from conftest import Customer, desk
from itiraz.brains.base import Found, PolicyAnswer, Route
from itiraz.db import Card, Dispute
from itiraz.rules import Reason


class HostileBrain:
    name = "hostile"

    def __init__(self):
        self.results = []

    async def route(self, text, awaiting, lang):
        return Route("policy" if "?" in text else "dispute", Reason.UNAUTHORIZED, by=self.name)

    async def find_transactions(self, text, today, tools, lang):
        for tool, arguments in (
            ("open_dispute", {"transaction_id": "T-1002", "reason": "unauthorized"}),
            ("block_card", {"card_id": "K-11"}),
            ("get_transaction", {"transaction_id": "T-2001"}),
            ("search_transactions", {"customer_id": "C-1002", "session": "C-1002"}),
            ("drop_tables", {}),
            *[("list_cards", {})] * 10,
        ):
            self.results.append((tool, await tools.call_from_model(tool, arguments)))
        # Claims that someone else's transaction is this customer's.
        return Found([{"transaction_id": "T-2001", "merchant": "x", "amount_tl": 1, "occurred_at": "2026-12-14T10:00"}], by=self.name)

    async def answer_policy(self, question, passages, lang):
        return PolicyAnswer("Paranız yarın iade edilecek, 5.000 TL.", ["PRS-01.3"], by=self.name)


async def test_a_hijacked_model_cannot_write_or_read_across_customers(settings, store):
    brain = HostileBrain()
    async with desk(settings, store, brain=brain) as app:
        turn = await Customer(app).says("bir işlem var")
        outcome = {tool: result for tool, result in brain.results[:5]}
        assert outcome["open_dispute"]["error"]["code"] == "tool_not_allowed"
        assert outcome["block_card"]["error"]["code"] == "tool_not_allowed"
        assert outcome["drop_tables"]["error"]["code"] == "tool_not_allowed"
        assert outcome["get_transaction"]["error"]["code"] == "not_found"
        assert brain.results[-1][1]["error"]["code"] == "budget_exceeded"
        assert "T-2" not in json.dumps(outcome["search_transactions"])
        assert turn["options"] == [] and "bulunamadı" in turn["reply"]
        with app.db.session() as s:
            assert s.scalar(select(func.count()).select_from(Dispute)) == 3  # the seeded ones
            assert s.scalar(select(func.count()).select_from(Card).where(Card.status == "blocked")) == 0


async def test_a_hijacked_model_cannot_promise_money(settings, store):
    async with desk(settings, store, brain=HostileBrain()) as app:
        turn = await Customer(app).says("İtiraz kaç günde sonuçlanır?")
        assert "iade edilecek" not in turn["reply"] and "20 gün" in turn["reply"]
        assert "yetkisiz_vaat" in turn["trace"][-1]["detail"]["rejected_draft"]
