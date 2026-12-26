from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
VALID_SLOTS = ("morning", "afternoon", "evening")


def now_ist() -> datetime:
    return datetime.now(IST)


def today_ist() -> date:
    return now_ist().date()


def allowed_reattempt_dates(reference_date: date | None = None) -> list[date]:
    """Return valid reattempt dates: today through today+3 (IST), excluding Sunday."""
    base = reference_date or today_ist()
    dates: list[date] = []
    for offset in range(0, 4):
        candidate = base + timedelta(days=offset)
        if candidate.weekday() != 6:  # Sunday == 6
            dates.append(candidate)
    return dates


def validate_reattempt_date(
    target_date: date,
    reference_date: date | None = None,
) -> tuple[bool, str | None]:
    base = reference_date or today_ist()
    if target_date < base:
        return False, "PAST_DATE"
    if target_date > base + timedelta(days=3):
        return False, "OUT_OF_WINDOW"
    if target_date.weekday() == 6:
        return False, "SUNDAY"
    return True, None


def next_valid_date_from_offset(
    day_offset: int,
    reference_date: date | None = None,
) -> tuple[date, date | None]:
    """
    Resolve a day offset (0..3) into the requested date and the suggested valid alternative
    when the requested date lands on a Sunday or outside the window.
    Returns (requested_date, error_code_if_invalid).
    """
    base = reference_date or today_ist()
    requested = base + timedelta(days=day_offset)
    ok, err = validate_reattempt_date(requested, base)
    return requested, (None if ok else err)


def format_date_human(d: date, language: str = "en") -> str:
    weekday_en = d.strftime("%a")
    return f"{weekday_en}, {d.strftime('%d %b %Y')}"
