import base64
import logging
import math
import os

import requests
from dotenv import load_dotenv

load_dotenv()

BLUEPRINT_MAP = {
    "tee": 12,       # Unisex Jersey Short Sleeve Tee
    "poster": 282,   # Matte Vertical Posters
    "mug": 68,       # Mug 11oz
    "hoodie": 458,   # Unisex Pullover Hoodie
    "sticker": 400,  # Kiss-Cut Stickers
}

BASE_URL = "https://api.printify.com/v1"

# Pricing: guarantee a take-home profit margin of >= PROFIT_MARGIN AFTER Etsy's
# fees, where margin = (price - printify_cost - etsy_fees) / price.
# Etsy fees per sale: 6.5% transaction + ~3% payment processing (percentage part),
# plus $0.25 payment + $0.20 listing (fixed part). Solving for price:
#   price = (cost + FIXED_FEE_CENTS) / (1 - ETSY_PERCENT_FEES - PROFIT_MARGIN)
PROFIT_MARGIN = 0.28
ETSY_PERCENT_FEES = 0.095          # 6.5% transaction + 3% payment processing
ETSY_FIXED_FEE_CENTS = 45          # $0.25 payment + $0.20 listing

# Apparel sizes above XL are excluded (they cost more and would erode margin /
# need their own pricing). Anything that isn't one of these plus-sizes is kept,
# so non-apparel options (poster dimensions, mug oz) pass through untouched.
PLUS_SIZES = {"2XL", "3XL", "4XL", "5XL", "XXL", "XXXL", "XXXXL", "2X", "3X", "4X", "5X"}

# Apparel blueprints get light-only colors + a small color cap. Designs are dark
# ink on a light background (which our background remover handles reliably), so
# only light/neutral garments are offered, and only a handful of them.
# NOTE: plain "white" is intentionally excluded per shop preference — only cream /
# natural / off-white-family neutrals are sold, never a pure white tee. (Because
# these are substring-matched, dropping "white" also drops "off white"/"vintage
# white" names; the common "natural"/"cream" options still cover the light garment.)
APPAREL_BLUEPRINTS = {12, 458}  # tee, hoodie
MAX_GARMENT_COLORS = 4
LIGHT_COLOR_KEYWORDS = (
    "natural", "cream", "ivory", "bone", "sand", "ash",
    "dust", "vanilla", "oatmeal", "stone", "almond", "pebble",
)


def _within_size_cap(variant: dict) -> bool:
    """True unless the variant is an apparel size larger than XL."""
    size = (variant.get("options", {}).get("size") or "").upper().replace(" ", "")
    return size not in PLUS_SIZES


def _is_light_color(variant: dict) -> bool:
    """True if the variant's garment color is a light neutral we sell on."""
    return any(k in _color_of(variant) for k in LIGHT_COLOR_KEYWORDS)


