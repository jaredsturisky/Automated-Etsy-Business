import json
import os
import re

from dotenv import load_dotenv
from google import genai

load_dotenv()


def generate_designs(niche: str) -> dict:
    client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))

    prompt = (
        f"You are designing t-shirts and posters for people with OPINIONS. For the niche '{niche}', "
        "generate 1 design concept that is: 1) Edgy, honest, or funny (NOT motivational fluff), "
        "2) Retro/vintage aesthetic (70s-90s vibe, like an old gym poster or band tee), "
        "3) LIMITED color palette (exactly 2-3 colors max, specific hex codes), "
        "4) Has PERSONALITY and an opinion (not generic), "
        "5) Could include wordplay, double meanings, or brutally honest humor, "
        "6) Text MUST be readable from 5 feet away — keep phrases short and punchy (under 8 words ideally). "
        'Output ONLY valid JSON: {"phrase": "SHORT PUNCHY PHRASE IN ALL CAPS", '
        '"text_lines": ["line 1", "line 2"] — split the phrase into 1 or 2 lines for best readability; '
        "longer phrases (5+ words) should always be split into 2 balanced lines, "
        '"text_style": "choose ONE that best fits the vibe — '
        "straight_centered (clean bold text, best default), "
        "arched (curved vintage arc like a gym crest), "
        "diagonal_slash (text tilted at an angle, edgy feel), "
        "stacked_words (each word on its own giant line, maximum impact), "
        'badge_block (text inside a bold retro border badge)", '
        '"vibe": "[retro gym poster / vintage band tee / distressed grunge / etc]", '
        '"imagery": "pure graphic shapes only — e.g. a muscular silhouette, crossed barbells, eagle wings, a planet, a basketball, flames, a lightning bolt, a skull, mountain peaks, waves — NEVER badges, frames, borders, signs, charts, graphs, or any shape that implies text goes inside it", '
        '"colors": {"color1": "#...", "color2": "#...", "color3": "#..."}, '
        '"style_description": "Retro aesthetic, limited 2-3 color palette, intentionally designed, NOT photorealistic", '
        '"product_type": "tee OR poster OR mug — choose the best fit for this niche"} '
        "(return as single object)"
    )

    from google.genai import types

    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
        config=types.GenerateContentConfig(response_mime_type="application/json"),
    )
    text = response.text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # Extract the first {...} block in case of surrounding noise
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if match:
            return json.loads(match.group())
        raise


