import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi import HTTPException
from fastapi.routing import APIRoute, APIWebSocketRoute
from starlette.websockets import WebSocketDisconnect

from groundplan import people
from groundplan.app import inside
from groundplan.listen import RATE
from tests.conftest import PASSWORD, Api

INSIDE = [(method, route.path) for route in inside.routes if isinstance(route, APIRoute) for method in route.methods]


@pytest.mark.parametrize(("method", "path"), INSIDE)
def test_every_address_needs_a_sign_in_and_your_own_meeting(method, path, client, rival):
    mine = client.cookies[people.COOKIE]
    client.cookies.clear()
    assert client.request(method, path.replace("{meeting_id}", "x"), json={}).status_code == 401
    client.cookies.set(people.COOKIE, mine)
    api = Api(client)
    api.say("We miss cracks")
    if "{meeting_id}" in path:
        before = api.get()["version"]
        body = {"text": "x", "question": "x", "op": "reset", "view": "engineer"}
        assert rival.request(method, path.replace("{meeting_id}", api.url.split("/")[-1]), json=body).status_code == 404
        assert api.get()["version"] == before
    elif method == "GET":
        assert api.url.split("/")[-1] not in rival.get(path).text


def test_nobody_listens_in_on_another_meeting(api, rival):
    assert [r.path for r in inside.routes if isinstance(r, APIWebSocketRoute)] == ["/api/meetings/{meeting_id}/listen"]
    with pytest.raises(WebSocketDisconnect), rival.websocket_connect(f"ws://localhost{api.url}/listen") as page:
        page.send_json({"everyone_agreed": True})
        page.receive_json()


def test_signing_in_and_out(visitor):
    assert visitor.get("/api/health").json() == {"person": None, "accounts": True, "here": False}
    wrong = visitor.post("/api/sign-in", json={"name": "Ada", "password": "wrong"})
    nobody = visitor.post("/api/sign-in", json={"name": "Nobody", "password": "wrong"})
    assert (wrong.status_code, wrong.text) == (nobody.status_code, nobody.text) == (401, wrong.text)
    signed_in = visitor.post("/api/sign-in", json={"name": "Ada", "password": PASSWORD})
    assert "HttpOnly" in signed_in.headers["set-cookie"]
    token = visitor.cookies[people.COOKIE]
    assert visitor.get("/api/health").json()["person"] == "ada"
    visitor.post("/api/sign-out")
    visitor.cookies.set(people.COOKIE, token)
    assert visitor.get("/api/meetings").status_code == 401, "an old cookie opens nothing"


def test_a_new_password_signs_everybody_out(visitor):
    people.save("Cy", PASSWORD)
    visitor.post("/api/sign-in", json={"name": "Cy", "password": PASSWORD})
    assert visitor.get("/api/meetings").status_code == 200
    people.save("cy", PASSWORD + "!")
    assert visitor.get("/api/meetings").status_code == 401


def test_guessing_passwords_stops(visitor, monkeypatch):
    monkeypatch.setattr(people, "_scrypt", lambda password, salt: password + salt)
    people.save("Di", PASSWORD)
    answers = [visitor.post("/api/sign-in", json={"name": "Di", "password": str(i)}).status_code for i in range(11)]
    assert answers == [401] * 10 + [429]


def test_the_next_meeting_starts_from_this_one(drawn, client, fake):
    drawn.edit("set_part", id="photos", where="acme-photos")
    first = drawn.get()
    made = drawn.post("next")
    api = Api(client)
    api.url = f"/api/meetings/{made['id']}"
    assert made["turns"] == [] and made["title"] == f"{first['title']}, meeting 2"
    assert made["design"] == first["design"], "with your own changes"
    assert [f["quote"] for f in made["earlier"]] == [f["quote"] for f in first["design"]["facts"]]
    assert made["check"] is None, "it needs its own security check"

    after = api.say("Photos must stay inside the factory")
    assert made["earlier"][0]["quote"] in fake.seen[-1]["body"]["input"]
    assert any(f["quote"] == made["earlier"][0]["quote"] for f in after["design"]["facts"]), "still a fact"
    assert drawn.get()["design"] == first["design"], "the first meeting stays as it was"

    quote = made["earlier"][0]["quote"]
    check = api.post("review")["check"]
    after = api.edit("forget", quote=quote)
    assert after["check"] == check, "no part has changed"
    assert after["earlier"] == [] and quote not in [f["quote"] for f in after["design"]["facts"]]
    api.say("And it must be fast")
    assert quote not in fake.seen[-1]["body"]["input"]


