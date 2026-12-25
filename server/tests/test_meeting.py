import array
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import openai
import pytest
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.websockets import WebSocketDisconnect

from groundplan import ai, check, db, tracing
from groundplan.listen import RATE, Sentences
from groundplan.models import Finding, Turn
from groundplan.settings import settings


def part(meeting, id, view="design"):
    return next((p for p in meeting[view]["parts"] if p["id"] == id), None)


def ids(meeting):
    return [p["id"] for p in meeting["design"]["parts"]]


def pairs(meeting):
    return {(a["source"], a["target"]) for a in meeting["design"]["arrows"]}


def test_what_was_said_becomes_a_checked_drawing(drawn):
    meeting = drawn.get()
    assert meeting["title"] == "Weld inspection"
    assert len(ids(meeting)) == len(set(ids(meeting))), "ids are unique"
    assert "bad id!" not in ids(meeting)
    assert part(meeting, "find")["tech"] == "Hosted vision model", "the first of two parts with one id wins"
    assert part(meeting, "trace")["area"] == "site", "a part in an unknown area goes to the first one"
    arrows = [(a["source"], a["target"]) for a in meeting["design"]["arrows"]]
    assert len(arrows) == len(set(arrows))
    assert all(s in ids(meeting) and t in ids(meeting) for s, t in arrows)
    assert [f["text"] for f in meeting["design"]["facts"]] == ["They miss cracks"], "invented quotes are dropped"
    assert meeting["design"]["memory"][0]["parts"] == ["results"], "unknown parts are dropped from rows"


def test_only_pages_the_search_returned_are_kept(drawn):
    found = drawn.post("research")["research"]
    assert [f["title"] for f in found] == ["Limit what each part may do"]
    assert found[0]["parts"] == ["api"]
    assert found[0]["url"] == "https://owasp.org/agents", "the search's own link, not the model's"


def test_the_web_search_never_sees_what_the_customer_said(drawn, fake):
    drawn.edit("set_part", id="photos", where="acme-photos")
    drawn.post("research")
    sent = fake.seen[-1]["body"]["input"]
    assert "Crack finder" in sent and "We miss too many" not in sent and "acme-photos" not in sent


def test_customer_picture_and_when_it_is_old(drawn):
    meeting = drawn.post("customer")
    assert meeting["customer"]["promise"] and not meeting["customer_old"]
    assert part(meeting, "insp", "customer")["built_from"] == ["page"]
    moved = drawn.edit("move", id="api", positions={"api": {"x": 100, "y": 100}})
    assert not moved["customer_old"], "moving a block changes nothing for the customer"
    assert drawn.edit("set_part", id="photos", tech="Amazon S3")["customer_old"]


def test_my_changes_survive_a_redraw(drawn):
    drawn.edit("set_part", id="photos", tech="Amazon S3", where="weld-photos, eu-west-1")
    drawn.edit("remove_part", id="results")
    drawn.edit("add_arrow", source="page", target="photos", label="opens")
    drawn.edit("remove_arrow", source="api", target="trace")
    new = drawn.edit("add_part")["touched"][0]
    drawn.edit("set_part", id=new, label="Alarm", area="keep")

    meeting = drawn.say("It has to run inside the factory")
    assert part(meeting, "find")["tech"] == "YOLO on a GPU", "the AI redrew"
    assert "box" in meeting["touched"] and "find" in meeting["touched"] and "photos" not in meeting["touched"]
    photos = part(meeting, "photos")
    assert (photos["tech"], photos["where"], photos["mine"]) == ("Amazon S3", "weld-photos, eu-west-1", True)
    assert part(meeting, "results") is None
    assert part(meeting, new)["label"] == "Alarm" and part(meeting, new)["area"] == "keep"
    assert ("page", "photos") in pairs(meeting) and ("api", "trace") not in pairs(meeting)


def test_the_model_is_told_what_is_mine(drawn, fake):
    drawn.edit("set_part", id="photos", tech="Amazon S3")
    drawn.say("It has to run inside the factory")
    sent = fake.seen[-1]["body"]
    assert '"tech": "Amazon S3"' in sent["input"] and '"mine": true' in sent["input"]
    assert sent["store"] is False


