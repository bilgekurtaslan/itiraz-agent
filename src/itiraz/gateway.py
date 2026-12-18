"""The only road from an agent to the banking tools."""

import json
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

from mcp import Client
from mcp.server import MCPServer

from .mcp_server import APPROVAL_META, SESSION_META

# What a language model may call. Writes are missing on purpose: they are run by the case workflow
# after a human decision, never because a model asked for them.
MODEL_TOOLS = frozenset({"search_transactions", "get_transaction", "list_cards", "list_disputes"})
MAX_MODEL_CALLS = 6


@dataclass
class CustomerTools:
    """Tools bound to one signed-in customer for the length of one request."""

    client: Client
    session_token: str = field(repr=False)
    schemas: list[dict[str, Any]] = field(repr=False)
    calls: list[dict[str, Any]] = field(default_factory=list)
    model_calls: int = 0

    async def call(self, tool: str, arguments: dict[str, Any] | None = None, *, approval: str | None = None) -> dict[str, Any]:
        """Trusted call made by our own code."""
        meta = {SESSION_META: self.session_token}
        if approval:
            meta[APPROVAL_META] = approval
        started = time.perf_counter()
        arguments = {k: v for k, v in (arguments or {}).items() if v is not None}
        response = await self.client.call_tool(tool, arguments, meta=meta)
        text = "".join(getattr(block, "text", "") for block in response.content)
        try:
            result = json.loads(text)
        except json.JSONDecodeError:
            code = "invalid_arguments" if response.is_error else "bad_response"
            result = {"ok": False, "error": {"code": code, "message": text[:300]}}
        self.calls.append({
            "tool": tool, "arguments": arguments, "ok": bool(result.get("ok")),
            "error": (result.get("error") or {}).get("code"), "ms": round((time.perf_counter() - started) * 1000, 1)})
        return result

    async def call_from_model(self, tool: str, arguments: dict[str, Any] | None) -> dict[str, Any]:
        """Call requested by a model: allow-listed, budgeted, and never with an approval."""
        self.model_calls += 1
        if tool not in MODEL_TOOLS:
            refusal = {"code": "tool_not_allowed", "message": f"'{tool}' is not available to the assistant."}
        elif self.model_calls > MAX_MODEL_CALLS:
            refusal = {"code": "budget_exceeded", "message": "Tool budget for this turn is used up."}
        else:
            return await self.call(tool, arguments if isinstance(arguments, dict) else {})
        self.calls.append({"tool": tool, "arguments": arguments, "ok": False, "error": refusal["code"], "ms": 0.0})
        return {"ok": False, "error": refusal}


class Gateway:
    def __init__(self, client: Client, schemas: list[dict[str, Any]]):
        self._client = client
        self._schemas = schemas

    @classmethod
    @asynccontextmanager
    async def connect(cls, target: MCPServer | str):
        """`target` is an in-process server or the URL of a remote one; callers cannot tell the difference."""
        async with Client(target) as client:
            listed = await client.list_tools()
            schemas = [
                {"type": "function", "function": {"name": t.name, "description": t.description, "parameters": t.input_schema}}
                for t in listed.tools if t.name in MODEL_TOOLS]
            yield cls(client, schemas)

    def for_customer(self, session_token: str) -> CustomerTools:
        return CustomerTools(self._client, session_token, self._schemas)
