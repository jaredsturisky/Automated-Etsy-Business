"""Legal gate — the load-bearing filter (see CLAUDE.md "The legal gate").

A candidate is REJECTED (returns False) if its phrase references a person,
brand, franchise, team/school, copyrighted text, or if the judge flagged it
``legal_risk`` of "high" or "medium". When in doubt, exclude: a false reject
costs nothing; a false accept can get the shop terminated.

Every rejection is logged with its reason.
"""

from __future__ import annotations

import logging
import re

logger = logging.getLogger(__name__)

# Blocklist of well-known proper nouns / marks. Lowercase, matched as whole words.
# Not exhaustive — a backstop for the judge's legal_risk flag, not a replacement.
_CELEBRITIES = {
    "taylor swift", "beyonce", "drake", "kanye", "rihanna", "ariana grande",
    "lebron", "messi", "ronaldo", "michael jordan", "kobe", "tom brady",
    "elvis", "marilyn monroe", "einstein", "mr rogers", "bob ross",
    "elon musk", "trump", "biden", "obama",
}
_BRANDS = {
    "nike", "adidas", "apple", "tesla", "starbucks", "disney", "coca cola",
    "coca-cola", "pepsi", "google", "amazon", "netflix", "mcdonalds",
    "louis vuitton", "gucci", "lego", "stanley", "yeti", "lululemon",
}
_FRANCHISES = {
    "star wars", "harry potter", "marvel", "pokemon", "minecraft", "fortnite",
    "spongebob", "mickey mouse", "barbie", "batman", "spiderman", "spider-man",
    "game of thrones", "stranger things", "the office", "friends",
    "lord of the rings", "mario", "zelda", "bluey", "taylor's version",
}
_TEAMS_SCHOOLS = {
    "lakers", "yankees", "cowboys", "patriots", "real madrid", "barcelona",
    "manchester united", "nfl", "nba", "mlb", "ncaa", "fifa",
    "harvard", "yale", "stanford", "ut austin", "longhorns", "aggies",
    "ohio state", "alabama", "duke", "lsu",
}

_BLOCKLIST = {
    "celebrity/public figure": _CELEBRITIES,
    "brand/company/product": _BRANDS,
    "movie/show/game/book franchise": _FRANCHISES,
    "sports team/league/university": _TEAMS_SCHOOLS,
}


def _matches(phrase_lc: str, terms: set[str]) -> str | None:
    """Return the first blocklist term that appears as a whole word in the phrase."""
    for term in terms:
        # Word-boundary match so "apple" doesn't fire on "applesauce".
        if re.search(rf"(?<!\w){re.escape(term)}(?!\w)", phrase_lc):
            return term
    return None


def is_legal(candidate: dict) -> bool:
    """Return True if the candidate passes the legal gate, False if rejected.

    Rejection reasons are logged. Conservative by design: anything flagged
    medium/high risk by the judge, or matching the blocklist, is rejected.
    """
    phrase = candidate.get("phrase", "")
    phrase_lc = phrase.lower()

    # 1) Judge's legal_risk flag — reject medium and high.
    legal_risk = str(candidate.get("legal_risk", "high")).lower()
    if legal_risk in ("high", "medium"):
        reason = f"judge flagged legal_risk={legal_risk}"
        logger.info(f"REJECTED: '{phrase}' — {reason}")
        return False

    # 2) Blocklist categories.
    for reason, terms in _BLOCKLIST.items():
        hit = _matches(phrase_lc, terms)
        if hit:
            logging.info(f"REJECTED: '{phrase}' — {reason} (matched '{hit}')")
            return False

    return True
