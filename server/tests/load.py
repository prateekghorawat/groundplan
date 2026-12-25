import asyncio
import os
import statistics
import subprocess
import sys
import tempfile
import time
from datetime import timedelta

import httpx

PEOPLE, PORT = 50, 8360
os.environ.setdefault("TEST_DATABASE_URL", f"sqlite:///{tempfile.mkdtemp(prefix='groundplan-')}/load.db")
os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]


async def meeting(number: int, times: list[float], drawings: list[float]) -> None:
    async def quick(method, path, **more):
        started = time.monotonic()
        answer = await client.request(method, path, **more)
        times.append(time.monotonic() - started)
        assert answer.is_success, answer.text
        return answer.json()

    async def draw():
        started = time.monotonic()
        answer = await client.post(f"{url}/draw")
        assert answer.is_success, answer.text
        drawings.append(time.monotonic() - started)

    cookies = {"groundplan": f"load-{number}"}
    async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{PORT}", cookies=cookies, timeout=60) as client:
        url = f"/api/meetings/{(await quick('POST', '/api/meetings'))['id']}"
        await quick("POST", f"{url}/turns", json={"text": f"We miss cracks, says customer {number}. It is slow"})
        for _ in range(2):
            drawing = asyncio.create_task(draw())
            while not drawing.done():
                await quick("GET", url)
                await asyncio.sleep(0.5)
            await drawing
            move = {"op": "move", "view": "engineer", "id": "photos", "positions": {"photos": {"x": number, "y": 1}}}
            await quick("POST", f"{url}/edits", json=move)
        assert len(await quick("GET", "/api/meetings")) == 1, "somebody else's meeting"
        mine = await quick("GET", url)
        assert mine["turns"][0]["text"].startswith(f"We miss cracks, says customer {number}.")
        assert mine["design"]["positions"]["photos"]["x"] == number, "a lost change"


async def everybody():
    times, drawings = [], []
    started = time.monotonic()
    await asyncio.gather(*(meeting(number, times, drawings) for number in range(PEOPLE)))
    print(
        f"{PEOPLE} people in {time.monotonic() - started:.0f} s: {len(drawings)} drawings, {len(times)} quick requests"
    )
    print(
        f"quick requests: half within {statistics.median(times):.2f} s, 95 of 100 within "
        f"{statistics.quantiles(times, n=20)[-1]:.2f} s, slowest {max(times):.2f} s"
    )
    print(f"drawings, with {min(drawings):.1f} s at best: slowest {max(drawings):.1f} s")


if __name__ == "__main__":
    server = subprocess.Popen([sys.executable, "-m", "tests.serve", str(PORT)])
    try:
        while True:
            try:
                httpx.get(f"http://127.0.0.1:{PORT}/api/health")
                break
            except httpx.TransportError:
                time.sleep(0.2)
        from sqlalchemy.orm import Session

        from groundplan import db, people

        with Session(db.engine) as session:
            for number in range(PEOPLE):
                person = db.Person(name=f"load-{number}", password=":")
                session.add(person)
                session.flush()
                until = db.now() + timedelta(days=1)
                session.add(db.Login(token=people._digest(f"load-{number}"), person_id=person.id, until=until))
            session.commit()
        asyncio.run(everybody())
    finally:
        server.terminate()
