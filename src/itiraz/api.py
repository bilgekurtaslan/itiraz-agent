"""HTTP API and the demo screen."""

import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, model_validator

from . import __version__
from .assistant import Assistant, CaseError, running_assistant
from .config import Settings, get_settings
from .security import TokenError
from .seed import CUSTOMERS
from .texts import Lang, tell

STATIC = Path(__file__).parent / "static"
bearer = HTTPBearer(auto_error=False)


class Selection(BaseModel):
    kind: Literal["transaction", "reason", "confirm", "card"]
    id: str = Field(min_length=1, max_length=32)


class ChatRequest(BaseModel):
    message: str = Field(default="", max_length=1000)
    selection: Selection | None = None

    @model_validator(mode="after")
    def _one_of(self) -> "ChatRequest":
        if bool(self.message.strip()) == bool(self.selection):
            raise ValueError("send either a message or a selection")
        return self


class OfficerDecision(BaseModel):
    approve: bool
    note: str = Field(default="", max_length=500)


class DemoSession(BaseModel):
    customer_id: str


class RateLimiter:
    """Sliding one-minute window, per customer, in memory."""

    def __init__(self, per_minute: int):
        self._limit = per_minute
        self._hits: defaultdict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, lang: Lang) -> None:
        now, hits = time.monotonic(), self._hits[key]
        while hits and now - hits[0] > 60:
            hits.popleft()
        if len(hits) >= self._limit:
            raise HTTPException(429, tell(lang, "error.too_fast"))
        hits.append(now)


def assistant_of(request: Request) -> Assistant:
    return request.app.state.assistant


def language(request: Request) -> Lang:
    """`Accept-Language: en` switches every text to English. Anything else is Turkish."""
    return "en" if request.headers.get("accept-language", "").strip().lower().startswith("en") else "tr"


App = Annotated[Assistant, Depends(assistant_of)]
Language = Annotated[Lang, Depends(language)]
Credentials = Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]


def customer_token(app: App, credentials: Credentials, lang: Language) -> str:
    token = credentials.credentials if credentials else None
    try:
        app.tokens.verify_session(token)
    except TokenError as exc:
        raise HTTPException(401, tell(lang, "error.session")) from exc
    return token


def officer_id(app: App, credentials: Credentials, lang: Language) -> str:
    try:
        return app.tokens.verify_ops(credentials.credentials if credentials else None)
    except TokenError as exc:
        raise HTTPException(401, tell(lang, "error.officer")) from exc


def demo_only(app: App) -> None:
    if app.settings.env != "dev":
        raise HTTPException(404)


CustomerToken = Annotated[str, Depends(customer_token)]
Officer = Annotated[str, Depends(officer_id)]


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async with running_assistant(settings) as assistant:
            app.state.assistant = assistant
            yield

    app = FastAPI(title="İtiraz Agent", version=__version__, lifespan=lifespan)
    limiter = RateLimiter(settings.max_messages_per_minute)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        if not request.url.path.startswith(("/docs", "/openapi")):
            response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'; base-uri 'none'"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/health")
    async def health(assistant: App) -> dict:
        return {"status": "ok", "brain": assistant.brain.name, "embeddings": assistant.store.embedder.name,
                "banking_tools": "remote" if settings.mcp_url else "in-process"}

    # -- customer --------------------------------------------------------------------------------

    @app.post("/api/chat")
    async def chat(body: ChatRequest, token: CustomerToken, assistant: App, lang: Language) -> dict:
        limiter.check(assistant.tokens.verify_session(token).customer_id, lang)
        return await assistant.chat(token, body.message, body.selection.model_dump() if body.selection else None, lang)

    @app.get("/api/conversation")
    async def conversation(token: CustomerToken, assistant: App) -> list[dict]:
        return await assistant.history(token)

    @app.get("/api/policies")
    async def policies(assistant: App, lang: Language) -> dict[str, dict[str, str]]:
        return {p.id: {"title": p.title, "document": p.document, "text": p.text} for p in assistant.store.books[lang].passages}

    # -- dispute officer -------------------------------------------------------------------------

    @app.get("/api/ops/cases")
    async def cases(_: Officer, assistant: App) -> list[dict]:
        return assistant.cases.overview()

    @app.post("/api/ops/cases/{case_id}/decision")
    async def decide(case_id: str, body: OfficerDecision, officer: Officer, assistant: App, lang: Language) -> dict:
        try:
            return await assistant.decide_case(case_id, officer, approve=body.approve, note=body.note.strip())
        except CaseError as exc:
            raise HTTPException(409, tell(lang, str(exc))) from exc

    @app.get("/api/ops/audit")
    async def audit(_: Officer, assistant: App) -> dict:
        intact, broken_at = assistant.db.verify_audit_chain()
        return {"intact": intact, "broken_at": broken_at, "entries": [
            {"id": e.id, "at": e.at, "actor": e.actor, "customer_id": e.customer_id, "action": e.action,
             "result": e.result, "hash": e.hash} for e in assistant.db.audit_entries(40)]}

    # -- demo sign-in (a real deployment would use the bank's identity provider) -------------------

    @app.get("/api/demo/customers", dependencies=[Depends(demo_only)])
    async def demo_customers() -> list[dict]:
        return [{"id": cid, "name": name} for cid, (name, *_) in CUSTOMERS.items()]

    @app.post("/api/demo/session", dependencies=[Depends(demo_only)])
    async def demo_session(body: DemoSession, assistant: App, lang: Language) -> dict:
        if body.customer_id not in CUSTOMERS:
            raise HTTPException(404, tell(lang, "error.no_customer"))
        return {"token": assistant.tokens.issue_session(body.customer_id)}

    @app.post("/api/demo/officer", dependencies=[Depends(demo_only)])
    async def demo_officer(assistant: App) -> dict:
        return {"token": assistant.tokens.issue_ops("OPS-07")}

    @app.post("/api/demo/reset", dependencies=[Depends(demo_only)])
    async def demo_reset(_: Officer, assistant: App) -> dict:
        await assistant.reset_demo()
        return {"status": "ok"}

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(STATIC / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app


def main() -> None:
    settings = get_settings()
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port)


if __name__ == "__main__":
    main()