def test_a_part_i_set_stays_when_the_ai_drops_it(drawn):
    drawn.edit("set_part", id="photos", where="weld-photos, eu-west-1")
    meeting = drawn.say("Actually, no photos please")
    assert part(meeting, "photos")["where"] == "weld-photos, eu-west-1"
    assert ("api", "photos") in pairs(meeting)
    assert any("left out Weld photos" in w for w in meeting["warnings"])
    drawn.edit("undo")
    assert part(drawn.say("And it has to run inside the factory"), "photos") is None


def test_my_changes_to_the_customer_picture_survive_a_rewrite(drawn, fake):
    drawn.post("customer")
    drawn.edit("set_part", view="customer", id="looks", label="Looks at each weld")
    drawn.edit("remove_part", view="customer", id="less")
    meeting = drawn.post("customer")
    assert part(meeting, "looks", "customer")["label"] == "Looks at each weld"
    assert part(meeting, "less", "customer") is None
    sent = fake.seen[-1]["body"]["input"].split("Current customer picture:")[1]
    assert '"label": "Looks at each weld"' in sent and '"removed_by_engineer": ["Fewer complaints"]' in sent


def test_research_is_kept_after_a_redraw(drawn):
    drawn.post("research")
    drawn.edit("remove_part", id="api")
    meeting = drawn.say("It has to run inside the factory")
    assert [f["parts"] for f in meeting["research"]] == [[]], "and points only to parts that exist"


def test_undo_goes_back_step_by_step(drawn):
    before = drawn.get()["design"]
    drawn.edit("set_part", id="photos", tech="Amazon S3")
    drawn.edit("remove_part", id="api")
    assert part(drawn.edit("undo"), "api")
    meeting = drawn.edit("undo")
    assert meeting["design"] == before and meeting["can_undo"] == []
    drawn.edit("undo")


def test_saving_the_same_thing_twice_is_one_undo(drawn):
    drawn.edit("set_part", id="photos", tech="Amazon S3")
    drawn.edit("set_part", id="photos", tech="Amazon S3")
    assert drawn.edit("undo")["can_undo"] == []


def test_reset_can_be_undone(drawn):
    drawn.edit("set_part", id="photos", tech="Amazon S3")
    assert not part(drawn.edit("reset"), "photos")["mine"]
    assert part(drawn.edit("undo"), "photos")["mine"]


def test_what_if_is_accepted_piece_by_piece(drawn):
    ask = drawn.post("asks", {"question": "What if the photos go to S3?"})["asks"][0]
    assert len(ask["answer"]["clash"]) == 1, "only quotes the customer really said"
    assert part(drawn.get(), "queue") is None, "nothing changes before you accept"

    meeting = drawn.edit("accept", ask=ask["id"], changes=[0])
    assert part(meeting, "photos")["tech"] == "Amazon S3, private"
    assert part(meeting, "queue") is None

    meeting = drawn.edit("accept", ask=ask["id"], changes=[0, 1, 2])
    assert part(meeting, "queue") and "bad id!" not in ids(meeting)
    assert {("api", "queue"), ("queue", "find")} <= pairs(meeting) and ("api", "find") not in pairs(meeting)
    assert [t["title"] for t in meeting["todo"]] == ["Test an old link"]
    assert len(meeting["accepted"]) == 3

    meeting = drawn.edit("undo")
    assert part(meeting, "queue") is None and len(meeting["accepted"]) == 1 and len(meeting["asks"]) == 1
    drawn.edit("accept", ask="gone", changes=[0], status=422)
    drawn.edit("accept", ask=ask["id"], changes=[9], status=422)


def test_it_warns_when_an_edit_opens_a_hole(drawn):
    assert drawn.get()["warnings"] == []
    found = drawn.edit("remove_part", id="rule")["warnings"]
    assert 'Nothing stops "Swapped photo" any more.' in found
    found = drawn.edit("remove_part", id="photos")["warnings"]
    assert '"Stolen photos" lost one of its protections.' in found
    found = drawn.edit("move", id="results", area="site", positions={"results": {"x": 0, "y": 0}})["warnings"]
    assert "Results now sits outside your control." in found


