"""Deterministic Etsy SEO validator / auto-fixer / scorer for the POD pipeline.

This is the mechanical backstop the `etsy-seo` skill leans on. The agent writes
the *quality* (the actual words), but the hard Etsy constraints — 140-char title,
exactly 13 unique tags each <=20 chars, keyword front-loading, no stuffing — are
enforced here so nothing sloppy ever reaches a Printify draft.

Ground truth for the rules lives in references/seo-rules-2026.md (with sources).

Usage:
    python etsy_seo.py audit  designs/briefs/<slug>.json      # score + issues
    python etsy_seo.py fix    designs/briefs/<slug>.json      # auto-fix in place
    python etsy_seo.py sheet  designs/briefs/<slug>.json      # write publish cheat-sheet

Importable:
    from etsy_seo import audit, autofix, recommend_attributes, write_publish_sheet
"""

import json
import os
import re
import sys

# --- Hard Etsy constraints (2026) ---------------------------------------------
TITLE_MAX = 140          # Etsy hard limit
TITLE_SWEET_MIN = 100    # below this you're leaving keyword coverage on the table
TITLE_FRONTLOAD = 40     # only the first ~40 chars are weighted heavily / shown in results
TAG_COUNT = 13           # Etsy gives exactly 13 slots; every empty one is wasted reach
TAG_MAX_LEN = 20         # per-tag hard limit, spaces included
DESC_FIRST = 160         # first ~160 chars carry the Google snippet + mobile fold
DESC_MIN_CHARS = 250     # a serious description; thin copy converts worse

# Words that don't count as "keywords" for front-load / overlap checks.
STOPWORDS = {
    "the", "a", "an", "and", "or", "for", "with", "to", "of", "in", "on", "your",
    "you", "this", "that", "is", "it", "gift", "gifts",  # 'gift' is a modifier, not a head noun
}

# Etsy's Color attribute vocabulary (what a buyer can filter by). We map the
# design's hex palette to the nearest of these so the publish sheet can pre-fill
# the Primary/Secondary color attributes.
ETSY_COLORS = {
    "Beige": (0xE8, 0xDC, 0xC0), "Black": (0x11, 0x11, 0x11), "Blue": (0x2A, 0x5B, 0xD7),
    "Bronze": (0x8C, 0x78, 0x53), "Brown": (0x6B, 0x4A, 0x2E), "Gold": (0xD4, 0xAF, 0x37),
    "Gray": (0x80, 0x80, 0x80), "Green": (0x2E, 0x7D, 0x32), "Orange": (0xE8, 0x6A, 0x17),
    "Pink": (0xE9, 0x6A, 0xA8), "Purple": (0x6A, 0x3D, 0x9A), "Red": (0xC1, 0x2B, 0x2B),
    "Silver": (0xC0, 0xC0, 0xC0), "White": (0xF7, 0xF4, 0xEC), "Yellow": (0xE7, 0xC5, 0x2B),
}


# --- helpers ------------------------------------------------------------------
def _words(text: str) -> list:
    return re.findall(r"[a-z0-9']+", (text or "").lower())


def _keywords(text: str) -> set:
    return {w for w in _words(text) if w not in STOPWORDS and len(w) > 2}


def _hex_to_rgb(h: str):
    h = (h or "").lstrip("#")
    if len(h) != 6:
        return None
    try:
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return None


def _nearest_etsy_color(hex_code: str) -> str:
    rgb = _hex_to_rgb(hex_code)
    if not rgb:
        return ""
    r, g, b = rgb
    return min(ETSY_COLORS, key=lambda name: sum(
        (c - t) ** 2 for c, t in zip((r, g, b), ETSY_COLORS[name])))


