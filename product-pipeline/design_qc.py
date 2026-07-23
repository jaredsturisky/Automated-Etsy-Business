"""Quality-control helpers for generated designs.

- edge_bleed(): detect when artwork runs off the canvas edge (clipped text or
  graphics), so a design with cut-off content is never shipped.
- autofit_transparent(): crop a transparent design to its content and re-pad with
  a uniform margin, so it fills the shirt's print area at a consistent, generous
  size (instead of floating small in the middle).

edge_bleed works on BOTH the cream-background Canva exports/thumbnails (keys out
the corner color) and already-transparent PNGs (uses the alpha channel), so it
can screen candidate thumbnails before commit AND gate the final design.
"""
import os

from PIL import Image, ImageChops


def _corner_bg(rgb: Image.Image) -> tuple:
    w, h = rgb.size
    pts = [(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)]
    cols = [rgb.getpixel(p) for p in pts]
    return tuple(sum(c[i] for c in cols) // len(cols) for i in range(3))


def _content_mask(img: Image.Image, tol: int = 48) -> Image.Image:
    """Binary ('L', 0/255) mask of real content vs background/transparency."""
    if img.mode in ("RGBA", "LA"):
        alpha = img.getchannel("A")
        if alpha.getextrema()[0] < 250:  # genuinely has transparency
            return alpha.point(lambda v: 255 if v > 16 else 0)
    rgb = img.convert("RGB")
    bg = Image.new("RGB", rgb.size, _corner_bg(rgb))
    diff = ImageChops.difference(rgb, bg)
    r, g, b = diff.split()
    max_diff = ImageChops.lighter(ImageChops.lighter(r, g), b)
    return max_diff.point(lambda d: 255 if d > tol else 0)


def edge_bleed(image_path: str, margin_px: int = 3, tol: int = 48, frac_threshold: float = 0.005) -> set:
    """Return the set of edges ('top'/'bottom'/'left'/'right') where artwork
    touches the canvas border -- i.e. the design is clipped / bleeding off.

    An edge is flagged when more than `frac_threshold` of its `margin_px`-thick
    border band is real content (ignores faint texture specks).
    """
    mask = _content_mask(Image.open(image_path), tol=tol)
    w, h = mask.size

    def frac(box):
        band = mask.crop(box)
        total = band.size[0] * band.size[1]
        return (band.histogram()[255] / total) if total else 0.0

    bled = set()
    if frac((0, 0, w, margin_px)) > frac_threshold:
        bled.add("top")
    if frac((0, h - margin_px, w, h)) > frac_threshold:
        bled.add("bottom")
    if frac((0, 0, margin_px, h)) > frac_threshold:
        bled.add("left")
    if frac((w - margin_px, 0, w, h)) > frac_threshold:
        bled.add("right")
    return bled


def background_luminance(image_path: str) -> tuple:
    """Return (mean_corner_luminance, bg_rgb) for the four corners of the export.

    The chroma-key samples the corners as the background color and assumes DARK
    ink on a LIGHT background. This lets `finalize` verify that assumption before
    keying: a dark-background design would otherwise get its own ink keyed away.
    """
    rgb = Image.open(image_path).convert("RGB")
    bg = _corner_bg(rgb)
    lum = 0.299 * bg[0] + 0.587 * bg[1] + 0.114 * bg[2]
    return lum, bg


def ink_retention(raw_path: str, keyed_path: str, ink_thr: int = 140) -> float:
    """Fraction of the dark ink that survived chroma-keying, as a 0..1 ratio.

    Builds an ink mask from the RAW export (pixels darker than `ink_thr`, i.e. the
    real letterforms/graphic) and returns the mean alpha those same pixels have in
    the keyed output. ~1.0 means the key left the artwork fully opaque; a low value
    means the key ate into the ink (ink color too close to the background, or a
    dark-ish background), which reads as faded/ghosted art.
    """
    raw = Image.open(raw_path).convert("RGB")
    keyed = Image.open(keyed_path).convert("RGBA")
    if raw.size != keyed.size:
        keyed = keyed.resize(raw.size)
    ink_mask = raw.convert("L").point(lambda v: 255 if v < ink_thr else 0)
    alpha = keyed.getchannel("A")
    hist = alpha.histogram(mask=ink_mask)
    n = sum(hist)
    if n == 0:
        return 1.0
    return sum(i * c for i, c in enumerate(hist)) / n / 255.0


def preview_on_color(transparent_path: str, output_path: str, bg: tuple = (255, 255, 255)) -> str:
    """Composite a transparent design over a solid color and save it as RGB.

    Judge designs the way a customer sees them (dark ink on a light garment), not
    against a dark image-viewer background that makes dark-slate ink look faded.
    Defaults to white — the worst case for a dark, semi-transparent-edged design.
    """
    parent = os.path.dirname(os.path.abspath(output_path))
    os.makedirs(parent, exist_ok=True)
    img = Image.open(transparent_path).convert("RGBA")
    canvas = Image.new("RGBA", img.size, tuple(bg) + (255,))
    canvas.alpha_composite(img)
    canvas.convert("RGB").save(output_path, "PNG")
    return output_path


def autofit_transparent(input_path: str, output_path: str, margin_frac: float = 0.07) -> str:
    """Crop a transparent design to its content bounding box, then re-pad with a
    uniform transparent margin (margin_frac of the longer side). This makes every
    design fill the print area at a consistent, generous size.
    """
    parent = os.path.dirname(os.path.abspath(output_path))
    os.makedirs(parent, exist_ok=True)

    img = Image.open(input_path).convert("RGBA")
    bbox = img.getchannel("A").getbbox()
    if not bbox:
        img.save(output_path, "PNG")
        return output_path

    cropped = img.crop(bbox)
    cw, ch = cropped.size
    margin = int(round(max(cw, ch) * margin_frac))
    canvas = Image.new("RGBA", (cw + 2 * margin, ch + 2 * margin), (0, 0, 0, 0))
    canvas.alpha_composite(cropped, (margin, margin))
    canvas.save(output_path, "PNG")
    return output_path


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Usage: python design_qc.py <image.png> [more.png ...]")
        raise SystemExit(1)
    for p in sys.argv[1:]:
        print(f"{os.path.basename(p)}: edge_bleed -> {sorted(edge_bleed(p)) or 'none (clean)'}")
