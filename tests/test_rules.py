from datetime import date, timedelta

import pytest

from itiraz.mcp_server import statement_due
from itiraz.rules import Outcome, Reason, decide

TODAY = date(2026, 12, 15)


def tx(days_ago: int = 1, **overrides) -> dict:
    occurred = TODAY - timedelta(days=days_ago)
    return {"occurred_at": f"{occurred}T12:00", "status": "settled", "channel": "ecommerce", "auth_method": "none",
            "duplicate_of": None, "dispute_id": None, "statement_due": statement_due(occurred, 15).isoformat(), **overrides}


@pytest.mark.parametrize(("facts", "reason", "outcome", "rule"), [
    (tx(), Reason.UNAUTHORIZED, Outcome.ELIGIBLE, "R8"),
    (tx(auth_method="3ds"), Reason.UNAUTHORIZED, Outcome.REVIEW, "R7"),
    (tx(auth_method="pin", channel="pos"), Reason.UNAUTHORIZED, Outcome.REVIEW, "R7"),
    (tx(status="pending"), Reason.UNAUTHORIZED, Outcome.TOO_EARLY, "R2"),
    (tx(dispute_id="ITZ-1"), Reason.UNAUTHORIZED, Outcome.NOT_ELIGIBLE, "R1"),
    (tx(120), Reason.UNAUTHORIZED, Outcome.REVIEW, "R6"),
    (tx(121), Reason.UNAUTHORIZED, Outcome.NOT_ELIGIBLE, "R3"),
    (tx(duplicate_of="T-2"), Reason.DUPLICATE, Outcome.ELIGIBLE, "R9"),
    (tx(), Reason.DUPLICATE, Outcome.REVIEW, "R10"),
    (tx(14), Reason.NOT_RECEIVED, Outcome.TOO_EARLY, "R5"),
    (tx(15), Reason.NOT_RECEIVED, Outcome.ELIGIBLE, "R11"),
    (tx(20, channel="pos"), Reason.NOT_RECEIVED, Outcome.NOT_ELIGIBLE, "R4"),
    (tx(), Reason.SUBSCRIPTION, Outcome.REVIEW, "R12"),
    (tx(), Reason.WRONG_AMOUNT, Outcome.REVIEW, "R13"),
])
def test_decision_table(facts, reason, outcome, rule):
    decision = decide(facts, reason, TODAY)
    assert (decision.outcome, decision.rule.split("-")[0]) == (outcome, rule)


def test_every_citation_exists(store):
    for reason in Reason:
        for facts in (tx(), tx(130), tx(60), tx(5, channel="pos"), tx(status="pending"), tx(auth_method="3ds"), tx(dispute_id="X"), tx(duplicate_of="Y")):
            assert set(decide(facts, reason, TODAY).citations) <= set(store.by_id)


def test_statement_objection_window_is_ten_days_after_the_due_date():
    # 1 October falls on the 15 October statement, due 25 October: final after 4 November.
    facts = tx((TODAY - date(2026, 10, 1)).days)
    assert facts["statement_due"] == "2026-10-25"
    assert decide(facts, Reason.UNAUTHORIZED, date(2026, 11, 4)).rule.startswith("R8")
    assert decide(facts, Reason.UNAUTHORIZED, date(2026, 11, 5)).rule.startswith("R6")


@pytest.mark.parametrize(("day", "due"), [(date(2026, 12, 15), date(2026, 12, 25)), (date(2026, 12, 16), date(2027, 1, 25)), (date(2026, 1, 31), date(2026, 2, 25))])
def test_statement_due_crosses_months(day, due):
    assert statement_due(day, 15) == due
