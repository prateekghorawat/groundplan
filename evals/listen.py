import array
import io
import re
import subprocess
import tempfile
import time
import wave
from pathlib import Path

from fastapi.testclient import TestClient

from groundplan import db, people
from groundplan.app import app
from groundplan.listen import RATE

SAID = [
    ("We keep our search data in Qdrant and it is far too slow.", ["Qdrant"]),
    ("Our invoices go into SAP, and the contracts are in SharePoint.", ["SAP", "SharePoint"]),
    ("Everybody signs in with Entra ID.", ["Entra ID"]),
    ("We tried Langfuse for tracing, but nobody looks at it.", ["Langfuse"]),
    ("The website is tested with Playwright every night.", ["Playwright"]),
    ("The photos are in an S3 bucket in Frankfurt.", ["S3", "Frankfurt"]),
    ("Our calls come in through Twilio, about 300 every morning.", ["Twilio", "300|three hundred"]),
    ("The old system runs on PostgreSQL and FastAPI.", ["PostgreSQL", "FastAPI"]),
    ("We throw away 12 percent of the bread in our 40 bakeries.", ["12|twelve", "40|forty"]),
    ("Somebody built an agent with LangGraph, and it stopped working.", ["LangGraph"]),
]


def speak(folder: Path) -> list[bytes]:
    lines = "".join(
        f"$s.SetOutputToWaveFile('{folder / f'{i}.wav'}', $f); $s.Speak('{text}'); " for i, (text, _) in enumerate(SAID)
    )
    subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            "Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            f"$f = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo({RATE}, 'Sixteen', 'Mono'); {lines}"
            "$s.Dispose()",
        ],
        check=True,
    )
    return [wave.open(io.BytesIO((folder / f"{i}.wav").read_bytes())).readframes(-1) for i in range(len(SAID))]


def main():
    people.who = lambda _: db.Person(id=0)
    client = TestClient(app, base_url="http://localhost")
    meeting = client.post("/api/meetings").json()["id"]
    good = 0
    try:
        with tempfile.TemporaryDirectory() as folder:
            sounds = speak(Path(folder))
        for (text, names), sound in zip(SAID, sounds, strict=True):
            first = None
            with client.websocket_connect(f"ws://localhost/api/meetings/{meeting}/listen") as page:
                page.send_json({"everyone_agreed": True})
                assert page.receive_json() == {"ready": True}
                sound += bytes(RATE * 2)
                started = time.monotonic()
                for i in range(0, len(sound), 4800):
                    page.send_bytes(sound[i : i + 4800])
                page.send_text("stop")
                while "said" not in (message := page.receive_json()):
                    if "error" in message:
                        raise SystemExit(message["error"])
                    first = first or time.monotonic() - started
                heard = message["said"]
            right = all(re.search(rf"\b{f'({name})'}\b", heard) for name in names)
            good += right
            seconds = len(array.array("h", sound)) / RATE
            print("ok  " if right else "FAIL", f"{seconds:4.1f} s, first words after {first or 0:.1f} s:", heard)
        calls = client.get(f"/api/meetings/{meeting}/calls").json()
        print(f"{good} of {len(SAID)} right, ${sum(c['usd'] for c in calls):.3f}")
    finally:
        client.delete(f"/api/meetings/{meeting}")


if __name__ == "__main__":
    main()