# --- tag cleaning (mechanical, Etsy-valid) ------------------------------------
def clean_tags(tags, limit: int = TAG_COUNT, max_len: int = TAG_MAX_LEN) -> list:
    """At most `limit` unique tags, each <= max_len chars, no '#'/commas, trimmed
    to a word boundary when too long. (Superset of printify_uploader._sanitize_tags.)"""
    cleaned, seen = [], set()
    for t in tags or []:
        if not isinstance(t, str):
            continue
        t = t.replace("#", "").replace(",", " ")
        t = re.sub(r"\s+", " ", t).strip()
        if len(t) > max_len:
            t = t[:max_len].rsplit(" ", 1)[0].strip() or t[:max_len].strip()
        key = t.lower()
        if t and key not in seen:
            seen.add(key)
            cleaned.append(t)
        if len(cleaned) >= limit:
            break
    return cleaned


# --- audit --------------------------------------------------------------------
def audit(design: dict) -> dict:
    """Score the listing 0-100 and list errors (must fix) + warnings (should fix).

    Errors are Etsy-invalid or SEO-fatal; warnings are quality gaps the agent
    should close by rewriting. Score is honest: it is the sum of the component
    checks below, not a vibe.
    """
    title = (design.get("seo_title") or "").strip()
    desc = (design.get("seo_description") or "").strip()
    tags = design.get("tags") or []
    errors, warnings, notes = [], [], []

    # ---- Title (35 pts) ----
    tscore = 0
    tlen = len(title)
    title_words = _words(title)
    title_kw = _keywords(title)
    if tlen == 0:
        errors.append("Title is empty.")
    elif tlen > TITLE_MAX:
        errors.append(f"Title is {tlen} chars (> {TITLE_MAX} hard limit).")
    else:
        # length band
        if TITLE_SWEET_MIN <= tlen <= TITLE_MAX:
            tscore += 10
        elif tlen >= 60:
            tscore += 6
            warnings.append(f"Title is only {tlen} chars — aim for {TITLE_SWEET_MIN}-{TITLE_MAX} to cover more long-tail keywords.")
        else:
            tscore += 2
            warnings.append(f"Title is short ({tlen} chars) — you're wasting keyword coverage.")
        # front-load: a real keyword (one that also appears in tags) in first 40 chars
        head = title[:TITLE_FRONTLOAD].lower()
        tag_kw = set()
        for t in tags:
            tag_kw |= _keywords(t)
        if any(k in head for k in (tag_kw or title_kw)):
            tscore += 10
        else:
            warnings.append(f"No primary keyword in the first {TITLE_FRONTLOAD} chars — front-load the phrase buyers actually search.")
        # product-type word present (so it matches product searches)
        if any(w in title_words for w in ("shirt", "t-shirt", "tee", "tshirt", "hoodie",
                                          "sweatshirt", "poster", "print", "mug", "sticker")):
            tscore += 5
        else:
            warnings.append("Title names no product type (shirt/tee/poster/mug/sticker) — add the word buyers search with.")
        # not shouting
        letters = [c for c in title if c.isalpha()]
        if letters and sum(c.isupper() for c in letters) / len(letters) > 0.6:
            warnings.append("Title is mostly UPPERCASE — write it Title Case; all-caps reads as spam.")
        else:
            tscore += 3
        # keyword stuffing: a content word repeated 3+ times
        stuffed = [w for w in set(title_words) if w not in STOPWORDS and len(w) > 2
                   and title_words.count(w) >= 3]
        if stuffed:
            warnings.append(f"Repeated keyword(s) {stuffed} — Etsy penalizes stuffing; use synonyms instead.")
        else:
            tscore += 4
        # multiple distinct phrases (comma/pipe separated) = broad coverage
        if len(re.split(r"[|,]", title)) >= 3:
            tscore += 3
        else:
            notes.append("Consider 3+ comma/pipe-separated keyword phrases in the title for broader coverage.")

    # ---- Tags (35 pts) ----
    gscore = 0
    clean = clean_tags(tags)
    if len(tags) != TAG_COUNT:
        warnings.append(f"{len(tags)} tags provided — use all {TAG_COUNT} slots.")
    over = [t for t in tags if isinstance(t, str) and len(t) > TAG_MAX_LEN]
    if over:
        errors.append(f"{len(over)} tag(s) exceed {TAG_MAX_LEN} chars: {over}")
    lowered = [t.lower() for t in tags if isinstance(t, str)]
    if len(lowered) != len(set(lowered)):
        errors.append("Duplicate tags present — every tag must be unique.")
    if any("#" in t or "," in t for t in tags if isinstance(t, str)):
        errors.append("A tag contains '#' or ',' — not allowed.")
    if len(clean) == TAG_COUNT:
        gscore += 10
    else:
        gscore += int(10 * len(clean) / TAG_COUNT)
    # multi-word share (long-tail is 70%+ of POD search traffic)
    multi = [t for t in clean if len(_words(t)) >= 2]
    frac_multi = len(multi) / len(clean) if clean else 0
    gscore += int(12 * frac_multi)
    if frac_multi < 0.7:
        warnings.append(f"Only {len(multi)}/{len(clean)} tags are multi-word — favor 2-3 word long-tail phrases.")
    # synonym expansion: tags shouldn't all just echo the title's words
    if title_kw and clean:
        fresh = [t for t in clean if _keywords(t) - title_kw]
        if len(fresh) / len(clean) >= 0.6:
            gscore += 8
        else:
            warnings.append("Most tags just repeat title words — use tags for SYNONYMS and new angles (audience, occasion, style).")
            gscore += int(8 * len(fresh) / len(clean))
    # angle coverage: reward distinct vocabulary breadth
    vocab = set()
    for t in clean:
        vocab |= _keywords(t)
    if len(vocab) >= 18:
        gscore += 5
    elif len(vocab) >= 12:
        gscore += 3
    else:
        notes.append("Tag vocabulary is narrow — cover audience, joke/theme, gift occasion, and style angles.")

    # ---- Description (30 pts) ----
    dscore = 0
    dlen = len(desc)
    if dlen == 0:
        errors.append("Description is empty.")
    else:
        if dlen >= DESC_MIN_CHARS:
            dscore += 8
        else:
            dscore += int(8 * dlen / DESC_MIN_CHARS)
            warnings.append(f"Description is thin ({dlen} chars) — expand to >={DESC_MIN_CHARS} for conversion + Google.")
        # primary keyword in first 160 chars
        first = desc[:DESC_FIRST].lower()
        if title_kw and any(k in first for k in title_kw):
            dscore += 10
        else:
            warnings.append(f"First {DESC_FIRST} chars lack the primary keyword — Google + mobile read only this far.")
        # gift / occasion language
        if re.search(r"\b(gift|birthday|christmas|holiday|mother'?s|father'?s|anniversary|for (him|her|mom|dad))\b", desc, re.I):
            dscore += 7
        else:
            warnings.append("Description names no gift occasion — add who it's for and when they'd buy it.")
        # scannable (has sentence structure, not one run-on)
        if desc.count(".") >= 2 or "\n" in desc:
            dscore += 5

    score = tscore + gscore + dscore
    return {
        "score": score,
        "breakdown": {"title": tscore, "tags": gscore, "description": dscore},
        "errors": errors,
        "warnings": warnings,
        "notes": notes,
        "title_len": tlen,
        "tag_count": len(clean),
    }


