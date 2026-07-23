"""Download Canva design exports (presigned URLs) to local PNG files.

In the Canva pipeline the generate -> judge -> create-from-candidate -> export
steps are driven by the Claude agent via the Canva MCP (they are NOT callable
from plain Python — there is no public REST endpoint for generative Magic). The
agent hands the resulting presigned export URL to this helper, which downloads
and validates it before the Printify upload step.

This replaces generate_image.py (Recraft) in the new pipeline. The Recraft path
is preserved in backup_recraft_pipeline/ for revert.
"""
import os

import requests
from PIL import Image

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def _downscale(path: str, max_px: int) -> str:
    """Shrink a PNG in place so its longest side is <= max_px (keeps aspect).

    Judging candidates only needs enough resolution to read the layout/text and
    catch flyer/edge-bleed problems; a ~500px preview does that at a fraction of
    the image tokens a full-size thumbnail costs when the agent Reads it.
    """
    with Image.open(path) as img:
        w, h = img.size
        if max(w, h) <= max_px:
            return path
        scale = max_px / max(w, h)
        img.resize((max(1, round(w * scale)), max(1, round(h * scale)))).save(path, "PNG")
    return path


def download_canva_export(url: str, output_path: str, timeout: int = 90) -> str:
    """Download a Canva PNG URL to output_path and return the path.

    Works for BOTH:
      * presigned export URLs from export-design (export-download.canva.com/...)
      * candidate preview thumbnails from generate-design (design.canva.ai/...)

    The candidate thumbnails are directly fetchable as PNGs via requests (a
    browser/curl may instead get an HTML app shell due to content negotiation),
    which lets the agent review every candidate WITHOUT committing it. Only the
    chosen winner needs create-design-from-candidate + a real export.

    Canva can return an HTML page or a small XML error instead of raising an HTTP
    error, so we validate the PNG magic bytes and fail loudly on anything that is
    not a real PNG.
    """
    parent = os.path.dirname(os.path.abspath(output_path))
    os.makedirs(parent, exist_ok=True)

    resp = requests.get(url, timeout=timeout)
    resp.raise_for_status()
    content = resp.content

    if not content.startswith(PNG_MAGIC):
        snippet = content[:200].decode("utf-8", "replace")
        raise ValueError(
            f"Expected a PNG but received {len(content)} bytes that are not a PNG "
            f"(likely an auth/expired/corrupted export URL). Starts with: {snippet!r}"
        )

    with open(output_path, "wb") as file:
        file.write(content)
    return output_path


def download_candidates(thumb_urls, out_dir="designs/candidates", prefix="cand", preview_max_px=500) -> list:
    """Download every generate-design candidate thumbnail to local PNGs for
    review BEFORE committing any of them.

    generate-design returns 4 candidates, each with a `thumbnail.url`
    (design.canva.ai/...). Those redirect (via a plain GET) straight to a
    presigned PNG, so `requests` fetches them directly. This lets the agent read
    and judge ALL FOUR candidates without calling create-design-from-candidate,
    then commit ONLY the winner -- 1x Canva usage instead of 4x.

    `preview_max_px` downscales each saved PNG to that longest-side size so the
    agent's Read of it costs far fewer image tokens (set 0/None to keep full size).

    Pass the list of `thumbnail.url` strings from the generate-design result.
    Returns the list of local file paths (index-aligned with `thumb_urls`), which
    the agent can then open with the Read tool and screen with design_qc.edge_bleed.
    """
    paths = []
    for i, url in enumerate(thumb_urls, start=1):
        out = os.path.join(out_dir, f"{prefix}{i}.png")
        download_canva_export(url, out)
        if preview_max_px:
            _downscale(out, preview_max_px)
        paths.append(out)
    return paths


def screen_candidates(thumb_urls, out_dir="designs/candidates", prefix="cand", preview_max_px=500) -> list:
    """Download the candidate thumbnails AND edge-bleed screen them in one shot.

    Returns a list of dicts (index-aligned with `thumb_urls`):
        {"index", "path", "bleed": [edges...], "clean": bool}

    Run this BEFORE reading/committing: candidates whose art bleeds off the canvas
    ('clean': False) can be dropped without spending image-read tokens on them or,
    worse, committing one (a metered Canva action) only to have finalize reject it.
    The full-res raw of the winner is exported later; this is judgement-only.
    """
    from design_qc import edge_bleed  # local import: design_qc only needs PIL

    paths = download_candidates(thumb_urls, out_dir=out_dir, prefix=prefix, preview_max_px=preview_max_px)
    screened = []
    for i, p in enumerate(paths, start=1):
        bled = sorted(edge_bleed(p))
        screened.append({"index": i, "path": p, "bleed": bled, "clean": not bled})
    return screened


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 3:
        print("Usage: python canva_export.py <presigned_url> <output_path>")
        raise SystemExit(1)

    out = download_canva_export(sys.argv[1], sys.argv[2])
    size = os.path.getsize(out)
    print(f"Saved valid PNG -> {out} ({size:,} bytes)")