@pytest.mark.parametrize(
    "text",
    [
        "sk-abcdefgh12345678",
        "password=hunter2",
        "DB_PASSWORD=hunter2",
        "CLIENT_SECRET: abc",
        "postgres://me:pw@host/db",
        "AKIAABCDEFGHIJKLMNOP",
        "API key: abc",
        "-----BEGIN RSA PRIVATE KEY-----",
        "aws_secret_access_key = wJalrXUtnFEMI",
        "OPENAI_API_KEY=abc123def456",
        '{"password": "abc"}',
        "the password is hunter2",
        "pwd=abc",
        "redis://:pw@host:6379",
        "SECRET_KEY=django-insecure",
        "PRIVATE_KEY=abc",
        "DB_PASS=hunter2",
        "GITLAB_TOKEN: abc123def456",
        "token=abc",
        "AccountKey=abc",
        "Authorization: Bearer abcdefghijklmnop1234",
        "sk_live_abcdefgh1234",
        "AIzaSyA1234567890abcdefghijklmnopqrstuv",
        "glpat-abcdefghij1234",
        "eyJhbGciOiJIUzI1.eyJzdWIiOiIxMjM0.abc",
    ],
)
def test_secrets_are_refused_everywhere(drawn, text):
    drawn.edit("set_part", id="photos", where=text, status=422)
    drawn.edit("add_arrow", source="api", target="page", label=text[:40], status=422)
    drawn.post("turns", {"text": f"use {text}"}, status=422)
    drawn.post("asks", {"question": f"what about {text}"}, status=422)


FINE = [
    "The password is shared by the whole team",
    "We pay per token: 3 cents",
    "Passwords are in Vault",
    "Password: customers reset it by phone",
    "The secret: good welders",
    "https://grafana.local:3000/d/x?user=ann@site.com",
    "They forget the password: 40 tickets a week",
    "The password is 12 characters or more",
    "One token = 1 euro",
    "We use SK-Hynix-memory chips",
]


def test_talking_about_passwords_is_fine(api):
    for text in FINE:
        api.post("turns", {"text": text})


@pytest.mark.parametrize(
    "fields",
    [
        {"op": "set_part", "id": "ghost", "tech": "x"},
        {"op": "set_part", "id": "photos", "area": "ghost"},
        {"op": "set_part", "id": "photos", "label": ""},
        {"op": "set_part", "id": "photos", "label": "   "},
        {"op": "set_part", "id": "photos", "kind": "robot"},
        {"op": "set_part", "id": "../../x", "tech": "x"},
        {"op": "add_arrow", "source": "api", "target": "api"},
        {"op": "add_arrow", "source": "api", "target": "ghost"},
        {"op": "move", "id": "api", "positions": {"api": {"x": "NaN", "y": 0}}},
        {"op": "explode"},
        {"op": "set_part", "id": "photos", "tehc": "S3"},
        {"op": "set_part", "id": "photos", "label": "\u200b\x00"},
        {"op": "set_part", "id": "photos", "tech": "x" * 161},
        {"op": "remove_arrow", "source": "line", "target": "results"},
    ],
)
def test_bad_edits_are_refused(drawn, fields):
    before = drawn.get()["version"]
    drawn.edit(fields.pop("op"), status=422, **fields)
    assert drawn.get()["version"] == before


@pytest.mark.parametrize(
    ("words", "message"),
    [
        ("fail 401", "did not accept the key"),
        ("fail 404", "no access to the model"),
        ("fail 429", "too busy"),
        ("no credit", "out of credit"),
        ("fail 500", "error 500"),
        ("cut off", "cut off"),
        ("refuse", "declined"),
        ("garbage", "not usable"),
        ("web page", "can't be read"),
    ],
)
def test_a_failed_call_keeps_the_words_and_the_old_drawing(drawn, words, message):
    old = drawn.get()["design"]
    drawn.post("turns", {"text": f"Please {words}"})
    assert message in drawn.post("draw", status=502)["detail"]
    meeting = drawn.get()
    assert meeting["design"] == old and len(meeting["turns"]) == 2 and meeting["drawn_turns"] == 1
    last = drawn.client.get(f"{drawn.url}/calls").json()[-1]
    assert last["error"] and last["job"] == "design"


def test_every_call_is_recorded_with_its_cost(drawn):
    drawn.post("research")
    design, research = drawn.client.get(f"{drawn.url}/calls").json()
    expected = (1_000 * 2 + 4_000 * 0.10 + 5_000 * 2.50 + 3_000 * 10) / 1_000_000
    assert design["usd"] == pytest.approx(expected) and design["error"] is None
    assert research["searches"] == 1 and research["usd"] == pytest.approx(expected + 0.01)
    assert drawn.get()["spent_usd"] == pytest.approx(2 * expected + 0.01)


