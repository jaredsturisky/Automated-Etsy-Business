"""Niche Finder — pipeline orchestrator.

Order (see CLAUDE.md): collectors -> judge -> legal gate -> store -> report.
Nothing is auto-published; the output is a ranked report for human review.
"""

import logging
import sys

from dotenv import load_dotenv

# Render UTF-8 (✓, ≥, —) cleanly even on legacy Windows console codepages.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass

load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(message)s")

from collectors import occasions  # noqa: E402
from collectors import trends_collector  # noqa: E402
import judge  # noqa: E402
import legal  # noqa: E402
import store  # noqa: E402
import report  # noqa: E402


if __name__ == "__main__":
    logging.info("Starting niche finder...")
    logging.info(f"API requests used so far: {judge.REQUEST_COUNT} / {judge.DAILY_REQUEST_LIMIT}")

    calendar_candidates = occasions.get_calendar_niches()
    trends_candidates = trends_collector.get_trends_niches()
    candidates = calendar_candidates + trends_candidates

    logging.info(f"Calendar: {len(calendar_candidates)} occasions")
    logging.info(f"Google Trends: {len(trends_candidates)} trending")
    logging.info(f"Total: {len(candidates)} candidates to judge")

    candidates = judge.rank_candidates(candidates)
    logging.info("Judge: ranked candidates")

    legal_candidates = [c for c in candidates if legal.is_legal(c)]
    logging.info(
        f"Legal gate: {len(legal_candidates)} passed, "
        f"{len(candidates) - len(legal_candidates)} rejected"
    )

    store.save_candidates(legal_candidates)
    logging.info(f"Stored: {len(legal_candidates)} candidates")

    all_candidates = store.get_all_candidates()
    report.generate_report(all_candidates)

    logging.info(f"API requests used this run: {judge.REQUEST_COUNT} / {judge.DAILY_REQUEST_LIMIT}")
    logging.info("Done.")
