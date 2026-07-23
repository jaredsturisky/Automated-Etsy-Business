"""Judge layer — ranks and enriches candidates with the Google Gemini API.

API EFFICIENCY IS CRITICAL. The free tier limits you on REQUEST COUNT and RATE
(requests-per-minute / requests-per-day), NOT per-token billing. So every
candidate is sent in ONE single batched request — never one request per
candidate. The module-level request counter (``REQUEST_COUNT``) is logged by
main.py so we can stay well under the daily quota.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time

from google import genai

logger = logging.getLogger(__name__)

MODEL = "gemini-2.5-flash"

# Free-tier reference ceiling for gemini-2.5-flash requests-per-day. Used only
# for the "X / daily limit" log line; adjust if your quota differs.
DAILY_REQUEST_LIMIT = 250

# Counts every HTTP request we make to Gemini this run (including retries).
REQUEST_COUNT = 0
_PROMPT_TEMPLATE = """You are a niche-detection judge for an Etsy print-on-demand shop.

Your job: rank candidates by likelihood of WINNING on Etsy (not just selling, but actually ranking and converting against existing competition).

CRITICAL SCORING RULES:
- Ultra-broad, evergreen niches (Coffee Lover, New Mom, Plant Parent, Independence Day, Father's Day, Graduation) = score 40-50 MAX. They have millions of existing listings. Penalize heavily.
- Specific, identity-based, or humorous niches (wtf is a kilometer, funny lesbian shirts, nurse graduation gift) = score 70-95. These have real niche buyers and less competition.
- Seasonal + specific (end of school year teacher gift) = score 75-90. Seasonal window + niche = winnable.
- Generic gift categories (book lover, dog mom, coffee gifts) = score 50-65. Too much existing inventory.

For EACH candidate, output:
- phrase: the exact phrase/occasion
- score: 0-100 (100 = specific + winnable + low competition; 0 = too saturated or no buyer intent)
- why_now: 1-2 sentence reasoning (timing, seasonality, buyer intent, AND saturation estimate)
- product_fit: best product type(s) for this phrase (one of: poster, mug, sticker, tee, hoodie)
- phrase_angles: list of exactly 3 alternative phrasings/angles a designer could use (witty, compelling, printable)
- legal_risk: "low", "medium", or "high" (high if it might reference a celebrity, brand, franchise, or copyrighted content)

Output ONLY valid JSON (no preamble, no markdown fences), as an array of objects:
[
  {{"phrase": "...", "score": NN, "why_now": "...", "product_fit": "...", "phrase_angles": ["...", "...", "..."], "legal_risk": "..."}},
  ...
]

Here are the candidates:
{candidates}
"""


def _strip_fences(text: str) -> str:
    """Remove ```json ... ``` fences if the model added them despite instructions."""
    text = text.strip()
    fence = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.DOTALL)
    if fence:
        return fence.group(1).strip()
    return text


def _call_gemini(prompt: str, max_retries: int = 5) -> str:
    """Single batched Gemini call with exponential backoff on rate limits (429)."""
    global REQUEST_COUNT
    client = genai.Client()  # reads GEMINI_API_KEY from the environment

    delay = 2.0
    for attempt in range(1, max_retries + 1):
        try:
            REQUEST_COUNT += 1
            response = client.models.generate_content(model=MODEL, contents=prompt)
            return response.text or ""
        except Exception as exc:  # noqa: BLE001 - we want to inspect the message
            message = str(exc)
            is_rate_limit = "429" in message or "RESOURCE_EXHAUSTED" in message.upper()
            if is_rate_limit and attempt < max_retries:
                logger.warning(
                    "Gemini rate-limited (attempt %d/%d); backing off %.0fs",
                    attempt,
                    max_retries,
                    delay,
                )
                time.sleep(delay)
                delay *= 2  # exponential backoff
                continue
            raise


def rank_candidates(candidates: list[dict]) -> list[dict]:
    """Rank and enrich every candidate in ONE batched Gemini request.

    Merges Gemini's output (score, why_now, product_fit, phrase_angles,
    legal_risk) back onto the original candidate dicts, matched by phrase. On any
    failure the original candidates are returned unranked so the pipeline can
    still proceed (the legal gate will then treat missing legal_risk as needing
    judgment).
    """
    if not candidates:
        return []

    # Send only the fields the judge needs — never names/secrets (Anonymity).
    payload = [
        {"phrase": c.get("phrase", ""), "occasion": c.get("occasion", ""), "date": c.get("date", "")}
        for c in candidates
    ]
    prompt = _PROMPT_TEMPLATE.format(candidates=json.dumps(payload, indent=2))

    try:
        raw = _call_gemini(prompt)
        parsed = json.loads(_strip_fences(raw))
    except Exception as exc:  # noqa: BLE001
        logger.error("Judge failed (%s); returning candidates unranked", exc)
        return candidates

    # Index judge results by phrase for merging back onto originals.
    by_phrase = {item.get("phrase", ""): item for item in parsed if isinstance(item, dict)}

    enriched: list[dict] = []
    for cand in candidates:
        result = by_phrase.get(cand.get("phrase", ""))
        merged = dict(cand)
        if result:
            merged.update(
                {
                    "score": result.get("score", 0),
                    "why_now": result.get("why_now", ""),
                    "product_fit": result.get("product_fit", ""),
                    "phrase_angles": result.get("phrase_angles", []),
                    "legal_risk": result.get("legal_risk", "high"),
                }
            )
        else:
            # No judge result for this phrase — be conservative on legal risk.
            logger.info("No judge result for '%s'; defaulting legal_risk=high", cand.get("phrase"))
            merged.setdefault("score", 0)
            merged.setdefault("legal_risk", "high")
        enriched.append(merged)

    return enriched
