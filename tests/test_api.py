import re

import pytest
from fastapi.testclient import TestClient

from itiraz.api import create_app


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as client:
        yield client


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def sign_in(client, customer="C-1001") -> dict:
    return bearer(client.post("/api/demo/session", json={"customer_id": customer}).json()["token"])


def officer(client) -> dict:
    return bearer(client.post("/api/demo/officer").json()["token"])


def test_full_flow_over_http(client):
    customer, ops = sign_in(client), officer(client)
    client.post("/api/chat", json={"message": "Dün 4.899 lira çekilmiş, ben yapmadım"}, headers=customer)
    case_id = client.post("/api/chat", json={"selection": {"kind": "confirm", "id": "yes"}}, headers=customer).json()["case_id"]
    assert client.get("/api/ops/cases", headers=ops).json()[0]["case_id"] == case_id
    decided = client.post(f"/api/ops/cases/{case_id}/decision", json={"approve": True}, headers=ops)
    assert decided.json()["status"] == "approved"
    assert client.get("/api/ops/cases", headers=ops).json()[0]["decided_at"].endswith("Z")  # UTC
    assert client.post(f"/api/ops/cases/{case_id}/decision", json={"approve": True}, headers=ops).status_code == 409
    assert client.get("/api/ops/audit", headers=ops).json()["intact"]
    assert client.get("/api/conversation", headers=customer).json()[-1]["notice"]
    assert client.get("/api/conversation", headers=sign_in(client, "C-1002")).json() == []


def test_roles_are_separate(client):
    customer, ops = sign_in(client), officer(client)
    assert client.get("/api/ops/cases").status_code == 401
    assert client.get("/api/ops/cases", headers=customer).status_code == 401
    assert client.post("/api/chat", json={"message": "merhaba"}, headers=ops).status_code == 401


@pytest.mark.parametrize("body", [{}, {"message": "  "}, {"message": "x" * 1001}, {"message": "a", "selection": {"kind": "confirm", "id": "yes"}},
                                  {"selection": {"kind": "shell", "id": "x"}}])
def test_bad_requests_are_refused(client, body):
    assert client.post("/api/chat", json=body, headers=sign_in(client)).status_code == 422


def test_rate_limit(settings):
    with TestClient(create_app(settings.model_copy(update={"max_messages_per_minute": 2}))) as client:
        customer = sign_in(client)
        codes = [client.post("/api/chat", json={"message": "merhaba"}, headers=customer).status_code for _ in range(3)]
        assert codes == [200, 200, 429]


def test_demo_sign_in_is_off_in_production(settings):
    strong = {"session_secret": "s" * 40, "approval_secret": "a" * 40, "ops_secret": "o" * 40}
    with TestClient(create_app(settings.model_copy(update={"env": "prod", **strong}))) as client:
        assert client.post("/api/demo/session", json={"customer_id": "C-1001"}).status_code == 404
        assert client.post("/api/demo/officer").status_code == 404


def test_reset_works_before_the_first_message(client):
    assert client.post("/api/demo/reset", headers=officer(client)).status_code == 200


def test_reset_and_page(client):
    customer, ops = sign_in(client), officer(client)
    client.post("/api/chat", json={"message": "merhaba"}, headers=customer)
    assert client.post("/api/demo/reset", headers=ops).status_code == 200
    assert client.get("/api/conversation", headers=customer).json() == []
    page = client.get("/")
    assert page.status_code == 200 and "default-src 'self'" in page.headers["content-security-policy"]


def test_page_needs_nothing_from_other_servers(client):
    page, fonts = client.get("/").text, client.get("/static/fonts.css").text
    files = re.findall(r'(?:src|href)="(/static/[^"]+)"', page) + [f"/static/{f}" for f in re.findall(r'url\("([^"]+)"\)', fonts)]
    assert len(files) >= 10 and all(client.get(f).status_code == 200 for f in files)
    assert "http" not in re.sub(r'xmlns="[^"]+"', "", page + fonts)
