"""Calendar collector — upcoming holidays, awareness weeks, and gifting occasions.

No API. Returns occasions whose date falls within the next ``LOOKAHEAD_DAYS``
days, plus a set of always-relevant ("evergreen") gifting niches. Every entry is
a real, verifiable occasion or gifting category.

Candidate schema:
    {"source": "calendar", "phrase": str, "occasion": str, "date": "YYYY-MM-DD"}
"""

from __future__ import annotations

import calendar as _cal
import datetime as _dt
import logging

logger = logging.getLogger(__name__)

LOOKAHEAD_DAYS = 60


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> _dt.date:
    """Date of the ``n``-th ``weekday`` (Mon=0 .. Sun=6) in ``month``/``year``."""
    days = [
        d
        for d in _cal.Calendar().itermonthdates(year, month)
        if d.month == month and d.weekday() == weekday
    ]
    return days[n - 1]


def _fixed(month: int, day: int):
    return lambda year: _dt.date(year, month, day)


# (phrase, occasion, rule(year) -> date). Floating holidays are computed so the
# collector stays correct across years; the run-time window filter selects which
# ones are actually "upcoming".
_DATED: list[tuple[str, str, object]] = [
    ("Father's Day", "Father's Day", lambda y: _nth_weekday(y, 6, 6, 3)),
    ("Juneteenth", "Juneteenth", _fixed(6, 19)),
    ("Summer Solstice", "First Day of Summer", _fixed(6, 21)),
    ("Independence Day", "Fourth of July (USA 250th)", _fixed(7, 4)),
    ("National Grilling Month", "National Grilling Month (July)", _fixed(7, 1)),
    ("National Ice Cream Day", "National Ice Cream Day", lambda y: _nth_weekday(y, 7, 6, 3)),
    ("World Emoji Day", "World Emoji Day", _fixed(7, 17)),
    ("Parents' Day", "National Parents' Day", lambda y: _nth_weekday(y, 7, 6, 4)),
    ("International Day of Friendship", "International Day of Friendship", _fixed(7, 30)),
    ("International Beer Day", "International Beer Day", lambda y: _nth_weekday(y, 8, 4, 1)),
    ("International Cat Day", "International Cat Day", _fixed(8, 8)),
    ("Back to School Season", "Back to School Season", _fixed(8, 1)),
]

# Always-relevant gifting niches (not tied to a single calendar date). Dated as
# "active now" so they always pass the look-ahead window.
_EVERGREEN: list[tuple[str, str]] = [
    ("New Mom", "New Baby / New Mom Gift"),
    ("Retirement Gift", "Retirement Gift"),
    ("Plant Parent", "Plant Parent / Houseplant Lover"),
    ("Coffee Lover", "Coffee Lover Gift"),
    ("Nurse Appreciation", "Nurse Appreciation Gift"),
    ("Teacher Appreciation Week", "End-of-Year Teacher Gift"),
    ("Graduation Season", "Graduation Season"),
]


def get_calendar_niches() -> list[dict]:
    """Return occasions within the next ``LOOKAHEAD_DAYS`` days, plus evergreen niches.

    Never raises: on any error it logs and returns whatever was collected so far
    (possibly an empty list), so this source can't kill the pipeline.
    """
    candidates: list[dict] = []
    try:
        today = _dt.date.today()
        horizon = today + _dt.timedelta(days=LOOKAHEAD_DAYS)

        for phrase, occasion, rule in _DATED:
            # Check this year and next so the window works across the year boundary.
            for year in (today.year, today.year + 1):
                try:
                    when = rule(year)
                except ValueError:
                    continue
                if today <= when <= horizon:
                    candidates.append(
                        {
                            "source": "calendar",
                            "phrase": phrase,
                            "occasion": occasion,
                            "date": when.isoformat(),
                        }
                    )
                    break

        for phrase, occasion in _EVERGREEN:
            candidates.append(
                {
                    "source": "calendar",
                    "phrase": phrase,
                    "occasion": occasion,
                    "date": today.isoformat(),
                }
            )
    except Exception as exc:  # never fatal — one dead source can't kill the run
        logger.warning("calendar collector failed: %s", exc)
        return candidates

    return candidates


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    for c in get_calendar_niches():
        logger.info("%s | %s | %s", c["date"], c["phrase"], c["occasion"])
