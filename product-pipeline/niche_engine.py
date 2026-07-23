"""Niche enrichment engine — the deterministic 'Analyst' half of the niche detector.

The morning-niches skill (the 'Scout' + 'Judge') over-generates candidate phrases,
then calls this module to attach HARD DATA to each one. No LLM lives here — this file
only gathers objective signals so the agent-judge never has to guess a number.

Two stages, called separately so the scarce resource (SerpApi) is spent last:

  1. etsy   — FREE, abundant (5000/day). Enrich every candidate:
              apparel competition count, saturation velocity, price band,
              POD-fitness, and mined long-tail tags (the autosuggest replacement).
  2. trends — SCARCE (250 SerpApi searches/month). Run ONLY on candidates that
              already survived the Etsy gate. Batches up to 5 phrases per call.

CLI:
  python niche_engine.py etsy   candidates.json   # -> enriched JSON to stdout
  python niche_engine.py expand enriched.json     # -> adjacent-phrase candidates (0 API calls)
  python niche_engine.py trends  survivors.json    # -> {phrase: trend} JSON to stdout
  python niche_engine.py ledger-add delivered.json # -> record delivered niches (freshness memory)
  python niche_engine.py ledger-recent --days 21   # -> phrases delivered in the last N days

etsy/trends input = a JSON array of buyer-phrase strings.
expand input      = the JSON output of `etsy` mode (dicts carrying top_tags).
ledger-add input  = a JSON array of delivered buyer-phrase strings (or {phrase} dicts).

Cross-day memory: the Scout has no state between daily runs, so the calendar (and evergreen
identity niches) re-surface the same phrases every day. The ledger records every DELIVERED
niche; `ledger-recent` lets the Scout exclude repeats, and `etsy --exclude-recent DAYS` drops
any that slip through before spending API calls. Dedup is on the stripped TOPIC, so
re-phrasings ("crazy cat lady tee" vs "... shirt") count as the same niche.
"""

import json
import os
import sys
import time
from collections import Counter
from datetime import datetime, timezone

import requests
from dotenv import load_dotenv

load_dotenv()

ETSY_KEY = os.getenv("ETSY_API_KEYSTRING")
ETSY_SECRET = os.getenv("ETSY_SHARED_SECRET")
SERPAPI_KEY = os.getenv("SERPAPI_KEY")

ETSY_HEADERS = {"x-api-key": f"{ETSY_KEY}:{ETSY_SECRET}"}  # Feb-2026 format: keystring:secret
ETSY_BASE = "https://openapi.etsy.com/v3/application/listings/active"
TSHIRT_TAXONOMY = 482  # verified: Etsy 'T-Shirts' node — clean apparel competition filter
THROTTLE = 0.22  # ~4.5 QPS, under the 5 QPS cap

# POD signals in a listing title/tags — proven printable + typography-friendly niche
POD_MARKERS = (
    "comfort colors", "bella canvas", "bella+canvas", "gildan", "unisex",
    "tee", "t-shirt", "tshirt", "shirt", "sweatshirt", "hoodie", "crewneck",
)


# Generic POD filler tags that are NOT niche ideas — dropped during tag-expansion so the
# agent only sees specific-identity adjacent phrases, not "funny shirt" / "gift for her".
GENERIC_TAG_STOPLIST = {
    "funny shirt", "funny t shirt", "funny tshirt", "funny tee", "funny t-shirt",
    "gift for her", "gift for him", "gift for mom", "gift for dad", "gift for women",
    "gift for men", "gift for kids", "birthday gift", "christmas gift", "gift idea",
    "gift ideas", "gift under 25", "gift under 20", "comfort colors", "graphic tee",
    "graphic shirt", "unisex shirt", "unisex tee", "vintage shirt", "retro shirt",
    "cute shirt", "trendy shirt", "womens shirt", "mens shirt", "tee t-shirt tshirt",
    "t shirt", "tshirt tee", "shirt for women", "shirt for men", "matching shirts",
    "aesthetic shirt", "trendy tshirt", "oversized shirt", "cotton shirt", "soft shirt",
}


