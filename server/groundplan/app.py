import logging
import re
import uuid
from contextlib import asynccontextmanager
from typing import Annotated, Literal
from urllib.parse import urlsplit

from anyio import to_thread
from fastapi import APIRouter, Body, Depends, FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import ai, db, edits, listen, pack, people, tracing
from .check import NotUsable, has_secret, was_said
from .models import Answer, Ask, Clean, Edit, Layer, Logged, Part, State, Turn
from .settings import DESIGN_MODEL, MAX_ASKS, MAX_CONVERSATION, MAX_REQUEST, ROOT, settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
logging.getLogger("httpx2").setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(_):
    to_thread.current_default_thread_limiter().total_tokens = 200
    yield


app = FastAPI(title="Groundplan", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)


def _foreign(headers) -> bool:
    origin = headers.get("origin")
    return headers.get("sec-fetch-site", "same-origin") not in ("same-origin", "none") or bool(
        origin and urlsplit(origin).netloc != headers.get("host")
    )


@app.middleware("http")
async def protect(request: Request, call_next):
    if request.method != "GET" and _foreign(request.headers):
        return JSONResponse({"detail": "Requests from other websites are not allowed."}, 403)
    if "transfer-encoding" in request.headers or int(request.headers.get("content-length", 0)) > MAX_REQUEST:
        return JSONResponse({"detail": "That is too much at once."}, 413)
    response = await call_next(request)
    if not request.url.path.startswith("/assets/"):
        response.headers["Cache-Control"] = "no-store"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; font-src 'self' data:; frame-ancestors 'none'; base-uri 'none'"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


def _problem(status: int):
    return lambda _, error: JSONResponse({"detail": str(error)}, getattr(error, "status", status))


UNREADABLE = "Something in there is missing, too long or not readable. Check it and try again."
app.add_exception_handler(RequestValidationError, lambda *_: JSONResponse({"detail": UNREADABLE}, 422))
app.add_exception_handler(ai.AiProblem, _problem(502))
app.add_exception_handler(NotUsable, _problem(502))
app.add_exception_handler(edits.Refused, _problem(422))
app.add_exception_handler(db.Gone, lambda *_: JSONResponse({"detail": "This meeting doesn't exist any more."}, 404))


def show(meeting_id: str, touched: list[str] | None = None) -> dict:
    meeting, state = db.load(meeting_id)
    with Session(db.engine) as session:
        finished = db.AiCall.meeting_id == meeting_id, db.AiCall.error.is_distinct_from(db.UNFINISHED)
        spent = session.scalar(select(func.sum(db.AiCall.usd)).where(*finished))
    design, research = edits.merged(state), state.research
    check = edits.last_check(state) if design else None
    if design and research:
        ids = {part["id"] for part in design["parts"]}
        research = [f.model_copy(update={"parts": [i for i in f.parts if i in ids]}) for f in research]
    return {
        "id": meeting.id,
        "title": meeting.title,
        "version": meeting.version,
        "turns": state.turns,
        "drawn_turns": state.drawn_turns,
        "earlier": state.earlier,
        "heard": state.heard,
        "heard_turns": state.heard_turns,
        "due": state.due_turns > state.drawn_turns,
        "log": state.log,
        "design": design,
        "customer": edits.merged(state, "customer"),
        "customer_old": state.customer is not None and state.customer_from != edits.fingerprint(state),
        "research": research,
        "asks": [a.model_dump(exclude={"before", "seen"}) | {"checked": bool(a.checked)} for a in state.asks],
        "accepted": state.edits.accepted,
        "risks": state.edits.risks,
        "check": check.id if check else None,
        "check_old": bool(check) and check.seen != edits.fingerprint(state),
        "open_holes": edits.open_holes(state) if design else [],
        "todo": state.edits.todo,
        "warnings": edits.warnings(state),
        "can_undo": [view for view in ("engineer", "customer") if any(past.view == view for past in state.history)],
        "changed": [view for view in ("engineer", "customer") if getattr(state.edits, view) != Layer()],
        "touched": touched or [],
        "running": db.running(meeting_id),
        "spent_usd": spent or 0,
    }


class NewTurn(BaseModel):
    who: Literal["customer", "engineer"] = "customer"
    text: Annotated[str, Clean, Field(min_length=1, max_length=20_000)]


class NewAsk(BaseModel):
    question: Annotated[str, Clean, Field(min_length=1, max_length=2_000)]


def _refuse_secrets(text: str) -> None:
    if has_secret(text):
        raise edits.Refused("That looks like it has a password or a key in it. Take it out and try again.")


@app.get("/api/health")
def health(request: Request):
    person = people.who(request)
    if not person:
        return {"person": None, "accounts": people.anybody(), "here": people.on_this_computer(request)}
    return {
        "person": person.name,
        "accounts": True,
        "here": people.on_this_computer(request),
        "key": bool(settings.openai_api_key.get_secret_value()),
        "langfuse": tracing.is_on(),
        "model": DESIGN_MODEL,
        "spent_today_usd": db.spent_today(),
        "daily_limit_usd": settings.daily_limit_usd,
    }


