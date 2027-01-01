"""Database access. SQLite by default; set DATABASE_URL to use PostgreSQL."""
import json
import os
import secrets
import time
from datetime import date

import sqlalchemy as sa

import clinic

KEEP_SECONDS = 24 * 3600
meta = sa.MetaData()
patients = sa.Table("patients", meta, sa.Column("id", sa.Integer, primary_key=True),
                    sa.Column("name", sa.String(80), nullable=False),
                    sa.Column("phone", sa.String(20), nullable=False, unique=True),
                    sa.Column("visits", sa.Integer, nullable=False))
sessions = sa.Table("sessions", meta, sa.Column("id", sa.String(40), primary_key=True),
                    sa.Column("data", sa.Text, nullable=False), sa.Column("updated", sa.Float, nullable=False, index=True))
# One row per half hour. The primary key is what makes a double booking impossible.
blocks = sa.Table("blocks", meta, sa.Column("doctor", sa.String(20), primary_key=True),
                  sa.Column("day", sa.String(10), primary_key=True), sa.Column("block", sa.Integer, primary_key=True),
                  sa.Column("session", sa.String(40), nullable=False, index=True))
SAMPLE = [("Maya Kapoor", "5550101", 4), ("Daniel Reed", "5550102", 2), ("Lena Ortiz", "5550103", 7)]


def _url() -> str:
    url = os.getenv("DATABASE_URL") or "sqlite:///clinic.db"
    for old in ("postgres://", "postgresql://"):
        if url.startswith(old):
            return "postgresql+psycopg://" + url[len(old):]
    return url


class Store:
    def __init__(self, url: str | None = None):
        url = url or _url()
        args = {"check_same_thread": False, "timeout": 10} if url.startswith("sqlite") else {}
        self.db = sa.create_engine(url, connect_args=args, pool_pre_ping=True)
        meta.create_all(self.db)
        with self.db.begin() as c:
            if not c.scalar(sa.select(sa.func.count()).select_from(patients)):
                c.execute(patients.insert(), [{"name": n, "phone": p, "visits": v} for n, p, v in SAMPLE])

    def find_patient(self, name: str, phone: str):
        """Phone first, then full name, as in the original agent."""
        with self.db.connect() as c:
            row = c.execute(sa.select(patients).where(patients.c.phone == phone)).first()
            return row or c.execute(sa.select(patients).where(sa.func.lower(patients.c.name) == name.lower())).first()

    def new_session(self) -> tuple[str, dict]:
        sid, data = secrets.token_urlsafe(24), {"turns": 0}
        with self.db.begin() as c:
            old = sa.select(sessions.c.id).where(sessions.c.updated < time.time() - KEEP_SECONDS)
            c.execute(blocks.delete().where(blocks.c.session.in_(old)))
            c.execute(sessions.delete().where(sessions.c.updated < time.time() - KEEP_SECONDS))
            c.execute(sessions.insert().values(id=sid, data=json.dumps(data), updated=time.time()))
        return sid, data

    def load(self, sid: str) -> dict | None:
        with self.db.connect() as c:
            raw = c.scalar(sa.select(sessions.c.data).where(sessions.c.id == sid))
        return json.loads(raw) if raw else None

    def save(self, sid: str, data: dict) -> None:
        with self.db.begin() as c:
            c.execute(sessions.update().where(sessions.c.id == sid).values(data=json.dumps(data), updated=time.time()))

    def taken(self, doctor: str, day: date) -> dict[int, str]:
        """Half hours already booked, as {block: session}."""
        with self.db.connect() as c:
            rows = c.execute(sa.select(blocks.c.block, blocks.c.session).where(
                blocks.c.doctor == doctor, blocks.c.day == day.isoformat()))
            return {r.block: r.session for r in rows}

    def free(self, doctor: str, day: date, length: int) -> list[int]:
        busy = clinic.sample_busy(doctor, day) | set(self.taken(doctor, day))
        return [b for b in range(clinic.OPEN, clinic.CLOSE)
                if clinic.fits(b, length) and not busy & set(range(b, b + length))]

    def book(self, sid: str, doctor: str, day: date, start: int, length: int) -> bool:
        """Claims every half hour in one transaction. False if any was just taken."""
        if start not in self.free(doctor, day, length):
            return False
        try:
            with self.db.begin() as c:
                c.execute(blocks.insert(), [{"doctor": doctor, "day": day.isoformat(), "block": b, "session": sid}
                                            for b in range(start, start + length)])
            return True
        except sa.exc.IntegrityError:
            return False

    def release(self, sid: str) -> None:
        with self.db.begin() as c:
            c.execute(blocks.delete().where(blocks.c.session == sid))