def _now():
    return datetime.now(timezone.utc)


def _etsy_get(params):
    for attempt in range(4):
        r = requests.get(ETSY_BASE, headers=ETSY_HEADERS, params=params, timeout=30)
        if r.status_code == 429:  # rate limited — back off
            time.sleep(1.5 * (attempt + 1))
            continue
        r.raise_for_status()
        return r.json()
    r.raise_for_status()


def _median(nums):
    s = sorted(n for n in nums if n is not None)
    if not s:
        return None
    m = len(s) // 2
    return s[m] if len(s) % 2 else (s[m - 1] + s[m]) / 2


def _price_usd(listing):
    p = listing.get("price") or {}
    amt = p.get("amount")
    div = p.get("divisor") or 100
    if amt is None:
        return None
    return round(amt / div, 2)


def enrich_etsy(phrase):
    """All FREE Etsy signals for one candidate phrase."""
    out = {"phrase": phrase}

    # --- Relevance sample: competition count, price band, POD-fitness, mined tags ---
    rel = _etsy_get({"keywords": phrase, "limit": 100, "taxonomy_id": TSHIRT_TAXONOMY})
    time.sleep(THROTTLE)
    results = rel.get("results") or []
    out["competition"] = rel.get("count")  # apparel-only rival count

    prices = [_price_usd(r) for r in results]
    out["price_median"] = _median(prices)
    valid = [p for p in prices if p]
    out["price_range"] = [min(valid), max(valid)] if valid else None

    pod_hits = 0
    for r in results:
        blob = (r.get("title", "") or "").lower() + " " + " ".join(r.get("tags") or []).lower()
        made_to_order = (r.get("when_made") == "made_to_order")
        if made_to_order or any(m in blob for m in POD_MARKERS):
            pod_hits += 1
    out["pod_fitness"] = round(pod_hits / len(results), 2) if results else None

    # Mined long-tail tags = the phrases the market actually uses (autosuggest replacement)
    tag_counter = Counter()
    for r in results:
        for t in (r.get("tags") or []):
            t = t.strip().lower()
            if " " in t:  # keep only multi-word long-tail tags
                tag_counter[t] += 1
    out["top_tags"] = [t for t, _ in tag_counter.most_common(15)]

    # --- Recency sample: saturation velocity (how fast new rivals flood in) ---
    new = _etsy_get({
        "keywords": phrase, "limit": 100, "taxonomy_id": TSHIRT_TAXONOMY,
        "sort_on": "created", "sort_order": "desc",
    })
    time.sleep(THROTTLE)
    now = _now()
    ts = [r.get("original_creation_timestamp") for r in (new.get("results") or [])
          if r.get("original_creation_timestamp")]
    if ts:
        days = [(now - datetime.fromtimestamp(t, timezone.utc)).days for t in ts]
        out["new_last_7d"] = sum(1 for d in days if d <= 7)
        out["new_last_30d"] = sum(1 for d in days if d <= 30)
        # how many days it took to accumulate the 100 newest listings — smaller = hotter/flooded
        out["newest_100_span_days"] = max(days) if days else None
    else:
        out["new_last_7d"] = out["new_last_30d"] = out["newest_100_span_days"] = None

    out["etsy_score"] = _etsy_score(out)
    return out


def _etsy_score(d):
    """Transparent 0-100 heuristic. Higher = more attractive for a NEW shop.
    Low competition + low influx velocity + high POD-fitness. The agent-judge
    treats this as a prior, then overrides with context (generic crowd vs served in-joke)."""
    import math
    comp = d.get("competition")
    if comp is None:
        return None
    # competition: ~100 rivals -> ~100pts, ~1M rivals -> ~0pts (log scale)
    comp_pts = max(0.0, 100 - (math.log10(max(comp, 1)) - 2) * 25)
    # velocity: fewer new listings in last 7d is better; 0 -> full, 30+ -> heavy penalty
    v = d.get("new_last_7d")
    vel_pts = 100 if v is None else max(0.0, 100 - v * 3.3)
    pod = d.get("pod_fitness")
    pod_pts = 50 if pod is None else pod * 100
    score = 0.55 * comp_pts + 0.25 * vel_pts + 0.20 * pod_pts
    return round(score, 1)


