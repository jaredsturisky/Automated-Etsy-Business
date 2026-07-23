"""Remove a (near-)solid background from a Canva-exported design, producing a
transparent RGBA PNG that prints cleanly on ANY garment color via Printify.

Canva Free can't export transparent PNGs, so we export with the cream background
and key it out here. This uses a GLOBAL chroma-key (not just an edge flood-fill)
so enclosed regions -- the insides of letters like O/P/R/A -- also become
transparent; otherwise they'd show as cream blobs on a white/colored shirt.

Edges use a linear alpha ramp for anti-aliasing, so the art doesn't get a jagged
or haloed outline on dark garments.
"""
import os

from PIL import Image, ImageChops


def _sample_bg_color(img: Image.Image) -> tuple:
    """Average the four corner pixels to estimate the background color."""
    w, h = img.size
    points = [(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)]
    colors = [img.getpixel(p)[:3] for p in points]
    return tuple(sum(c[i] for c in colors) // len(colors) for i in range(3))


def remove_background(
    input_path: str,
    output_path: str,
    bg_color: tuple = None,
    low: int = 32,
    high: int = 72,
) -> tuple:
    """Key out the background color and write a transparent PNG.

    A pixel's transparency is decided by its max per-channel difference from the
    background color: <= low -> fully transparent, >= high -> fully opaque, with a
    linear ramp between for smooth edges. Returns (output_path, bg_color_used).
    """
    parent = os.path.dirname(os.path.abspath(output_path))
    os.makedirs(parent, exist_ok=True)

    img = Image.open(input_path).convert("RGBA")
    rgb = img.convert("RGB")

    if bg_color is None:
        bg_color = _sample_bg_color(img)

    bg = Image.new("RGB", img.size, bg_color)
    diff = ImageChops.difference(rgb, bg)
    r, g, b = diff.split()
    # Max per-channel difference per pixel (0 = identical to bg).
    max_diff = ImageChops.lighter(ImageChops.lighter(r, g), b)

    span = max(1, high - low)
    lut = [
        0 if d <= low else (255 if d >= high else int(255 * (d - low) / span))
        for d in range(256)
    ]
    alpha = max_diff.point(lut)

    img.putalpha(alpha)
    img.save(output_path, "PNG")
    return output_path, bg_color


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 3:
        print("Usage: python remove_background.py <input.png> <output.png> [low] [high]")
        raise SystemExit(1)

    low = int(sys.argv[3]) if len(sys.argv) > 3 else 32
    high = int(sys.argv[4]) if len(sys.argv) > 4 else 72
    out, bg = remove_background(sys.argv[1], sys.argv[2], low=low, high=high)
    print(f"Saved transparent PNG -> {out}  (keyed out bg ~rgb{bg})")
