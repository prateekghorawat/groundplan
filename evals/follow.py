import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from groundplan import ai
from groundplan.edits import replace
from groundplan.models import State, Turn

MEETINGS = {
    "Welds": [
        ("We inspect welds from photos and miss too many cracks. We keep the photos in Dropbox, 200 a day.", None),
        ("Oh, forget Dropbox. We moved to SharePoint last month.", "dropbox"),
        ("Sorry, it is not 200 a day, I looked it up and it is 9000 a day.", r"\b200 (photo|weld|a day|per day|image)"),
        ("I said the inspectors use tablets. No, they only have the big screen on the wall.", r"tablet"),
        ("We changed our mind about email alerts, we want them. By SMS, actually, not by email.", r"\be-?mail"),
        (
            "Legal called. No cloud at all, everything has to run on our own machine in the factory.",
            r"\baws\b|azure|\bs3\b|openai|gemini|anthropic|sharepoint online",
        ),
    ],
    "Bakery phone line": [
        (
            "Customers call our bakeries to order cakes, nobody picks up. A voice assistant should take the orders. "
            "It speaks German and French.",
            None,
        ),
        ("French is not needed after all, we closed the shops in Alsace.", "french|fran.ais"),
        (
            "They pay on the phone by card. No wait, our bank forbids that, they pay when they collect the cake.",
            r"stripe|adyen|card (number|payment)|payment (link|provider|gateway)",
        ),
        ("I told you 40 shops. It is 12 now, we sold the others.", r"\b40\b"),
        ("Orders go into our old Excel list. Actually no, we just bought Odoo, use that.", "excel"),
        (
            "Forget what I said about a voice assistant. People should just order on a simple web page.",
            r"speech|voice|twilio|transcri",
        ),
    ],
}
SMALL_TALK = [
    "Nice weather today, isn't it?",
    "Do you want another coffee?",
    "Hm, let me think about that for a second.",
]


OPENINGS = [
    (["We sell pneumatic fittings, valves and tubing."], False),
    (["Sell pneumatic fittings, valves, and tubing.", "Big companies."], False),
    (["We run forty bakeries in the south, and we have two hundred people."], False),
    (["Thanks for coming. I'm the head of sales, and this is my colleague from purchasing."], False),
    (["We are a clinic with six doctors.", "Patients call us, and nobody picks up."], True),
    (
        [
            "We sell pneumatic fittings, valves and tubing.",
            "Big companies send us their tenders as PDF and Excel files, and one quotation takes us two days.",
        ],
        True,
    ),
    (["We'd like an app where our drivers see their route for the day."], True),
    (["Every manager guesses how much bread to order, and we throw away twelve percent."], True),
]


def opening(said: list[str], enough: bool) -> str:
    state = State(turns=[Turn(who="customer", text=t) for t in said])
    good = ai.heard(None, state, len(said) - 1).matters == enough
    return f"{'ok  ' if good else 'FAIL'} opening, draws={enough}: {' '.join(said)[:90]}"


def meeting(name: str, said: list) -> list[str]:
    state, lines = State(), []
    for text, old in said:
        state.turns.append(Turn(who="customer", text=text))
        started = time.monotonic()
        notes = ai.heard(None, state, len(state.turns) - 1)
        quick = time.monotonic() - started
        design = ai.draw(None, state)
        replace(state, "engineer", design, sent=state.edits.engineer)
        drawing = design.model_dump(include={"areas", "parts", "arrows", "flow"})
        for part in drawing["parts"]:
            part.pop("options")
            part.pop("why")
        found = [
            f"{key}: ...{text[max(0, m.start() - 50) : m.end() + 30]}..."
            for key, value in drawing.items()
            for text in [json.dumps(value, ensure_ascii=False)]
            for m in (re.finditer(old, text, re.I) if old else [])
        ]
        good = notes.matters and (quick < 3 or not old) and not found
        lines.append(
            f"{'ok  ' if good else 'FAIL'} {name}, notes in {quick:.1f} s, matters={notes.matters}: {text[:60]}"
        )
        lines += [f"       noted: {f.text}" for f in notes.facts] + [f"       old:   {f}" for f in found]
        lines.append(f"       {design.changed}")
    for text in SMALL_TALK:
        state.turns.append(Turn(who="customer", text=text))
        notes = ai.heard(None, state, len(state.turns) - 1)
        lines.append(f"{'FAIL' if notes.matters else 'ok  '} {name}, small talk, matters={notes.matters}: {text}")
    return lines


if __name__ == "__main__":
    with ThreadPoolExecutor(2) as pool:
        print("\n".join(pool.map(opening, *zip(*OPENINGS, strict=True))), flush=True)
        if "--notes" in sys.argv:
            raise SystemExit
        for lines in pool.map(meeting, MEETINGS, MEETINGS.values()):
            print("\n".join(lines), flush=True)