def test_the_daily_limit_stops_calls_before_they_cost_anything(drawn, monkeypatch, fake):
    monkeypatch.setattr(settings, "daily_limit_usd", 0)
    count = len(fake.seen)
    assert "limit" in drawn.post("draw", status=429)["detail"]
    assert len(fake.seen) == count


def test_a_call_that_hangs_counts_against_the_limit(drawn, monkeypatch, fake):
    real = openai.OpenAI
    monkeypatch.setattr(openai, "OpenAI", lambda **options: real(**options | {"timeout": 0.3}))
    count = len(fake.seen)
    drawn.post("turns", {"text": "please hang up"})
    assert "too long" in drawn.post("draw", status=502)["detail"]
    assert len(fake.seen) == count + 1, "one press, one request"
    assert drawn.client.get(f"{drawn.url}/calls").json()[-1]["usd"] == pytest.approx(0.30)


def test_edits_made_while_the_model_thinks_are_kept(drawn):
    drawn.post("turns", {"text": "Go slow, it has to run inside the factory"})
    with ThreadPoolExecutor() as pool:
        drawing = pool.submit(drawn.post, "draw")
        edits = [pool.submit(drawn.edit, "set_part", id=i, where=f"place {i}") for i in ("photos", "results", "api")]
        for edit in edits:
            edit.result()
        meeting = drawing.result()
    assert [part(meeting, i)["where"] for i in ("photos", "results", "api")] == [
        "place photos",
        "place results",
        "place api",
    ]
    assert part(meeting, "box")


def test_an_older_drawing_never_replaces_a_newer_one(api, fake):
    api.post("turns", {"text": "We miss cracks, go slow"})
    count = len(fake.seen)
    with ThreadPoolExecutor() as pool:
        old = pool.submit(api.post, "draw")
        while len(fake.seen) == count:
            time.sleep(0.02)
        api.post("turns", {"text": "It has to run inside the factory"})
        api.post("draw")
        old.result()
    meeting = api.get()
    assert meeting["drawn_turns"] == 2 and part(meeting, "box")


def test_the_build_file_has_everything(drawn):
    drawn.post("review")
    assert drawn.client.get(f"{drawn.url}/build-file").text.count("FILL IN") >= 3
    drawn.post("customer")
    drawn.post("research")
    drawn.edit("set_part", id="photos", tech="Amazon S3", where="weld-photos | eu")
    drawn.edit("remove_part", id="rule")
    response = drawn.client.get(f"{drawn.url}/build-file")
    text = response.text
    assert 'filename="weld-inspection.md"' in response.headers["content-disposition"]
    assert "| Weld photos | Amazon S3 | weld-photos / eu |" in text
    assert "- [ ] Nothing stops" in text and "https://owasp.org/agents" in text and "```mermaid" in text
    assert "## Do this" not in text and "<img" not in text and "![" not in text.replace("\\!\\[", "")
    diagram = text.split("```mermaid")[1].split("```")[0]
    assert "<b>" not in diagram and "Second look" not in diagram


def test_meetings_are_listed_and_deleted(drawn):
    listed = drawn.client.get("/api/meetings").json()
    assert listed[0]["id"] in drawn.url and listed[0]["title"] == "Weld inspection"
    assert drawn.client.delete(drawn.url).status_code == 204
    assert drawn.client.get(drawn.url).status_code == 404
    drawn.post("turns", {"text": "hello"}, status=404)


def test_nothing_works_before_there_is_a_drawing(api):
    for path in ("draw", "research", "customer"):
        api.post(path, status=422)
    api.post("turns", {"text": "   "}, status=422)
    api.edit("add_part", status=422)
    api.edit("undo")


def test_the_key_never_leaves_the_server(drawn):
    drawn.post("customer")
    drawn.post("review")
    pages = [drawn.url, f"{drawn.url}/calls", f"{drawn.url}/build-file", "/api/health", "/api/meetings"]
    assert all("must-never-leak" not in drawn.client.get(page).text for page in pages)
    drawn.post("turns", {"text": "fail 401"})
    assert "must-never-leak" not in str(drawn.post("draw", status=502))


