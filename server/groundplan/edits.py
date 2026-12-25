import hashlib
import json
import uuid

from .check import has_secret
from .models import (
    Accept,
    AcceptRisk,
    AddArrow,
    AddPart,
    Arrow,
    ArrowRef,
    Ask,
    Edit,
    Edits,
    Forget,
    Layer,
    Move,
    Note,
    PartEdit,
    Past,
    RemoveArrow,
    RemovePart,
    Reset,
    SetPart,
    State,
    Tidy,
    Undo,
)
from .settings import KEEP_UNDO, MAX_PARTS

FIELDS = ("label", "tech", "where", "why", "kind", "area")
ROWS = ("flow", "memory", "evals", "tracing", "breaks", "security")


class Refused(Exception):
    pass


def _base(state: State, view: str) -> dict | None:
    if view == "engineer":
        return state.design and state.design.model_dump()
    if not state.customer:
        return None
    drawing = state.customer.model_dump()
    for area in drawing["areas"]:
        area["trust"] = "ours"
    for part in drawing["parts"]:
        part |= {"tech": part["result"], "why": part["result"], "options": [], "fill": ""}
    return drawing


def home(areas: list[dict]) -> str:
    return next((a["id"] for a in areas if a["trust"] == "ours"), areas[0]["id"])


def merged(state: State, view: str = "engineer") -> dict | None:
    drawing = _base(state, view)
    if not drawing:
        return None
    layer: Layer = getattr(state.edits, view)
    areas, ours = [area["id"] for area in drawing["areas"]], home(drawing["areas"])
    parts = {p["id"]: p | {"where": "", "mine": False, "added": False} for p in drawing["parts"]}
    for id, edit in layer.parts.items():
        if id not in parts and not edit.added:
            continue
        new = {"id": id, "label": id, "tech": "", "kind": "service", "area": ours, "why": "", "where": ""}
        part = parts.setdefault(id, new | {"options": [], "fill": "", "built_from": []})
        part |= {k: v for k, v in edit.model_dump(exclude={"added", "area"}).items() if v is not None}
        if edit.area in areas:
            part["area"] = edit.area
        part["mine"] = edit.added or any(getattr(edit, field) is not None for field in FIELDS)
        part["added"] = edit.added
    for id in layer.removed:
        parts.pop(id, None)
    for part in parts.values():
        if part["area"] not in areas:
            part["area"] = ours
    gone = {(a.source, a.target) for a in [*layer.cut, *layer.arrows]}
    arrows = [a for a in drawing["arrows"] if (a["source"], a["target"]) not in gone]
    arrows += [a.model_dump() for a in layer.arrows]
    drawing["parts"] = list(parts.values())
    drawing["arrows"] = [a for a in arrows if a["source"] in parts and a["target"] in parts]
    for row in [row for name in ROWS for row in drawing.get(name, [])]:
        row["parts"] = [id for id in row["parts"] if id in parts]
    drawing["positions"] = {id: p.model_dump() for id, p in layer.positions.items() if id in parts}
    return drawing


def removed(state: State, view: str) -> list[str]:
    names = {part["id"]: part["label"] for part in _base(state, view)["parts"]}
    return [names.get(id, id) for id in getattr(state.edits, view).removed]


def replace(state: State, view: str, new, sent: Layer) -> None:
    old = state.design if view == "engineer" else state.customer
    layer: Layer = getattr(state.edits, view)
    before = {part.id: part for part in old.parts} if old else {}
    parts = []
    for part in new.parts:
        edit = sent.parts.get(part.id)
        if edit and edit.added:
            continue
        if edit and (was := before.get(part.id)):
            mine = edit.model_dump(exclude_unset=True)
            if view == "customer" and "tech" in mine:
                mine["result"] = mine.pop("tech")
            copied = [f for f, value in mine.items() if hasattr(part, f) and getattr(part, f) == value]
            part = part.model_copy(update={f: getattr(was, f) for f in copied})
        parts.append(part)
    ids = {part.id for part in new.parts}
    kept = [p for p in before.values() if p.id not in ids and p.id in {*layer.parts, *layer.removed, *sent.removed}]
    stay = {part.id for part in kept}
    owned = {(a.source, a.target) for a in [*layer.cut, *layer.arrows, *sent.cut, *sent.arrows]}
    arrows = {(a.source, a.target): a for a in new.arrows if (a.source, a.target) not in owned}
    for arrow in old.arrows if old else []:
        pair = (arrow.source, arrow.target)
        if (pair in owned or stay & set(pair)) and set(pair) <= ids | stay:
            arrows.setdefault(pair, arrow)
    new = new.model_copy(update={"parts": [*parts, *kept], "arrows": list(arrows.values())})
    if view == "engineer":
        state.design, state.kept = new, [part.id for part in kept if part.id in layer.parts]
    else:
        state.customer = new