class SignIn(BaseModel):
    name: Annotated[str, Field(max_length=60)]
    password: Annotated[str, Field(max_length=200)]


@app.post("/api/sign-in", status_code=204)
def sign_in(who: SignIn, request: Request, response: Response):
    token = people.sign_in(who.name, who.password)
    if not token:
        raise HTTPException(401, "Wrong name or password.")
    response.set_cookie(
        people.COOKIE,
        token,
        max_age=people.DAYS * 86400,
        httponly=True,
        samesite="lax",
        secure=request.headers.get("origin", str(request.url)).startswith("https:"),
    )


@app.post("/api/first-account", status_code=204)
def first_account(who: SignIn, request: Request, response: Response):
    if not people.on_this_computer(request):
        raise HTTPException(403, "Make the first account on the computer that runs Groundplan.")
    people.make_first(who.name, who.password)
    sign_in(who, request, response)


@app.post("/api/sign-out", status_code=204)
def sign_out(request: Request, response: Response):
    people.sign_out(request.cookies.get(people.COOKIE, ""))
    response.delete_cookie(people.COOKIE)


inside = APIRouter(dependencies=[Depends(people.door)])
Me = Annotated[db.Person, Depends(people.door)]


@inside.get("/api/meetings")
def list_meetings(me: Me):
    with Session(db.engine) as session:
        rows = session.execute(
            select(db.Meeting.id, db.Meeting.title, db.Meeting.created_at)
            .where(db.Meeting.person_id == me.id)
            .order_by(db.Meeting.created_at.desc())
            .limit(100)
        )
        return [{"id": r.id, "title": r.title, "created_at": f"{r.created_at.isoformat()}Z"} for r in rows]


@inside.post("/api/meetings", status_code=201)
def new_meeting(me: Me):
    return show(db.add(me.id, State()))


@inside.post("/api/meetings/{meeting_id}/next", status_code=201)
def next_meeting(meeting_id: str, me: Me):
    state = _drawn(meeting_id)
    return show(db.add(me.id, edits.next_meeting(state)))


@inside.get("/api/meetings/{meeting_id}")
def get_meeting(meeting_id: str):
    return show(meeting_id)


@inside.delete("/api/meetings/{meeting_id}", status_code=204)
def delete_meeting(meeting_id: str):
    with Session(db.engine) as session:
        meeting = session.get(db.Meeting, meeting_id)
        if not meeting:
            raise db.Gone
        session.delete(meeting)
        session.commit()


@inside.post("/api/meetings/{meeting_id}/turns", status_code=201)
def add_turn(meeting_id: str, turn: NewTurn):
    _refuse_secrets(turn.text)

    def add(state: State):
        if sum(len(t.text) for t in state.turns) + len(turn.text) > MAX_CONVERSATION:
            raise edits.Refused("This meeting is too long for one drawing. Start a new meeting for the next part.")
        state.turns.append(Turn(who=turn.who, text=turn.text))

    db.change(meeting_id, add)
    return show(meeting_id)


@inside.websocket("/api/meetings/{meeting_id}/listen")
async def hear(socket: WebSocket, meeting_id: str):
    if _foreign(socket.headers):
        return await socket.close(1008)
    await socket.accept()
    try:
        if await socket.receive_json() != {"everyone_agreed": True}:
            raise ai.AiProblem("Everyone in the room must agree before Groundplan listens.")
        await listen.listen(socket, meeting_id)
        await socket.close()
    except (ai.AiProblem, db.Gone) as problem:
        await socket.send_json({"error": str(problem) or "This meeting doesn't exist any more."})
        await socket.close()
    except (WebSocketDisconnect, RuntimeError):
        pass


@inside.post("/api/meetings/{meeting_id}/heard")
def heard(meeting_id: str):
    _, state = db.load(meeting_id)
    since, until = max(state.heard_turns, state.drawn_turns), len(state.turns)
    if since < until:
        notes = ai.heard(meeting_id, state, since)

        def save(fresh: State):
            if until > fresh.drawn_turns:
                known = {f.quote for f in fresh.heard}
                fresh.heard += [f for f in notes.facts if f.quote not in known]
            fresh.heard_turns = max(fresh.heard_turns, until)
            if notes.matters:
                fresh.due_turns = max(fresh.due_turns, until)

        db.change(meeting_id, save)
    return show(meeting_id)


