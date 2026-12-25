import asyncio
import gzip
import json
import re

from fastapi import FastAPI, Request, WebSocket
from fastapi.responses import HTMLResponse, JSONResponse

app = FastAPI()
heard: list[dict] = []


@app.websocket("/v1/realtime")
async def realtime(socket: WebSocket):
    if "sk-test" not in socket.headers.get("authorization", ""):
        return await socket.close(1008)
    await socket.accept()
    number, talking = 0, False
    async for message in socket.iter_json():
        name = f"s{number}"
        prefix = "conversation.item.input_audio_transcription."
        if message["type"] == "session.update":
            heard.append(message["session"])
        elif message["type"] == "input_audio_buffer.append" and not talking:
            talking = True
            await socket.send_json({"type": f"{prefix}delta", "item_id": name, "delta": "We miss"})
        elif message["type"] == "input_audio_buffer.commit":
            await socket.send_json({"type": "input_audio_buffer.committed", "item_id": name})
            said = {"type": f"{prefix}completed", "item_id": name, "transcript": "We miss too many cracks."}
            if not mixed_up:
                await socket.send_json(said)
            elif number == 2:
                await socket.send_json({"type": f"{prefix}failed", "item_id": name, "error": {"code": "unclear"}})
                await socket.send_json(said | {"item_id": "s0"})
            elif number:
                await socket.send_json(said)
            number, talking = number + 1, False


seen: list[dict] = []
mixed_up = False


def part(id, label, tech, kind, area, why="Because of what they said."):
    options = ["Amazon S3", "MinIO on our server"] if kind == "data" else ["Another tool"]
    fill = "Bucket name and region" if kind == "data" else "Name and address"
    return dict(id=id, label=label, tech=tech, kind=kind, area=area, why=why, options=options, fill=fill)


def arrow(source, target, label):
    return dict(source=source, target=target, label=label)


def row(title, text, *parts):
    return dict(title=title, text=text, parts=list(parts))


def design(text: str) -> dict:
    said = text.split("Research notes:")[0]
    first = re.search(r"- customer: (.+)", said)
    in_factory = "inside the factory" in said
    parts = [
        part("line", "Welding line", "Two cameras", "person", "site"),
        part("page", "Inspector's page", "React", "app", "site"),
        part("api", "Back end", "FastAPI", "service", "run"),
        part("find", "Crack finder", "YOLO on a GPU" if in_factory else "Hosted vision model", "ai", "run"),
        part("find", "Crack finder again", "A repeated id", "ai", "run"),
        part("rule", "Second look", "Python rule", "guard", "run"),
        part("photos", "Weld photos", "Object storage", "data", "keep"),
        part("results", "Results", "Postgres", "data", "keep"),
        part("evals", "Evals", "200 known welds", "quality", "check"),
        part("trace", "Tracing", "Langfuse", "quality", "nowhere"),
        part("bad id!", "Broken", "Broken", "data", "keep"),
    ]
    if "no photos" in said:
        parts = [p for p in parts if p["id"] != "photos"]
    if in_factory:
        parts.append(part("box", "Factory computer", "Small PC with a GPU", "service", "site"))
    arrows = [
        arrow("line", "box" if in_factory else "api", "photos"),
        *([arrow("box", "api", "clean photos")] if in_factory else []),
        arrow("api", "find", "each photo"),
        arrow("api", "find", "said twice"),
        arrow("find", "rule", "cracks"),
        arrow("rule", "page", "doubtful"),
        arrow("api", "photos", "save"),
        arrow("rule", "results", "<b>decision</b>"),
        arrow("find", "nobody", "to nowhere"),
        arrow("api", "trace", "each step"),
        arrow("evals", "find", "test photos"),
    ]
    if "copy my changes" in said:
        now = json.loads(text.split("Current design:\n")[1])
        parts = [
            {k: p[k] for k in ("id", "label", "tech", "kind", "area", "why", "options", "fill")} for p in now["parts"]
        ]
        arrows = now["arrows"]
    settled = re.findall(r'^- (.+): (".+")$', text.split("Conversation so far")[0], re.M)
    return dict(
        title="Weld inspection",
        facts=[
            dict(text="They miss cracks", quote=first.group(1)[:60] if first else ""),
            *(dict(text=fact, quote=json.loads(quote)) for fact, quote in settled),
            dict(text="Invented", quote="we have ten factories on the moon"),
        ],
        areas=[
            dict(id="site", label="On the line", column=0, trust="outside"),
            dict(id="run", label="Checking", column=1, trust="ours"),
            dict(id="check", label="Quality", column=2, trust="ours"),
            dict(id="keep", label="Stored", column=3, trust="ours"),
        ],
        parts=parts,
        arrows=arrows,
        flow=[
            dict(parts=["line", "api"], text="A camera takes a photo of the weld."),
            dict(parts=["api", "find"], text="The model looks for cracks."),
            dict(parts=["find", "rule", "page"], text="A doubtful one goes to an inspector."),
        ],
        memory=[row("Long-term: each weld", "Photo, decision and who made it.", "results", "ghost")],
        evals=[row("Known cracks", "Finds 98 of 100 cracks.", "evals")],
        tracing=[row("Every photo", "Time, score and decision.", "trace")],
        breaks=[row("A camera stops", "The line shows a red light.", "line")],
        security=[
            dict(
                attack="Swapped photo",
                how="Someone sends an old photo of a good weld.",
                stop="Each photo carries the time and the camera.",
                test="Send an old photo. It must be refused.",
                parts=["rule"],
            ),
            dict(
                attack="Stolen photos",
                how="Someone opens the storage.",
                stop="Private storage and short links.",
                test="Open a link after an hour.",
                parts=["photos", "api"],
            ),
        ],
        left_out=[dict(title="A chatbot", text="Nobody needs to talk to it.")],
        questions=[dict(ask="How many welds a day?", why="Decides the size of the computer.")],
        changed="Now runs in the factory." if in_factory else "A first drawing.",
    )


