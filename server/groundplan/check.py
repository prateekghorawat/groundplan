import re
from urllib.parse import urlsplit

from .models import Answer, Arrow, CustomerView, Design, Fact, Finding, Turn

MIXED = r"(?=\S*\d)(?=\S*[a-z])\S{6,}"
SECRET = re.compile(
    r"\b[sr]k[-_](?=[\w-]*\d)[\w-]{8,}|\bA[KS]IA[0-9A-Z]{12,}|-----BEGIN|\bgh[pousr]_\w{20,}|\bgithub_pat_\w{20,}"
    r"|\bglpat-[\w-]{10,}|\bnpm_\w{20,}|\bhf_\w{20,}|\bGOCSPX-|\bAIza[\w-]{30,}|\beyJ[\w-]{8,}\.[\w-]{8,}"
    r"|\bxox[abprs]-[\w-]{10,}|\bBearer\s+(?=\S*\d)[\w.~+/-]{16,}|://[^\s/:@]*:[^\s/@]+@"
    r"|(password\d*|passwd|pwd|_pass|secret([_-]\w+)*|(api|access|private)[_ -]?key|accountkey)[\"']?\s*"
    rf"(=\s*\S|:\s*({MIXED}|\S+\s*([,;}}]|$))|is\s+{MIXED})"
    rf"|token[\"']?\s*(=\s*[a-z]|[=:]\s*{MIXED})",
    re.IGNORECASE | re.MULTILINE,
)
ID = re.compile(r"^[\w-]{1,60}$")


class NotUsable(Exception):
    pass


def has_secret(*texts: str | None) -> bool:
    return any(text and SECRET.search(text) for text in texts)


def _plain(text: str) -> str:
    text = text.translate(str.maketrans("‘’“”", "''\"\""))
    return " ".join(text.lower().split()).strip(" .\"'")


def was_said(quote: str, turns: list[Turn], earlier: list[Fact] = ()) -> bool:
    quote = _plain(quote)
    words = re.compile(rf"(?<!\w){re.escape(quote)}(?!\w)")
    said = [*(turn.text for turn in turns), *(fact.quote for fact in earlier)]
    return len(quote) > 2 and any(words.search(_plain(text)) for text in said)


def _unique(items):
    seen: dict[str, object] = {}
    for item in items:
        if ID.match(item.id):
            seen.setdefault(item.id, item)
    return list(seen.values())


def _arrows(arrows: list[Arrow], ids: set[str]) -> list[Arrow]:
    seen: dict[tuple[str, str], Arrow] = {}
    for arrow in arrows:
        if arrow.source in ids and arrow.target in ids and arrow.source != arrow.target:
            seen.setdefault((arrow.source, arrow.target), arrow)
    return list(seen.values())


def _drawing(drawing):
    drawing.areas = _unique(drawing.areas)
    drawing.parts = _unique(drawing.parts)
    if not drawing.areas or not drawing.parts:
        raise NotUsable("The model returned an empty drawing. Add a little more detail and try again.")
    areas = {area.id for area in drawing.areas}
    for part in drawing.parts:
        if part.area not in areas:
            part.area = drawing.areas[0].id
    ids = {part.id for part in drawing.parts}
    drawing.arrows = _arrows(drawing.arrows, ids)
    return ids


def clean_design(design: Design, turns: list[Turn], earlier: list[Fact]) -> Design:
    ids = _drawing(design)
    design.facts = [fact for fact in design.facts if was_said(fact.quote, turns, earlier)]
    rows = [*design.flow, *design.memory, *design.evals, *design.tracing, *design.breaks, *design.security]
    for row in rows:
        row.parts = [i for i in row.parts if i in ids]
    return design


def clean_customer(view: CustomerView, engineer_ids: set[str]) -> CustomerView:
    _drawing(view)
    for part in view.parts:
        part.built_from = [i for i in part.built_from if i in engineer_ids]
    return view


def page(url: str) -> str:
    try:
        parts = urlsplit(url)
    except ValueError:
        return ""
    return f"{parts.netloc.lower().removeprefix('www.')}{parts.path.rstrip('/')}" if parts.scheme == "https" else ""


def clean_findings(findings: list[Finding], pages: dict[str, str], ids: set[str]) -> list[Finding]:
    kept = [f for f in findings if page(f.url) in pages]
    for finding in kept:
        finding.url = pages[page(finding.url)]
        finding.parts = [i for i in finding.parts if i in ids]
    return kept


def clean_answer(answer: Answer, turns: list[Turn], drawing: dict, home: str) -> Answer:
    ids = {part["id"]: part["area"] for part in drawing["parts"]}
    areas = [area["id"] for area in drawing["areas"]]
    customer = [turn for turn in turns if turn.who == "customer"]
    answer.clash = [clash for clash in answer.clash if was_said(clash.quote, customer)]
    known = ids.keys() | {part.id for change in answer.changes for part in change.parts if ID.match(part.id)}
    for change in answer.changes:
        change.parts = _unique(change.parts)
        for part in change.parts:
            if part.area not in areas:
                part.area = ids.get(part.id, home)
        change.remove = [i for i in change.remove if i in ids]
        change.unlink = [a for a in change.unlink if a.source in ids and a.target in ids]
        change.arrows = _arrows(change.arrows, known)
    return answer