def test_other_websites_cannot_use_the_server(drawn):
    client, url = drawn.client, drawn.url
    for site in ("cross-site", "same-site"):
        assert client.post(f"{url}/draw", headers={"Sec-Fetch-Site": site}).status_code == 403
        assert client.delete(url, headers={"Sec-Fetch-Site": site}).status_code == 403
    assert client.get(url, headers={"Host": "evil.example"}).status_code == 400
    old_browser = {"Origin": "https://evil.example"}
    assert client.post("/api/meetings", headers=old_browser).status_code == 403
    assert client.post("/api/meetings", headers={"Origin": "http://localhost"}).status_code == 201
    form = client.post(f"{url}/turns", content='{"text": "hi"}', headers={"Content-Type": "text/plain"})
    assert form.status_code == 422
    assert "access-control-allow-origin" not in client.get(url, headers={"Origin": "https://evil.example"}).headers


def test_huge_input_is_refused(api):
    api.post("turns", {"text": "a" * 20_001}, status=422)
    for _ in range(6):
        api.post("turns", {"text": "a" * 20_000})
    api.post("turns", {"text": "one more"}, status=422)


def test_undo_after_a_redraw_brings_back_what_the_ai_wanted(drawn):
    before = drawn.get()["design"]
    drawn.edit("set_part", id="photos", tech="Amazon S3")
    drawn.edit("remove_part", id="rule")
    drawn.edit("add_part")
    drawn.edit("add_arrow", source="page", target="photos", label="opens")
    drawn.edit("remove_arrow", source="api", target="trace")
    drawn.say("copy my changes please")
    assert part(drawn.get(), "photos")["tech"] == "Amazon S3" and part(drawn.get(), "rule") is None
    meeting = drawn.edit("reset")

    def looks(d):
        return {(p["id"], p["tech"]) for p in d["parts"]}, {(a["source"], a["target"]) for a in d["arrows"]}

    assert looks(meeting["design"]) == looks(before)


def test_undo_in_one_picture_leaves_the_other_alone(drawn):
    drawn.post("customer")
    drawn.edit("set_part", id="photos", tech="Amazon S3")
    drawn.edit("set_part", view="customer", id="looks", label="Mine")
    drawn.edit("undo", view="customer")
    meeting = drawn.edit("undo", view="customer")
    assert part(meeting, "photos")["tech"] == "Amazon S3" and meeting["can_undo"] == ["engineer"]
    assert part(drawn.edit("reset", view="customer"), "photos")["mine"]


def test_accepting_later_keeps_what_i_did_in_between(drawn):
    ask = drawn.post("asks", {"question": "What if S3?"})["asks"][0]["id"]
    drawn.edit("set_part", id="photos", label="Raw photos")
    meeting = drawn.edit("accept", ask=ask, changes=[0])
    assert part(meeting, "photos")["label"] == "Raw photos" and part(meeting, "photos")["tech"] == "Amazon S3, private"


def test_a_change_that_cannot_be_drawn_says_so(drawn):
    ask = drawn.post("asks", {"question": "What if S3?"})["asks"][0]["id"]
    drawn.edit("remove_part", id="find")
    assert "needs a part" in drawn.edit("accept", ask=ask, changes=[1], status=422)["detail"]
    assert part(drawn.get(), "queue") is None


def test_the_customer_picture_is_old_only_when_the_design_changed(drawn):
    drawn.post("customer")
    drawn.edit("set_part", view="customer", id="looks", label="Mine")
    assert not drawn.edit("undo", view="customer")["customer_old"]
    drawn.edit("set_part", id="photos", tech="Amazon S3")
    drawn.post("review")
    assert "The design changed after" in drawn.client.get(f"{drawn.url}/build-file").text
    assert not drawn.edit("undo")["customer_old"]


def test_rows_never_point_to_removed_parts(drawn):
    meeting = drawn.edit("remove_part", id="rule")
    assert meeting["design"]["security"][0]["parts"] == []


def test_a_day_starts_at_midnight_here(drawn, monkeypatch):
    drawn.get()
    assert db.spent_today() > 0
    with Session(db.engine) as session:
        old = session.scalars(select(db.AiCall)).all()
        yesterday = datetime.now().astimezone().replace(hour=0, minute=0, second=0) - timedelta(minutes=5)
        for call in old:
            call.at = yesterday.astimezone(UTC).replace(tzinfo=None)
        session.commit()
    assert db.spent_today() == 0