def drawn(state: State) -> str:
    return hashlib.sha256(state.design.model_dump_json(exclude={"facts"}).encode()).hexdigest()


def last_check(state: State) -> Ask | None:
    checks = [ask for ask in state.asks if ask.checked and ask.checked == drawn(state)]
    now = fingerprint(state) if checks else ""
    return next((check for check in reversed(checks) if check.seen == now), checks[-1] if checks else None)


def fixed(state: State, check: Ask, i: int) -> bool:
    change = check.answer.changes[i]
    draws = change.parts or change.remove or change.arrows or change.unlink
    return bool(draws) and f"{check.id}.{i}" in state.edits.accepted


def open_holes(state: State) -> list[int]:
    check = last_check(state)
    if not check:
        return []
    return [i for i in check.serious if not fixed(state, check, i) and f"{check.id}.{i}" not in state.edits.risks]


def fingerprint(state: State) -> str:
    drawing = merged(state)
    content = {key: drawing[key] for key in ("facts", "areas", "parts", "arrows", "flow", "security")}
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()


def trust(drawing: dict, part: dict) -> str:
    if part["kind"] == "ext":
        return "other_company"
    return next(a["trust"] for a in drawing["areas"] if a["id"] == part["area"])


def warnings(state: State) -> list[str]:
    now = merged(state)
    if not now:
        return []
    ids = {part["id"] for part in now["parts"]}
    joined = {i for arrow in now["arrows"] for i in (arrow["source"], arrow["target"])}
    found = [f"{p['label']} has no arrows yet." for p in now["parts"] if p["id"] not in joined]
    for part in now["parts"]:
        if part["id"] in state.kept and part["mine"]:
            found.append(f"The AI left out {part['label']}. It stays because you set it up. Remove it if you agree.")
    for attack in state.design.security:
        left = [i for i in attack.parts if i in ids]
        if attack.parts and not left:
            found.append(f'Nothing stops "{attack.attack}" any more.')
        elif len(left) < len(attack.parts):
            found.append(f'"{attack.attack}" lost one of its protections.')
    for part in now["parts"]:
        edit = state.edits.engineer.parts.get(part["id"])
        if part["kind"] in ("data", "guard") and edit and edit.area and trust(now, part) != "ours":
            found.append(f"{part['label']} now sits outside your control.")
    return found


def _set(layer: Layer, id: str, **fields) -> None:
    edit = layer.parts.get(id, PartEdit())
    layer.parts[id] = edit.model_copy(update=fields)
    if id in layer.removed:
        layer.removed.remove(id)


def _link(layer: Layer, arrow: Arrow) -> None:
    _unlink(layer, arrow.source, arrow.target)
    layer.cut = [a for a in layer.cut if (a.source, a.target) != (arrow.source, arrow.target)]
    layer.arrows.append(arrow)


def _unlink(layer: Layer, source: str, target: str) -> None:
    layer.arrows = [a for a in layer.arrows if (a.source, a.target) != (source, target)]
    if not any((a.source, a.target) == (source, target) for a in layer.cut):
        layer.cut.append(ArrowRef(source=source, target=target))


def _accept(state: State, edit: Accept) -> list[str]:
    ask = next((a for a in state.asks if a.id == edit.ask), None)
    if not ask or any(not 0 <= i < len(ask.answer.changes) for i in edit.changes):
        raise Refused("That suggestion is no longer there. Ask again.")
    layer, touched = state.edits.engineer, []
    for i in edit.changes:
        key = f"{ask.id}.{i}"
        if key in state.edits.accepted:
            continue
        state.edits.accepted.append(key)
        change = ask.answer.changes[i]
        if not (change.parts or change.remove or change.arrows or change.unlink):
            state.edits.todo.append(Note(title=change.title, text=change.why))
            continue
        known = {part["id"] for part in merged(state)["parts"]}
        earlier = {p.id: p for c in ask.answer.changes[:i] for p in c.parts}
        for part in change.parts:
            new = part.model_dump(exclude={"id"})
            old = ask.before.get(part.id) or earlier.get(part.id)
            if old and part.id in known:
                new = {k: v for k, v in new.items() if v != getattr(old, k)}
            elif part.id not in {p.id for p in state.design.parts}:
                new["added"] = True
            _set(layer, part.id, **new)
            if "area" in new:
                layer.positions.pop(part.id, None)
            touched.append(part.id)
        for id in change.remove:
            _remove(layer, id)
        for arrow in change.unlink:
            _unlink(layer, arrow.source, arrow.target)
        for arrow in change.arrows:
            _link(layer, arrow)
            touched += [arrow.source, arrow.target]
    known = {part["id"] for part in merged(state)["parts"]}
    if any(a.source not in known or a.target not in known for i in edit.changes for a in ask.answer.changes[i].arrows):
        raise Refused("This change needs a part that isn't in the drawing. Do the change that adds it, or ask again.")
    return touched