# Product/format words stripped before a Google Trends lookup — people Google the
# topic ("crazy cat lady"), not the full buyer phrase ("crazy cat lady shirt").
_SUFFIX_WORDS = {
    "shirt", "shirts", "tshirt", "tshirts", "t-shirt", "tee", "tees", "gift", "gifts",
    "sweatshirt", "hoodie", "hoodies", "mug", "sticker", "poster", "apparel", "merch",
    "for", "men", "women", "womens", "mens", "kids",
}


def trends_topic(phrase):
    """Reduce a buyer phrase to its searchable Google Trends topic."""
    words = [w for w in phrase.lower().split() if w not in _SUFFIX_WORDS]
    return " ".join(words) or phrase


def expand_tags(enriched, total_cap=12):
    """One-hop adjacency discovery: aggregate the mined tags ALREADY fetched during
    `etsy` enrichment and surface adjacent/long-tail phrases the Scout didn't propose.
    Pure aggregation — makes ZERO new API calls. Returns ranked candidate phrases with
    provenance; the agent-judge curates which to promote (rejecting bare categories /
    off-identity tags), keeping Etsy's saturation bias on a leash.

    `enriched` = the list of dicts produced by `etsy` mode (each has phrase + top_tags)."""
    seeds = {(d.get("phrase") or "").strip().lower() for d in enriched}
    seed_topics = {trends_topic(d.get("phrase") or "") for d in enriched}

    counter = Counter()
    origins = {}
    for d in enriched:
        seed = d.get("phrase") or ""
        for t in (d.get("top_tags") or []):
            t = t.strip().lower()
            if not t or t in GENERIC_TAG_STOPLIST:
                continue
            if t in seeds:  # already a candidate
                continue
            if trends_topic(t) in seed_topics:  # same core idea as an existing seed
                continue
            counter[t] += 1
            origins.setdefault(t, set()).add(seed)

    # Rank by cross-seed frequency (appears under multiple seeds = validated adjacency),
    # then by specificity (more words = more long-tail). Agent applies final judgment.
    ranked = sorted(
        counter.items(),
        key=lambda kv: (kv[1], len(kv[0].split())),
        reverse=True,
    )
    return [
        {"phrase": tag, "seed_freq": freq, "from_seeds": sorted(origins[tag])[:3]}
        for tag, freq in ranked[:total_cap]
    ]


def enrich_trends(phrases):
    """One batched SerpApi Google Trends call for up to 5 phrases. Returns
    {phrase: {slope_pct, direction, has_data}}. slope = last-quarter mean vs prior-quarter mean.
    Trends is queried on the stripped topic, but results stay keyed to the original phrase."""
    phrases = phrases[:5]
    topics = [trends_topic(p) for p in phrases]
    r = requests.get("https://serpapi.com/search", params={
        "engine": "google_trends",
        "q": ",".join(topics),
        "data_type": "TIMESERIES",
        "date": "today 12-m",
        "api_key": SERPAPI_KEY,
    }, timeout=60)
    r.raise_for_status()
    j = r.json()
    timeline = (j.get("interest_over_time") or {}).get("timeline_data") or []

    out = {}
    for i, ph in enumerate(phrases):
        series = []
        for point in timeline:
            vals = point.get("values") or []
            if i < len(vals):
                v = vals[i].get("extracted_value")
                if v is not None:
                    series.append(v)
        if len(series) < 8:
            out[ph] = {"slope_pct": None, "direction": "no_data", "has_data": False}
            continue
        q = max(1, len(series) // 4)
        recent = sum(series[-q:]) / q
        prior = sum(series[-2 * q:-q]) / q
        slope = round((recent - prior) / prior * 100, 1) if prior else None
        if slope is None:
            direction = "flat"
        elif slope >= 15:
            direction = "rising"
        elif slope <= -15:
            direction = "falling"
        else:
            direction = "flat"
        out[ph] = {"slope_pct": slope, "direction": direction, "has_data": True,
                   "recent_level": round(recent, 1), "topic": topics[i]}
    return out


# --- Cross-day memory ledger -------------------------------------------------
# The Scout has no state between daily runs, so the calendar and evergreen identity
# niches re-surface the same phrases every day. This ledger records every DELIVERED
# niche so the next run can exclude it and its close variants. Dedup is on the
# stripped TOPIC (trends_topic), so "crazy cat lady shirt" and "crazy cat lady tee"
# collapse to one niche. Anchored to the script dir so it works from any CWD.

LEDGER_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "designs", "niche_ledger.json")


