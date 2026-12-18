from contextlib import asynccontextmanager
from datetime import date

import pytest

from itiraz.assistant import Assistant, running_assistant
from itiraz.config import Settings
from itiraz.rag.store import PolicyStore

TODAY = date(2026, 12, 15)


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        _env_file=None, today=TODAY, database_url=f"sqlite:///{tmp_path.as_posix()}/bank.db",
        checkpoint_path=f"{tmp_path.as_posix()}/checkpoints.db", max_messages_per_minute=1000)


@pytest.fixture(scope="session")
def store() -> PolicyStore:
    return PolicyStore(Settings(_env_file=None))


class Customer:
    """A signed-in customer talking to the assistant."""

    def __init__(self, app: Assistant, customer_id: str = "C-1001"):
        self.app, self.token = app, app.tokens.issue_session(customer_id)

    async def says(self, text: str) -> dict:
        return await self.app.chat(self.token, text)

    async def picks(self, kind: str, id_: str) -> dict:
        return await self.app.chat(self.token, selection={"kind": kind, "id": id_})


@asynccontextmanager
async def desk(settings: Settings, store: PolicyStore, **kwargs):
    async with running_assistant(settings, store=store, **kwargs) as app:
        yield app