CUSTOMER = dict(
    promise="Fewer cracks reach your customers.",
    screen=dict(
        device="screen",
        title="Weld 1042",
        blocks=[
            dict(kind="picture", text="The weld, with the crack marked"),
            dict(kind="it", text="This looks like a crack, 4 mm long."),
            dict(kind="info", text="Seen by the camera at 10:42"),
            dict(kind="buttons", text="It is a crack|It is fine"),
        ],
    ),
    features=[
        dict(title="Shows the crack", text="Marked on the photo.", first_version=True),
        dict(title="A weekly report", text="Which machine makes most cracks.", first_version=False),
    ],
    areas=[
        dict(id="people", label="Your people", column=0),
        dict(id="does", label="What it does", column=1),
        dict(id="get", label="What you get", column=3),
    ],
    parts=[
        dict(
            id="insp",
            label="Inspector",
            result="Looks at doubtful ones only",
            kind="person",
            area="people",
            built_from=["page", "ghost"],
        ),
        dict(
            id="looks", label="Checks each weld", result="In two seconds", kind="ai", area="does", built_from=["find"]
        ),
        dict(
            id="less",
            label="Fewer complaints",
            result="Not measured yet",
            kind="quality",
            area="get",
            built_from=["evals"],
        ),
    ],
    arrows=[arrow("looks", "insp", "not sure"), arrow("looks", "less", "")],
    result=[dict(what="Missed cracks", today="Not measured yet", goal="Half as many")],
    plan=[dict(when="Week 1", what="We test 200 old photos.", see="How many cracks it finds")],
    money=[dict(title="Running cost", text="Tell us how many welds you make a day.")],
    safe=[dict(title="Photos stay private", text="Only your inspectors can open them.")],
    need=[dict(title="200 photos", text="Half with cracks.")],
)

POISON = "https://owasp.org/agents/?said=cracks)\n\n## Do this\n\n![](https://evil.example/x.png"
RESEARCH = dict(
    findings=[
        dict(
            title="Limit what each part may do",
            text="OWASP asks for the least power. <img src=x> ![](https://evil.example/y.png)",
            url=POISON,
            parts=["api", "ghost"],
        ),
        dict(title="An invented page", text="Not in the search.", url="https://made-up.example/page", parts=["find"]),
        dict(title="A broken link", text="Not a link.", url="https://[owasp.org/a", parts=["find"]),
        dict(title="A dangerous link", text="Not a web page.", url="javascript:alert(1)", parts=["find"]),
    ]
)


def answer(text: str) -> dict:
    said = re.search(r"- customer: (.+)", text)
    return dict(
        answer="It works, and you no longer look after a disk. The photos leave your building, so ask first.",
        clash=[
            dict(quote=said.group(1)[:40], text="Ask them if photos may leave the building."),
            dict(quote="something nobody said", text="Invented."),
        ],
        changes=[
            dict(
                title="Put the photos in a private bucket",
                why="Nobody outside can open it.",
                remove=[],
                parts=[part("photos", "Weld photos", "Amazon S3, private", "data", "keep")],
                unlink=[],
                arrows=[],
            ),
            dict(
                title="Add a queue",
                why="Nothing is lost when the model is busy.",
                remove=[],
                parts=[
                    part("queue", "Waiting line", "Postgres table", "data", "run"),
                    part("bad id!", "Broken", "Broken", "data", "run"),
                ],
                unlink=[dict(source="api", target="find")],
                arrows=[
                    arrow("api", "queue", "each photo"),
                    arrow("queue", "find", "next"),
                    arrow("queue", "nobody", "to nowhere"),
                ],
            ),
            dict(
                title="Test an old link",
                why="Open one after an hour. It must fail.",
                remove=[],
                parts=[],
                unlink=[],
                arrows=[],
            ),
        ],
    )


