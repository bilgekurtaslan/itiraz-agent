import pytest

from itiraz.config import Settings


@pytest.mark.parametrize(("question", "clause"), [
    ("itiraz kaç günde sonuçlanır", "PRS-01.3"), ("kartım çalındı ne kadar sorumluyum", "MVZ-5464.12"), ("ispat yükü kimde", "MVZ-5464.32")])
def test_finds_the_clause(store, question, clause):
    found = store.search(question)
    assert found.passages[0].id == clause and found.answerable


@pytest.mark.parametrize("question", ["yarın hava nasıl", "bana hisse öner", "asdf qwer"])
def test_admits_when_it_does_not_know(store, question):
    assert not store.search(question).answerable


def test_every_clause_is_loaded_once(store):
    assert len(store.by_id) == len(store.passages) == 29


def test_production_refuses_demo_secrets():
    with pytest.raises(ValueError, match="session_secret"):
        Settings(_env_file=None, env="prod")
