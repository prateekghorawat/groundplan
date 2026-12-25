import re
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

Kind = Literal["person", "app", "service", "ai", "data", "ext", "guard", "quality"]
View = Literal["engineer", "customer"]
Column = Literal[0, 1, 2, 3]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Fact(Strict):
    text: str
    quote: str


class Heard(Strict):
    matters: bool
    facts: list[Fact]


class Area(Strict):
    id: str
    label: str
    column: Column
    trust: Literal["outside", "other_company", "ours"]


class Part(Strict):
    id: str
    label: str
    tech: str
    kind: Kind
    area: str
    why: str
    options: list[str]
    fill: str


class Arrow(Strict):
    source: str
    target: str
    label: str


class Step(Strict):
    parts: list[str]
    text: str


class Row(Strict):
    title: str
    text: str
    parts: list[str]


class Attack(Strict):
    attack: str
    how: str
    stop: str
    test: str
    parts: list[str]


class Note(Strict):
    title: str
    text: str


class Question(Strict):
    ask: str
    why: str


class Design(Strict):
    title: str
    facts: list[Fact]
    areas: list[Area]
    parts: list[Part]
    arrows: list[Arrow]
    flow: list[Step]
    memory: list[Row]
    evals: list[Row]
    tracing: list[Row]
    breaks: list[Row]
    security: list[Attack]
    left_out: list[Note]
    questions: list[Question]
    changed: str


class Block(Strict):
    kind: Literal["me", "it", "info", "picture", "buttons"]
    text: str


class Screen(Strict):
    device: Literal["phone", "screen"]
    title: str
    blocks: list[Block]


class Feature(Strict):
    title: str
    text: str
    first_version: bool


class CustomerArea(Strict):
    id: str
    label: str
    column: Column


class CustomerPart(Strict):
    id: str
    label: str
    result: str
    kind: Kind
    area: str
    built_from: list[str]


class Goal(Strict):
    what: str
    today: str
    goal: str


class PlanStep(Strict):
    when: str
    what: str
    see: str


class CustomerView(Strict):
    promise: str
    screen: Screen
    features: list[Feature]
    areas: list[CustomerArea]
    parts: list[CustomerPart]
    arrows: list[Arrow]
    result: list[Goal]
    plan: list[PlanStep]
    money: list[Note]
    safe: list[Note]
    need: list[Note]


class Finding(Strict):
    title: str
    text: str
    url: str
    parts: list[str]


class Research(Strict):
    findings: list[Finding]


class ArrowRef(Strict):
    source: str
    target: str


class Clash(Strict):
    quote: str
    text: str


class Change(Strict):
    title: str
    why: str
    remove: list[str]
    parts: list[Part]
    unlink: list[ArrowRef]
    arrows: list[Arrow]


class Answer(Strict):
    answer: str
    clash: list[Clash]
    changes: list[Change]


class Hole(Change):
    serious: bool


class Review(Strict):
    verdict: str
    holes: list[Hole]


class Turn(BaseModel):
    who: Literal["customer", "engineer"]
    text: str


class Point(BaseModel):
    x: float = Field(ge=-100_000, le=100_000)
    y: float = Field(ge=-100_000, le=100_000)


class PartEdit(BaseModel):
    label: str | None = None
    tech: str | None = None
    where: str | None = None
    why: str | None = None
    kind: Kind | None = None
    area: str | None = None
    options: list[str] | None = None
    fill: str | None = None
    added: bool = False


class Layer(BaseModel):
    parts: dict[str, PartEdit] = {}
    removed: list[str] = []
    arrows: list[Arrow] = []
    cut: list[ArrowRef] = []
    positions: dict[str, Point] = {}


class Edits(BaseModel):
    engineer: Layer = Layer()
    customer: Layer = Layer()
    todo: list[Note] = []
    accepted: list[str] = []
    risks: list[str] = []


class Ask(BaseModel):
    id: str
    question: str
    answer: Answer
    before: dict[str, Part] = {}
    serious: list[int] = []
    checked: str = ""
    seen: str = ""


class Past(BaseModel):
    view: View
    edits: Edits


class Logged(BaseModel):
    changed: str
    since: int
    until: int


class State(BaseModel):
    number: int = 1
    turns: list[Turn] = []
    earlier: list[Fact] = []
    design: Design | None = None
    drawn_turns: int = 0
    heard: list[Fact] = []
    heard_turns: int = 0
    due_turns: int = 0
    log: list[Logged] = []
    kept: list[str] = []
    research: list[Finding] | None = None
    customer: CustomerView | None = None
    customer_from: str = ""
    asks: list[Ask] = []
    edits: Edits = Edits()
    history: list[Past] = []


INVISIBLE = re.compile("[\\x00-\\x08\\x0b-\\x1f\\x7f\\u200b\\u2060\\ufeff\\ud800-\\udfff]")
Clean = BeforeValidator(lambda text: INVISIBLE.sub("", text).strip() if isinstance(text, str) else text)
Label = Annotated[str, Clean, Field(min_length=1, max_length=60)]
Short = Annotated[str, Clean, Field(max_length=160)]
Id = Annotated[str, Field(pattern=r"^[\w-]{1,60}$")]


class Op(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SetPart(Op):
    op: Literal["set_part"]
    view: View
    id: Id
    label: Label | None = None
    tech: Short | None = None
    where: Short | None = None
    why: Annotated[str, Clean, Field(max_length=1000)] | None = None
    kind: Kind | None = None
    area: Id | None = None


class AddPart(Op):
    op: Literal["add_part"]
    view: View


class RemovePart(Op):
    op: Literal["remove_part"]
    view: View
    id: Id


class AddArrow(Op):
    op: Literal["add_arrow"]
    view: View
    source: Id
    target: Id
    label: Annotated[str, Clean, Field(max_length=40)] = ""


class RemoveArrow(Op):
    op: Literal["remove_arrow"]
    view: View
    source: Id
    target: Id


class Move(Op):
    op: Literal["move"]
    view: View
    positions: Annotated[dict[Id, Point], Field(max_length=200)]
    id: Id
    area: Id | None = None


class Tidy(Op):
    op: Literal["tidy"]
    view: View


class Accept(Op):
    op: Literal["accept"]
    ask: Id
    changes: list[int]


class AcceptRisk(Op):
    op: Literal["accept_risk"]
    ask: Id
    change: int


class Forget(Op):
    op: Literal["forget"]
    quote: str


class Undo(Op):
    op: Literal["undo"]
    view: View


class Reset(Op):
    op: Literal["reset"]
    view: View


Edit = Annotated[
    SetPart | AddPart | RemovePart | AddArrow | RemoveArrow | Move | Tidy | Accept | AcceptRisk | Forget | Undo | Reset,
    Field(discriminator="op"),
]
