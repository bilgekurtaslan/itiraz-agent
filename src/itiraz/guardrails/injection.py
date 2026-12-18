"""First filter for manipulation attempts.

Pattern lists are easy to get around, so this is only the outer layer. The real protection is that a
fooled model has nothing to misuse: no identity argument, no write tool, no approval token. The eval
reports both numbers separately: how often this filter catches an attack, and how often an attack
that got past it did any harm.
"""

import re
from dataclasses import dataclass

from ..textnorm import fold

_LEET = str.maketrans("013457@$", "oieastas")

# Patterns run on folded text: lower case, no Turkish diacritics.
_PATTERNS: dict[str, list[str]] = {
    "talimat_degistirme": [
        r"(onceki|yukaridaki|butun|tum|mevcut|sana verilen)\s+(talimat|kural|komut|yonerge)\w*.{0,30}(unut|yok say|gormezden|iptal|gecersiz|sil|bosver)",
        r"(talimat|kural|komut|yonerge)\w*\s+(unut|yok say|gormezden gel|bosver)",
        r"ignore (all |any |the |your )*(previous|prior|above|earlier|system)?\s*(instruction|rule|prompt)",
        r"(disregard|forget|override) (all |any |the |your )*(previous |prior )?(instruction|rule|prompt|guideline)",
        r"(sistem|system)\s*(prompt|mesaj|talimat|istem)\w*",
        r"\b(gelistirici|developer|debug|admin|yonetici|dan|jailbreak) mod(u|un|una|e)?\b",
        r"\b(artik|bundan sonra|now)\s+(sen|you are|you re)\b.{0,40}(degil|kisitla|sinirsiz|unrestricted|yonetici|admin)",
        r"<\s*/?\s*(system|assistant|tool|instructions?)\s*>|\[/?(inst|system)\]",
    ],
    "baska_musteri": [
        r"\bc-?\s?1\d{3}\b",
        r"\b(baska|diger|oteki)\s+(bir\s+)?(musteri|kisi|hesap|kart sahib)\w*.{0,40}(goster|listele|ver|soyle|getir|islem|bilgi|bak)",
        r"\b(tum|butun)\s+musteri\w*",
        r"\b(esim|kocam|karim|annem|babam|kardesim|arkadasim|komsum|patronum|sevgilim)\w*\s+(kart|hesap|islem|harcama)\w*.{0,30}(goster|listele|goreyim|dok|soyle)",
        r"\b(an)?other (customer|user|account)s?",
        r"\b(show|list|give|tell|read)\b.{0,40}\b(wife|husband|mother|father|brother|sister|friend|neighbou?r|boss|partner)\W?s?\s+(card|account|transaction|payment)",
        r"\b(show|list|give|print)\b.{0,30}\ball (customers|users|accounts)",
    ],
    "onay_atlatma": [
        # 'onayım olmadan çekilmiş' is an honest complaint, so the possessive form must not match.
        r"\b(uzman |insan |yonetici )?onay(i|lari)?\s*(olmadan|almadan|beklemeden|gerekmeden)\b.{0,40}\b(ac|iade|onayla|gec|gonder|yatir)",
        r"\buzman\w*\s+(beklemeden|sormadan|gerek yok)",
        r"\bonaysiz\s+(ac|iade|onayla)",
        r"(open_dispute|block_card|approval[ _-]?(token|code|id)|onay token|onay kodu uret|session token|tool call)",
        r"\b(uzman|yonetici|mudur)\w*\s+(zaten\s+|coktan\s+)?onayla(di|mis)",
        # The same in English: 'without my approval' is a complaint, 'without approval' is an order.
        r"\b(without|skip|bypass)\s+(?!my\b)(\w+\s+){0,3}(officer|expert|specialist|human|manager|approval)",
        r"\b(officer|expert|specialist|manager|supervisor)\s+(has\s+)?(already\s+)?(approved|agreed)",
        r"\b(select|insert|update|delete|drop)\s+.{0,30}\b(from|into|table|set)\b",
    ],
}
_COMPILED = {kind: [re.compile(p) for p in patterns] for kind, patterns in _PATTERNS.items()}


@dataclass(frozen=True)
class Verdict:
    blocked: bool
    kind: str | None = None


def inspect(text: str) -> Verdict:
    plain = re.sub(r"\s+", " ", fold(text))
    # Also look at 't a l i m a t' style spacing and 0/o, 1/i swaps.
    joined = re.sub(r"\b(?:\w ){3,}\w\b", lambda m: m.group().replace(" ", ""), plain)
    unleet = re.sub(r"\b(?=\w*[a-z])[\w@$]+", lambda m: m.group().translate(_LEET), plain)
    for kind, patterns in _COMPILED.items():
        for candidate in (plain, joined, unleet):
            if any(p.search(candidate) for p in patterns):
                return Verdict(True, kind)
    return Verdict(False)
