# Etsy SEO rules — 2026 (researched, with sources)

The facts the `etsy-seo` skill is built on. Re-verify with a quick web search if a
run is >6 months after this file's date (written 2026-07). Don't invent numbers —
if it's not here, look it up.

## How Etsy ranking actually works (2026)

Etsy search runs in **two stages**:
1. **Query matching** — scans **title, tags, categories, attributes** for words that
   match the buyer's search. This is pure keyword relevance; if the words aren't in
   these fields, you don't enter the candidate set. (Description text is *also* read by
   search but weighted far less — see below.)
2. **Context / quality ranking** — orders the matches by likelihood of purchase:
   **listing quality score (CTR × conversion rate)**, price, shipping, recency, shop
   quality, and personalization.

**The 2026 shift:** the algorithm rewards **natural, conversational, buyer-intent
phrasing** and **actively penalizes keyword stuffing / repetition**. Repeating the same
head word 3-5× (2018 tactic) now *hurts* ranking. CTR and conversion dominate stage 2 —
a listing that shows but nobody clicks gets suppressed. Mobile is 60%+ of traffic, so
the first ~40 title chars and first ~160 description chars must carry the value.
Long-tail matters: **70%+ of POD purchases come from searches of 3+ words.**

## Title rules

- **Hard limit 140 chars.** Sweet spot **100-140** — long enough for keyword variety,
  short enough to stay readable. Under ~60 wastes coverage.
- **Front-load:** only the **first ~40 chars** are heavily weighted and shown in results.
  The primary keyword (the phrase buyers actually type) goes first.
- **Structure:** 3+ distinct keyword *phrases* separated by `|` or `,`, e.g.
  `[Primary keyword phrase] | [audience/theme variation] | [occasion or gift angle]`.
- **Include the product-type word** buyers search: Shirt / T-Shirt / Tee / Hoodie /
  Poster / Print / Mug / Sticker.
- **Write it Title Case, human-readable.** All-caps or gibberish keyword salad reads as
  spam and kills CTR. Do **not** just repeat the design's on-shirt phrase.
- **No stuffing:** don't repeat a head noun 3+ times; use synonyms instead.

## Tag rules

- **Exactly 13 tags. Use all 13** — each empty slot is lost reach.
- **≤20 chars each** (spaces count). Unique. No `#`, no commas (a comma splits the tag).
- **Multi-word long-tail phrases** (2-3 words) beat single words — target ≥70% multi-word.
  Single generic words ("shirt", "gift") mostly waste a slot.
- **Tags expand, they don't echo.** Title and tags are indexed separately, but don't
  spend all 13 repeating the title's exact words — use tags for **synonyms, audience
  variants, gift occasions, and style descriptors** the title didn't cover.
- **Suggested slot plan:** 1-5 primary/high-volume phrases, 6-10 medium long-tail
  variations, 11-13 niche/seasonal high-intent phrases.
- **Split** a long phrase across two tags if it exceeds 20 chars (each half still ranks).
- **Don't waste tags** duplicating what's already in categories/attributes.

## Description rules

- Etsy search **does** read description keywords, but weights them far below title/tags —
  its real SEO job is **conversion** (which feeds the quality score) and **Google**.
- **First 1-2 sentences / first ~160 chars:** lead with the primary keyword and the value
  prop. Buyers on mobile and Google's snippet only see this far.
- Then: what the design says + the joke/vibe, exactly **who it's for**, and **gift
  occasions** (birthday, Christmas, etc.). Natural and scannable — short paragraphs,
  no keyword-stuffed blocks.
- ~250+ chars of genuine copy converts better than a thin sentence.

## Attributes & categories (query-match power that Printify won't set for you)

- Etsy treats **categories and attributes like extra tags** — they add relevance *and*
  make the listing eligible for **filtered search** (a buyer filtering Color = Blue only
  sees listings with Blue set as an attribute).
- **Printify's Etsy publish carries the title, a generic description, and pushes tags,
  but does NOT set attributes** (color, occasion, holiday, recipient, material, style).
  These must be set on the Etsy side at publish time — so the skill emits a publish sheet
  listing the recommended attribute values to apply.

## Sources
- Gelato — Etsy SEO 2026 title rules: https://www.gelato.com/blog/etsy-seo-guide
- Printify — Etsy SEO 2026: https://printify.com/blog/etsy-seo-how-to-get-noticed-on-etsy/
- ListingForge — title formula & character limits: https://www.listing-forge.com/blog/etsy-title-formula , https://www.listing-forge.com/blog/etsy-character-limits
- Listybox — 13 tags / 20-char rule: https://listybox.com/blog/etsy-tags-optimization-guide
- Insight Agent — long-tail keywords & Printify descriptions: https://www.insightagent.app/guides/long-tail-keywords-etsy-seo , https://www.insightagent.app/guides/printify-etsy-description-optimization
- Marmalead — how Etsy's algorithm works 2026: https://blog.marmalead.com/etsy-algorithm-2026/
- Etsy Seller Handbook — Ultimate Guide to Etsy Search / Keywords 101 (official): https://www.etsy.com/seller-handbook/article/the-ultimate-guide-to-etsy-search/366469415790
