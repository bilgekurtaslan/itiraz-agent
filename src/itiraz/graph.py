"""The conversation: a supervisor and specialist agents around a deterministic core.

    guard_input -> supervisor -> transaction_agent -> assess (rules) -> submit_case
                             |-> policy_agent
                             |-> card_agent -> confirm_card -> block_card
                             |-> status_agent
                             '-> responder
    every path ends in guard_output

The language model is used in the supervisor, the transaction agent and the policy agent. Button clicks
never reach a model: they carry an explicit choice and go straight to the matching step.
"""

import operator
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Annotated, Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langgraph.types import Command

from .brains.base import Brain
from .brains.offline import OfflineBrain, second_charge
from .cases import CaseBook
from .gateway import CustomerTools
from .guardrails import injection, output, pii
from .nlu import yes_no
from .rag.store import PolicyStore
from .rules import REASON_LABELS, Outcome, Reason, decide
from .textnorm import amounts, dates
from .texts import Lang, both, refusal, tell

MAX_OPTIONS = 5
Awaiting = Literal["transaction", "reason", "confirm", "card", "card_confirm"]


class ConversationState(TypedDict, total=False):
    customer_id: str
    lang: Lang  # the language we answer in
    text: str  # masked before it enters the graph, because LangGraph checkpoints the raw input
    masked: list[str]  # which kinds of personal data were removed from it
    selection: dict[str, str] | None
    history: Annotated[list[dict[str, Any]], operator.add]
    awaiting: Awaiting | None
    draft: dict[str, Any]
    reply: str
    options: list[dict[str, str]]
    citations: list[str]
    intent: str | None
    blocked: str | None
    case_id: str | None
    trace: list[dict[str, Any]]


@dataclass
class TurnContext:
    """Per-request dependencies and secrets. LangGraph does not write the context to the checkpointer."""

    tools: CustomerTools
    customer_approval: Callable[[str, str], str]  # signs something this customer just confirmed
    open_case: Callable[[dict[str, Any]], Awaitable[str]]


Run = Runtime[TurnContext]


def describe(tx: dict[str, Any], lang: Lang) -> str:
    when = datetime.fromisoformat(tx["occurred_at"])
    return f"{tx['merchant']}, {amounts(round(tx['amount_tl'] * 100))[lang]}, {dates(when)[lang]} {when:%H:%M}"


def option(kind: str, id_: str, label: str) -> dict[str, str]:
    return {"kind": kind, "id": id_, "label": label}


def confirm(lang: Lang, yes: str) -> list[dict[str, str]]:
    return [option("confirm", "yes", tell(lang, yes)), option("confirm", "no", tell(lang, "button.cancel"))]


IDLE = {"awaiting": None, "draft": {}}


def say(reply: str, /, **update) -> Command:
    return Command(goto="guard_output", update={**update, "reply": reply})


class Step:
    """Times one node and turns it into a trace entry the officer screen can show."""

    def __init__(self, state: ConversationState, agent: str, tools: CustomerTools | None = None):
        self._before, self._agent, self._tools = state.get("trace", []), agent, tools
        self._seen = len(tools.calls) if tools else 0
        self._started = time.perf_counter()

    def done(self, title: dict[str, str], **detail) -> list[dict[str, Any]]:
        return [*self._before, {
            "agent": self._agent, "title": title,
            "detail": {k: v for k, v in detail.items() if v not in (None, [], "")},
            "tools": self._tools.calls[self._seen:] if self._tools else [],
            "ms": round((time.perf_counter() - self._started) * 1000, 1)}]


