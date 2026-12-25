import textwrap
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import (
    JSON,
    Float,
    ForeignKey,
    Integer,
    String,
    create_engine,
    event,
    func,
    inspect,
    select,
    text,
    update,
)
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from .models import State
from .settings import settings


def now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class Person(Base):
    __tablename__ = "people"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60), unique=True)
    password: Mapped[str] = mapped_column(String(200))


class Login(Base):
    __tablename__ = "logins"
    token: Mapped[str] = mapped_column(String(64), primary_key=True)
    person_id: Mapped[int] = mapped_column(ForeignKey("people.id"))
    until: Mapped[datetime]


class Meeting(Base):
    __tablename__ = "meetings"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: uuid.uuid4().hex)
    person_id: Mapped[int | None] = mapped_column(Integer, index=True)
    title: Mapped[str] = mapped_column(String(80), default="New meeting")
    created_at: Mapped[datetime] = mapped_column(default=now)
    updated_at: Mapped[datetime] = mapped_column(default=now)
    version: Mapped[int] = mapped_column(Integer, default=0)
    state: Mapped[dict] = mapped_column(JSON)


UNFINISHED = "Unfinished"


class AiCall(Base):
    __tablename__ = "ai_calls"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(default=now, index=True)
    meeting_id: Mapped[str | None] = mapped_column(String(32), index=True)
    job: Mapped[str] = mapped_column(String(20))
    model: Mapped[str] = mapped_column(String(60))
    input_tokens: Mapped[int] = mapped_column(default=0)
    cached_tokens: Mapped[int] = mapped_column(default=0)
    output_tokens: Mapped[int] = mapped_column(default=0)
    searches: Mapped[int] = mapped_column(default=0)
    usd: Mapped[float] = mapped_column(Float, default=0.0)
    ms: Mapped[int] = mapped_column(default=0)
    error: Mapped[str | None] = mapped_column(String(200))


_url = make_url(settings.database_url)
if _url.get_backend_name() == "sqlite" and _url.database:
    Path(_url.database).parent.mkdir(parents=True, exist_ok=True)
if _url.get_backend_name() in ("postgres", "postgresql"):
    _url = _url.set(drivername="postgresql+psycopg")
_options = {}
if _url.get_backend_name() == "postgresql":
    _options = {"pool_pre_ping": True, "connect_args": {"prepare_threshold": None}}
engine = create_engine(_url, **_options)

if _url.get_backend_name() == "sqlite":

    @event.listens_for(engine, "connect")
    def _sqlite(connection, _):
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA busy_timeout=5000")


Base.metadata.create_all(engine)
if "person_id" not in {column["name"] for column in inspect(engine).get_columns("meetings")}:
    with engine.begin() as connection:
        connection.execute(text("ALTER TABLE meetings ADD COLUMN person_id INTEGER"))


class Gone(Exception):
    pass


def _title(state: State) -> str:
    if state.design and state.design.title:
        return state.design.title[:60] + (f", meeting {state.number}" if state.number > 1 else "")
    return textwrap.shorten(state.turns[0].text, 45, placeholder="...") if state.turns else "New meeting"


def add(person_id: int, state: State) -> str:
    with Session(engine, expire_on_commit=False) as session:
        meeting = Meeting(person_id=person_id, title=_title(state), state=state.model_dump(mode="json"))
        session.add(meeting)
        session.commit()
        return meeting.id


def load(meeting_id: str) -> tuple[Meeting, State]:
    with Session(engine, expire_on_commit=False) as session:
        meeting = session.get(Meeting, meeting_id)
        if not meeting:
            raise Gone
        return meeting, State.model_validate(meeting.state)


def change(meeting_id: str, edit):
    for _ in range(20):
        meeting, state = load(meeting_id)
        result = edit(state)
        with Session(engine) as session:
            saved = session.execute(
                update(Meeting)
                .where(Meeting.id == meeting_id, Meeting.version == meeting.version)
                .values(
                    state=state.model_dump(mode="json"),
                    title=_title(state),
                    version=meeting.version + 1,
                    updated_at=now(),
                )
            )
            session.commit()
        if saved.rowcount:
            return result
    raise RuntimeError(f"Could not save meeting {meeting_id}: too many changes at once")


def running(meeting_id: str) -> list[str]:
    with Session(engine) as session:
        return list(
            session.scalars(
                select(AiCall.job)
                .where(AiCall.meeting_id == meeting_id, AiCall.error == UNFINISHED)
                .where(AiCall.at > now() - timedelta(minutes=3))
            )
        )


def spent_today() -> float:
    midnight = datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
    midnight = midnight.astimezone(UTC).replace(tzinfo=None)
    with Session(engine) as session:
        return session.scalar(select(func.coalesce(func.sum(AiCall.usd), 0.0)).where(AiCall.at >= midnight))