def _price_for_cost(cost: int, margin: float = PROFIT_MARGIN) -> int:
    """Retail price (cents) so take-home profit AFTER Etsy fees is >= margin.

    margin = (price - cost - ETSY_PERCENT_FEES*price - ETSY_FIXED_FEE_CENTS) / price
    Rounded up so the realized take-home margin is always >= target.
    """
    denom = 1.0 - ETSY_PERCENT_FEES - margin
    # +1e-6 guards the exact-boundary case so floating point never lands below target.
    base = int(math.ceil((cost + ETSY_FIXED_FEE_CENTS) / denom + 1e-6))
    # Charm pricing: round UP to the next $X.99 (rounding up keeps margin >= target).
    candidate = (base // 100) * 100 + 99
    if candidate < base:
        candidate += 100
    return candidate


def _headers():
    return {"Authorization": f"Bearer {os.getenv('PRINTIFY_API_KEY')}"}


def _upload_image(design_path: str) -> str:
    """Upload PNG to Printify and return the image ID."""
    with open(design_path, "rb") as f:
        contents = base64.b64encode(f.read()).decode("utf-8")

    file_name = os.path.basename(design_path)
    resp = requests.post(
        f"{BASE_URL}/uploads/images.json",
        headers=_headers(),
        json={"file_name": file_name, "contents": contents},
    )
    resp.raise_for_status()
    image_id = resp.json()["id"]
    logging.info(f"Uploaded image to Printify: {image_id}")
    return image_id


def _color_of(variant: dict) -> str:
    """Garment color from a Printify variant title like 'Heather Navy / L'."""
    return variant.get("title", "").split("/")[0].strip().lower()


def _fetch_variants(blueprint_id: int, provider_id: int) -> list:
    resp = requests.get(
        f"{BASE_URL}/catalog/blueprints/{blueprint_id}/print_providers/{provider_id}/variants.json",
        headers=_headers(),
    )
    resp.raise_for_status()
    # Drop apparel sizes above XL up front so they never reach the product.
    return [v for v in resp.json().get("variants", []) if _within_size_cap(v)]


def _match_variants(variants: list, desired_colors: list) -> list:
    """Variants whose garment color matches any desired color (substring, both ways)."""
    if not desired_colors:
        return []
    wanted = [c.strip().lower() for c in desired_colors if c and c.strip()]
    return [
        v for v in variants
        if any(w in _color_of(v) or _color_of(v) in w for w in wanted)
    ]


def _select_apparel_variants(variants: list, desired_colors: list) -> list:
    """For apparel: keep only LIGHT garment colors, prefer the design's desired
    colors, and cap to MAX_GARMENT_COLORS distinct colors (all sizes per color)."""
    light = [v for v in variants if _is_light_color(v)]
    if not light:
        return []

    matched = _match_variants(light, desired_colors)
    # Order colors: desired matches first (in desired order), then other light neutrals.
    ordered_colors, seen = [], set()
    for group in (matched, light):
        for v in group:
            c = _color_of(v)
            if c not in seen:
                seen.add(c)
                ordered_colors.append(c)

    chosen_colors = ordered_colors[:MAX_GARMENT_COLORS]
    return [v for v in light if _color_of(v) in chosen_colors]


def _choose_provider_and_variants(blueprint_id: int, desired_colors: list) -> tuple:
    """Pick a print provider and return (provider_id, variant_ids).

    Apparel: only LIGHT garment colors, capped to a handful (MAX_GARMENT_COLORS),
    choosing the provider with the best coverage of the design's desired light
    colors. Non-apparel (poster/mug/sticker) keeps all variants.
    """
    resp = requests.get(
        f"{BASE_URL}/catalog/blueprints/{blueprint_id}/print_providers.json",
        headers=_headers(),
    )
    resp.raise_for_status()
    providers = resp.json()
    is_apparel = blueprint_id in APPAREL_BLUEPRINTS

    if is_apparel:
        target = min(MAX_GARMENT_COLORS, len([c for c in (desired_colors or []) if c and c.strip()]) or MAX_GARMENT_COLORS)
        best = None  # (num_colors, provider, variant_ids, colors_set)
        for p in providers:
            sel = _select_apparel_variants(_fetch_variants(blueprint_id, p["id"]), desired_colors)
            if not sel:
                continue
            colors = {_color_of(v) for v in sel}
            if best is None or len(colors) > best[0]:
                best = (len(colors), p, [v["id"] for v in sel], colors)
            if len(colors) >= target:
                break
        if best:
            _, p, ids, colors = best
            logging.info(
                f"Provider '{p['title']}' (id={p['id']}) -> {len(colors)} light colors "
                f"{sorted(colors)}, {len(ids)} variants"
            )
            return p["id"], ids

    # Non-apparel, or no light apparel match: first provider, all (size-capped) variants.
    p = providers[0]
    ids = [v["id"] for v in _fetch_variants(blueprint_id, p["id"])]
    logging.info(f"Provider '{p['title']}' (id={p['id']}) -> {len(ids)} variants (unfiltered)")
    return p["id"], ids


def _sanitize_tags(tags, limit: int = 13, max_len: int = 20) -> list:
    """Make Gemini's tags Etsy-valid: at most `limit` unique tags, each <= max_len
    chars, no '#', trimmed to a word boundary when too long."""
    cleaned, seen = [], set()
    for t in tags or []:
        if not isinstance(t, str):
            continue
        t = t.replace("#", "").strip()
        if len(t) > max_len:
            t = t[:max_len].rsplit(" ", 1)[0].strip() or t[:max_len].strip()
        key = t.lower()
        if t and key not in seen:
            seen.add(key)
            cleaned.append(t)
        if len(cleaned) >= limit:
            break
    return cleaned


def upload_to_printify(design_path: str, design: dict, niche: str) -> dict:
    product_type = design.get("product_type", "tee").lower()
    if product_type not in BLUEPRINT_MAP:
        product_type = "tee"

    blueprint_id = BLUEPRINT_MAP[product_type]
    phrase = design.get("phrase", niche)
    desired_colors = design.get("garment_colors") or []

    # SEO listing fields from Gemini (one call), with safe fallbacks.
    title = (design.get("seo_title") or f"{niche.title()} - {phrase.title()}").strip()[:140]
    description = (design.get("seo_description") or phrase).strip()
    tags = _sanitize_tags(design.get("tags"))

    logging.info(
        f"Uploading to Printify: '{title}' as {product_type} "
        f"(blueprint {blueprint_id}), {len(tags)} tags, desired colors: {desired_colors or 'default'}"
    )

    # Step 1: Upload the image
    image_id = _upload_image(design_path)

    # Step 2: Pick the provider with the best color coverage + its variants
    provider_id, variant_ids = _choose_provider_and_variants(blueprint_id, desired_colors)

    # Step 3: Create the product. Per-variant cost is only known AFTER creation,
    # so we create with a provisional price, then update each price from cost.
    payload = {
        "title": title,
        "description": description,
        "tags": tags,
        "blueprint_id": blueprint_id,
        "print_provider_id": provider_id,
        "variants": [{"id": vid, "price": 2000, "is_enabled": True} for vid in variant_ids],
        "print_areas": [
            {
                "variant_ids": variant_ids,
                "placeholders": [
                    {
                        "position": "front",
                        "images": [
                            {"id": image_id, "x": 0.5, "y": 0.5, "scale": 1, "angle": 0}
                        ],
                    }
                ],
            }
        ],
    }

    shop_id = os.getenv("PRINTIFY_SHOP_ID")
    resp = requests.post(
        f"{BASE_URL}/shops/{shop_id}/products.json",
        headers=_headers(),
        json=payload,
    )
    if not resp.ok:
        logging.error(f"Printify product creation failed {resp.status_code}: {resp.text}")
    resp.raise_for_status()
    product = resp.json()
    product_id = product["id"]
    logging.info(f"Created Printify product: {product_id}")

    # Step 4: Set each variant's price from its cost at the target profit margin.
    selected = set(variant_ids)
    priced = [
        {"id": v["id"], "price": _price_for_cost(v["cost"]), "is_enabled": True}
        for v in product.get("variants", [])
        if v["id"] in selected and v.get("cost")
    ]
    if priced:
        # Re-send title/description/tags too: a variants-only PUT wipes tags.
        pr = requests.put(
            f"{BASE_URL}/shops/{shop_id}/products/{product_id}.json",
            headers=_headers(),
            json={
                "title": title,
                "description": description,
                "tags": tags,
                "variants": priced,
            },
        )
        if not pr.ok:
            logging.error(f"Price update failed {pr.status_code}: {pr.text}")
        pr.raise_for_status()
        prices = sorted({p["price"] for p in priced})
        logging.info(
            f"Priced {len(priced)} variants at {int(PROFIT_MARGIN*100)}% margin: "
            f"{', '.join(f'${p/100:.2f}' for p in prices)}"
        )

    images = product.get("images", [])
    mockup_url = images[0]["src"] if images else ""
    if mockup_url:
        logging.info(f"Mockup URL: {mockup_url}")

    return {"product_id": product_id, "mockup_url": mockup_url, "product_type": product_type}
