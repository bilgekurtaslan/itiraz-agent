"""Workflow of one case: wait for an officer, then act.

It runs on its own LangGraph thread, so the customer can keep chatting while the case waits. The wait is
an `interrupt`: the state sits in the checkpointer and survives a restart.
"""

from dataclasses import dataclass, field
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langgraph.types import interrupt

from .cases import CaseBook
from .gateway import CustomerTools


class CaseState(TypedDict, total=False):
    case_id: str
    transaction_id: str
    card_id: str
    reason: str
    block_card: bool
    verdict: dict[str, Any]
    result: dict[str, Any]


@dataclass
class CaseContext:
    """Per-run secrets. LangGraph does not write the context to the checkpointer."""

    cases: CaseBook
    tools: CustomerTools | None = None
    approvals: dict[str, str] = field(default_factory=dict, repr=False)  # action -> signed approval token


def wait_for_officer(state: CaseState) -> CaseState:
    verdict = interrupt({"case_id": state["case_id"], "question": "İtiraz kaydı açılsın mı?"})
    return {"verdict": verdict}


async def execute(state: CaseState, runtime: Runtime[CaseContext]) -> CaseState:
    ctx, verdict = runtime.context, state["verdict"]
    result: dict[str, Any] = {"dispute_id": None, "card_blocked": False, "error": None}
    status = "rejected"
    if verdict["approved"]:
        # Protect the customer first: stop the card, then open the record.
        if state["block_card"]:
            blocked = await ctx.tools.call("block_card", {"card_id": state["card_id"]}, approval=ctx.approvals.get("block_card"))
            result["card_blocked"] = blocked["ok"]
        opened = await ctx.tools.call(
            "open_dispute", {"transaction_id": state["transaction_id"], "reason": state["reason"]},
            approval=ctx.approvals.get("open_dispute"))
        result["dispute_id"] = opened.get("dispute_id")
        result["error"] = (opened.get("error") or {}).get("code")
        status = "approved" if opened["ok"] else "failed"
    ctx.cases.close(state["case_id"], status=status, officer=verdict["officer"], note=verdict["note"],
                    dispute_id=result["dispute_id"])
    return {"result": {**result, "status": status}}


def build_case_graph(checkpointer):
    graph = StateGraph(CaseState, context_schema=CaseContext)
    graph.add_node("wait_for_officer", wait_for_officer)
    graph.add_node("execute", execute)
    graph.add_edge(START, "wait_for_officer")
    graph.add_edge("wait_for_officer", "execute")
    graph.add_edge("execute", END)
    return graph.compile(checkpointer=checkpointer)
