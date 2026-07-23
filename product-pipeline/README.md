# Product Pipeline

Turns a validated niche into a print-ready, professionally listed product —
no manual design work. An LLM writes the creative brief and SEO copy, a
generative-design tool produces the artwork, a from-scratch computer-vision QC
layer verifies it's print-safe, and a pricing engine lists it on Printify at a
guaranteed profit margin.

## Showcase — real pipeline output

| | | |
|---|---|---|
| ![](showcase/dogmom_mockup.jpg) | ![](showcase/homegrown_tomatoes_shirt_preview_on_white.png) | ![](showcase/orange_cat_behavior_shirt_preview_on_white.png) |
| ![](showcase/chess_transparent.png) | ![](showcase/woman_police_officer_transparent.png) | ![](showcase/this_meeting_could_have_been_an_email_shirt_transparent.png) |

## Architecture

The generative-design step runs through an MCP-connected design tool with no
plain REST API, so the pipeline is deliberately split around an agent-driven
middle step:

```
niche
  │
  ▼
1. Brief (pipeline.start)        Gemini: brainstorm 6 concepts → pick a winner
  │                               → expand into a full design brief + Etsy SEO
  ▼
2. Generate (agent + MCP)        4 design candidates generated
  ▼
3. Judge pre-commit (agent)      All 4 downloaded & screened locally;
  │                               only the winner is committed (1x cost, not 4x)
  ▼
4. Export                        High-res PNG export
  ▼
5. Finalize (pipeline.finalize)  QC gates → background removal → autofit →
  │                               resolution guard
  ▼
6. Printify                      Draft product created, priced, ready to list
```

## The computer-vision QC layer (`design_qc.py`)

Built from scratch on PIL — no external CV library — to catch print defects
before they ever ship:

- **Edge-bleed detection** — flags artwork clipped at the canvas border by
  diffing each edge band against the sampled background color.
- **Transparency vs. chroma-key auto-detection** — samples the four corner
  alpha values to decide whether an export is genuinely transparent or needs
  background removal, since a full-canvas image fill can report transparency
  support without actually being transparent at the edges.
- **Ink-retention verification** — after chroma-keying, measures what fraction
  of the original dark ink pixels survived the key, catching the case where
  keying fades artwork whose ink color sits too close to the background.
- **Print-resolution guard** — hard-rejects any export below a pixel-size floor
  and warns below the recommended DPI-equivalent size for apparel printing.

## Automated pricing engine (`printify_uploader.py`)

Every SKU is priced by inverting the marketplace fee structure to solve for
the exact price that guarantees a target profit margin *after* percentage and
fixed transaction fees, then rounded to psychological "charm pricing"
($X.99). No spreadsheet, no manual price-setting — margin is enforced in code
across the entire catalog.

There's also a provider/variant selection algorithm that queries multiple
print providers and picks the one with the best coverage of the design's
desired garment colors under catalog constraints (light-neutral-only, capped
SKU count per listing).

## Reusable Claude Code skills (`skills/`)

Two packaged skills that encode domain expertise as repeatable procedures:

- **`morning-niches/`** — a "Scout → Analyst → Judge" niche-discovery workflow:
  an LLM over-generates candidate phrases from live cultural signals, a
  deterministic engine enriches each with real Etsy competition/demand data
  (Etsy Open API v3 + Google Trends via SerpApi), and the LLM ranks survivors
  with an adversarial self-critique pass before handing them off.
- **`etsy-seo/`** — turns a finished product into a marketplace-optimized
  listing (title, tags, description) against a documented Etsy SEO ruleset.

## Running it

```bash
pip install -r requirements.txt
cp .env.example .env       # add your API keys
cp .mcp.json.example .mcp.json   # add your Dynamic Mockups key
python pipeline.py "<niche>"
```

Step 1 (the brief) runs standalone. The generative-design step is agent-driven
(Canva MCP tools) — see `pipeline.py` for the full flow this repo automates
around.
