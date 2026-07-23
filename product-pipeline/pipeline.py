"""Orchestrator for the niche -> Canva -> Printify product pipeline.

Canva's generative design step runs through the Claude agent (Canva MCP tools,
which are not callable from plain Python), so the pipeline has an agent-driven
middle. This module wraps the two Python-runnable halves into clean calls:

    1. pipeline.start(niche)
         -> design brief dict: phrase, product_type, garment_colors,
            product_rationale, colors, canva_query.
         The AGENT then: feeds `canva_query` to Canva generate-design, downloads
            + edge-bleed-screens the candidate thumbnails (no commit), judges the
            clean ones, commits ONLY the winner, and exports it to a PNG. Export
            OPAQUE (cream background) at pro quality and a large enough size for
            print (export-design format: type=png, transparent_background=FALSE,
            export_quality=pro, ~4500px wide). Canva can't drop the full-canvas
            cream image fill, so finalize's chroma-key removes it instead. Hand
            the presigned URL to finalize().

    2. pipeline.finalize(niche, design, canva_png)
         -> downloads the chosen export (URL or local path). If the export is
            already transparent (native Canva transparent PNG, preferred) it is
            used as-is; otherwise a solid (cream) background is chroma-keyed out
            as a fallback. Crops/auto-fits, guards print resolution, then creates
            the Printify product.
         Returns the Printify result (product_id, mockup_url, product_type).

CLI: `python pipeline.py <niche>` runs step 1 and prints the brief to hand to
Canva. Step 2 is driven by the agent once a winner is exported.
"""
import logging
import os

from PIL import Image

import design_generator
import printify_uploader
from canva_export import download_canva_export
from design_qc import (
    autofit_transparent,
    background_luminance,
    edge_bleed,
    ink_retention,
    preview_on_color,
)
from remove_background import remove_background

logging.basicConfig(level=logging.INFO, format="%(message)s")

DESIGNS_DIR = "designs"
RAW_DIR = os.path.join(DESIGNS_DIR, "canva_raw")
FINAL_DIR = os.path.join(DESIGNS_DIR, "final")

# Print-quality floor: Printify scales the uploaded PNG to fill the print area,
# so pixel size sets the effective DPI. Below MIN we refuse to ship; below
# RECOMMENDED (~300 DPI across a ~12in tee front) we warn but continue.
MIN_PRINT_PX = 2000
RECOMMENDED_PRINT_PX = 3600

# Chroma-key guards. The key assumes DARK ink on a LIGHT background: it samples
# the corners as "background" and keys out everything near that color. Two ways
# that produces faded art, each with a guard:
#   - the whole design sits on a DARK background -> the key eats the art. A corner
#     luminance below this floor is rejected (dark bg is never valid per our
#     design constraints, so this is a hard gate).
#   - the ink color is too close to the (light) background, so the ramp only
#     partially keeps it -> letters print faded. We measure how much dark ink
#     survived the key and WARN below this floor (a genuinely pastel-ink design
#     could trip it legitimately, so it's a warning, not a hard reject).
MIN_BG_LUMINANCE = 180
MIN_INK_RETENTION = 0.90


def _slug(niche: str) -> str:
    return niche.strip().lower().replace(" ", "_").replace("/", "-")


def _has_transparency(path: str, corner_alpha_max: int = 16) -> bool:
    """True only if the export has a genuinely transparent BACKGROUND -- i.e. the
    four corners are (near-)fully transparent, so chroma-keying can be skipped.

    A global "any alpha < 255" check is not enough: a design whose background is a
    full-canvas IMAGE fill (not a page background color) still exports with opaque
    corners even when transparent_background=true, because Canva can't drop an
    image element. Such exports must fall through to the chroma-key path, so we
    key on the corners actually being transparent rather than on any alpha at all.
    """
    with Image.open(path) as img:
        if img.mode not in ("RGBA", "LA"):
            return False
        alpha = img.getchannel("A")
        w, h = alpha.size
        corners = [
            alpha.getpixel((0, 0)),
            alpha.getpixel((w - 1, 0)),
            alpha.getpixel((0, h - 1)),
            alpha.getpixel((w - 1, h - 1)),
        ]
        return max(corners) <= corner_alpha_max


def start(niche: str) -> dict:
    """Step 1: turn a niche into a design brief for the agent to feed to Canva."""
    design = design_generator.generate_canva_prompt(niche)
    logging.info(
        f"Brief for '{niche}': {design['phrase']} "
        f"({design.get('product_type')}, colors={design.get('garment_colors')})"
    )
    return design