def _remove(layer: Layer, id: str) -> None:
    layer.parts.pop(id, None)
    layer.positions.pop(id, None)
    if id not in layer.removed:
        layer.removed.append(id)


def next_meeting(state: State) -> State:
    fields = ("design", "kept", "research", "customer", "customer_from")
    settled = {fact.quote: fact for fact in [*state.earlier, *state.design.facts, *state.heard]}
    more = {"accepted": [], "risks": []}
    return State(
        **{field: getattr(state, field) for field in fields},
        number=state.number + 1,
        earlier=list(settled.values()),
        edits=state.edits.model_copy(update=more),
    )


def apply(state: State, edit: Edit) -> list[str]:
    if isinstance(edit, Undo):
        mine = [i for i, past in enumerate(state.history) if past.view == edit.view]
        if mine:
            _restore(state, state.history.pop(mine[-1]))
        return []

    if isinstance(edit, Forget):
        state.earlier = [fact for fact in state.earlier if fact.quote != edit.quote]
        if state.design:
            state.design.facts = [fact for fact in state.design.facts if fact.quote != edit.quote]
        return []

    before = state.edits.model_copy(deep=True)
    touched = _change(state, edit)
    if state.edits != before:
        state.history = [*state.history, Past(view=getattr(edit, "view", "engineer"), edits=before)][-KEEP_UNDO:]
    return touched


def _restore(state: State, past: Past) -> None:
    if past.view == "customer":
        state.edits.customer = past.edits.customer
    else:
        state.edits = past.edits.model_copy(update={"customer": state.edits.customer})


def _change(state: State, edit: Edit) -> list[str]:
    if isinstance(edit, Reset):
        _restore(state, Past(view=edit.view, edits=Edits()))
        return []
    if isinstance(edit, Accept):
        return _accept(state, edit)
    if isinstance(edit, AcceptRisk):
        check = last_check(state)
        if not check or check.id != edit.ask or edit.change not in open_holes(state):
            raise Refused("That hole is no longer open. Check the design again.")
        state.edits.risks.append(f"{edit.ask}.{edit.change}")
        return []

    drawing = merged(state, edit.view)
    if not drawing:
        raise Refused("There is no drawing yet.")
    layer: Layer = getattr(state.edits, edit.view)
    if isinstance(edit, Tidy):
        layer.positions = {}
        return []

    ids = {part["id"] for part in drawing["parts"]}
    areas = {area["id"]: area for area in drawing["areas"]}
    if isinstance(edit, AddPart):
        if len(ids) >= MAX_PARTS:
            raise Refused(f"A drawing holds at most {MAX_PARTS} parts. Remove some first.")
        new = f"new_{uuid.uuid4().hex[:6]}"
        layer.parts[new] = PartEdit(
            label="New part", tech="Not chosen yet", kind="service", area=home(drawing["areas"]), why="", added=True
        )
        return [new]

    needed = [edit.source, edit.target] if isinstance(edit, AddArrow | RemoveArrow) else [edit.id]
    if any(id not in ids for id in needed):
        raise Refused("That part is no longer in the drawing.")
    if getattr(edit, "area", None) and edit.area not in areas:
        raise Refused("That area is no longer in the drawing.")

    match edit:
        case SetPart():
            fields = edit.model_dump(exclude={"op", "view", "id"}, exclude_none=True)
            if has_secret(*[v for v in fields.values() if isinstance(v, str)]):
                raise Refused(
                    "That looks like a password or a key. Put only the name here, "
                    "and keep the secret in your server settings."
                )
            part = next(p for p in drawing["parts"] if p["id"] == edit.id)
            fields = {k: v for k, v in fields.items() if v != part[k]}
            if fields:
                _set(layer, edit.id, **fields)
            if "area" in fields:
                layer.positions.pop(edit.id, None)
            return [edit.id]
        case RemovePart():
            near = [
                a["target"] if a["source"] == edit.id else a["source"]
                for a in drawing["arrows"]
                if edit.id in (a["source"], a["target"])
            ]
            _remove(layer, edit.id)
            return near
        case AddArrow():
            if edit.source == edit.target:
                raise Refused("An arrow needs two different parts.")
            if has_secret(edit.label):
                raise Refused("That looks like a password or a key. Describe what moves along the arrow.")
            _link(layer, Arrow(source=edit.source, target=edit.target, label=edit.label))
            return [edit.source, edit.target]
        case RemoveArrow():
            if not any((a["source"], a["target"]) == (edit.source, edit.target) for a in drawing["arrows"]):
                raise Refused("That arrow is no longer in the drawing.")
            _unlink(layer, edit.source, edit.target)
            return [edit.source, edit.target]
        case Move():
            layer.positions = {i: p for i, p in edit.positions.items() if i in ids}
            if edit.area:
                _set(layer, edit.id, area=edit.area)
            return [edit.id]
