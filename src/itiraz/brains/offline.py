"""Rule-based baseline. No model, no network, always available.

It exists for three reasons: CI and the demo run without a key, the evaluation has a floor that a
language model must beat, and production has something to fall back to when the model is down.
"""

import re
from datetime import date

from ..gateway import CustomerTools
from ..nlu import detect_reason, has_term, mentions, parse_amounts, parse_dates
from ..rag.store import Passage
from ..rules import Reason
from ..textnorm import fold
from ..texts import Lang
from .base import Found, PolicyAnswer, Route

_QUESTION = re.compile(
    r"\?|\b(nedir|nasil|ne kadar|ne zaman|kac (gun|lira|tl|is gunu|yil)|hangi|hakkim var mi|sart mi|gerekir mi|gerekiyor mu|lazim mi|miyim|"
    r"mumkun mu|olur mu|edebilir mi\w*|yapabilir mi\w*|sorumlu mu\w*|ne demek|neden|kim karar|kime)\b"
    r"|^(what|how|when|which|who|why|can (i|you|the)|do i|does|am i|will|should i|must i)\b|\bhow (long|much|many)\b")
_CARD_LOST = re.compile(
    r"kart\w*\s+(\w+\s+){0,2}(kaybettim|kaybol|kayip|caldir|calindi|bulamiyorum|dusurdum|kapat|bloke|iptal et)|(kapat|bloke)\w*\s+(\w+\s+)?kart"
    r"|\b(lost|lose|stole|missing|block|freeze|find|cancel)\w*\s+(\w+\s+){0,2}(card|wallet)\b|\b(card|wallet)\s+(\w+\s+){0,2}(lost|stolen|missing)\b")
_STATUS = re.compile(r"(itiraz|basvuru|kayd)\w*\s+(\w+\s+){0,2}(durum|ne oldu|ne asamada|sonuclandi mi|ne halde|hangi asamada|acildi mi)|basvurular\w*\s+(goster|listele)|itirazlar\w*\s+(goster|listele|neler)"
    r"|\b(status|progress|outcome|result|happened|update)\b\s+(\w+\s+){0,3}(dispute|application|case)|\b(dispute|application|case)s?\s+(\w+\s+){0,2}(status|progress)"
    r"|\b(show|list)\s+(\w+\s+){0,2}(disputes|applications|cases)\b|\b(where|how) is my (dispute|application|case)")
_HELLO = (r"(?:merhaba|selam|selamlar|iyi (?:gunler|aksamlar|sabahlar)|gunaydin|tesekkur\w*(?: ederim)?|sag ?ol\w*|eyvallah|kolay gelsin|nasilsin\w*"
          r"|(?:hi|hello|hey)(?: there)?|good (?:morning|afternoon|evening|day)|thank(?:s| you)(?: very much| so much)?)")
_GREETING = re.compile(rf"^{_HELLO}(?:[\s!.,]+{_HELLO})*[\s!.,]*$")
_DOMAIN = ("itiraz", "kart", "işlem", "harcama", "çekim", "çekilmiş", "çekildi", "çekilen", "ekstre", "hesap özeti", "iade", "abonelik",
           "provizyon", "şifre", "kod", "asistan", "banka", "kanun", "sipariş", "ürün", "kimlik", "veri", "cvv", "fatura", "belge", "uzman",
           "dispute", "card", "cards", "charge", "payment", "transaction", "purchase", "statement", "refund", "subscription", "password",
           "code", "codes", "assistant", "law", "order", "delivery", "receipt", "officer", "pending")


class OfflineBrain:
    name = "offline"

    async def route(self, text: str, awaiting: str | None, lang: Lang = "tr") -> Route:
        plain = fold(text).strip()
        reason = detect_reason(text)
        specific = bool(parse_amounts(text) or re.search(
            r"\b(dun|bugun|gecen|gun once|hafta once|yesterday|today|last (night|week|month)|(days?|weeks?) ago)\b", plain))
        question = bool(_QUESTION.search(plain))

        if _GREETING.match(plain):
            return Route("smalltalk")
        if _STATUS.search(plain):
            return Route("status")
        if _CARD_LOST.search(plain) and not question and not specific:
            return Route("card_block")
        if question and not specific:
            return Route("policy")  # retrieval refuses questions the documents do not cover
        if reason or (specific and (awaiting or has_term(text, *_DOMAIN))):
            return Route("dispute", reason)
        if has_term(text, "itiraz", "dispute") and not question:
            return Route("dispute")
        if awaiting in ("transaction", "reason") and not question:
            return Route("dispute")
        return Route("policy" if has_term(text, *_DOMAIN) else "out_of_scope")

    async def find_transactions(self, text: str, today: date, tools: CustomerTools, lang: Lang = "tr") -> Found:
        result = await tools.call("search_transactions", {"limit": 60})
        rows = result.get("transactions", [])
        amounts, dates = parse_amounts(text), parse_dates(text, today)
        if detect_reason(text) is Reason.SUBSCRIPTION:
            dates = None  # "geçen ay iptal ettim" dates the cancellation, not the charge

        def by_merchant(row):
            return mentions(text, row["merchant"]) > 0

        def by_amount(row):
            return any(a.matches(round(row["amount_tl"] * 100)) for a in amounts)

        def by_date(row):
            return dates is not None and dates[0] <= date.fromisoformat(row["occurred_at"][:10]) <= dates[1]

        # Strongest combination of clues first, then relax. A date alone is the weakest clue.
        named = any(by_merchant(r) for r in rows)
        for clues in ([by_merchant, by_amount, by_date], [by_merchant, by_amount], [by_merchant, by_date],
                      [by_amount, by_date], [by_merchant], [by_amount], [by_date]):
            if named and by_merchant not in clues:
                continue  # a shop was named: never offer a different shop
            hits = [r for r in rows if all(clue(r) for clue in clues)]
            if hits:
                return Found(hits)
            if amounts and clues == [by_amount]:
                break  # an amount was given and nothing has it: ask, do not guess from the date
        return Found([])

    async def answer_policy(self, question: str, passages: list[Passage], lang: Lang = "tr") -> PolicyAnswer:
        """Extractive: quote the best clause word for word, so nothing can be invented."""
        best = passages[0]
        return PolicyAnswer(best.text, [best.id])


def second_charge(rows: list[dict], reason: Reason | None) -> list[dict]:
    """For a double charge the customer means the later of the two identical rows."""
    if reason is Reason.DUPLICATE and len(rows) == 2 and len({(r["merchant"], r["amount_tl"]) for r in rows}) == 1:
        return [max(rows, key=lambda r: r["occurred_at"])]
    return rows