def _norm(s):
    return " ".join((s or "").strip().lower().split())


def _phrase_of(item):
    """Accept a bare phrase string or a dict carrying a 'phrase' key."""
    if isinstance(item, str):
        return item
    if isinstance(item, dict):
        return item.get("phrase") or ""
    return ""


def _load_ledger():
    try:
        with open(LEDGER_PATH, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def _save_ledger(entries):
    os.makedirs(os.path.dirname(LEDGER_PATH), exist_ok=True)
    with open(LEDGER_PATH, "w", encoding="utf-8") as f:
        json.dump(entries, f, indent=2)


def ledger_add(items):
    """Append delivered phrases to the ledger, stamped with today's date. Idempotent
    within a day (a phrase already recorded today is skipped). Returns the count added."""
    entries = _load_ledger()
    today = _now().date().isoformat()
    have_today = {(_norm(e.get("phrase")), e.get("date")) for e in entries}
    added = 0
    for item in items:
        phrase = _phrase_of(item).strip()
        if not phrase:
            continue
        key = (_norm(phrase), today)
        if key in have_today:
            continue
        entries.append({"phrase": phrase, "topic": _norm(trends_topic(phrase)), "date": today})
        have_today.add(key)
        added += 1
    _save_ledger(entries)
    return added


def recent_entries(days=21):
    """Ledger entries delivered within the last `days`, nearest-first, with days_ago."""
    today = _now().date()
    out = []
    for e in _load_ledger():
        try:
            d = datetime.strptime(e.get("date", ""), "%Y-%m-%d").date()
        except ValueError:
            continue
        ago = (today - d).days
        if 0 <= ago <= days:
            out.append({"phrase": e.get("phrase", ""), "topic": e.get("topic", ""), "days_ago": ago})
    out.sort(key=lambda x: x["days_ago"])
    return out


def recent_topics(days=21):
    """Set of stripped topics delivered within the last `days` (dedup key)."""
    return {e["topic"] for e in recent_entries(days) if e.get("topic")}


def filter_recent(phrases, days=21):
    """Split `phrases` into (kept, dropped) by whether their TOPIC was delivered within
    the last `days`. Dedup on trends_topic catches re-phrasings of the same niche."""
    seen = recent_topics(days)
    kept, dropped = [], []
    for p in phrases:
        topic = _norm(trends_topic(_phrase_of(p)))
        (dropped if topic in seen else kept).append(p)
    return kept, dropped


def _fmt_summary(results: list, top=None) -> str:
    """Compact fixed-width table of the enriched candidates for the agent to read.

    Drops the bulky per-candidate `top_tags` arrays (the biggest token cost) — those
    stay in the full JSON on disk (--out) and can be grepped when an angle needs a
    mined long-tail. stdout carries only the numbers needed to gate/rank.
    """
    rows = results if top is None else results[:top]
    header = f"{'#':>2}  {'phrase':<34} {'comp':>8} {'new7d':>6} {'price':>7} {'pod':>4} {'score':>6}"
    lines = [header, "-" * len(header)]
    for i, d in enumerate(rows, start=1):
        if d.get("error"):
            lines.append(f"{i:>2}  {d.get('phrase','')[:34]:<34} {'ERROR: ' + d['error'][:40]}")
            continue
        ph = (d.get("phrase") or "")[:34]
        comp = d.get("competition")
        new7 = d.get("new_last_7d")
        price = d.get("price_median")
        pod = d.get("pod_fitness")
        score = d.get("etsy_score")
        lines.append(
            f"{i:>2}  {ph:<34} "
            f"{('' if comp is None else comp):>8} "
            f"{('' if new7 is None else new7):>6} "
            f"{('' if price is None else round(price,2)):>7} "
            f"{('' if pod is None else round(pod,2)):>4} "
            f"{('' if score is None else round(score,1)):>6}"
        )
    lines.append(f"\n[{len(results)} candidates enriched; full detail incl. top_tags -> file via --out]")
    return "\n".join(lines)


def main():
    if len(sys.argv) < 2:
        print("usage: python niche_engine.py {etsy|expand|trends|ledger-add|ledger-recent} "
              "[input.json] [--summary] [--out FILE] [--top N] [--exclude-recent DAYS] [--days N]",
              file=sys.stderr)
        sys.exit(2)
    mode = sys.argv[1]
    flags = sys.argv[2:]

    def flag_val(name, cast=str, default=None):
        return cast(flags[flags.index(name) + 1]) if name in flags else default

    # ledger-recent takes no input file — it reads the on-disk ledger.
    if mode == "ledger-recent":
        rows = recent_entries(flag_val("--days", int, 21))
        if "--json" in flags:
            print(json.dumps(rows, indent=2))
        elif not rows:
            print("(ledger empty in window)")
        else:
            for r in rows:
                print(f"{r['days_ago']:>3}d ago  {r['phrase']}")
        return

    # All other modes take a JSON input file as the first non-flag arg.
    path = flags[0] if flags and not flags[0].startswith("--") else None
    if path is None:
        print(f"usage: python niche_engine.py {mode} input.json [flags]", file=sys.stderr)
        sys.exit(2)
    with open(path, encoding="utf-8") as f:
        phrases = json.load(f)

    if mode == "ledger-add":
        print(f"Ledger: added {ledger_add(phrases)} phrase(s) -> {LEDGER_PATH}")
        return

    if mode == "etsy":
        exclude_days = flag_val("--exclude-recent", int, None)
        if exclude_days is not None:
            phrases, dropped = filter_recent(phrases, exclude_days)
            if dropped:
                print(f"[exclude-recent {exclude_days}d] skipped {len(dropped)} recently-"
                      f"delivered: {', '.join(_phrase_of(d) for d in dropped)}", file=sys.stderr)
        results = []
        for ph in phrases:
            try:
                results.append(enrich_etsy(_phrase_of(ph)))
            except Exception as e:
                results.append({"phrase": _phrase_of(ph), "error": str(e)})
        # sort best-first by the heuristic prior so the agent sees the strongest candidates on top
        results.sort(key=lambda d: (d.get("etsy_score") is not None, d.get("etsy_score") or 0), reverse=True)
        # Always allow persisting the FULL detail to disk (keeps top_tags out of the agent's context).
        out_path = flag_val("--out", str, None)
        if out_path:
            with open(out_path, "w", encoding="utf-8") as fo:
                json.dump(results, fo, indent=2)
        # stdout: compact table (token-lean) with --summary, else the full JSON (back-compat).
        print(_fmt_summary(results, top=flag_val("--top", int, None)) if "--summary" in flags
              else json.dumps(results, indent=2))
    elif mode == "expand":
        # input file here is the ENRICHED output of `etsy` mode (list of dicts w/ top_tags)
        print(json.dumps(expand_tags(phrases), indent=2))
    elif mode == "trends":
        print(json.dumps(enrich_trends(phrases), indent=2))
    else:
        print(f"unknown mode: {mode}", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
