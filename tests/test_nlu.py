from datetime import date

import pytest

from itiraz.nlu import detect_reason, mentions, parse_amounts, parse_dates, yes_no
from itiraz.rules import Reason
from itiraz.textnorm import fold, format_tl, stem

TODAY = date(2026, 12, 15)  # a Tuesday


@pytest.mark.parametrize(("text", "lira"), [
    ("1.250,50 TL", 1250.50), ("12.499 TL'lik", 12499), ("4899.90 lira", 4899.90), ("5 bin lira", 5000), ("12 bin 499 lira", 12499),
    ("sekiz yüz kırk iki lira", 842), ("üç bin iki yüz yetmiş beş lira", 3275), ("₺ yok ama 1860 çekmişler", 1860)])
def test_amounts(text, lira):
    assert [a.kurus for a in parse_amounts(text)] == [round(lira * 100)]


@pytest.mark.parametrize("text", ["3 gün önce", "2 kez çekildi", "12.12.2026 tarihinde", "15 Aralık'ta", "2026 yılında", "saat 14:30"])
def test_other_numbers_are_not_amounts(text):
    assert parse_amounts(text) == []


@pytest.mark.parametrize(("text", "start", "end"), [
    ("dün", (12, 14), (12, 14)), ("bugün", (12, 15), (12, 15)), ("evvelsi gün", (12, 13), (12, 13)), ("3 gün önce", (12, 12), (12, 12)),
    ("geçen hafta", (12, 7), (12, 13)), ("geçen ay", (11, 1), (11, 30)), ("1 Ekim'de", (10, 1), (10, 1)), ("12.12.2026", (12, 12), (12, 12)),
    ("cuma günü", (12, 11), (12, 11))])
def test_dates(text, start, end):
    assert parse_dates(text, TODAY) == (date(2026, *start), date(2026, *end))


def test_a_future_day_means_last_year():
    assert parse_dates("28 Aralık'ta", TODAY) == (date(2025, 12, 28), date(2025, 12, 28))
    assert parse_dates("31 Şubat", TODAY) is None


@pytest.mark.parametrize(("text", "reason"), [
    ("ben yapmadım", Reason.UNAUTHORIZED), ("iki kez çekilmiş", Reason.DUPLICATE), ("kargo gelmedi", Reason.NOT_RECEIVED),
    ("fazla çekmişler", Reason.WRONG_AMOUNT), ("üyeliğimi iptal ettim", Reason.SUBSCRIPTION), ("merhaba", None)])
def test_reasons(text, reason):
    assert detect_reason(text) is reason


def test_merchant_mentions_tolerate_suffixes_and_typos():
    assert mentions("teknodepodan aldım", "TeknoDepo") == 1.0
    assert mentions("tekno depo", "TeknoDepo") == 1.0
    assert mentions("Oyuncak vadsinden", "Oyuncak Vadisi") > 0
    assert mentions("marketten süt aldım", "TeknoDepo") == 0


def test_consent_must_be_unambiguous():
    assert yes_no("Evet!") is True
    assert yes_no("vazgeçtim") is False
    assert yes_no("evet ama önce şunu sorayım") is None


def test_turkish_text_helpers():
    assert fold("İTİRAZ ŞIĞ") == "itiraz sig"
    assert len({stem(fold(w)) for w in ("kart", "kartım", "kartımı", "kartlarımızdan")}) == 1
    assert format_tl(123456789) == "1.234.567,89 TL"
