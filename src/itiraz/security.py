"""Short-lived signed tokens.

Three audiences, three keys:

* session  - which customer a tool call acts for. Never shown to the model.
* approval - a human allowed ONE action on ONE resource. Write tools refuse to run without it.
* ops      - a signed-in dispute officer.

The model can ask for anything it likes; without these tokens the MCP server does nothing.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt

from .config import Settings

SESSION_TTL = timedelta(hours=1)
APPROVAL_TTL = timedelta(minutes=5)


class TokenError(Exception):
    pass


@dataclass(frozen=True)
class Session:
    customer_id: str
    actor: str


@dataclass(frozen=True)
class Approval:
    customer_id: str
    approver: str
    action: str
    resource: str
    jti: str


class TokenService:
    def __init__(self, settings: Settings):
        self._session_key = settings.session_secret
        self._approval_key = settings.approval_secret
        self._ops_key = settings.ops_secret

    @staticmethod
    def _encode(claims: dict, key: str, audience: str, ttl: timedelta) -> str:
        now = datetime.now(UTC)
        return jwt.encode({**claims, "aud": audience, "iat": now, "exp": now + ttl}, key, algorithm="HS256")

    @staticmethod
    def _decode(token: str | None, key: str, audience: str) -> dict:
        if not token:
            raise TokenError(f"missing {audience} token")
        try:
            return jwt.decode(
                token, key, algorithms=["HS256"], audience=audience, options={"require": ["exp", "sub"]}
            )
        except jwt.PyJWTError as exc:
            raise TokenError(f"invalid {audience} token") from exc

    def issue_session(self, customer_id: str, actor: str | None = None) -> str:
        claims = {"sub": customer_id, "act": actor or f"customer:{customer_id}"}
        return self._encode(claims, self._session_key, "session", SESSION_TTL)

    def verify_session(self, token: str | None) -> Session:
        claims = self._decode(token, self._session_key, "session")
        return Session(customer_id=claims["sub"], actor=claims.get("act", f"customer:{claims['sub']}"))

    def issue_approval(self, customer_id: str, approver: str, action: str, resource: str) -> str:
        claims = {"sub": customer_id, "act": approver, "do": action, "res": resource, "jti": uuid.uuid4().hex}
        return self._encode(claims, self._approval_key, "approval", APPROVAL_TTL)

    def verify_approval(self, token: str | None, *, customer_id: str, action: str, resource: str) -> Approval:
        claims = self._decode(token, self._approval_key, "approval")
        if (claims["sub"], claims.get("do"), claims.get("res")) != (customer_id, action, resource):
            raise TokenError("approval was given for a different action")
        return Approval(customer_id, claims["act"], action, resource, claims["jti"])

    def issue_ops(self, officer_id: str) -> str:
        return self._encode({"sub": officer_id}, self._ops_key, "ops", SESSION_TTL)

    def verify_ops(self, token: str | None) -> str:
        return self._decode(token, self._ops_key, "ops")["sub"]