# --- auto-fix (mechanical only; quality is the agent's job) --------------------
def autofix(design: dict) -> tuple:
    """Apply Etsy-validity fixes that don't require judgment. Returns (design, changes)."""
    changes = []
    d = dict(design)

    title = (d.get("seo_title") or "").strip()
    if len(title) > TITLE_MAX:
        title = title[:TITLE_MAX].rsplit(" ", 1)[0].strip()
        changes.append(f"Trimmed title to {len(title)} chars.")
    d["seo_title"] = title

    before = d.get("tags") or []
    fixed = clean_tags(before)
    if fixed != before:
        changes.append(f"Cleaned tags: {len(before)} -> {len(fixed)} valid unique tags.")
    d["tags"] = fixed

    return d, changes


# --- Etsy publish attributes (what Printify won't carry over) ------------------
def recommend_attributes(design: dict) -> dict:
    """Best-effort Etsy attribute values for the publish sheet. Colors are computed
    from the palette; the rest are prompts for the agent/human to confirm."""
    colors = design.get("colors") or {}
    hexes = [v for v in colors.values() if isinstance(v, str)]
    named = []
    for h in hexes:
        n = _nearest_etsy_color(h)
        if n and n not in named:
            named.append(n)
    return {
        "primary_color": named[0] if named else "(pick from artwork)",
        "secondary_color": named[1] if len(named) > 1 else "",
        "holiday": "(set if seasonal — e.g. Christmas, Halloween; else leave blank)",
        "occasion": "(Birthday / Christmas / etc. if the design targets one)",
        "recipient": "(Men / Women / Unisex adults / Teens — match the audience)",
    }


