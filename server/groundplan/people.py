import getpass
import hashlib
import secrets
import sys
import threading
import time
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session
from starlette.requests import HTTPConnection

from . import db

COOKIE = "groundplan"
DAYS = 30
SHORTEST = 10
TRIES, MINUTES = 10, 15

_tries: dict[str, list[float]] = {}
_counting = threading.Lock()
_first = threading.Lock()
_checking = threading.BoundedSemaphore(4)


def _scrypt(password: str, salt: str) -> str:
    return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=5).hex()


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _plain(name: str) -> str:
    return name.strip().lower()


def save(name: str, password: str) -> None:
    name, salt = _plain(name), secrets.token_hex(16)
    with Session(db.engine) as session:
        first = not session.scalar(select(db.Person.id).limit(1))
        person = session.scalar(select(db.Person).where(db.Person.name == name)) or db.Person(name=name)
        person.password = f"{salt}:{_scrypt(password, salt)}"
        session.add(person)
        session.flush()
        session.execute(delete(db.Login).where(db.Login.person_id == person.id))
        if first:
            session.execute(update(db.Meeting).where(db.Meeting.person_id.is_(None)).values(person_id=person.id))
        session.commit()


def anybody() -> bool:
    with Session(db.engine) as session:
        return bool(session.scalar(select(db.Person.id).limit(1)))


def on_this_computer(request: HTTPConnection) -> bool:
    here = ("127.0.0.1", "::1", "localhost")
    return bool(request.client) and request.client.host in here and request.url.hostname in here


def make_first(name: str, password: str) -> None:
    if not _plain(name):
        raise HTTPException(422, "Write a name.")
    if len(password) < SHORTEST:
        raise HTTPException(422, f"Use at least {SHORTEST} characters, for example four random words.")
    with _first:
        if anybody():
            raise HTTPException(403, "There is an account already. Sign in with it.")
        save(name, password)


def sign_in(name: str, password: str) -> str | None:
    name, now = _plain(name), time.time()
    with Session(db.engine, expire_on_commit=False) as session:
        person = session.scalar(select(db.Person).where(db.Person.name == name))
    if not _checking.acquire(timeout=2):
        raise HTTPException(429, "Too many people are signing in right now. Try again in a moment.")
    try:
        with _counting:
            tries = [at for at in _tries.get(name, []) if at > now - MINUTES * 60]
            if len(tries) >= TRIES:
                raise HTTPException(429, f"Too many wrong passwords for this name. Try again in {MINUTES} minutes.")
            if person:
                _tries[name] = [*tries, now]
        salt, right = (person.password if person else f"{'00' * 16}:").split(":")
        if not secrets.compare_digest(_scrypt(password, salt), right):
            return None
    finally:
        _checking.release()
    _tries.pop(name, None)
    token = secrets.token_urlsafe(32)
    with Session(db.engine) as session:
        session.execute(delete(db.Login).where(db.Login.until < db.now()))
        session.add(db.Login(token=_digest(token), person_id=person.id, until=db.now() + timedelta(days=DAYS)))
        session.commit()
    return token


def sign_out(token: str) -> None:
    with Session(db.engine) as session:
        session.execute(delete(db.Login).where(db.Login.token == _digest(token)))
        session.commit()


def who(connection: HTTPConnection) -> db.Person | None:
    token = connection.cookies.get(COOKIE)
    if not token:
        return None
    with Session(db.engine, expire_on_commit=False) as session:
        return session.scalar(
            select(db.Person)
            .join(db.Login, db.Login.person_id == db.Person.id)
            .where(db.Login.token == _digest(token), db.Login.until > db.now())
        )


def door(connection: HTTPConnection) -> db.Person:
    person = who(connection)
    if not person:
        raise HTTPException(401, "You are signed out. Sign in again in a new tab, then go on here.")
    if meeting_id := connection.path_params.get("meeting_id"):
        with Session(db.engine) as session:
            if session.scalar(select(db.Meeting.person_id).where(db.Meeting.id == meeting_id)) != person.id:
                raise HTTPException(404, "This meeting doesn't exist any more.")
    return person


def ask_password(name: str) -> None:
    if not 1 <= len(_plain(name)) <= 60:
        raise SystemExit("Use a name of 1 to 60 characters.")
    typed = getpass.getpass(f"New password for {_plain(name)}, you won't see it while you type: ")
    if len(typed) < SHORTEST:
        raise SystemExit(f"Too short. Use at least {SHORTEST} characters, for example four random words.")
    if getpass.getpass("Once more: ") != typed:
        raise SystemExit("These were not the same. Nothing was saved.")
    save(name, typed)
    print("Saved.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("uv run python -m groundplan.people NAME")
    ask_password(sys.argv[1])