def generate_canva_prompt(niche: str, num_concepts: int = 6) -> dict:
    """Turn a niche into a single rich design brief for Canva's AI generator.

    Multi-concept curation (ONE Gemini call): the model first brainstorms
    `num_concepts` DISTINCT joke/angle concepts, self-selects the best seller,
    and fully expands ONLY that winner into the design brief + SEO. The full
    concept list is returned under `concepts` (with `chosen_index`/`chosen_reason`)
    so the agent can review the alternatives and override if a different joke is
    stronger. The chosen concept's fields are also flattened to the top level for
    the Printify uploader.
    """
    client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))

    prompt = (
        f"You are designing print-on-demand merch (t-shirts and posters) for people with "
        f"strong OPINIONS and identities. For the niche '{niche}':\n\n"
        f"FIRST brainstorm {num_concepts} DISTINCT design concepts — each a genuinely different "
        "joke, angle, or insight (not variations of one idea). For each, give a punchy ALL-CAPS "
        "phrase and a one-line pitch on why that audience would buy and wear it.\n"
        "THEN act as a savvy Etsy merch buyer and pick the SINGLE concept most likely to SELL "
        "(funniest / most shareable / strongest identity pull — not the safest). Give its index "
        "and a one-line reason.\n"
        "FINALLY, fully expand ONLY the chosen concept into the design brief + SEO below.\n\n"
        "The chosen concept must be: 1) Edgy, honest, or funny (NOT motivational fluff), "
        "2) Retro/vintage screen-print aesthetic (70s-90s vibe with only a SUBTLE worn texture — "
        "bold and clean, NOT heavily distressed or faded), 3) A LIMITED palette of exactly 2-3 colors, "
        "4) Built around a SHORT punchy phrase (ALL CAPS, ideally under 8 words) that is "
        "readable from 5 feet away, 5) Paired with a single bold graphic (a strong silhouette "
        "or icon — e.g. crossed barbells, an eagle, flames, a skull, mountains), 6) Genuinely "
        "original, with personality — avoid AI cliches like rhyming couplets or 'fueled by'.\n\n"
        "Avoid generic Canva-template blandness; describe an intentional, designed look.\n\n"
        "The 'canva_query' MUST be a complete, self-contained instruction that names: the exact "
        "headline text in quotes, the font feeling (e.g. heavy condensed vintage athletic block), "
        "the graphic, the layout (where text vs graphic sit), the limited color palette with the "
        "background color, and the distressed retro screen-print style.\n\n"
        "CRITICAL GUARDRAILS the 'canva_query' MUST state explicitly: this is a STANDALONE "
        "apparel/print graphic, NOT a flyer, poster template, or event announcement. It MUST "
        "forbid any body paragraphs, event details, dates, times, locations, addresses, website "
        "URLs, phone numbers, prices, registration or 'sign up' text, social handles, captions, "
        "and any invented, decorative, or placeholder lettering. The ONLY readable text in the "
        "entire design is the headline phrase plus, optionally, ONE short tagline — nothing else. "
        "Every letter must be a real, correctly-spelled word (no gibberish or fake text).\n"
        "- SAFE MARGINS: ALL text and graphics MUST sit fully inside the canvas with a comfortable "
        "margin on every side; nothing may touch or run off any edge. Do NOT use wide, full-width "
        "arched/curved text (it gets clipped at the sides) — keep every line clearly narrower than "
        "the canvas width so the whole phrase is always visible.\n"
        "- LEGIBILITY & CONTRAST (critical for print): the text and main graphic must be SOLID, BOLD, "
        "and high-coverage with STRONG contrast against the garment so they read clearly from across "
        "a room. Keep any vintage/distressed/halftone texture SUBTLE and LIGHT — a faint worn feel "
        "only. Do NOT heavily erode, crack, fade, or break up the letters, and avoid scattered "
        "speckle/splatter noise around the design. Choose a NEAR-BLACK or very deep, saturated primary "
        "ink (e.g. true black, charcoal, deep navy, forest) for the text — NOT a muted slate, washed-out "
        "mid-gray, or pastel tone. Every color in the design must be either that dark ink, one or two "
        "strong accent colors, or the plain light background — NO intermediate grays. Do NOT place any "
        "soft gray smudge, watercolor wash, cloudy haze, fog, gradient, drop shadow, or blurred patch "
        "behind or around the text or graphic: these semi-transparent mid-gray elements cannot be "
        "cleanly keyed off the background and print as dirty blotches on the garment. The design MUST be "
        "composed on a LIGHT / off-white background (NEVER a dark background) so it suits light "
        "garments and prints cleanly. Readability beats grunge — never faded or low-contrast.\n\n"
        "PRODUCT & GARMENT DECISION — cater this to THIS specific design, and vary it across "
        "designs (do NOT default everything to a plain white tee):\n"
        "- Choose 'product_type' deliberately based on what the concept is best worn/displayed as: "
        "punchy jokes & identity slogans -> 'tee' or 'hoodie'; bold, wall-worthy or aesthetic "
        "statements -> 'poster'; short quippy one-liners -> 'mug' or 'sticker'.\n"
        "- For apparel ('tee'/'hoodie'), choose 'garment_colors': 3-4 LIGHT, NEUTRAL garment colors "
        "ONLY — shades within one cohesive CREAM/OFF-WHITE family (e.g. natural, cream, ivory, bone, "
        "sand, ash, oatmeal). NEVER choose plain/pure WHITE, and never dark or saturated garments "
        "(no white, black, navy, charcoal, grey, forest, maroon, etc.). The design is always DARK ink "
        "on a LIGHT background, so only cream/neutral light garments are allowed — never a plain white "
        "tee. Use common, real garment color names. For non-apparel, garment_colors = [].\n\n"
        "SEO & ETSY LISTING — generate ALL of this in THIS SAME response (one call), optimized for "
        "Etsy search. Base it on the actual design, phrase, audience and product (ignore any "
        "parenthetical niche instructions):\n"
        "- 'seo_title': an Etsy-optimized listing title, MAX 140 characters. FRONT-LOAD the highest-"
        "traffic search keywords in the first ~40 characters. Naturally weave in: the product type "
        "buyers search ('Shirt' / 'T-Shirt' / 'Tee'), the target audience/niche, the design's theme "
        "or joke, the retro/vintage style, and a gift angle. Keyword-rich but human-readable; do NOT "
        "simply repeat the phrase, and do NOT write the whole title in caps.\n"
        "- 'seo_description': 2-4 sentences (~60-100 words). Lead with a keyword-rich first sentence "
        "(Google uses it). Describe the design and its humor, exactly who it is for, and gift "
        "occasions (birthday, Christmas, etc.). Natural and scannable — no keyword stuffing.\n"
        "- 'tags': EXACTLY 13 Etsy tags. Each tag is a SHORT phrase, AT MOST 20 characters including "
        "spaces. Strongly prefer multi-word long-tail phrases people actually search (e.g. 'funny "
        "gamer shirt', 'gamer gift', 'retro gaming tee') over single words. Cover varied angles: "
        "audience/niche, the joke/theme, gift occasions, and product/style descriptors. All 13 must "
        "be UNIQUE, no '#' symbols, and no commas inside a tag.\n\n"
        'Output ONLY valid JSON: {'
        f'"concepts": [{num_concepts} objects: {{"phrase": "ALL CAPS PHRASE", "pitch": "why it sells"}}], '
        '"chosen_index": 0-based index of the chosen concept in the concepts array, '
        '"chosen_reason": "one line on why this one is the best seller", '
        '"phrase": "THE CHOSEN SHORT PUNCHY PHRASE IN ALL CAPS (must match concepts[chosen_index].phrase)", '
        '"product_type": "ONE of: tee, poster, mug, hoodie, sticker — the best fit for THIS design", '
        '"garment_colors": ["garment color names that suit and contrast this design; [] if non-apparel"], '
        '"product_rationale": "one short sentence on why this product + these colors fit this design", '
        '"seo_title": "Etsy listing title, <=140 chars, keywords front-loaded, human-readable", '
        '"seo_description": "2-4 keyword-rich sentences (~60-100 words) with a gift angle", '
        '"tags": ["exactly 13 unique Etsy tags, each <=20 chars, long-tail search phrases"], '
        '"colors": {"color1": "#...", "color2": "#...", "color3": "#..."}, '
        '"canva_query": "the full detailed design brief described above, as one paragraph"} '
        "(return as a single object)"
    )

    from google.genai import types

    response = client.models.generate_content(
        model="gemini-2.5-pro",
        contents=prompt,
        config=types.GenerateContentConfig(response_mime_type="application/json"),
    )
    text = response.text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if match:
            return json.loads(match.group())
        raise


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1 and sys.argv[1] == "canva":
        niche = sys.argv[2] if len(sys.argv) > 2 else "powerlifter"
        d = generate_canva_prompt(niche)
        print(f"Niche:          {niche}")
        concepts = d.get("concepts", [])
        if concepts:
            chosen = d.get("chosen_index", 0)
            print(f"Concepts ({len(concepts)}):")
            for i, c in enumerate(concepts):
                mark = " <-- CHOSEN" if i == chosen else ""
                print(f"  [{i}] {c.get('phrase')} — {c.get('pitch')}{mark}")
            print(f"Why chosen:     {d.get('chosen_reason')}")
            print("---")
        print(f"Phrase:         {d['phrase']}")
        print(f"Product type:   {d.get('product_type', 'N/A')}")
        print(f"Garment colors: {d.get('garment_colors', 'N/A')}")
        print(f"Rationale:      {d.get('product_rationale', 'N/A')}")
        print(f"Colors:         {d['colors']}")
        print("Canva query:")
        print(d["canva_query"])
    else:
        d = generate_designs("protein lover")
        print(f"Phrase:     {d['phrase']}")
        print(f"Text lines: {d.get('text_lines', 'N/A')}")
        print(f"Text style: {d.get('text_style', 'N/A')}")
        print(f"Colors:     {d['colors']}")