# --- publish cheat-sheet (the human pastes this at Etsy publish time) ----------
def write_publish_sheet(design: dict, out_path: str) -> str:
    a = audit(design)
    attrs = recommend_attributes(design)
    tags = clean_tags(design.get("tags") or [])
    title = (design.get("seo_title") or "").strip()
    desc = (design.get("seo_description") or "").strip()

    lines = [
        f"# Etsy publish sheet — {design.get('phrase', '')}",
        "",
        f"**SEO score: {a['score']}/100**  "
        f"(title {a['breakdown']['title']}/35 · tags {a['breakdown']['tags']}/35 · desc {a['breakdown']['description']}/30)",
        "",
        "## Title  (paste into Etsy title)",
        f"`{title}`  ",
        f"_{len(title)}/140 chars_",
        "",
        "## Tags  (13 — paste one per slot)",
    ]
    lines += [f"{i+1}. {t}" for i, t in enumerate(tags)]
    lines += [
        "",
        "## Description",
        desc,
        "",
        "## Attributes to set in Etsy (Printify does NOT carry these — set them at publish)",
        f"- Primary color: {attrs['primary_color']}",
        f"- Secondary color: {attrs['secondary_color'] or '(none)'}",
        f"- Recipient: {attrs['recipient']}",
        f"- Occasion: {attrs['occasion']}",
        f"- Holiday: {attrs['holiday']}",
        "- Also confirm: Category (auto by blueprint), Material (e.g. Cotton), Size, Style.",
    ]
    if a["errors"]:
        lines += ["", "## ⛔ Errors (fix before publishing)"] + [f"- {e}" for e in a["errors"]]
    if a["warnings"]:
        lines += ["", "## ⚠ Warnings"] + [f"- {w}" for w in a["warnings"]]

    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return out_path


# --- CLI ----------------------------------------------------------------------
def _load(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _print_audit(a: dict):
    print(f"SEO score: {a['score']}/100  "
          f"(title {a['breakdown']['title']}/35 · tags {a['breakdown']['tags']}/35 · desc {a['breakdown']['description']}/30)")
    print(f"title {a['title_len']}/140 chars · {a['tag_count']} tags")
    for e in a["errors"]:
        print(f"  ERROR  {e}")
    for w in a["warnings"]:
        print(f"  warn   {w}")
    for n in a["notes"]:
        print(f"  note   {n}")


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)
    cmd, path = sys.argv[1], sys.argv[2]
    design = _load(path)
    if cmd == "audit":
        _print_audit(audit(design))
    elif cmd == "fix":
        fixed, changes = autofix(design)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(fixed, f, ensure_ascii=False, indent=2)
        for c in changes:
            print(f"  fixed  {c}")
        print(f"Wrote {path}")
        _print_audit(audit(fixed))
    elif cmd == "sheet":
        out = os.path.join("designs", "final",
                           re.sub(r"[^a-z0-9]+", "_", (design.get("phrase") or "listing").lower()).strip("_") + "_etsy_publish.md")
        if len(sys.argv) > 3:
            out = sys.argv[3]
        print(f"Wrote {write_publish_sheet(design, out)}")
    else:
        print(__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()
