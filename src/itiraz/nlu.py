"""Small parsers for amounts, dates and merchant mentions, in Turkish and English.

They power the offline baseline, and they are the fallback when the language model is down.
"""

import difflib
import re
from dataclasses import dataclass
from datetime import date, timedelta

from .rules import Reason
from .textnorm import fold, stem, tokens

_UNITS = {"bir": 1, "iki": 2, "uc": 3, "dort": 4, "bes": 5, "alti": 6, "yedi": 7, "sekiz": 8, "dokuz": 9}
_TENS = {"on": 10, "yirmi": 20, "otuz": 30, "kirk": 40, "elli": 50, "altmis": 60, "yetmis": 70, "seksen": 80, "doksan": 90}
_MONTHS = {"ocak": 1, "subat": 2, "mart": 3, "nisan": 4, "mayis": 5, "haziran": 6, "temmuz": 7, "agustos": 8,
           "eylul": 9, "ekim": 10, "kasim": 11, "aralik": 12}
_WEEKDAYS = {"pazartesi": 0, "sali": 1, "carsamba": 2, "persembe": 3, "cuma": 4, "cumartesi": 5, "pazar": 6}
_UNITS_EN = {"a": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_MONTHS_EN = {m: i for i, m in enumerate(("january", "february", "march", "april", "may", "june", "july", "august", "september",
                                          "october", "november", "december"), 1)}
_WEEKDAYS_EN = {d: i for i, d in enumerate(("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"))}

_CURRENCY = r"(?:tl|lira|try|₺)"
_AMOUNT = re.compile(
    rf"(?<![\d.,/])(?P<num>\d{{1,3}}(?:\.\d{{3}})+(?:,\d{{1,2}})?|\d{{1,3}}(?:,\d{{3}})+(?:\.\d{{1,2}})?|\d+(?:[.,]\d{{1,2}})?)(?P<bin>\s*(?:bin|thousand\b|k\b))?(?:\s*(?P<more>\d{{1,3}}))?\s*(?P<cur>{_CURRENCY})?(?![\d/])")
_NOT_MONEY = re.compile(r"^\s*(?:gun|hafta|ay|yil|kere|kez|defa|adet|numara|saat|\.|:|['’]?(?:te|ta|de|da|si|sinde|inde|unde)\b|(?:days?|weeks?|months?|years?|hours?|times|pieces|am|pm|st|nd|rd|th)\b)")
_ENGLISH_NUMBER = re.compile(r"\d{1,3}(,\d{3})+(\.\d{1,2})?")
_APPROX = re.compile(r"(yaklasik|civar|kusur|asagi yukari|gibi bir|falan|tahminen|\b(about|around|roughly|approximately|some)\b)")


@dataclass(frozen=True)
class AmountHint:
    kurus: int
    approximate: bool = False

    def matches(self, kurus: int) -> bool:
        if self.approximate:
            return abs(kurus - self.kurus) <= max(self.kurus * 0.12, 5000)
        return abs(kurus - self.kurus) < 100  # people leave the kuruş out


def _spoken_numbers(text: str) -> list[int]:
    """'sekiz yüz kırk iki lira' -> 842. Only when a currency word follows."""
    found, total, part, seen = [], 0, 0, False
    for word in re.findall(r"[a-z]+", text):
        base = re.sub(r"(lik|luk|lira\w*)$", "", word) or word
        if word in _UNITS or word in _TENS:
            part += _UNITS.get(word, 0) + _TENS.get(word, 0)
            seen = True
        elif word == "yuz":
            part, seen = max(part, 1) * 100, True
        elif word == "bin":
            total, part, seen = (total + max(part, 1)) * 1000, 0, True
        else:
            if seen and (word.startswith("lira") or word == "tl" or base == "tl") and total + part >= 10:
                found.append(total + part)
            total, part, seen = 0, 0, False
    return found


def parse_amounts(text: str) -> list[AmountHint]:
    plain = fold(text)
    approximate = bool(_APPROX.search(plain))
    hints = []
    for m in _AMOUNT.finditer(plain):
        raw = m["num"]
        if _ENGLISH_NUMBER.fullmatch(raw):
            raw = raw.replace(",", "")  # 4,899.90
        value = float(raw.replace(".", "").replace(",", ".")) if "," in raw or re.fullmatch(r"\d{1,3}(\.\d{3})+", raw) else float(raw)
        if m["bin"]:
            value = value * 1000 + int(m["more"] or 0)
        elif m["more"]:
            continue
        if not m["cur"] and not m["bin"]:
            rest = plain[m.end():]
            if value < 50 or _NOT_MONEY.match(rest) or re.match(rf"\s*({'|'.join(_MONTHS)})", rest) or 1990 <= value <= 2100:
                continue
        hints.append(AmountHint(round(value * 100), approximate))
    if not hints:
        hints = [AmountHint(v * 100, approximate) for v in _spoken_numbers(plain)]
    return hints


def parse_dates(text: str, today: date) -> tuple[date, date] | None:
    """The day or range the customer means, or None."""
    plain = fold(text)

    def around(days: int, slack: int = 0) -> tuple[date, date]:
        centre = today - timedelta(days=days)
        return centre - timedelta(days=slack), min(centre + timedelta(days=slack), today)

    if m := re.search(r"\b(\d{1,2})[./](\d{1,2})(?:[./](\d{4}))?\b", plain):
        day, month, year = int(m[1]), int(m[2]), int(m[3] or today.year)
        if 1 <= month <= 12 and 1 <= day <= 31:
            return _single_day(year, month, day, today, explicit_year=bool(m[3]))
    if m := re.search(rf"\b(\d{{1,2}})\s*({'|'.join(_MONTHS)})", plain):
        return _single_day(today.year, _MONTHS[m[2]], int(m[1]), today)
    if m := re.search(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({'|'.join(_MONTHS_EN)})\b", plain):
        return _single_day(today.year, _MONTHS_EN[m[2]], int(m[1]), today)
    if m := re.search(rf"\b({'|'.join(_MONTHS_EN)})\s+(\d{{1,2}})(?:st|nd|rd|th)?\b", plain):
        return _single_day(today.year, _MONTHS_EN[m[1]], int(m[2]), today)
    if re.search(r"\b(evvelsi|evvelki|onceki) gun\b|\bday before yesterday\b", plain):
        return around(2)
    if re.search(r"\bdun\b|\bdunku\b|\byesterday\b|\blast night\b", plain):
        return around(1)
    if re.search(r"\bbugun\b|\bbu sabah\b|\bbu aksam\b|\baz once\b|\bdemin\b|\btoday\b|\bthis morning\b|\bjust now\b", plain):
        return around(0)
    count = r"(\d{1,3}|bir|iki|uc|dort|bes|alti|yedi|sekiz|dokuz|on|yirmi)"
    if m := re.search(rf"\b{count}\s*(gun|hafta|ay)\s*(kadar\s*)?once", plain):
        n = int(m[1]) if m[1].isdigit() else {**_UNITS, **_TENS}[m[1]]
        return {"gun": around(n, 0 if n <= 3 else 1), "hafta": around(n * 7, 3), "ay": around(n * 30, 12)}[m[2]]
    if m := re.search(rf"\b(\d{{1,3}}|{'|'.join(_UNITS_EN)})\s+(day|week|month)s?\s+ago\b", plain):
        n = int(m[1]) if m[1].isdigit() else _UNITS_EN[m[1]]
        return {"day": around(n, 0 if n <= 3 else 1), "week": around(n * 7, 3), "month": around(n * 30, 12)}[m[2]]
    if re.search(r"\bgecen hafta\b|\blast week\b", plain):
        monday = today - timedelta(days=today.weekday())
        return monday - timedelta(days=7), monday - timedelta(days=1)
    if re.search(r"\bbu hafta\b|\bthis week\b", plain):
        return today - timedelta(days=today.weekday()), today
    if re.search(r"\bgecen ay\b|\blast month\b", plain):
        last = today.replace(day=1) - timedelta(days=1)
        return last.replace(day=1), last
    if re.search(r"\bbu ay\b|\bthis month\b", plain):
        return today.replace(day=1), today
    if m := re.search(rf"\b({'|'.join(_WEEKDAYS)})(?:\s+gunu|\s+aksami|\s+sabahi)\b", plain):
        return around((today.weekday() - _WEEKDAYS[m[1]]) % 7 or 7)
    if m := re.search(rf"\b(?:on|last)\s+({'|'.join(_WEEKDAYS_EN)})\b", plain):
        return around((today.weekday() - _WEEKDAYS_EN[m[1]]) % 7 or 7)
    return None


def _single_day(year: int, month: int, day: int, today: date, explicit_year: bool = False) -> tuple[date, date] | None:
    try:
        found = date(year, month, day)
        if found > today and not explicit_year:
            found = date(year - 1, month, day)
    except ValueError:
        return None
    return found, found


def mentions(text: str, merchant: str) -> float:
    """How clearly `text` names `merchant` (0..1). Tolerates suffixes, spacing and typos."""
    words = tokens(text)
    grams = words + ["".join(pair) for pair in zip(words, words[1:], strict=False)]
    best = 0.0
    for part in [w for w in tokens(merchant) if len(w) >= 4] + ["".join(tokens(merchant))]:
        for gram in grams:
            if len(gram) < 4:
                continue
            if gram.startswith(part):
                return 1.0
            cut = gram[: len(part) + 1]
            best = max(best, difflib.SequenceMatcher(None, cut, part).ratio())
    return best if best >= 0.82 else 0.0


_REASONS: list[tuple[Reason, str]] = [
    (Reason.SUBSCRIPTION, r"(abonelig|uyelig|abonelik|uyelik)\w*.{0,60}(iptal|sonlandir|kapat|cikmis|birak)|(iptal|sonlandir)\w*.{0,60}(abonelig|uyelig|abonelik|uyelik)|iptal et\w+ (halde|ragmen)"),
    (Reason.DUPLICATE, r"(iki|2|cift|uc|3)\s*(kere|kez|defa|sefer)|cift cek|mukerrer|(tekrar|yeniden|ikinci kez|ust uste) (para )?cek|ayni (tutar|islem|para)\w* (iki|2|tekrar)"),
    (Reason.NOT_RECEIVED, r"(gelmedi|ulasmadi|teslim (edilmedi|almadim|olmadi)|elime gecmedi|kargo\w* (yok|kayip|cikmadi)|hala (yok|bekliyorum|gelme)|gondermedi|gonderilmedi)"),
    (Reason.UNAUTHORIZED, r"(ben (yapmadim|almadim|cekmedim|harcamadim)|yapmadigim|bana ait degil|benim degil|bilgim (disinda|yok)|haberim (yok|olmadan)|tanimiyorum|tanimadigim|bilmedigim|dolandir|calin(di|mis)|kopyalan|izinsiz|izni?m olmadan|onayim olmadan|yetkisiz|kim (yapti|cekti)|hic (alisveris|islem) yapmad|boyle bir (sey|alisveris|islem|harcama) yapmad|ben degilim)"),
    (Reason.WRONG_AMOUNT, r"(fazla (cek|para|tutar|al)|yanlis (tutar|cek|fiyat)|farkli (tutar|cek)|eksik indirim|olmasi gereken(den)?|fazladan|yerine .{0,25}cek|hatali (tutar|cek))"),
]


_NOT = r"\b(?:not|never|no|\w+n\W?t)\s+(?:yet\s+)?(?:been\s+)?"
_REASONS_EN: list[tuple[Reason, str]] = [
    (Reason.SUBSCRIPTION, r"\b(subscription|membership)\b.{0,60}\b(cancel|ended|stopped|quit)|\bcancel\w*\b.{0,60}\b(subscription|membership)"),
    (Reason.DUPLICATE, r"\b(twice|two times|2 times|duplicate|second time|double[ -]?(charg|bill|payment)\w*|charged (me )?again)\b"),
    (Reason.NOT_RECEIVED, rf"{_NOT}(arriv|came\b|come\b|receiv|deliver|shipped|shown up|turned up|got\b)|still waiting for"),
    (Reason.UNAUTHORIZED, rf"{_NOT}(make|made|do|did|buy|bought|authori[sz]|approve|order|spen[dt]|recogni[sz]|me\b|mine\b|my (purchase|payment|transaction))|\bunrecogni[sz]ed|\bunauthori[sz]ed|\bunknown (charge|payment|transaction|merchant)|\b(fraud|scam|hack|clon|stole|copied)|\bsomeone (else )?(used|has used|is using)|\bwithout my (knowledge|consent|permission|approval)|\b(no idea|know nothing about)"),
    (Reason.WRONG_AMOUNT, r"\b(wrong|incorrect|different) (amount|price|total)|\bovercharged|\bcharged (me )?(too much|more)|\btoo much\b|\binstead of\b|\bshould have been\b|\b(bill|price|total|receipt)\b.{0,40}\b(was|said|is)\b.{0,30}\bbut\b"),
]


def detect_reason(text: str) -> Reason | None:
    plain = fold(text)
    return next((reason for reason, pattern in [*_REASONS, *_REASONS_EN] if re.search(pattern, plain)), None)


_YES = {"evet", "onayliyorum", "onay", "tamam", "olur", "kabul", "evet onayliyorum", "tamam onayliyorum", "evet lutfen", "gonder", "evet gonder",
        "yes", "yes please", "yes send it", "yes block it", "i confirm", "yes i confirm", "confirm", "ok", "okay"}
_NO = {"hayir", "vazgectim", "iptal", "istemiyorum", "gerek yok", "hayir istemiyorum", "kalsin", "bosver", "no", "no thanks",
       "no thank you", "cancel", "never mind", "nevermind"}


def yes_no(text: str) -> bool | None:
    """Consent is only read from a short, unambiguous message."""
    plain = " ".join(tokens(text))
    return True if plain in _YES else False if plain in _NO else None


def has_term(text: str, *words: str) -> bool:
    present = {stem(t) for t in tokens(text)}
    return any(stem(fold(w)) in present for w in words)