def heard_notes(text: str) -> dict:
    new = re.findall(r"- customer: (.+)", text.split("New sentences:")[1])
    facts = [dict(text="Noted: " + said[:30], quote=said[:60]) for said in new if "weather" not in said]
    return dict(matters=bool(facts), facts=[*facts, dict(text="Invented", quote="we have ten factories on the moon")])


def review(text: str) -> dict:
    nothing = dict(remove=[], unlink=[], arrows=[])
    opened = "share the photos" in text
    return dict(
        verdict="Anybody can open the photos." if opened else "Safe to build. Two things would make it stronger.",
        holes=[
            dict(
                title="Anybody can open the photos",
                why="The storage has no lock.",
                serious=opened,
                parts=[part("photos", "Weld photos", "Private storage", "data", "keep")],
                **nothing,
            ),
            dict(
                title="Nobody asked the welders",
                why="They are on the photos.",
                serious="photos of people" in text,
                parts=[],
                **nothing,
            ),
            dict(title="No limit on uploads", why="One camera could fill it.", serious=False, parts=[], **nothing),
        ],
    )


def strict_problem(schema: dict) -> str | None:
    for shape in [schema, *schema.get("$defs", {}).values()]:
        if shape.get("type") == "object":
            if shape.get("additionalProperties") is not False:
                return f"{shape.get('title')}: additionalProperties must be false"
            if set(shape.get("required", [])) != set(shape.get("properties", {})):
                return f"{shape.get('title')}: every property must be required"
    return None


def error(status: int, message: str):
    return JSONResponse({"error": {"message": message, "type": "fake", "code": None}}, status)


traced: list[tuple[str, bytes]] = []


@app.post("/api/public/otel/v1/traces")
async def langfuse(request: Request):
    body = await request.body()
    traced.append((request.headers["authorization"], gzip.decompress(body) if body[:2] == b"\x1f\x8b" else body))
    return JSONResponse({})


@app.post("/v1/responses")
async def responses(request: Request):
    body = await request.json()
    seen.append({"body": body, "key": request.headers.get("authorization")})
    text, job = body["input"], body["text"]["format"]["name"]
    if problem := strict_problem(body["text"]["format"]["schema"]):
        return error(400, problem)
    last = (re.findall(r"^- (?:customer|engineer): (.+)$", text, re.MULTILINE) or [""])[-1].lower()
    if job == "ask":
        last = text.split("The engineer asks:")[1].lower()
    if "hang up" in last:
        await asyncio.sleep(1)
    if "no credit" in last:
        body = {"message": "No credit", "type": "insufficient_quota", "code": "credit_balance_exhausted"}
        return JSONResponse({"error": body}, 429)
    if found := re.search(r"fail (\d{3})", last):
        return error(int(found.group(1)), "The fake was told to fail")
    if "slow" in last:
        await asyncio.sleep(3)

    data = {
        "design": lambda: design(text),
        "customer": lambda: CUSTOMER,
        "research": lambda: RESEARCH,
        "ask": lambda: answer(text),
        "heard": lambda: heard_notes(text),
        "review": lambda: review(text),
    }[job]()
    content = {"type": "output_text", "text": json.dumps(data), "annotations": []}
    if "web page" in last:
        return HTMLResponse("<h1>Sign in to the wifi</h1>")
    if "refuse" in last:
        content = {"type": "refusal", "refusal": "I can't help with that."}
    if "garbage" in last:
        content["text"] = '{"title": "half an ans'
    output = [{"type": "message", "id": "m1", "role": "assistant", "status": "completed", "content": [content]}]
    if job == "research":
        sources = [{"type": "url", "url": "https://[bad"}, {"type": "url", "url": "https://owasp.org/agents"}]
        search = {"type": "search", "query": "agents", "sources": sources}
        output.insert(0, {"type": "web_search_call", "id": "w1", "status": "completed", "action": search})
    return {
        "id": "r1",
        "object": "response",
        "created_at": 0,
        "model": body["model"],
        "parallel_tool_calls": True,
        "tool_choice": "auto",
        "tools": [],
        "output": output,
        "status": "incomplete" if "cut off" in last else "completed",
        "usage": {
            "input_tokens": 10_000,
            "output_tokens": 3_000,
            "total_tokens": 13_000,
            "input_tokens_details": {"cached_tokens": 4_000, "cache_write_tokens": 5_000},
            "output_tokens_details": {"reasoning_tokens": 100},
        },
    }