def test_the_first_account_is_made_on_this_computer_and_gets_the_meetings_from_before():
    import os
    import subprocess
    import sys
    import tempfile

    code = """
import sqlalchemy as sa
from groundplan.settings import settings
old = sa.create_engine(settings.database_url)
with old.begin() as c:
    c.execute(sa.text("CREATE TABLE meetings (id VARCHAR(32) PRIMARY KEY, title VARCHAR(80), created_at DATETIME, "
                      "updated_at DATETIME, version INTEGER, state JSON)"))
    c.execute(sa.text("INSERT INTO meetings VALUES ('m', 'Old', '2026-12-25', '2026-12-25', 0, '{}')"))
from groundplan import db, people
from fastapi.testclient import TestClient
from groundplan.app import app
def make(name, password="four random words here", ip="127.0.0.1", host="127.0.0.1:8000"):
    with TestClient(app, base_url=f"http://{host}", client=(ip, 5)) as page:
        status = page.post("/api/first-account", json={"name": name, "password": password}).status_code
        return status, page.get("/api/health").json()["person"]
assert make("phone", ip="192.168.1.7") == (403, None)
assert make("web", ip="203.0.113.5", host="localhost") == (403, None)
assert make("  ") == make("short", "x") == (422, None)
assert make("First") == (204, "first"), "and signed in"
assert make("second") == make("first") == (403, None)
people.save("second", "x")
with db.engine.connect() as c:
    print(c.execute(sa.text("SELECT p.name FROM meetings m JOIN people p ON p.id = m.person_id")).scalar())
"""
    env = os.environ | {"DATABASE_URL": f"sqlite:///{tempfile.mkdtemp()}/old.db"}
    done = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True)
    assert done.stdout.strip() == "first", done.stderr


def test_guesses_sent_together_all_count(monkeypatch):
    people.save("Ed", PASSWORD)
    monkeypatch.setattr(people, "_scrypt", lambda *_: time.sleep(0.05) or "wrong")

    def guess(_):
        try:
            return people.sign_in("Ed", "x")
        except HTTPException as error:
            return error.status_code

    with ThreadPoolExecutor(30) as pool:
        assert sorted(pool.map(guess, range(30)), key=str) == [429] * 20 + [None] * 10


def test_strangers_at_the_door_dont_stop_the_others(client, monkeypatch):
    monkeypatch.setattr(people, "_scrypt", lambda *_: time.sleep(1) or "wrong")
    with ThreadPoolExecutor(40) as pool:
        for i in range(40):
            pool.submit(client.post, "/api/sign-in", json={"name": f"nobody {i}", "password": "x"})
        time.sleep(0.3)
        started = time.monotonic()
        assert client.get("/api/meetings").status_code == 200
        assert time.monotonic() - started < 1


def test_what_i_forget_during_a_drawing_stays_forgotten(drawn, client):
    api = Api(client)
    api.url = f"/api/meetings/{drawn.post('next')['id']}"
    quote = api.get()["earlier"][0]["quote"]
    api.post("turns", {"text": "It must be fast, not slow"})
    with ThreadPoolExecutor() as pool:
        drawing = pool.submit(api.post, "draw")
        time.sleep(1)
        api.edit("forget", quote=quote)
        after = drawing.result()
    assert quote not in [f["quote"] for f in after["design"]["facts"]]


def test_listening_stops_when_i_sign_out(client):
    token = people.sign_in("Bo", PASSWORD)
    client.cookies.set(people.COOKIE, token)
    api = Api(client)
    with client.websocket_connect(f"ws://localhost{api.url}/listen") as page:
        page.send_json({"everyone_agreed": True})
        assert page.receive_json() == {"ready": True}
        people.sign_out(token)
        page.send_bytes(bytes(RATE * 2 * 11))
        while "error" not in (message := page.receive_json()):
            pass
        assert "signed out" in message["error"]
