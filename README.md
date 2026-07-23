# Automated Etsy Business

An autonomous AI pipeline that takes a print-on-demand business from *"what
should we sell?"* to *"live product listing"* with no manual design work —
market research, generative design, computer-vision quality control, and
margin-guaranteed pricing, wired end to end.

Two coupled systems:

| | |
|---|---|
| **[`niche-engine/`](niche-engine)** | Discovers and ranks profitable, low-competition product niches from live market signals, filtered through a hard IP/legal safety gate. |
| **[`product-pipeline/`](product-pipeline)** | Turns a validated niche into a finished product: LLM-written design brief + SEO, generative artwork, from-scratch CV quality control, and automated Printify listing at a guaranteed profit margin. |

```
live signals ──▶ niche-engine ──▶ validated niche ──▶ product-pipeline ──▶ live listing
 (trends,          (LLM judge +      (human reviews      (design brief,      (Printify
  calendar,          legal gate)       the ranked           generation,         draft
  Etsy data)                           report)               QC, pricing)       product)
```

## What's technically interesting here

- **API-quota engineering** — every external call (Gemini, Etsy Open API v3,
  SerpApi) is architected around its real-world rate/quota limits: batching
  many candidates into single LLM requests, spending scarce trend-search
  quota only on pre-filtered finalists, exponential backoff on rate limits.
- **A from-scratch computer-vision QC pipeline** (`product-pipeline/design_qc.py`) —
  edge-bleed detection, transparency vs. chroma-key auto-detection, and an
  ink-retention metric that mathematically verifies background removal didn't
  degrade the artwork, all built on raw pixel/alpha-channel analysis with PIL.
- **A closed-form dynamic pricing engine** — inverts the marketplace fee
  structure to solve for the exact price that guarantees a target profit
  margin per SKU, automatically, across the whole catalog.
- **A fail-closed legal/IP safety gate** — every product candidate is screened
  against celebrity/brand/franchise blocklists plus an LLM risk classifier,
  with a "when in doubt, reject" design philosophy, since a bad listing can
  get a storefront terminated.
- **Human-in-the-loop by design** — the system proposes and validates
  autonomously, but nothing publishes without a human review step. Automation
  is applied everywhere *except* the one irreversible action.

See each subfolder's README for architecture details, and
[`product-pipeline/showcase`](product-pipeline/showcase) for real generated output.

## Stack

Python · Google Gemini API · Etsy Open API v3 · Google Trends (SerpApi) ·
Canva (generative design, via MCP) · Printify API · PIL/Pillow (custom CV) ·
SQLite
