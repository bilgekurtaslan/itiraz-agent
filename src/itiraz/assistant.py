"""Wires everything together. The API, the tests and the evaluation all use this class."""

import asyncio
import contextvars
from collections import defaultdict
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command

from .brains import build_brain
from .brains.base import Brain
from .case_graph import CaseContext, build_case_graph
from .cases import CaseBook
from .config import Settings
from .db import Database
from .gateway import Gateway
from .graph import ConversationGraph, TurnContext
from .guardrails import pii
from .mcp_server import build_server
from .rag.store import PolicyStore
from .security import TokenService
from .seed import CUSTOMERS, seed
from .texts import Lang, tell

REPLY_KEYS = ("reply", "options", "citations", "intent", "blocked", "case_id", "trace", "awaiting")


class CaseError(Exception):
    """Carries the key of a text, so the API can answer in the caller's language."""


class Assistant:
    def __init__(self, settings: Settings, db: Database, tokens: TokenService, gateway: Gateway, checkpointer,
                 brain: Brain, store: PolicyStore):
        self.settings, self.db, self.tokens, self.gateway = settings, db, tokens, gateway
        self.brain, self.store, self._checkpointer = brain, store, checkpointer
        self.cases = CaseBook(db, settings.current_date().year)
        self._chat = ConversationGraph(brain, store, self.cases, settings.current_date).compile(checkpointer)
        self._case = build_case_graph(checkpointer)
        self._locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    @staticmethod
    def _thread(kind: str, id_: str) -> dict[str, Any]:
        return {"configurable": {"thread_id": f"{kind}:{id_}"}}

    async def chat(self, session_token: str, text: str = "", selection: dict[str, str] | None = None,
                   lang: Lang = "tr") -> dict[str, Any]:
        """One customer turn. The customer comes from the signed token, never from the message."""
        customer = self.tokens.verify_session(session_token).customer_id

        async def open_case(draft: dict[str, Any]) -> str:
            # A fresh context keeps LangGraph from treating the case as a subgraph of this conversation:
            # the case must pause on its own thread while the chat goes on.
            return await asyncio.create_task(self._open_case(customer, draft), context=contextvars.Context())

        context = TurnContext(
            tools=self.gateway.for_customer(session_token), open_case=open_case,
            customer_approval=lambda action, resource: self.tokens.issue_approval(customer, f"customer:{customer}", action, resource))
        clean = pii.mask(text, lang)
        turn = {"customer_id": customer, "lang": lang, "text": clean.text, "masked": list(clean.found), "selection": selection}
        async with self._locks[customer]:
            state = await self._chat.ainvoke(turn, self._thread("chat", customer), context=context)
        return {key: state.get(key) for key in REPLY_KEYS}

    async def history(self, session_token: str) -> list[dict[str, Any]]:
        customer = self.tokens.verify_session(session_token).customer_id
        return (await self._chat.aget_state(self._thread("chat", customer))).values.get("history", [])

    async def forget_conversation(self, customer_id: str) -> None:
        await self._checkpointer.adelete_thread(f"chat:{customer_id}")

    async def _open_case(self, customer_id: str, draft: dict[str, Any]) -> str:
        case_id = self.cases.create(
            customer_id=customer_id, transaction_id=draft["transaction_id"], reason=draft["reason"],
            decision=draft["decision"], note=draft.get("note", ""))
        await self._case.ainvoke(
            {"case_id": case_id, "transaction_id": draft["transaction_id"], "card_id": draft["card_id"],
             "reason": draft["reason"], "block_card": draft["decision"]["block_card"]},
            self._thread("case", case_id), context=CaseContext(self.cases))
        return case_id  # the case graph is now paused, waiting for an officer

    async def decide_case(self, case_id: str, officer_id: str, *, approve: bool, note: str = "") -> dict[str, Any]:
        """An officer decided. Approvals are signed here, for exactly this case, and expire in minutes."""
        async with self._locks[case_id]:
            case = self.cases.get(case_id)
            if case is None:
                raise CaseError("error.no_case")
            if case.status != "pending":
                raise CaseError("error.closed_case")
            officer, thread = f"officer:{officer_id}", self._thread("case", case_id)
            card_id = (await self._case.aget_state(thread)).values["card_id"]
            on_behalf = self.tokens.issue_session(case.customer_id, actor=officer)
            context = CaseContext(self.cases, self.gateway.for_customer(on_behalf))
            if approve:
                context.approvals = {
                    action: self.tokens.issue_approval(case.customer_id, officer, action, resource)
                    for action, resource in (("open_dispute", case.transaction_id), ("block_card", card_id))}
            state = await self._case.ainvoke(
                Command(resume={"approved": approve, "officer": officer, "note": note}), thread, context=context)
        await self._tell_customer(case.customer_id, case_id, state["result"], note)
        return state["result"]

    async def reset_demo(self) -> None:
        """Put the synthetic bank back to its first day. Only reachable in the dev environment."""
        threads = [self._thread("chat", c) for c in CUSTOMERS] + [self._thread("case", c["case_id"]) for c in self.cases.overview()]
        for thread in threads:
            await self._checkpointer.adelete_thread(thread["configurable"]["thread_id"])
        seed(self.db, self.settings.current_date())

    async def _tell_customer(self, customer_id: str, case_id: str, result: dict[str, Any], note: str) -> None:
        citations, thread = ["PRS-01.3"], self._thread("chat", customer_id)
        async with self._locks[customer_id]:
            lang = (await self._chat.aget_state(thread)).values.get("lang", "tr")  # the one they last used
            text = [tell(lang, f"notice.{result['status']}", case=case_id, dispute=result["dispute_id"])]
            if result["status"] == "approved" and result["card_blocked"]:
                text.append(tell(lang, "notice.card"))
                citations.append("PRS-06.3")
            if result["status"] == "rejected" and note:
                text.append(tell(lang, "notice.why", note=note))
            message = {"role": "assistant", "text": " ".join(text), "options": [], "citations": citations,
                       "case_id": case_id, "notice": True}
            await self._chat.aupdate_state(thread, {"history": [message]}, as_node="guard_output")


@asynccontextmanager
async def running_assistant(settings: Settings, *, brain: Brain | None = None, store: PolicyStore | None = None, durable: bool = True):
    """Start the whole system. With `mcp_url` set, the banking tools live in another process."""
    db = Database(settings.database_url)
    db.create_all()
    if not db.is_seeded():
        seed(db, settings.current_date())
    tokens = TokenService(settings)
    brain, store = brain or build_brain(settings), store or PolicyStore(settings)
    try:
        async with Gateway.connect(settings.mcp_url or build_server(db, tokens, settings)) as gateway:
            if durable:
                Path(settings.checkpoint_path).parent.mkdir(parents=True, exist_ok=True)
                async with AsyncSqliteSaver.from_conn_string(settings.checkpoint_path) as saver:
                    await saver.setup()  # create the tables now; a reset may come before the first message
                    yield Assistant(settings, db, tokens, gateway, saver, brain, store)
            else:
                yield Assistant(settings, db, tokens, gateway, InMemorySaver(), brain, store)
    finally:
        db.engine.dispose()
