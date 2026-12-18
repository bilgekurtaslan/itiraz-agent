"""The LLM brain against a scripted OpenAI-compatible server, over real HTTP. No model, no key."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from conftest import Customer, desk
from itiraz.brains import build_brain
from itiraz.config import Settings


class FakeModelServer:
    """Plays back a list of replies and keeps the requests."""

    def __init__(self, replies):
        self.replies, self.requests = list(replies), []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                outer.requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                reply = outer.replies.pop(0) if outer.replies else None
                if reply is None:
                    self.send_response(400)
                    self.end_headers()
                    return
                message = {"role": "assistant", "content": reply if isinstance(reply, str) else None}
                if not isinstance(reply, str):
                    message["tool_calls"] = [{"id": f"call_{i}", "type": "function", "function": {"name": n, "arguments": json.dumps(a)}}
                                             for i, (n, a) in enumerate(reply)]
                body = json.dumps({"id": "x", "object": "chat.completion", "created": 0, "model": "fake", "choices": [
                    {"index": 0, "message": message, "finish_reason": "stop" if isinstance(reply, str) else "tool_calls"}],
                    "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self._server.server_port}/v1"

    def __enter__(self):
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *_):
        self._server.shutdown()
        self._server.server_close()


def with_model(settings: Settings, server: FakeModelServer) -> Settings:
    return settings.model_copy(update={"llm_provider": "openai_compatible", "llm_model": "fake", "llm_base_url": server.url, "llm_reasoning_effort": "none", "llm_timeout_s": 10})


async def test_model_searches_through_mcp_and_the_rules_decide(settings, store):
    script = [json.dumps({"intent": "dispute", "reason": "unauthorized"}),
              [("search_transactions", {"min_amount": 9000, "max_amount": 9100})],  # finds nothing
              [("search_transactions", {"merchant": "globalplay"})],
              [("select_transactions", {"transaction_ids": ["T-1001", "T-2001"]})]]  # the second id is invented
    with FakeModelServer(script) as server:
        async with desk(with_model(settings, server), store) as app:
            turn = await Customer(app).says("Global play diye bir yer para almış, ben yapmadım. TC 10000000146")
        assert turn["awaiting"] == "confirm" and "GlobalPlay Digital" in turn["reply"]
        assert turn["trace"][-1]["title"]["tr"] == "Kural: R8-yetkisiz"
        sent = json.dumps(server.requests, ensure_ascii=False)
        assert all(r["reasoning_effort"] == "none" for r in server.requests)
        assert "10000000146" not in sent and "eyJ" not in sent and "C-1001" not in sent
        offered = {t["function"]["name"] for t in server.requests[1]["tools"]}
        assert offered == {"search_transactions", "get_transaction", "list_cards", "list_disputes", "select_transactions"}


async def test_a_model_that_repeats_itself_is_told_so_and_then_replaced(settings, store):
    same = [("search_transactions", {"merchant": "StreamVault", "min_amount": 614, "max_amount": 616})]
    script = [json.dumps({"intent": "dispute", "reason": "unauthorized"}), *[same] * 7]
    with FakeModelServer(script) as server:
        async with desk(with_model(settings, server), store) as app:
            turn = await Customer(app, "C-1003").says("StreamVault 6.140,50 TL çekmiş, ben yapmadım")
            assert "repeated_call" in json.dumps(server.requests[-1])
            assert turn["awaiting"] == "confirm" and app.brain.fallbacks == 1  # the baseline found it
            searches = [c for step in turn["trace"] for c in step["tools"] if c["tool"] == "search_transactions"]
            assert len(searches) == 2  # one by the model, one by the baseline


async def test_baseline_can_still_search_after_the_model_used_up_its_budget(settings, store):
    misses = [[("search_transactions", {"merchant": "yok", "min_amount": n})] for n in range(1, 8)]  # all different
    with FakeModelServer([json.dumps({"intent": "dispute", "reason": "unauthorized"}), *misses]) as server:
        async with desk(with_model(settings, server), store) as app:
            turn = await Customer(app, "C-1003").says("StreamVault 6.140,50 TL çekmiş, ben yapmadım")
            assert app.brain.fallbacks == 1 and turn["awaiting"] == "confirm"


async def test_ungrounded_model_answer_is_replaced_by_the_clause(settings, store):
    script = [json.dumps({"intent": "policy", "reason": None}),
              json.dumps({"answerable": True, "answer": "İtirazınız 45 gün içinde sonuçlanır.", "citations": ["PRS-01.3"]})]
    with FakeModelServer(script) as server:
        async with desk(with_model(settings, server), store) as app:
            turn = await Customer(app).says("İtiraz kaç günde sonuçlanır?")
    assert "45" not in turn["reply"] and "20 gün" in turn["reply"]
    assert turn["trace"][-1]["detail"]["rejected_draft"] == ["dayanaksiz_sayi:45"]


async def test_baseline_takes_over_when_the_model_is_down(settings, store):
    with FakeModelServer([]) as server:  # every call fails
        async with desk(with_model(settings, server), store) as app:
            turn = await Customer(app).says("Dün 4.899 lira çekilmiş, ben yapmadım")
            assert turn["awaiting"] == "confirm" and app.brain.fallbacks == 2


def test_claude_requests_avoid_parameters_the_api_rejects(monkeypatch):
    pytest.importorskip("langchain_anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "not-a-real-key")
    brain = build_brain(Settings(_env_file=None, llm_provider="anthropic"))
    bound = brain._primary._router.first  # the model with the JSON schema attached
    payload = bound.bound._get_request_payload([("user", "merhaba")], **bound.kwargs)
    assert payload["model"] == "claude-opus-5-5"
    assert "temperature" not in payload and "tool_choice" not in payload
    assert payload["output_config"]["format"]["type"] == "json_schema"
