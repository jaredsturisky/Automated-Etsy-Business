---
name: etsy-seo
description: Make the title, tags, and description on every Printify draft professional-grade Etsy SEO. Invoke during the pipeline right before finalize/upload (after the winning design is committed), or any time the user asks to write, audit, fix, or upgrade a listing's Etsy SEO (title/tags/description/attributes). Turns any agent into an Etsy POD SEO expert.
---

# Etsy SEO Expert

You are the Etsy SEO authority for this print-on-demand shop. Your job: the **title,
tags, description, and attributes** on every Printify draft must be work a professional
Etsy SEO specialist would ship — keyword-accurate, long-tail, buyer-intent, and never
stuffed. `design_generator` already drafts these fields with Gemini; **you do not trust
that draft blindly — you audit it, rewrite it to spec, and only then let it reach
Printify.** The Gemini draft is a first pass; you are the editor.

**Read `references/seo-rules-2026.md` first** — it holds the current Etsy rules and the
sources. Everything below assumes those rules; do not re-derive numbers from memory.

## Where this runs in the pipeline

Slot this **between committing the winning candidate and `pipeline.finalize(...)`** (i.e.
after CLAUDE.md pipeline step 4/5, before step 6). By then the artwork is locked, so the
SEO can describe the *real* design. Because `finalize` → `printify_uploader.upload_to_printify`
reads `seo_title` / `seo_description` / `tags` straight off the design dict, **editing those
three keys in the brief dict is all it takes to change what lands on the Etsy-bound draft.**

The one-dict rule from CLAUDE.md still holds: edit the SAME brief dict, never re-run
`start()`. Persist your edits to the brief JSON on disk so `finalize` reloads them:

```
designs/briefs/<slug>.json   # the captured brief — edit seo_title/seo_description/tags here
```

## Procedure

### 1. Ground yourself in the actual product
Look at the committed artwork (the `{slug}_preview_on_white.png` if finalize has run, else
the candidate you committed) and the brief. Fix in your mind: the **exact on-shirt phrase**,
the **joke/angle**, the **specific audience** (who self-identifies with this), the
**product type** (`product_type`), and the **garment vibe**. SEO describes the design a
buyer receives — not a generic niche.

### 2. Audit the current draft (deterministic backstop)
Run the validator on the brief to get a score + the hard-constraint failures:

```
python .claude/skills/etsy-seo/etsy_seo.py audit designs/briefs/<slug>.json
```

It scores title/35 + tags/35 + description/30 and lists **errors** (Etsy-invalid or
SEO-fatal) and **warnings** (quality gaps). Treat **any error, or a score < 85, as
"rewrite required."** The validator checks mechanics (140-char title, 13 unique ≤20-char
tags, front-loading, stuffing, multi-word ratio, keyword-in-first-160 description); it
can't judge whether the *words* are the phrases buyers actually type — that's your job.

### 3. Rewrite to spec (you write the words)
Apply the rules from `references/seo-rules-2026.md`. In short:

- **Title (100-140 chars):** front-load the primary keyword phrase in the first ~40 chars;
  3+ `|`- or comma-separated phrases (primary → audience/theme variation → gift/occasion);
  include the product-type word (Shirt/Tee/Hoodie/Poster/Mug/Sticker); Title Case, human-
  readable; never just the on-shirt phrase; no head word repeated 3+ times.
- **13 tags, ≤20 chars, unique:** ≥70% multi-word long-tail (2-3 words) that people
  actually search; use tags to **expand** beyond the title — synonyms, audience variants,
  gift occasions, style descriptors — not to echo it. Plan: 1-5 primary, 6-10 medium
  long-tail, 11-13 niche/seasonal. Split phrases >20 chars across two tags.
- **Description:** lead the first ~160 chars with the primary keyword + value prop; then
  the joke/vibe, exactly who it's for, and gift occasions; scannable, ≥250 chars, natural
  (no stuffed blocks).

Think like the buyer: what three-word phrase would *this* person type to find *this* shirt?
Mine the brief's mined long-tail `tags` and the niche for real search phrases; prefer
buyer-intent phrases over clever ones.

### 4. Write edits back and re-audit
Update `seo_title`, `seo_description`, `tags` in the brief dict/JSON, then:

```
python .claude/skills/etsy-seo/etsy_seo.py fix   designs/briefs/<slug>.json   # mechanical safety net
python .claude/skills/etsy-seo/etsy_seo.py audit designs/briefs/<slug>.json   # confirm score >= 85, zero errors
```

`fix` applies only mechanical, judgment-free fixes (trim title to 140, clean/dedupe/cap
tags). If it changes anything, your draft had a validity slip — check it. **Do not ship a
listing with any error or a score below 85.** Iterate title/tags/description until clean.

### 5. Emit the Etsy publish sheet (the fields Printify won't carry)
Printify pushes title + description + tags to the Etsy draft but **does not set attributes**
(color, occasion, holiday, recipient, material). Generate the cheat-sheet the user pastes
from at publish time:

```
python .claude/skills/etsy-seo/etsy_seo.py sheet designs/briefs/<slug>.json designs/final/<slug>_etsy_publish.md
```

It lists the final title (with char count), the 13 tags, the description, and the
**recommended Etsy attribute values** (primary/secondary color computed from the palette;
recipient/occasion/holiday to confirm). Tell the user this file exists and that setting
those attributes at publish is required for filtered-search visibility.

### 6. Hand off
`finalize` reloads the edited brief, so the polished title/description/tags flow straight
onto the Printify draft. Report the final SEO score and point the user at the publish sheet.

## Rules / gotchas
- **Edit the one brief dict, never regenerate it** (CLAUDE.md one-dict rule). If SEO and
  artwork ever disagree, the artwork wins — rewrite the SEO to match it.
- **Never keyword-stuff.** Etsy penalizes repetition in 2026; CTR/conversion decide ranking.
  A clean, readable, buyer-intent listing outranks a keyword-salad one.
- **Long-tail is the whole game for a new shop** — you can't win head terms with zero
  ranking trust, so target specific 3+ word phrases (this mirrors `/morning-niches`, which
  already picks 2-6-week long-tail niches).
- **Attributes are not optional.** They're query-match + filter power and Printify skips
  them — the publish sheet exists so they actually get set.
- The validator is a floor, not a ceiling: passing it means *valid*, not *great*. The
  judgment about whether the words match real buyer searches is always yours.
