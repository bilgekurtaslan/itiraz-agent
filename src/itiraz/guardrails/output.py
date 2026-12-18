"""Checks on model-written text before a customer sees it. Any failure means: use the safe fallback."""

import re

from ..textnorm import fold
from .pii import mask

_PROMISES = re.compile(
    r"(para|tutar|ucret|bedel)\w*\s+(\w+\s+){0,3}(iade edilecek|iade edilmistir|iade edildi|geri odenecek|yatirilacak|yatirildi|hesabiniza gecti)"
    r"|iadeniz\s+(onaylandi|yapildi|gerceklesti)|kesinlikle\s+(iade|geri)|garanti ed(er|iyor)"
    r"|itiraz\w*\s+(kaydi\w*\s+)?(actim|acildi|onaylandi|kabul edildi)"
    r"|(will be|has been|have been|was|is being)\s+(refunded|credited|reimbursed|paid back|returned)"
    r"|\byou(\W?ll| will) (get|receive) (your money|a refund|the money)"
    r"|\brefund\s+(is|was|has been)\s+(approved|issued|made|completed)|\bguarantee"
    r"|\bdispute\s+(was|is|has been)\s+(opened|approved|accepted)|\bi (have )?opened")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_CITATION = re.compile(r"\b(?:PRS|MVZ)-[\d.]+")


def numbers(text: str) -> set[str]:
    """Figures in Turkish notation, normalised: '1.250,50' -> '1250.5', '24' -> '24'."""
    out = set()
    for raw in _NUMBER.findall(text):
        value = raw.replace(".", "").replace(",", ".")
        out.add(value.rstrip("0").rstrip(".") if "." in value else value)
    return out


def check_answer(answer: str, citations: list[str], passages: dict[str, str], question: str = "") -> list[str]:
    """Return the list of problems; an empty list means the answer may be shown."""
    problems = []
    if not answer.strip():
        problems.append("bos_yanit")
    if not citations or any(c not in passages for c in citations):
        problems.append("gecersiz_kaynak")
    if mask(answer).found:
        problems.append("kisisel_veri")
    if _PROMISES.search(fold(answer)):
        problems.append("yetkisiz_vaat")
    # Every figure (days, TL, article numbers) must come from a cited passage or the question itself.
    allowed = numbers(" ".join([*(passages[c] for c in citations if c in passages), question]))
    invented = numbers(_CITATION.sub("", answer)) - allowed
    if invented:
        problems.append("dayanaksiz_sayi:" + ",".join(sorted(invented)))
    return problems
