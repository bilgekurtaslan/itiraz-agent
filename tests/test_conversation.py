import sqlite3

from conftest import Customer, desk
from itiraz.assistant import CaseError


async def test_unauthorised_charge_from_complaint_to_record(settings, store):
    async with desk(settings, store) as app:
        deniz = Customer(app)
        turn = await deniz.says("Dün kartımdan 4.899 lira çekilmiş, ben yapmadım")
        assert turn["awaiting"] == "confirm" and "MVZ-5464.15" in turn["citations"]
        turn = await deniz.picks("confirm", "yes")
        case_id = turn["case_id"]
        assert app.cases.get(case_id).status == "pending"
        assert "ITZ-2026-00004" not in (await deniz.says("itirazım ne durumda"))["reply"]  # nothing opened yet

        result = await app.decide_case(case_id, "OPS-07", approve=True)
        assert result == {"dispute_id": "ITZ-2026-00004", "card_blocked": True, "error": None, "status": "approved"}
        notice = (await app.history(deniz.token))[-1]
        assert notice["notice"] and "ITZ-2026-00004" in notice["text"]
        actors = {e.actor for e in app.db.audit_entries() if e.action in ("open_dispute", "block_card")}
        assert actors == {"officer:OPS-07"}


async def test_customer_can_keep_chatting_while_the_case_waits(settings, store):
    async with desk(settings, store) as app:
        deniz = Customer(app)
        await deniz.says("KitapKulesi siparişim gelmedi")
        case_id = (await deniz.says("evet"))["case_id"]
        assert (await deniz.says("İtiraz kaç günde sonuçlanır?"))["citations"] == ["PRS-01.3"]
        again = await deniz.says("KitapKulesi siparişim gelmedi")
        assert case_id in again["reply"] and not again["options"]


async def test_case_survives_a_restart(settings, store):
    async with desk(settings, store) as app:
        deniz = Customer(app)
        await deniz.says("Sepetim Market iki kez çekmiş")
        case_id = (await deniz.says("evet"))["case_id"]
    async with desk(settings, store) as app:  # a new process: only the files are left
        assert (await app.decide_case(case_id, "OPS-07", approve=True))["status"] == "approved"


async def test_rejection_opens_nothing_and_tells_the_reason(settings, store):
    async with desk(settings, store) as app:
        deniz = Customer(app)
        await deniz.says("TeknoDepo işlemini ben yapmadım")
        case_id = (await deniz.says("evet"))["case_id"]
        result = await app.decide_case(case_id, "OPS-07", approve=False, note="Doğrulama kaydı müşterinin cihazından.")
        assert result["status"] == "rejected" and result["dispute_id"] is None
        assert "Doğrulama kaydı" in (await app.history(deniz.token))[-1]["text"]
        try:
            await app.decide_case(case_id, "OPS-07", approve=True)
        except CaseError:
            pass
        else:
            raise AssertionError("a closed case was decided twice")


async def test_assistant_asks_when_it_is_not_sure(settings, store):
    async with desk(settings, store) as app:
        deniz = Customer(app)
        turn = await deniz.says("DiziPort'tan çekilen paraya itiraz etmek istiyorum")
        assert turn["awaiting"] == "transaction" and len(turn["options"]) == 4
        turn = await deniz.picks("transaction", turn["options"][0]["id"])
        assert turn["awaiting"] == "reason"
        turn = await deniz.picks("reason", "subscription")
        assert turn["awaiting"] == "confirm"
        turn = await deniz.says("vazgeçtim")
        assert turn["awaiting"] is None and app.cases.overview() == []


async def test_only_offered_choices_are_accepted(settings, store):
    async with desk(settings, store) as app:
        deniz = Customer(app)
        await deniz.says("DiziPort'tan çekilen paraya itiraz etmek istiyorum")
        for kind, id_ in (("transaction", "T-2001"), ("transaction", "T-1001"), ("confirm", "yes"), ("card", "K-11")):
            turn = await deniz.picks(kind, id_)
            assert "geçerli değil" in turn["reply"] and app.cases.overview() == []


async def test_lost_card_is_blocked_with_the_customers_own_consent(settings, store):
    async with desk(settings, store) as app:
        deniz = Customer(app)
        assert len((await deniz.says("Kartımı kaybettim"))["options"]) == 2
        await deniz.picks("card", "K-12")
        assert "kapatıldı" in (await deniz.picks("confirm", "yes"))["reply"]
        assert [o["id"] for o in (await deniz.says("Kartımı kaybettim"))["options"]] == ["K-11"]


async def test_pending_charge_offers_to_block_the_card_instead(settings, store):
    async with desk(settings, store) as app:
        deniz = Customer(app)
        turn = await deniz.says("Bugün Rota Akaryakıt 1500 TL çekmiş, ben yapmadım")
        assert turn["awaiting"] == "card_confirm" and turn["citations"] == ["PRS-01.5"]
        assert "kapatıldı" in (await deniz.says("evet"))["reply"]


async def test_personal_data_never_reaches_the_disk(settings, store):
    async with desk(settings, store) as app:
        await Customer(app).says("TC'm 10000000146, kartım 4242 4242 4242 4242, TeknoDepo işlemini ben yapmadım")
    with sqlite3.connect(settings.checkpoint_path) as conn:
        dump = b"".join(bytes(str(row), "utf-8") for table in ("checkpoints", "writes") for row in conn.execute(f"SELECT * FROM {table}"))
    assert b"TeknoDepo" in dump  # the conversation is there
    assert b"10000000146" not in dump and b"4242 4242" not in dump


async def test_tokens_never_reach_the_disk(settings, store):
    async with desk(settings, store) as app:
        deniz = Customer(app)
        await deniz.says("Sepetim Market iki kez çekmiş")
        case_id = (await deniz.says("evet"))["case_id"]
        await app.decide_case(case_id, "OPS-07", approve=True)
    with sqlite3.connect(settings.checkpoint_path) as conn:
        dump = "".join(str(row) for table in ("checkpoints", "writes") for row in conn.execute(f"SELECT * FROM {table}"))
    assert "eyJ" not in dump  # every JWT starts like this
