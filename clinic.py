"""Clinic facts and calendar rules. No database or AI in here."""
import hashlib
import os
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo(os.getenv("CLINIC_TZ", "Asia/Kolkata"))
DOCTORS = {
    "smith": ("Dr. Smith", "General medicine"),
    "johnson": ("Dr. Johnson", "Cardiology"),
    "williams": ("Dr. Williams", "Dermatology"),
    "brown": ("Dr. Brown", "Orthopedics"),
}
INSURERS = ["Aetna", "Cigna", "Blue Cross", "No insurance"]
DAYS_AHEAD = 5
# The day is split into half-hour blocks: 18 is 9:00, 34 is 17:00.
OPEN, LUNCH, LUNCH_END, CLOSE = 18, 24, 26, 34
NEW_BLOCKS, RETURNING_BLOCKS = 2, 1  # 60 and 30 minutes


def now() -> datetime:
    return datetime.now(TZ)


def days() -> list[date]:
    """The next working days, starting tomorrow."""
    found, day = [], now().date()
    while len(found) < DAYS_AHEAD:
        day += timedelta(days=1)
        if day.weekday() < 5:
            found.append(day)
    return found


def sample_busy(doctor: str, day: date) -> set[int]:
    """Made-up existing bookings, always the same for a doctor and day."""
    digest = hashlib.sha256(f"{doctor}{day}".encode()).digest()
    blocks = [b for b in range(OPEN, CLOSE) if not LUNCH <= b < LUNCH_END]
    return {b for b, n in zip(blocks, digest) if n < 95}


def fits(start: int, length: int) -> bool:
    end = start + length
    return start >= OPEN and end <= CLOSE and (end <= LUNCH or start >= LUNCH_END)


def clock(block: int) -> str:
    hour = block // 2
    return f"{hour % 12 or 12}:{'30' if block % 2 else '00'} {'am' if hour < 12 else 'pm'}"


def short(day: date) -> str:
    return f"{day:%a} {day.day} {day:%b}"


def full(day: date) -> str:
    return f"{day:%A} {day.day} {day:%B}"
