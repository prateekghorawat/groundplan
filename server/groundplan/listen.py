import array
import asyncio
import base64
import json
import logging
import math

import websockets
from anyio import to_thread
from fastapi import WebSocket
from sqlalchemy.orm import Session

from . import ai, db, people, prompts
from .edits import merged
from .models import State
from .settings import LISTEN_MODEL, LISTEN_PRICE, settings

log = logging.getLogger("groundplan.listen")
RATE = 24_000
LOUD = 350
PAUSE = 0.8
LONGEST = 20


class Sentences:
    def __init__(self):
        self.talking = False
        self.quiet = self.length = 0.0

    def ended(self, sound: bytes) -> bool:
        samples = array.array("h", sound)
        seconds = len(samples) / RATE
        if math.sqrt(sum(s * s for s in samples) / max(1, len(samples))) > LOUD:
            self.talking, self.quiet = True, 0.0
        else:
            self.quiet += seconds
        self.length += seconds if self.talking else 0
        if self.talking and (self.quiet >= PAUSE or self.length >= LONGEST):
            self.__init__()
            return True
        return False


def _setup(state: State) -> str:
    drawing = merged(state)
    names = [*prompts.TOOL_NAMES, *[part["tech"] for part in drawing["parts"]]] if drawing else prompts.TOOL_NAMES
    names = [" ".join(name.translate(str.maketrans("<>", "  ")).split()) for name in names]
    transcription = {
        "model": LISTEN_MODEL,
        "prompt": prompts.LISTEN,
        "keywords": list(dict.fromkeys(filter(None, names))),
    }
    sound = {
        "format": {"type": "audio/pcm", "rate": RATE},
        "transcription": transcription,
        "turn_detection": None,
    }
    return json.dumps({"type": "session.update", "session": {"type": "transcription", "audio": {"input": sound}}})


async def listen(browser: WebSocket, meeting_id: str) -> None:
    _, state = await to_thread.run_sync(db.load, meeting_id)
    key = await to_thread.run_sync(ai.ready)
    url = settings.openai_base_url.replace("http", "ws", 1) + "/realtime?intent=transcription"
    row = db.AiCall(meeting_id=meeting_id, job="listen", model=LISTEN_MODEL, usd=0)
    seconds = booked = 0.0
    waiting = 0
    stopping = False
    order: list[str] = []
    done: dict[str, dict] = {}

    async def pass_on(everything=False):
        while order and (everything or order[0] in done):
            if sentence := done.pop(order.pop(0), None):
                await browser.send_json(sentence)

    def book():
        nonlocal booked
        booked = seconds
        row.usd, row.ms = seconds / 60 * LISTEN_PRICE, round(seconds * 1000)
        with Session(db.engine, expire_on_commit=False) as session:
            session.add(row)
            session.commit()

    async def send(openai):
        nonlocal seconds, waiting
        sentences = Sentences()
        while (message := await browser.receive())["type"] != "websocket.disconnect":
            if sound := message.get("bytes"):
                await openai.send(
                    json.dumps({"type": "input_audio_buffer.append", "audio": base64.b64encode(sound).decode()})
                )
                seconds += len(sound) / 2 / RATE
            if sentences.ended(sound) if sound else sentences.talking:
                waiting += 1
                await openai.send('{"type": "input_audio_buffer.commit"}')
            if seconds - booked >= 10:
                await to_thread.run_sync(book)
                await to_thread.run_sync(ai.ready)
                if not await to_thread.run_sync(people.who, browser):
                    raise ai.AiProblem("You are signed out. Sign in again in a new tab, then go on here.")
            if not sound:
                return

    async def receive(openai):
        nonlocal waiting
        async for message in openai:
            event = json.loads(message)
            kind = event["type"].removeprefix("conversation.item.input_audio_transcription.")
            if kind == "input_audio_buffer.committed":
                order.append(event["item_id"])
            elif kind == "delta":
                await browser.send_json({"id": event["item_id"], "more": event["delta"]})
            elif kind in ("completed", "failed"):
                waiting -= 1
                name = event["item_id"]
                done[name] = {"id": name, "said": event.get("transcript", "").strip()}
                if kind == "failed":
                    log.warning("OpenAI could not write down a sentence: %s", (event.get("error") or {}).get("code"))
                    done[name]["missed"] = True
                if name not in order:
                    order.append(name)
                await pass_on()
                if stopping and not waiting:
                    return
            elif kind == "error":
                log.warning("OpenAI: %s", event["error"].get("message"))
                raise ai.AiProblem("OpenAI stopped listening. Press Listen to go on.")

    try:
        async with websockets.connect(url, additional_headers={"Authorization": f"Bearer {key}"}) as openai:
            await openai.send(_setup(state))
            await browser.send_json({"ready": True})
            sender, receiver = asyncio.create_task(send(openai)), asyncio.create_task(receive(openai))
            try:
                await asyncio.wait({sender, receiver}, return_when=asyncio.FIRST_COMPLETED)
                stopping = True
                if sender.done() and waiting:
                    await asyncio.wait({receiver}, timeout=5)
                await pass_on(everything=True)
                for task in (sender, receiver):
                    if task.done():
                        task.result()
                if not sender.done():
                    raise ai.AiProblem("OpenAI ends each connection after an hour. Press Listen to go on.")
            finally:
                sender.cancel()
                receiver.cancel()
    except websockets.InvalidStatus as error:
        raise ai.explain_status(error.response.status_code) from error
    except (OSError, websockets.WebSocketException) as error:
        raise ai.AiProblem("Lost the connection to OpenAI. Press Listen to go on.") from error
    finally:
        book()
        log.info("listen %s %.0f s $%.4f", LISTEN_MODEL, seconds, row.usd)
