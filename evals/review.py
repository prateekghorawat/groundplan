import argparse
import json
import tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from groundplan import ai
from groundplan.models import Arrow, Design, State, Strict, Turn
from groundplan.settings import DESIGN_MODEL

HERE = Path(__file__).parent
DESIGNS = "2026-12-25-16*.json"


class Found(Strict):
    numbers: list[int]


GRADE = """Below are holes that were planted in a design, and what a reviewer reported. numbers: the planted holes that \
the reviewer reported. The same weakness in the same part counts, whatever the words. A general remark does not."""


def plant(design: Design, hole: dict) -> None:
    pairs = [pair.split(">") for pair in hole.get("unlink", [])]
    gone = hole.get("remove")
    design.arrows = [a for a in design.arrows if [a.source, a.target] not in pairs and gone not in (a.source, a.target)]
    design.arrows += [Arrow(source=s, target=t, label="") for s, t in (p.split(">") for p in hole.get("arrow", []))]
    design.parts = [part for part in design.parts if part.id != gone]
    parts = {part.id: part for part in design.parts}
    for id, values in hole.get("set", {}).items():
        for name, value in values.items():
            setattr(parts[id], name, value)
    before = len(design.security)
    design.security = [a for a in design.security if not a.attack.startswith(hole["cut"])]
    assert len(design.security) == before - 1, hole["cut"]


def review(name: str, turns: list[str], design: dict, holes: list[dict]) -> tuple[str, int, int, int]:
    state = State(turns=[Turn(who="customer", text=t) for t in turns], design=Design.model_validate(design))
    for hole in holes:
        plant(state.design, hole)
    answer, serious = ai.review(None, state)
    reported = [answer.changes[i] for i in serious]
    lines = [f"\n{name}: {answer.answer}"]
    lines += [f"   {'!' if i in serious else ' '} {c.title}: {c.why}" for i, c in enumerate(answer.changes)]
    found = set()
    if holes and reported:
        text = "Planted:\n" + "\n".join(f"{i}. {h['hole']}" for i, h in enumerate(holes))
        text += "\n\nReported:\n" + "\n".join(f"- {c.title}: {c.why}" for c in reported)
        found = set(ai.call("grade", Found, GRADE, text, model=DESIGN_MODEL)[0].numbers) & set(range(len(holes)))
    lines += [f"   MISSED {h['hole']}" for i, h in enumerate(holes) if i not in found]
    fixes = sum(bool(c.parts or c.remove or c.arrows or c.unlink) for c in reported)
    return "\n".join(lines), len(found), len(reported), fixes


def main():
    options = argparse.ArgumentParser()
    options.add_argument("--clean", action="store_true")
    clean = options.parse_args().clean
    drawn = {}
    for file in sorted((HERE / "results").glob(DESIGNS)):
        for result in json.loads(file.read_text("utf-8"))["results"]:
            if result["designs"]:
                drawn[result["name"]] = result["designs"][-1]
    planted = tomllib.loads((HERE / "holes.toml").read_text("utf-8"))
    meetings = tomllib.loads((HERE / "meetings.toml").read_text("utf-8"))["meeting"]
    jobs = [
        (m["name"], m["turns"] + m.get("then", []), drawn[m["name"]], [] if clean else planted[m["name"]])
        for m in meetings
    ]
    spent = ai.db.spent_today()
    with ThreadPoolExecutor(3) as pool:
        results = list(pool.map(lambda job: review(*job), jobs))
    print("\n".join(r[0] for r in results))
    found, reported, fixes = (sum(r[i] for r in results) for i in (1, 2, 3))
    print(f"\nFound {found} of {0 if clean else sum(map(len, planted.values()))} planted holes.", end=" ")
    print(f"{reported} serious holes reported, {fixes} with a fix to draw. ${ai.db.spent_today() - spent:.2f}")


if __name__ == "__main__":
    main()
