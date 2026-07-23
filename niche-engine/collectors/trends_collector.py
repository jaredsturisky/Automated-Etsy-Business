"""Google Trends collector — rising-query signals for niche detection.

Google has removed their trending-searches endpoints (daily RSS, trending_searches,
realtime_trending_searches all return 404 as of mid-2025). What still works is the
Explore API, accessed via pytrends.build_payload() + related_queries().

Strategy: query Explore for POD-relevant seed terms, extract the "rising" related
queries (phrases with breakout momentum) and "top" related queries (sustained demand).
Rising queries are more actionable for timing; top queries confirm stable buyer interest.

Candidate schema:
    {"source": "google_trends", "phrase": str, "trend_type": "rising_query" | "top_query"}
"""

from __future__ import annotations

import logging
import time

from pytrends.request import TrendReq

logger = logging.getLogger(__name__)

# Seed terms chosen for POD relevance — broad enough to surface niche sub-phrases.
# Batches of 5 (pytrends hard limit per build_payload call).
# Google's Trends session allows ~2 batch requests before returning 429; keep this at 2
# batches for reliable results. Rotate seeds across runs if wider coverage is needed.
_SEED_BATCHES: list[list[str]] = [
    ["gift ideas", "funny shirt", "nurse gift", "teacher gift", "dog mom"],
    ["cat lover", "book lover", "coffee lover", "plant mom", "introvert"],
]

_TOP_PER_SEED = 3      # "top" related queries to keep per seed term
_RISING_PER_SEED = 3   # "rising" related queries to keep per seed term
_BATCH_DELAY = 6.0     # seconds between Explore API calls — Google rate-limits aggressively
_MAX_PHRASE_LEN = 60   # discard implausibly long "queries" (Trends occasionally returns garbage)


def _fetch_related_batch(
    pytrends: TrendReq, batch: list[str]
) -> dict[str, dict[str, list[str]]]:
    """Fetch top and rising related queries for one batch of seed terms.

    Returns {seed_term: {"top": [...], "rising": [...]}}. Never raises.
    """
    result: dict[str, dict[str, list[str]]] = {t: {"top": [], "rising": []} for t in batch}
    try:
        pytrends.build_payload(batch, geo="US", timeframe="today 3-m")
        data = pytrends.related_queries()
        for term in batch:
            entry = data.get(term) or {}
            top_df = entry.get("top")
            rising_df = entry.get("rising")
            if top_df is not None and not top_df.empty:
                result[term]["top"] = [
                    q for q in top_df["query"].tolist()[:_TOP_PER_SEED]
                    if len(q) <= _MAX_PHRASE_LEN
                ]
            if rising_df is not None and not rising_df.empty:
                result[term]["rising"] = [
                    q for q in rising_df["query"].tolist()[:_RISING_PER_SEED]
                    if len(q) <= _MAX_PHRASE_LEN
                ]
    except Exception as exc:
        logger.warning("Trends: related_queries() failed for %s: %s", batch, exc)
    return result


def get_trends_niches() -> list[dict]:
    """Return trending niche candidates from Google Trends Explore API (US).

    Queries seed terms and extracts rising + top related queries. Never raises —
    on any error it logs and returns whatever was collected so far so this source
    can't kill the pipeline.
    """
    candidates: list[dict] = []
    seen: set[str] = set()

    def _add(phrase: str, trend_type: str) -> None:
        phrase = phrase.strip()
        if not phrase or phrase.lower() in seen:
            return
        seen.add(phrase.lower())
        candidates.append({"source": "google_trends", "phrase": phrase, "trend_type": trend_type})

    try:
        pytrends = TrendReq(hl="en-US", tz=360)

        for i, batch in enumerate(_SEED_BATCHES):
            if i > 0:
                time.sleep(_BATCH_DELAY)
            batch_data = _fetch_related_batch(pytrends, batch)
            for term, queries in batch_data.items():
                for phrase in queries["rising"]:
                    _add(phrase, "rising_query")
                for phrase in queries["top"]:
                    _add(phrase, "top_query")
            logger.info(
                "Trends: batch %d/%d done (%d candidates so far)",
                i + 1,
                len(_SEED_BATCHES),
                len(candidates),
            )

    except Exception as exc:
        logger.warning("google_trends collector failed unexpectedly: %s", exc)

    return candidates


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    results = get_trends_niches()
    for c in results:
        logger.info("[%s] %s", c["trend_type"], c["phrase"])
    logger.info("Total: %d candidates", len(results))
