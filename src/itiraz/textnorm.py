"""Turkish-aware text normalisation shared by search, retrieval and the guardrails."""

import re
import unicodedata
from datetime import date
from functools import lru_cache

_TURKISH = str.maketrans("İIıŞşĞğÜüÖöÇçÂâÎîÛû", "iiissgguuooccaaiiuu")
_ZERO_WIDTH = re.compile(r"[\u200b-\u200f\u2060\ufeff\u00ad]")
_TOKEN = re.compile(r"[a-z0-9]+")


def fold(text: str) -> str:
    """Lower-case and strip Turkish diacritics, so 'İtiraz', 'ITIRAZ' and 'itiraz' match."""
    text = _ZERO_WIDTH.sub("", unicodedata.normalize("NFKC", text))
    text = unicodedata.normalize("NFD", text.translate(_TURKISH).lower())
    return "".join(c for c in text if not unicodedata.combining(c))


def tokens(text: str) -> list[str]:
    return _TOKEN.findall(fold(text))


_SUFFIXES = sorted(
    ["larimiz", "lariniz", "lerimiz", "leriniz", "larin", "lerin", "lari", "leri", "lar", "ler", "imiz", "iniz", "umuz", "unuz", "nin", "nun", "dan", "den", "tan", "ten", "da", "de", "ta", "te", "yi", "yu", "ya", "ye", "si", "su", "ni", "nu", "na", "ne", "sin", "sun", "im", "in", "um", "un", "i", "u", "e", "a"], key=len, reverse=True)


@lru_cache(maxsize=20_000)
def stem(token: str) -> str:
    """Light Turkish stemmer: peel up to three inflections, then keep five letters.

    Turkish is agglutinative ('kart', 'kartım', 'kartlarınızdan'). The stem does not have to be the right
    dictionary word; it only has to be the same for every form of it. Expects a folded token.
    """
    if token.isdigit():
        return token
    for _ in range(3):
        suffix = next((s for s in _SUFFIXES if token.endswith(s) and len(token) - len(s) >= 3), None)
        if suffix is None:
            break
        token = token[: -len(suffix)]
    return token[:5]


def format_tl(kurus: int) -> str:
    return amounts(kurus)["tr"]


def dates(day: date) -> dict[str, str]:
    """'18.12.2026' in Turkish, '18 Dec 2026' in English."""
    return {"tr": f"{day:%d.%m.%Y}", "en": f"{day.day} {day:%b %Y}"}


def amounts(kurus: int) -> dict[str, str]:
    """'1.250,50 TL' in Turkish, '1,250.50 TL' in English."""
    lira, rest = divmod(abs(kurus), 100)
    english = f"{'-' if kurus < 0 else ''}{lira:,}.{rest:02d} TL"
    return {"tr": english.translate(str.maketrans(",.", ".,")), "en": english}
