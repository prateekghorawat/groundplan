import pytest
from sqlalchemy import create_engine, text

from groundplan import db
from tests.conftest import PASSWORD


def test_a_stranger_cannot_fill_the_memory(visitor, fake):
    huge = b'{"name": "' + b"a" * 1_000_000 + b'"}'
    headers = {"Content-Type": "application/json"}
    assert visitor.post("/api/sign-in", content=huge, headers=headers).status_code == 413
    pieces = visitor.post("/api/sign-in", content=iter([huge]), headers=headers)
    assert pieces.status_code == 413


def test_nothing_of_a_meeting_stays_in_the_browser(drawn):
    for path in ("/api/meetings", drawn.url, f"{drawn.url}/calls"):
        assert drawn.client.get(path).headers["cache-control"] == "no-store"


def test_behind_https_the_cookie_never_travels_open(visitor):
    who = {"name": "Ada", "password": PASSWORD}
    proxied = visitor.post("/api/sign-in", json=who, headers={"Origin": "https://localhost"})
    assert proxied.status_code == 204 and "Secure" in proxied.headers["set-cookie"]
    plain = visitor.post("/api/sign-in", json=who, headers={"Origin": "http://localhost"})
    assert "Secure" not in plain.headers["set-cookie"], "at home there is no https, and you could not sign in"


@pytest.mark.skipif(db.engine.name == "sqlite", reason="a file has no connections to lose")
def test_a_database_that_drops_idle_connections(client):
    assert client.get("/api/meetings").status_code == 200
    with create_engine(db.engine.url).connect() as other:
        other.execute(
            text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE pid <> pg_backend_pid() "
                "AND datname = current_database()"
            )
        )
    assert client.get("/api/meetings").status_code == 200


def test_a_risk_that_was_fixed_later_is_not_in_the_build_file(api):
    api.say("We miss cracks and want to share the photos")
    check = api.post("review")["check"]
    api.edit("accept_risk", ask=check, change=0)
    api.edit("accept", ask=check, changes=[0])
    text = api.client.get(f"{api.url}/build-file").text
    assert "None." in text.split("Risks the engineer accepted")[1].split("##")[0]
