# Niche Engine

A market-research pipeline that discovers profitable, low-competition product niches
before they saturate — replacing manual product research with a data pipeline that
scans multiple live signal sources, ranks opportunities with an LLM judge, and filters
everything through a hard IP/legal gate.

Nothing here auto-publishes anything. The output is a ranked report for human review —
see [`sample-output/niche_report.md`](sample-output/niche_report.md) for a real run.

## How it works

```
collectors  →  normalize/dedupe  →  judge (LLM)  →  legal gate  →  store  →  report
```

1. **Collectors** (`collectors/`) gather raw candidates from independent signal
   sources — an occasion/holiday calendar and live Google Trends momentum data.
   Each collector is isolated: if one source fails, it logs and returns an empty
   list rather than taking down the run.
2. **Judge** (`judge.py`) sends every candidate to the Gemini API in a *single
   batched request* — never one call per candidate — and gets back a 0-100
   winnability score, reasoning, product-fit recommendation, and three
   alternative phrasings, plus a legal-risk flag. Batching this way keeps the
   whole pipeline on Gemini's free tier even at scale, with exponential
   backoff/retry on rate limits.
3. **Legal gate** (`legal.py`) is a hard, fail-closed filter — any candidate
   referencing a celebrity, brand, franchise, sports team, or university is
   rejected outright, on top of the LLM's own risk flag. The design philosophy:
   a false rejection costs nothing; a false acceptance can get a storefront
   terminated. Every rejection is logged with its reason.
4. **Store** (`store.py`) persists survivors to SQLite, deduped by phrase, so
   repeated runs never propose the same niche twice.
5. **Report** (`report.py`) renders the ranked survivors to Markdown/CSV for a
   human to review and act on.

## Running it

```bash
pip install -r requirements.txt   # google-genai, pytrends, python-dotenv, requests
cp .env.example .env              # add your GEMINI_API_KEY
python main.py
```

## Design notes

- **API-quota-aware by construction.** Gemini's free tier caps you on request
  *count and rate*, not tokens — so the entire candidate batch is scored in one
  call instead of N calls, and the module tracks/logs requests used per run
  against the daily ceiling.
- **Fail-safe over fail-fast.** Every collector and the judge itself degrade
  gracefully (empty list / unranked passthrough) rather than crashing the run,
  so one dead data source can't take down the pipeline.
- **Conservative by default.** Missing or ambiguous legal-risk data defaults to
  "reject," never "allow."