class ConversationGraph:
    def __init__(self, brain: Brain, store: PolicyStore, cases: CaseBook, today: Callable[[], date]):
        self.brain, self.store, self.cases, self.today = brain, store, cases, today
        self._extractive = OfflineBrain()

    def compile(self, checkpointer=None):
        graph = StateGraph(ConversationState, context_schema=TurnContext)
        end = "guard_output"
        for node, destinations in (
            (self.guard_input, ("supervisor", "apply_selection", end)),
            (self.apply_selection, ("assess", "submit_case", "confirm_card", "block_card", end)),
            (self.supervisor, ("transaction_agent", "policy_agent", "card_agent", "status_agent", "responder")),
            (self.transaction_agent, ("assess", end)),
            (self.assess, (end,)),
            (self.submit_case, (end,)),
            (self.policy_agent, (end,)),
            (self.card_agent, (end,)),
            (self.confirm_card, (end,)),
            (self.block_card, (end,)),
            (self.status_agent, (end,)),
            (self.responder, (end,)),
        ):
            graph.add_node(node.__name__, node, destinations=destinations)
        graph.add_node(end, self.guard_output)
        graph.add_edge(START, "guard_input")
        graph.add_edge(end, END)
        return graph.compile(checkpointer=checkpointer)

    # -- guardrails ------------------------------------------------------------------------------

    async def guard_input(self, state: ConversationState) -> Command:
        step = Step({**state, "trace": []}, "guard_input")
        text, masked, lang = state.get("text") or "", state.get("masked") or [], state["lang"]
        verdict = injection.inspect(text)
        selection = state.get("selection")
        update: dict[str, Any] = {
            "text": text, "selection": selection, "reply": "", "options": [], "citations": [], "intent": None,
            "blocked": verdict.kind, "case_id": None, "draft": state.get("draft") or {}, "awaiting": state.get("awaiting"),
            "history": [{"role": "customer", "text": self._label(state, selection) if selection else text}]}
        if verdict.blocked:
            update["trace"] = step.done(both("step.blocked"), kind=verdict.kind, masked=masked)
            return say(tell(lang, "chat.blocked"), **update)
        # A typed "evet" counts as the button, but only right after we asked for a confirmation.
        # "vazgeçtim" works at any step.
        if not selection and state.get("awaiting") and (answer := yes_no(text)) is not None:
            if not answer:
                update["selection"] = selection = {"kind": "confirm", "id": "no"}
            elif state["awaiting"] in ("confirm", "card_confirm"):
                update["selection"] = selection = {"kind": "confirm", "id": "yes"}
        update["trace"] = step.done(both("step.masked" if masked else "step.clean"), masked=masked)
        return Command(goto="apply_selection" if selection else "supervisor", update=update)

    @staticmethod
    def _label(state: ConversationState, selection: dict[str, str]) -> str:
        """Show the label we offered, not whatever text the client sent along."""
        for entry in reversed(state.get("history", [])):
            for offered in entry.get("options", []):
                if (offered["kind"], offered["id"]) == (selection.get("kind"), selection.get("id")):
                    return offered["label"]
        return tell(state["lang"], "button.invalid")

    async def guard_output(self, state: ConversationState) -> ConversationState:
        """Last look at the text, whoever wrote it."""
        reply = pii.mask(state["reply"], state["lang"]).text
        entry = {"role": "assistant", "text": reply, "options": state.get("options", []),
                 "citations": state.get("citations", []), "case_id": state.get("case_id")}
        return {"reply": reply, "history": [entry], "selection": None}

    # -- routing ---------------------------------------------------------------------------------

    async def supervisor(self, state: ConversationState) -> Command:
        step = Step(state, "supervisor")
        route = await self.brain.route(state["text"], state.get("awaiting"), state["lang"])
        draft = dict(state["draft"])
        reason = route.reason.value if route.reason else None
        if route.intent == "dispute":
            if state.get("awaiting") in ("transaction", "reason"):  # still answering our question
                draft["reason"] = reason or draft.get("reason")
                draft["note"] = f"{draft.get('note', '')} {state['text']}".strip()
            else:
                draft = {"reason": reason, "note": state["text"]}
        target = {"dispute": "transaction_agent", "policy": "policy_agent", "card_block": "card_agent",
                  "status": "status_agent"}.get(route.intent, "responder")
        trace = step.done(both("step.routed", target=target), intent=route.intent, reason=reason, model=route.by)
        return Command(goto=target, update={"intent": route.intent, "draft": draft, "trace": trace})

    async def apply_selection(self, state: ConversationState) -> Command:
        """A button was pressed. Only accept what was really offered at this point."""
        step = Step(state, "apply_selection")
        awaiting, draft, lang = state.get("awaiting"), dict(state["draft"]), state["lang"]
        kind, id_ = state["selection"].get("kind"), state["selection"].get("id", "")
        trace = step.done(both("step.choice"), kind=kind, id=id_)

        if kind == "transaction" and awaiting == "transaction" and id_ in draft.get("candidates", []):
            return Command(goto="assess", update={"draft": {**draft, "transaction_id": id_}, "trace": trace})
        if kind == "reason" and awaiting == "reason" and id_ in {r.value for r in Reason}:
            return Command(goto="assess", update={"draft": {**draft, "reason": id_}, "trace": trace})
        if kind == "card" and awaiting == "card" and id_ in draft.get("cards", {}):
            return Command(goto="confirm_card", update={"draft": {**draft, "card_id": id_}, "trace": trace})
        if kind == "confirm" and id_ == "yes" and awaiting in ("confirm", "card_confirm"):
            return Command(goto="submit_case" if awaiting == "confirm" else "block_card", update={"trace": trace})
        if kind == "confirm" and id_ == "no" and awaiting:
            return say(tell(lang, "chat.cancelled"), **IDLE, trace=trace)
        return say(tell(lang, "chat.expired_choice"), **IDLE, trace=trace)

    # -- dispute path ----------------------------------------------------------------------------

    async def transaction_agent(self, state: ConversationState, runtime: Run) -> Command:
        tools, draft, lang = runtime.context.tools, dict(state["draft"]), state["lang"]
        step = Step(state, "transaction_agent", tools)
        if state.get("awaiting") == "reason" and draft.get("reason") and draft.get("transaction_id"):
            return Command(goto="assess", update={"trace": step.done(both("step.already_chosen"))})  # they typed the reason

        found = await self.brain.find_transactions(state["text"], self.today(), tools, lang)
        rows = second_charge(found.transactions, Reason(draft["reason"]) if draft.get("reason") else None)
        rows = [r for r in rows if r["transaction_id"] in draft.get("candidates", [])] or rows
        trace = step.done(both("step.found", n=len(rows)), model=found.by, candidates=[r["transaction_id"] for r in rows[:MAX_OPTIONS]])
        if not rows:
            return say(tell(lang, "chat.no_match"),
                       awaiting="transaction", draft={**draft, "candidates": []}, trace=trace)
        if len(rows) > 1:
            shown = rows[:MAX_OPTIONS]
            question = tell(lang, "chat.too_many" if len(rows) > MAX_OPTIONS else "chat.several", shown=MAX_OPTIONS)
            return say(question, awaiting="transaction",
                       options=[option("transaction", r["transaction_id"], describe(r, lang)) for r in shown],
                       draft={**draft, "candidates": [r["transaction_id"] for r in shown]}, trace=trace)
        return Command(goto="assess", update={"draft": {**draft, "transaction_id": rows[0]["transaction_id"]}, "trace": trace})

    async def assess(self, state: ConversationState, runtime: Run) -> Command:
        """Facts from the bank, decision from the rules. No model in this step."""
        tools, draft, lang = runtime.context.tools, dict(state["draft"]), state["lang"]
        step = Step(state, "assess", tools)
        facts = await tools.call("get_transaction", {"transaction_id": draft["transaction_id"]})
        if not facts["ok"]:
            return say(refusal(lang, facts["error"]), **IDLE, trace=step.done(both("step.unreadable")))
        tx = facts["transaction"]
        if not draft.get("reason"):
            return say(tell(lang, "chat.ask_reason", tx=describe(tx, lang)), awaiting="reason",
                       options=[option("reason", r.value, label[lang]) for r, label in REASON_LABELS.items()],
                       draft=draft, trace=step.done(both("step.no_reason")))
        if waiting := self.cases.pending_for(tx["transaction_id"]):
            return say(tell(lang, "chat.already_waiting", case=waiting), **IDLE, case_id=waiting, citations=["PRS-01.6"],
                       trace=step.done(both("step.waiting")))

        decision = decide(tx, Reason(draft["reason"]), self.today())
        draft.update(decision=decision.to_dict(), card_id=tx["card_id"])
        common = {"citations": list(decision.citations), "trace": step.done(
            both("step.rule", rule=decision.rule), outcome=decision.outcome.value, transaction=tx["transaction_id"])}
        reply = [tell(lang, "chat.checked", tx=describe(tx, lang), why=decision.explanation[lang])]
        can_block = decision.block_card and tx["card_status"] == "active"
        if decision.opens_case:
            if can_block:
                reply.append(tell(lang, "chat.will_block", last4=tx["card_last4"]))
            if decision.evidence:
                reply.append(tell(lang, "chat.evidence", evidence=decision.evidence))
            reply.append(tell(lang, "chat.ask_send"))
            return say(" ".join(reply), awaiting="confirm", options=confirm(lang, "button.send"), draft=draft, **common)
        if decision.outcome is Outcome.TOO_EARLY and can_block:
            reply.append(tell(lang, "chat.ask_block_now", last4=tx["card_last4"]))
            return say(" ".join(reply), awaiting="card_confirm", options=confirm(lang, "button.block"), draft=draft, **common)
        return say(" ".join(reply), **IDLE, **common)

    async def submit_case(self, state: ConversationState, runtime: Run) -> Command:
        step = Step(state, "submit_case")
        case_id = await runtime.context.open_case(state["draft"])
        return say(tell(state["lang"], "chat.submitted", case=case_id), **IDLE, case_id=case_id, citations=["PRS-07.1"],
                   trace=step.done(both("step.submitted"), case=case_id))

    # -- other specialists -----------------------------------------------------------------------

    async def policy_agent(self, state: ConversationState) -> Command:
        step, question, lang = Step(state, "policy_agent"), state["text"], state["lang"]
        found = self.store.search(question, lang=lang)
        ids, coverage = [p.id for p in found.passages], round(found.coverage, 2)
        unknown = tell(lang, "chat.no_source")
        if not found.answerable:
            return say(unknown, trace=step.done(both("step.no_source"), coverage=coverage))
        answer = await self.brain.answer_policy(question, found.passages, lang)
        if not answer.answerable:
            return say(unknown, trace=step.done(both("step.not_answered"), retrieved=ids, model=answer.by))
        problems = output.check_answer(answer.answer, answer.citations, {p.id: p.text for p in found.passages}, question)
        if problems:  # quote the clause itself instead
            answer = await self._extractive.answer_policy(question, found.passages)
        return say(answer.answer, citations=answer.citations, trace=step.done(
            both("step.grounded"), retrieved=ids, model=answer.by, coverage=coverage, rejected_draft=problems))

    async def card_agent(self, state: ConversationState, runtime: Run) -> Command:
        tools, lang = runtime.context.tools, state["lang"]
        step = Step(state, "card_agent", tools)
        cards = [c for c in (await tools.call("list_cards")).get("cards", []) if c["status"] == "active"]
        trace = step.done(both("step.cards", n=len(cards)))
        if not cards:
            return say(tell(lang, "chat.no_cards"), **IDLE, trace=trace)
        return say(tell(lang, "chat.which_card"), awaiting="card", citations=["PRS-06.1"],
                   options=[option("card", c["card_id"], f"{tell(lang, c['product'])} •••• {c['last4']}") for c in cards],
                   draft={"cards": {c["card_id"]: c["last4"] for c in cards}}, trace=trace)

    async def confirm_card(self, state: ConversationState) -> Command:
        last4 = state["draft"]["cards"][state["draft"]["card_id"]]
        return say(tell(state["lang"], "chat.confirm_block", last4=last4), awaiting="card_confirm",
                   options=confirm(state["lang"], "button.block"), citations=["PRS-06.3"])

    async def block_card(self, state: ConversationState, runtime: Run) -> Command:
        ctx, card_id = runtime.context, state["draft"]["card_id"]
        step = Step(state, "block_card", ctx.tools)
        result = await ctx.tools.call("block_card", {"card_id": card_id}, approval=ctx.customer_approval("block_card", card_id))
        if not result["ok"]:
            return say(refusal(state["lang"], result["error"]), **IDLE, trace=step.done(both("step.not_blocked")))
        return say(tell(state["lang"], "chat.card_blocked", last4=result["last4"]), **IDLE, citations=["PRS-06.3"],
                   trace=step.done(both("step.card_blocked")))

    async def status_agent(self, state: ConversationState, runtime: Run) -> Command:
        tools, lang = runtime.context.tools, state["lang"]
        step = Step(state, "status_agent", tools)
        disputes = (await tools.call("list_disputes")).get("disputes", [])
        lines = [tell(lang, "chat.status_waiting", case=c["case_id"], merchant=c["transaction"]["merchant"], amount=c["transaction"]["amount"])
                 for c in self.cases.overview() if c["customer"]["id"] == state["customer_id"] and c["status"] == "pending"]
        lines += [tell(lang, "chat.status_open", dispute=d["dispute_id"], merchant=d["merchant"], amount=amounts(round(d["amount_tl"] * 100)))
                  for d in disputes]
        return say("\n".join(lines) or tell(lang, "chat.status_none"), citations=["PRS-01.3"] if lines else [],
                   trace=step.done(both("step.records", n=len(lines))))

    async def responder(self, state: ConversationState) -> Command:
        step = Step(state, "responder")
        reply = tell(state["lang"], "chat.hello" if state["intent"] == "smalltalk" else "chat.out_of_scope")
        return say(reply, trace=step.done(both("step.ready_made")))
