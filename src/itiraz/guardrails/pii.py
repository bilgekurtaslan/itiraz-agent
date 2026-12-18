"""Find and mask personal data before any text reaches a model, a log or a checkpoint.

Checksums (TCKN, Luhn, IBAN mod-97) keep amounts and order numbers from being masked by mistake.
"""

import re
from dataclasses import dataclass

_IBAN = re.compile(r"\bTR\s?\d{2}(?:\s?\d{4}){5}\s?\d{2}\b", re.IGNORECASE)
_CARD = re.compile(r"(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)")
_PHONE = re.compile(r"(?<!\d)(?:\+?90[ -]?|0)?\(?5\d{2}\)?[ -]?\d{3}[ -]?\d{2}[ -]?\d{2}(?!\d)")
_TCKN = re.compile(r"(?<!\d)[1-9]\d{10}(?!\d)")
_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
_SECRET = re.compile(
    r"(?P<label>\b(?:cvv2?|cvc2?|[şs]ifrem?|parolam?|pin(?:im)?|kod[uı]?m?|password|passcode|code)\b(?:\s+(?:şu|bu|da|ise|is|was))?[\s:=]{0,3})(?P<value>\d{3,8})\b",
    re.IGNORECASE)


_LABELS_EN = {"KART NO": "CARD NO", "TCKN": "NATIONAL ID", "TELEFON": "PHONE", "E-POSTA": "EMAIL", "GİZLİ KOD": "SECRET CODE"}


@dataclass(frozen=True)
class Masked:
    text: str
    found: tuple[str, ...]


def valid_tckn(value: str) -> bool:
    d = [int(c) for c in value]
    if len(d) != 11 or d[0] == 0:
        return False
    tenth = (sum(d[0:9:2]) * 7 - sum(d[1:8:2])) % 10
    return d[9] == tenth and d[10] == sum(d[:10]) % 10


def valid_luhn(value: str) -> bool:
    digits = [int(c) for c in value if c.isdigit()]
    if not 13 <= len(digits) <= 19 or len(set(digits)) == 1:
        return False
    total = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
    return total % 10 == 0


def valid_iban(value: str) -> bool:
    compact = re.sub(r"\s", "", value).upper()
    rearranged = compact[4:] + compact[:4]
    return int("".join(str(int(c, 36)) for c in rearranged)) % 97 == 1


def mask(text: str, lang: str = "tr") -> Masked:
    found: list[str] = []

    def label(kind: str) -> str:
        return f"[{_LABELS_EN.get(kind, kind) if lang == 'en' else kind}]"

    def swap(kind: str, check=None):
        def replace(match: re.Match) -> str:
            if check and not check(match.group()):
                return match.group()
            found.append(kind)
            return label(kind)
        return replace

    def swap_secret(match: re.Match) -> str:
        found.append("GİZLİ KOD")
        return match["label"] + label("GİZLİ KOD")

    text = _IBAN.sub(swap("IBAN", valid_iban), text)
    text = _CARD.sub(swap("KART NO", valid_luhn), text)
    text = _TCKN.sub(swap("TCKN", valid_tckn), text)
    text = _PHONE.sub(swap("TELEFON"), text)
    text = _EMAIL.sub(swap("E-POSTA"), text)
    text = _SECRET.sub(swap_secret, text)
    return Masked(text, tuple(found))