def test_quotes_and_links_that_are_almost_right():
    turns = [Turn(who="customer", text="Often factories call us")]
    assert not check.was_said("ten factories", turns) and not check.was_said("e", turns)
    assert check.was_said("often factories", turns)
    pages = {"youtube.com/watch": "https://youtube.com/watch?v=REAL"}
    found = [
        Finding(title="", text="", url=u, parts=[]) for u in ("https://youtube.com/watch?v=FAKE", "https://[a.org/b")
    ]
    assert [f.url for f in check.clean_findings(found, pages, set())] == ["https://youtube.com/watch?v=REAL"]


@pytest.mark.parametrize("body", ['{"text": NaN}', "{", '{"text": "%s"}' % ("a" * 50_000)])
def test_unreadable_input_gets_a_short_clear_answer(api, body):
    response = api.client.post(f"{api.url}/turns", content=body, headers={"Content-Type": "application/json"})
    assert response.status_code == 422 and "not readable" in response.json()["detail"]


def test_half_an_emoji_is_dropped(api):
    headers = {"Content-Type": "application/json"}
    response = api.client.post(f"{api.url}/turns", content='{"text": "hi \\ud800\\u200b"}', headers=headers)
    assert response.json()["turns"][0]["text"] == "hi"


def test_the_page_can_see_that_a_call_is_running(drawn):
    drawn.post("turns", {"text": "Go slow please"})
    with ThreadPoolExecutor() as pool:
        drawing = pool.submit(drawn.post, "draw")
        while not (running := drawn.get()["running"]):
            time.sleep(0.02)
        assert running == ["design"] and drawing.result()["running"] == []


def test_a_meeting_without_a_drawing_is_named_after_its_first_words(api):
    api.post("turns", {"text": "We run forty bakeries and every manager guesses how much bread to order"})
    assert api.get()["title"] == "We run forty bakeries and every manager..."


def test_a_crash_during_a_call_leaves_it_on_the_books(drawn, monkeypatch):
    spent, today = drawn.get()["spent_usd"], db.spent_today()

    class Crash(BaseException):
        pass

    def crash(**_):
        with Session(db.engine) as session:
            row = session.scalars(select(db.AiCall).order_by(db.AiCall.id.desc())).first()
            assert (row.job, row.error, row.usd) == ("design", "Unfinished", pytest.approx(0.30))
        assert db.spent_today() == pytest.approx(today + 0.30), "the limit counts it"
        assert drawn.get()["spent_usd"] == pytest.approx(spent), "the page does not show it as spent"
        raise Crash

    monkeypatch.setattr(openai, "OpenAI", crash)
    with pytest.raises(Crash):
        ai.draw(drawn.url.split("/")[-1], db.load(drawn.url.split("/")[-1])[1])


def test_an_edit_that_changes_nothing_is_no_undo_step(drawn):
    drawn.edit("set_part", id="photos", tech="Object storage")
    drawn.edit("set_part", id="photos")
    assert drawn.get()["can_undo"] == []


def test_accepting_a_new_area_lets_go_of_the_old_place(drawn):
    ask = drawn.post("asks", {"question": "What if S3?"})["asks"][0]["id"]
    drawn.edit("move", id="photos", area="run", positions={"photos": {"x": 500, "y": 300}})
    meeting = drawn.edit("accept", ask=ask, changes=[0])
    assert part(meeting, "photos")["area"] == "run", "the suggestion did not change the area, so yours stays"


def test_undo_walks_back_through_the_same_edit_made_twice(drawn):
    start = part(drawn.get(), "photos")["tech"]
    for tech in ("One", "Two", "One", "Two"):
        drawn.edit("set_part", id="photos", tech=tech)
    seen = [part(drawn.edit("undo"), "photos")["tech"] for _ in range(4)]
    assert seen == ["One", "Two", "One", start]


def test_what_i_undo_during_a_drawing_stays_undone(drawn):
    start = part(drawn.get(), "photos")["tech"]
    drawn.edit("remove_part", id="rule")
    drawn.edit("set_part", id="photos", tech="Amazon S3")
    drawn.post("turns", {"text": "Go slow and copy my changes"})
    with ThreadPoolExecutor() as pool:
        drawing = pool.submit(drawn.post, "draw")
        while not drawn.get()["running"]:
            time.sleep(0.02)
        drawn.edit("undo")
        drawn.edit("undo")
        meeting = drawing.result()
    assert part(meeting, "photos")["tech"] == start and part(meeting, "rule")


