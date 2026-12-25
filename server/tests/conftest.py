import os
import socket
import tempfile
import threading
import time

import pytest
import uvicorn


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


PORT = _free_port()
os.environ |= {
    "OPENAI_API_KEY": "sk-test-key-that-must-never-leak",
    "OPENAI_BASE_URL": f"http://127.0.0.1:{PORT}/v1",
    "DATABASE_URL": os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{tempfile.mkdtemp()}/test.db",
    "DAILY_LIMIT_USD": "1000",
    "LANGFUSE_PUBLIC_KEY": "",
    "LANGFUSE_SECRET_KEY": "",
}

from fastapi.testclient import TestClient

from groundplan import people
from groundplan.app import app
from tests import fake_openai


@pytest.fixture(scope="session", autouse=True)
def fake():
    server = uvicorn.Server(uvicorn.Config(fake_openai.app, port=PORT, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.02)
    yield fake_openai
    server.should_exit = True


PASSWORD = "four random words here"


@pytest.fixture(scope="session", autouse=True)
def accounts():
    for name in ("Ada", "Bo"):
        people.save(name, PASSWORD)
    return {name: people.sign_in(f" {name.upper()}", PASSWORD) for name in ("Ada", "Bo")}


@pytest.fixture
def visitor():
    with TestClient(app, base_url="http://localhost") as client:
        yield client


@pytest.fixture
def client(visitor, accounts):
    visitor.cookies.set(people.COOKIE, accounts["Ada"])
    return visitor


@pytest.fixture
def rival(accounts):
    with TestClient(app, base_url="http://localhost") as client:
        client.cookies.set(people.COOKIE, accounts["Bo"])
        yield client


class Api:
    def __init__(self, client):
        self.client = client
        self.url = f"/api/meetings/{client.post('/api/meetings').json()['id']}"

    def post(self, path, body=None, status=None):
        response = self.client.post(f"{self.url}/{path}", json=body)
        if status:
            assert response.status_code == status, response.text
        else:
            assert response.is_success, response.text
        return response.json()

    def get(self):
        return self.client.get(self.url).json()

    def say(self, text):
        self.post("turns", {"text": text})
        return self.post("draw")

    def edit(self, op, status=None, view="engineer", **fields):
        if op not in ("accept", "accept_risk", "forget"):
            fields["view"] = view
        return self.post("edits", {"op": op, **fields}, status)


@pytest.fixture
def api(client):
    return Api(client)


@pytest.fixture
def drawn(api):
    api.say("We miss too many cracks in our welds")
    return api
