import json
import logging
import re
import threading
import time

import openai
from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from . import check, db, prompts, tracing
from .edits import home, merged, removed
from .models import Answer, Change, CustomerView, Design, Finding, Heard, Research, Review, State
from .settings import DESIGN_MODEL, MAX_OUTPUT_TOKENS, MAX_SEARCHES, NOTES_MODEL, PRICES, WEB_SEARCH_PRICE, settings

log = logging.getLogger("groundplan.ai")
_booking = threading.Lock()


class AiProblem(Exception):
    def __init__(self, message: str, status: int = 502, reason: str | None = None):
        super().__init__(message)
        self.status = status
        self.reason = reason or message


def _explain(error: Exception) -> AiProblem:
    match error:
        case openai.AuthenticationError() | openai.PermissionDeniedError():
            return explain_status(401)
        case openai.RateLimitError():
            if error.type == "insufficient_quota":
                return AiProblem("Your OpenAI account is out of credit. Add some on its billing page and try again.")
            return AiProblem("OpenAI is too busy for this key right now. Wait a minute and try again.")
        case openai.APITimeoutError():
            return AiProblem("OpenAI took too long. Try again.")
        case openai.APIConnectionError():
            return AiProblem("Could not reach OpenAI. Check your connection and try again.")
        case openai.NotFoundError():
            return AiProblem("This key has no access to the model. Check the model names in settings.py.")
        case openai.APIStatusError():
            return explain_status(error.status_code)
    return AiProblem("OpenAI sent an answer that can't be read. Try again, and check OPENAI_BASE_URL if you set it.")


def explain_status(status: int) -> AiProblem:
    if status in (401, 403):
        return AiProblem("OpenAI did not accept the key. Check OPENAI_API_KEY in .env and restart the server.")
    if status == 429:
        return AiProblem("OpenAI is too busy for this key, or its credit is used up. Check the billing page.")
    return AiProblem(f"OpenAI answered with error {status}. Try again in a minute.")


def ready() -> str:
    key = settings.openai_api_key.get_secret_value()
    if not key:
        raise AiProblem("No OpenAI key yet. Put it after OPENAI_API_KEY= in .env and restart the server.", 503)
    if db.spent_today() >= settings.daily_limit_usd:
        raise AiProblem(
            f"Today's limit of ${settings.daily_limit_usd:g} is used up. Raise DAILY_LIMIT_USD in .env to go on.",
            429,
        )
    return key


def _cost(model: str, response, searches: int) -> dict:
    usage = response.usage
    if not usage:
        return {"searches": searches, "usd": searches * WEB_SEARCH_PRICE}
    fresh, cached, written, output = PRICES[model]
    details = usage.input_tokens_details
    read, wrote = details.cached_tokens or 0, getattr(details, "cache_write_tokens", 0) or 0
    new = max(0, usage.input_tokens - read - wrote)
    usd = (new * fresh + read * cached + wrote * written + usage.output_tokens * output) / 1_000_000
    return {
        "input_tokens": usage.input_tokens,
        "cached_tokens": read,
        "output_tokens": usage.output_tokens,
        "searches": searches,
        "usd": usd + searches * WEB_SEARCH_PRICE,
    }


def call[T: BaseModel](
    job: str,
    shape: type[T],
    instructions: str,
    text: str,
    *,
    meeting_id=None,
    model=DESIGN_MODEL,
    search=False,
) -> tuple[T, dict[str, str]]:
    extra = {}
    if search:
        extra = {
            "tools": [{"type": "web_search"}],
            "max_tool_calls": MAX_SEARCHES,
            "include": ["web_search_call.action.sources"],
        }
    worst = MAX_OUTPUT_TOKENS * PRICES[model][3] / 1_000_000
    row = db.AiCall(meeting_id=meeting_id, job=job, model=model, usd=worst, error=db.UNFINISHED)
    with _booking, Session(db.engine, expire_on_commit=False) as session:
        key = ready()
        session.add(row)
        session.commit()
    row.usd, row.error = 0, None
    started, response = time.monotonic(), None
    trace = tracing.start(row, instructions, text)
    try:
        client = openai.OpenAI(api_key=key, base_url=settings.openai_base_url, timeout=120, max_retries=0)
        response = client.responses.create(
            model=model,
            instructions=instructions,
            input=text,
            store=False,
            reasoning={"effort": "low"},
            max_output_tokens=MAX_OUTPUT_TOKENS,
            text={
                "format": {
                    "type": "json_schema",
                    "name": job,
                    "strict": True,
                    "schema": shape.model_json_schema(),
                }
            },
            **extra,
        )
        if not isinstance(getattr(response, "output", None), list):
            raise ValueError("not an answer")
        searches = [item for item in response.output if item.type == "web_search_call"]
        for name, value in _cost(model, response, len(searches)).items():
            setattr(row, name, value)
        for item in response.output:
            for content in getattr(item, "content", None) or []:
                if content.type == "refusal":
                    raise AiProblem(f"The model declined: {content.refusal}", reason="The model declined.")
        if response.status == "failed":
            raise AiProblem("OpenAI could not finish this one. Try again.")
        if response.status != "completed":
            raise AiProblem("The answer was cut off. Try again, or say it in fewer words.")
        try:
            answer = shape.model_validate_json(response.output_text)
        except ValidationError as error:
            raise AiProblem("The model's answer was not usable. Try again.") from error
        links = [s.url for item in searches for s in getattr(item.action, "sources", None) or [] if s.type == "url"]
        links += [re.split("[?#]", url)[0] for item in searches if (url := getattr(item.action, "url", None))]
        return answer, {check.page(url): url for url in reversed(links) if check.page(url)}
    except Exception as error:
        problem = _explain(error) if isinstance(error, openai.APIError | ValueError) else error
        row.error = problem.reason if isinstance(problem, AiProblem) else type(error).__name__
        if isinstance(error, openai.APITimeoutError):
            row.usd = worst
        if problem is not error:
            raise problem from error
        raise
    finally:
        row.ms = round((time.monotonic() - started) * 1000)
        with Session(db.engine, expire_on_commit=False) as session:
            session.add(row)
            session.commit()
        tracing.finish(trace, row, getattr(response, "output_text", None))
        log.info("%s %s %d ms $%.4f %s", job, model, row.ms, row.usd or 0, row.error or "ok")