TALK = array.array("h", [8000, -8000] * (RATE // 20)).tobytes()
QUIET = bytes(len(TALK))
AGREED = {"everyone_agreed": True}


def ear(api, **headers):
    return api.client.websocket_connect(f"ws://localhost{api.url}/listen", headers=headers)


def test_it_listens_and_books_the_cost(drawn, fake):
    before = drawn.get()["spent_usd"]
    with ear(drawn) as page:
        page.send_json(AGREED)
        assert page.receive_json() == {"ready": True}
        for sound in [TALK] * 10 + [QUIET] * 10 + [TALK] * 5:
            page.send_bytes(sound)
        page.send_text("stop")
        got = [page.receive_json() for _ in range(4)]
    assert [m["said"] for m in got if "said" in m] == ["We miss too many cracks."] * 2
    assert got[0] == {"id": "s0", "more": "We miss"}
    setup = fake.heard[-1]["audio"]["input"]
    assert "Langfuse" in setup["transcription"]["keywords"], "names every engineer uses"
    assert "Object storage" in setup["transcription"]["keywords"], "and the names in this drawing"
    call = drawn.client.get(f"{drawn.url}/calls").json()
    assert drawn.get()["spent_usd"] == pytest.approx(before + 2.5 / 60 * 0.017)
    assert any(c["job"] == "listen" for c in call) and drawn.get()["running"] == []


def test_sentences_keep_their_order_and_a_missed_one_is_told(drawn, fake, monkeypatch):
    monkeypatch.setattr(fake, "mixed_up", True)
    with ear(drawn) as page:
        page.send_json(AGREED)
        for sound in ([TALK] * 10 + [QUIET] * 10) * 3:
            page.send_bytes(sound)
        page.send_text("stop")
        said = []
        while len(said) < 3:
            if "said" in (message := page.receive_json()):
                said.append((message["id"], bool(message["said"]), "missed" in message))
    assert said == [("s0", True, False), ("s1", True, False), ("s2", False, True)]


def test_it_never_listens_without_the_yes(drawn, fake):
    before = len(fake.heard)
    for answer in ({"everyone_agreed": False}, {}, ["everyone_agreed"]):
        with ear(drawn) as page:
            page.send_json(answer)
            assert "must agree" in page.receive_json()["error"]
    assert len(fake.heard) == before


def test_another_website_can_not_listen(drawn):
    with pytest.raises(WebSocketDisconnect), ear(drawn, origin="https://evil.example"):
        pass


def test_listening_stops_at_the_daily_limit(drawn, monkeypatch):
    with ear(drawn) as page:
        page.send_json(AGREED)
        assert page.receive_json() == {"ready": True}
        monkeypatch.setattr(settings, "daily_limit_usd", 0)
        for sound in [QUIET] * 101:
            page.send_bytes(sound)
        while "error" not in (message := page.receive_json()):
            pass
        assert "limit" in message["error"]


def test_a_sentence_ends_at_a_pause_or_after_twenty_seconds():
    def ends(sounds):
        sentences = Sentences()
        return [i for i, sound in enumerate(sounds) if sentences.ended(sound)]

    assert ends([QUIET] * 300) == [], "silence is no sentence"
    assert len(ends([QUIET] * 5 + [TALK] * 10 + [QUIET] * 3 + [TALK] * 5 + [QUIET] * 20)) == 1, (
        "a short breath is no end"
    )
    assert len(ends([TALK] * 450)) == 2


def test_the_drawing_follows_what_was_heard(drawn):
    drawn.post("turns", {"text": "Nice weather today"})
    meeting = drawn.post("heard")
    assert not meeting["due"] and meeting["heard"] == [], "small talk changes nothing"
    drawn.post("turns", {"text": "Photos must stay inside the factory"})
    meeting = drawn.post("heard")
    assert meeting["due"] and [f["quote"] for f in meeting["heard"]] == ["Photos must stay inside the factory"]
    calls = len(drawn.client.get(f"{drawn.url}/calls").json())
    drawn.post("heard")
    assert len(drawn.client.get(f"{drawn.url}/calls").json()) == calls, "nothing new, so no call"

    meeting = drawn.post("draw")
    assert not meeting["due"] and meeting["heard"] == [], "the drawing has them now"
    assert meeting["log"][-1] == {"changed": "Now runs in the factory.", "since": 1, "until": 3}


def test_words_heard_during_a_drawing_ask_for_another(drawn):
    drawn.post("turns", {"text": "Make it slow"})
    with ThreadPoolExecutor() as pool:
        drawing = pool.submit(drawn.post, "draw")
        time.sleep(1)
        drawn.post("turns", {"text": "Photos must stay inside the factory"})
        drawn.post("heard")
        meeting = drawing.result()
    assert meeting["due"] and [f["quote"] for f in meeting["heard"]] == ["Photos must stay inside the factory"]
    assert not drawn.post("draw")["due"]


def test_small_talk_during_a_drawing_does_not_pay_for_another(drawn):
    drawn.post("turns", {"text": "Make it slow"})
    with ThreadPoolExecutor() as pool:
        drawing = pool.submit(drawn.post, "draw")
        time.sleep(1)
        drawn.post("turns", {"text": "Nice weather today"})
        drawn.post("heard")
        assert not drawing.result()["due"]


def test_words_stay_due_when_the_drawing_fails(drawn):
    drawn.post("turns", {"text": "fail 500"})
    drawn.post("draw", status=502)
    assert drawn.get()["due"]


def build(api):
    return api.client.get(f"{api.url}/build-file")


def test_a_serious_hole_blocks_the_build_file(api):
    api.say("We miss cracks and want to share the photos")
    assert "Check the design first" in build(api).json()["detail"]
    meeting = api.post("review")
    check = meeting["check"]
    assert meeting["open_holes"] == [0] and "serious hole" in build(api).json()["detail"]
    assert api.edit("accept", ask=check, changes=[0])["open_holes"] == []
    assert part(api.get(), "photos")["tech"] == "Private storage"
    text = build(api).text
    assert "Anybody can open the photos." in text and "No limit on uploads" in text.split("still open")[1]
    assert api.edit("undo")["open_holes"] == [0], "without the fix the hole is open again"
    assert build(api).status_code == 422


def test_an_accepted_risk_is_written_down(api):
    api.say("We miss cracks and want to share the photos")
    check = api.post("review")["check"]
    api.edit("accept_risk", ask=check, change=1, status=422)
    assert api.edit("accept_risk", ask=check, change=0)["open_holes"] == []
    api.edit("accept_risk", ask=check, change=0, status=422)
    assert "Anybody can open the photos" in build(api).text.split("Risks the engineer accepted")[1]
    api.say("They must stay inside the factory")
    assert api.get()["check"] is None and build(api).status_code == 422, "a new drawing needs a new check"


def test_langfuse_gets_each_call_only_when_it_has_keys(api, monkeypatch, fake):
    api.say("We miss cracks")
    assert fake.traced == []
    monkeypatch.setattr(settings, "langfuse_public_key", "pk-lf-test")
    monkeypatch.setattr(settings, "langfuse_secret_key", SecretStr("sk-lf-test"))
    monkeypatch.setattr(settings, "langfuse_base_url", settings.openai_base_url.removesuffix("/v1"))
    tracing._langfuse.cache_clear()
    try:
        api.say("They must stay inside the factory")
        api.post("turns", {"text": "fail 500"})
        api.post("draw", status=502)
        tracing._langfuse().flush()
    finally:
        tracing._langfuse().shutdown()
        monkeypatch.undo()
        tracing._langfuse.cache_clear()
    sent = b"".join(body for _, body in fake.traced)
    for word in ("inside the factory", api.url.split("/")[-1], "gpt-6.2-sol", "error 500", "input_cached_tokens"):
        assert word.encode() in sent, word
    assert b"sk-test-key" not in sent


def test_a_note_does_not_settle_a_serious_hole(api):
    api.say("We take photos of people")
    check = api.post("review")["check"]
    assert api.edit("accept", ask=check, changes=[1])["open_holes"] == [1], "it only went on the to-do list"
    assert api.edit("accept_risk", ask=check, change=1)["open_holes"] == []


def test_the_same_drawing_is_not_checked_until_the_answer_is_nice(api):
    api.say("We miss cracks and want to share the photos")
    check = api.post("review")["check"]
    api.post("review", status=422)
    api.edit("accept", ask=check, changes=[0])
    meeting = api.get()
    assert meeting["check_old"] and "changed after this check" in build(api).text
    again = api.post("review")
    assert not again["check_old"] and again["check"] != check
    meeting = api.edit("undo")
    assert meeting["check"] == check and meeting["open_holes"] == [0], "back to the drawing the first check saw"