def finalize(
    niche: str,
    design: dict,
    canva_png: str,
    enforce_no_bleed: bool = True,
    enforce_light_bg: bool = True,
    enforce_ink_retention: bool = False,
    min_print_px: int = MIN_PRINT_PX,
    min_bg_luminance: int = MIN_BG_LUMINANCE,
    min_ink_retention: float = MIN_INK_RETENTION,
) -> dict:
    """Step 2: chosen Canva export -> transparent, auto-fitted PNG -> Printify product.

    `canva_png` may be a presigned Canva export URL or a local PNG path. A design
    whose art is clipped at the canvas edge is rejected (enforce_no_bleed) so we
    never ship cut-off text. A transparent export is used directly; a solid
    (cream) background is chroma-keyed out only as a fallback. Two fade guards
    protect that fallback: a dark-background export is rejected before keying
    (enforce_light_bg) since the key would eat its own ink, and low dark-ink
    retention after keying is warned about (enforce_ink_retention to hard-fail).
    An on-white preview is written alongside the final so it can be judged the
    way a customer sees it. The final PNG must be at least `min_print_px` on its
    longest side or it is rejected as too low-res to print cleanly.
    """
    os.makedirs(RAW_DIR, exist_ok=True)
    os.makedirs(FINAL_DIR, exist_ok=True)

    slug = _slug(niche)
    final_path = os.path.join(FINAL_DIR, f"{slug}_transparent.png")

    if canva_png.startswith(("http://", "https://")):
        raw_path = os.path.join(RAW_DIR, f"{slug}_raw.png")
        download_canva_export(canva_png, raw_path)
    else:
        raw_path = canva_png

    # QC gate: never ship a design whose art is clipped/bleeding at the canvas edge.
    bled = edge_bleed(raw_path)
    if bled:
        msg = f"Design art is clipped/bleeding at edge(s): {sorted(bled)}."
        if enforce_no_bleed:
            raise ValueError(
                msg + " Rejected — pick or regenerate a candidate whose art sits within margins."
            )
        logging.warning(msg + " (continuing because enforce_no_bleed=False)")

    # Prefer Canva's native transparent PNG export; only chroma-key a solid
    # (cream) background out when the export isn't already transparent. The
    # chroma-key path can punch holes in cream-colored interior art, so it is a
    # fallback, not the default.
    if _has_transparency(raw_path):
        logging.info("Export already has a transparent background; skipping chroma-key.")
        cut_path = raw_path
    else:
        # Guard: the chroma-key samples the corners as the background and assumes
        # DARK ink on a LIGHT background. A dark-background design would get its
        # own ink keyed away (ghosted/faded art), so reject it before keying.
        bg_lum, bg_rgb = background_luminance(raw_path)
        if bg_lum < min_bg_luminance:
            msg = (
                f"Export background is dark (corner luminance {bg_lum:.0f} < "
                f"{min_bg_luminance}, ~rgb{bg_rgb}). The chroma-key assumes dark ink "
                "on a LIGHT background; keying this would fade/ghost the artwork."
            )
            if enforce_light_bg:
                raise ValueError(
                    msg + " Rejected — regenerate on a light / off-white background."
                )
            logging.warning(msg + " (continuing because enforce_light_bg=False)")

        cut_path = os.path.join(RAW_DIR, f"{slug}_cut.png")
        remove_background(raw_path, cut_path)
        logging.info("Export was opaque; chroma-keyed the solid background out.")

        # Fade guard: verify the key left the dark ink intact. Low retention means
        # the ink color sat too close to the background and the key ate into the
        # letters/graphic. Warn (not reject) — a truly pastel-ink design is rare
        # but legitimate; flip enforce_ink_retention=True to make it a hard gate.
        retention = ink_retention(raw_path, cut_path)
        if retention < min_ink_retention:
            msg = (
                f"Chroma-key retained only {retention:.0%} of the dark ink "
                f"(< {min_ink_retention:.0%} floor); the artwork is being faded by "
                "the key (ink too close to the background color)."
            )
            if enforce_ink_retention:
                raise ValueError(
                    msg + " Rejected — regenerate with darker, higher-contrast ink."
                )
            logging.warning(msg + " (continuing because enforce_ink_retention=False)")

    # Crop-to-content + uniform margin so it fills the print area.
    autofit_transparent(cut_path, final_path)

    # Save an on-white composite so the design is judged the way a customer sees
    # it (dark ink on a light garment), not against a dark image-viewer background
    # that makes dark-slate ink look far more faded than it prints.
    preview_path = os.path.join(FINAL_DIR, f"{slug}_preview_on_white.png")
    preview_on_color(final_path, preview_path)
    logging.info(f"On-white preview saved for review: {preview_path}")

    # Print-quality guard: Printify scales the uploaded PNG to fill the print
    # area, so a small file prints blurry. Reject below the floor; warn if below
    # the ~300 DPI recommendation.
    with Image.open(final_path) as fimg:
        long_side = max(fimg.size)
    if long_side < min_print_px:
        raise ValueError(
            f"Final design longest side is {long_side}px (< {min_print_px}px floor). "
            "Re-export from Canva at a larger size (transparent, pro quality)."
        )
    if long_side < RECOMMENDED_PRINT_PX:
        logging.warning(
            f"Final design longest side {long_side}px is below the recommended "
            f"{RECOMMENDED_PRINT_PX}px (~300 DPI on a tee); the print may look soft."
        )
    logging.info(
        f"Transparent, auto-fitted design ready: {final_path} ({long_side}px long side)"
    )

    result = printify_uploader.upload_to_printify(final_path, design, niche)
    logging.info(
        f"Printify product {result['product_id']} ({result['product_type']}) "
        f"-> mockup: {result['mockup_url']}"
    )
    return result


if __name__ == "__main__":
    import sys

    niche = " ".join(sys.argv[1:]).strip() or input("Enter niche: ").strip()
    design = start(niche)
    print("\n=== DESIGN BRIEF — feed canva_query into Canva generate-design ===")
    print(f"Phrase:         {design['phrase']}")
    print(f"Product type:   {design.get('product_type')}")
    print(f"Garment colors: {design.get('garment_colors')}")
    print(f"Rationale:      {design.get('product_rationale')}")
    print(f"\nCanva query:\n{design['canva_query']}")