def _said(state: State) -> str:
    said = "Conversation so far, one line for each turn:\n" + "\n".join(f"- {t.who}: {t.text}" for t in state.turns)
    if not state.earlier:
        return said
    settled = "\n".join(f"- {fact.text}: {json.dumps(fact.quote, ensure_ascii=False)}" for fact in state.earlier)
    return f"Settled in earlier meetings, with the customer's words:\n{settled}\n\n{said}"


def _design(state: State, view: str = "engineer") -> str:
    drawing = merged(state, view)
    if not drawing:
        return "none yet"
    for name in ("positions", "title"):
        drawing.pop(name, None)
    drawing["removed_by_engineer"] = removed(state, view)
    for part in drawing["parts"]:
        part.pop("added")
    return json.dumps(drawing, ensure_ascii=False)


def _ids(state: State) -> set[str]:
    return {part["id"] for part in merged(state)["parts"]}


def draw(meeting_id: str, state: State) -> Design:
    notes = json.dumps([f.model_dump() for f in state.research or []], ensure_ascii=False)
    text = f"{_said(state)}\n\nResearch notes:\n{notes}\n\nCurrent design:\n{_design(state)}"
    design, _ = call("design", Design, prompts.DESIGN, text, meeting_id=meeting_id)
    return check.clean_design(design, state.turns, state.earlier)


def heard(meeting_id: str, state: State, since: int) -> Heard:
    drawing = merged(state)
    known = "none yet"
    if drawing:
        known = "\n".join(
            [*(f["text"] for f in drawing["facts"]), *(f"{p['label']}: {p['tech']}" for p in drawing["parts"])]
        )
    earlier, new = (
        "\n".join(f"- {t.who}: {t.text}" for t in turns)
        for turns in (state.turns[max(0, since - 6) : since], state.turns[since:])
    )
    text = f"In the drawing now:\n{known}\n\nSaid earlier:\n{earlier}\n\nNew sentences:\n{new}"
    notes, _ = call("heard", Heard, prompts.HEARD, text, meeting_id=meeting_id, model=NOTES_MODEL)
    notes.facts = [fact for fact in notes.facts if check.was_said(fact.quote, state.turns[since:])]
    return notes


def research(meeting_id: str, state: State) -> list[Finding]:
    parts = [{k: p[k] for k in ("id", "label", "kind", "tech", "options")} for p in merged(state)["parts"]]
    text = f"Project: {state.design.title}\nParts:\n{json.dumps(parts, ensure_ascii=False)}"
    found, pages = call("research", Research, prompts.RESEARCH, text, meeting_id=meeting_id, search=True)
    return check.clean_findings(found.findings, pages, _ids(state))


def customer_view(meeting_id: str, state: State) -> CustomerView:
    text = f"{_said(state)}\n\nEngineering design:\n{_design(state)}"
    text += f"\n\nCurrent customer picture:\n{_design(state, 'customer')}"
    view, _ = call("customer", CustomerView, prompts.CUSTOMER, text, meeting_id=meeting_id)
    return check.clean_customer(view, _ids(state))


def ask(meeting_id: str, state: State, question: str) -> Answer:
    earlier = "\n".join(f"Engineer: {a.question}\nYou: {a.answer.answer}" for a in state.asks[-6:]) or "nothing"
    text = f"{_said(state)}\n\nDesign now:\n{_design(state)}\n\nEarlier in this chat:\n{earlier}\n\n"
    text += f"The engineer asks:\n{question}"
    answer, _ = call("ask", Answer, prompts.ASK, text, meeting_id=meeting_id)
    drawing = merged(state)
    return check.clean_answer(answer, state.turns, drawing, home(drawing["areas"]))


def review(meeting_id: str, state: State) -> tuple[Answer, list[int]]:
    text = f"{_said(state)}\n\nDesign now:\n{_design(state)}"
    found, _ = call("review", Review, prompts.REVIEW, text, meeting_id=meeting_id)
    changes = [Change.model_validate(hole.model_dump(exclude={"serious"})) for hole in found.holes]
    drawing = merged(state)
    answer = Answer(answer=found.verdict, clash=[], changes=changes)
    answer = check.clean_answer(answer, state.turns, drawing, home(drawing["areas"]))
    return answer, [i for i, hole in enumerate(found.holes) if hole.serious]