@inside.post("/api/meetings/{meeting_id}/draw")
def draw(meeting_id: str):
    _, state = db.load(meeting_id)
    if not state.turns:
        raise edits.Refused("Write down what the customer said first.")
    before = edits.merged(state)
    used = len(state.turns)

    def start(fresh: State):
        fresh.heard_turns, fresh.due_turns = max(fresh.heard_turns, used), max(fresh.due_turns, used)

    db.change(meeting_id, start)
    design = ai.draw(meeting_id, state)

    def save(fresh: State):
        if fresh.drawn_turns <= used:
            design.facts = [f for f in design.facts if was_said(f.quote, fresh.turns, fresh.earlier)]
            edits.replace(fresh, "engineer", design, sent=state.edits.engineer)
            fresh.log.append(Logged(changed=design.changed, since=fresh.drawn_turns, until=used))
            fresh.drawn_turns = used
            fresh.heard = [f for f in fresh.heard if was_said(f.quote, fresh.turns[used:])]

    db.change(meeting_id, save)
    _, state = db.load(meeting_id)

    def looks(drawing: dict) -> dict:
        return {p["id"]: (p["label"], p["tech"], p["kind"], p["area"]) for p in drawing["parts"]}

    old = looks(before) if before else None
    return show(meeting_id, [id for id, now in looks(edits.merged(state)).items() if old.get(id) != now] if old else [])


def _drawn(meeting_id: str) -> State:
    _, state = db.load(meeting_id)
    if not state.design:
        raise edits.Refused("There is no drawing yet.")
    return state


@inside.post("/api/meetings/{meeting_id}/research")
def research(meeting_id: str):
    state = _drawn(meeting_id)
    findings = ai.research(meeting_id, state)

    def save(fresh: State):
        fresh.research = findings

    db.change(meeting_id, save)
    return show(meeting_id)


@inside.post("/api/meetings/{meeting_id}/customer")
def customer(meeting_id: str):
    state = _drawn(meeting_id)
    view = ai.customer_view(meeting_id, state)

    def save(fresh: State):
        edits.replace(fresh, "customer", view, sent=state.edits.customer)
        fresh.customer_from = edits.fingerprint(state)

    db.change(meeting_id, save)
    return show(meeting_id)


@inside.post("/api/meetings/{meeting_id}/asks", status_code=201)
def ask(meeting_id: str, new: NewAsk):
    _refuse_secrets(new.question)
    state = _drawn(meeting_id)
    return _keep(meeting_id, state, new.question, ai.ask(meeting_id, state, new.question))


@inside.post("/api/meetings/{meeting_id}/review", status_code=201)
def review(meeting_id: str):
    state = _drawn(meeting_id)
    seen, last = edits.fingerprint(state), edits.last_check(state)
    if last and last.seen == seen:
        raise edits.Refused("Nothing has changed since the last check.")
    answer, serious = ai.review(meeting_id, state)
    more = {"serious": serious, "checked": edits.drawn(state), "seen": seen}
    return _keep(meeting_id, state, "Is this safe to build?", answer, **more)


def _keep(meeting_id: str, state: State, question: str, answer: Answer, **more) -> dict:
    changed = {part.id for change in answer.changes for part in change.parts}
    before = {p["id"]: {k: p[k] for k in Part.model_fields} for p in edits.merged(state)["parts"] if p["id"] in changed}

    def save(fresh: State):
        new = Ask(id=uuid.uuid4().hex[:8], question=question, answer=answer, before=before, **more)
        fresh.asks = [*fresh.asks, new][-MAX_ASKS:]

    db.change(meeting_id, save)
    return show(meeting_id)


@inside.post("/api/meetings/{meeting_id}/edits")
def edit(meeting_id: str, edit: Annotated[Edit, Body()]):
    return show(meeting_id, db.change(meeting_id, lambda state: edits.apply(state, edit)))


@inside.get("/api/meetings/{meeting_id}/calls")
def calls(meeting_id: str):
    with Session(db.engine) as session:
        rows = session.scalars(select(db.AiCall).where(db.AiCall.meeting_id == meeting_id).order_by(db.AiCall.id))
        return [
            {
                "at": f"{r.at.isoformat()}Z",
                "job": r.job,
                "model": r.model,
                "input_tokens": r.input_tokens,
                "cached_tokens": r.cached_tokens,
                "output_tokens": r.output_tokens,
                "searches": r.searches,
                "usd": r.usd,
                "ms": r.ms,
                "error": r.error,
            }
            for r in rows
        ]


@inside.get("/api/meetings/{meeting_id}/build-file")
def build_file(meeting_id: str):
    state = _drawn(meeting_id)
    if not edits.last_check(state):
        raise edits.Refused("Check the design first.")
    if edits.open_holes(state):
        raise edits.Refused("The check found a serious hole. Fix it, or accept the risk, and try again.")
    meeting, _ = db.load(meeting_id)
    name = re.sub(r"[^a-z0-9]+", "-", meeting.title.lower()).strip("-") or "design"
    return PlainTextResponse(
        pack.build_file(meeting.title, state),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}.md"'},
    )


app.include_router(inside)

DIST = ROOT / "web" / "dist"
if DIST.is_dir():
    app.mount("/", StaticFiles(directory=DIST, html=True))
