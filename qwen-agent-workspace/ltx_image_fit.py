"""ltx_image_fit -- derive the ltx-2-mlx video geometry from a seed image, and fit
images into it without ever cropping them.

No-crop policy. Nothing in the ltx-movie pipeline crops the seed image. The video's
width and height are derived from the seed's own aspect ratio (derive_video_dims),
and the seed is then scaled to FIT inside that size with one uniform factor and
centred on a black canvas (fit_letterbox). The only padding is the residual gap the
64 px grid cannot close; up to PAD_TOLERANCE_PX of it counts as "no bar".

Seed outpaint (docs/superpowers/specs/2026-11-27-seed-outpaint-design.md): bin/ltx-movie
--seed-outpaint bypasses derive_video_dims and fixes the video at 1024x576. conform_plan
places the seed on that canvas: a seed within SCALE_TOLERANCE_PCT of 16:9 is scaled to
cover it, cropping at most that sliver (the one exception to the no-crop policy), and any
other seed is fitted inside it with bands that a Qwen edit fills.
````

The 64 px grid. ltx-2-mlx's distilled pipeline is two-stage, and it calls
snap_output_dimensions(height, width, two_stage=True)
(ltx-core-mlx/src/ltx_core_mlx/components/patchifiers.py:127-177), which silently
floors both width and height to multiples of 64. Every size this module returns is a
multiple of GRID_PX, so the snap is a no-op, and ltx-2-mlx's two I2V conditioning
resizes (half size and full size) are exact scalings of a W x H still: its
resize_and_center_crop crops nothing.

The area cap. 704x448 (77 cells of 64x64) is the ONLY resolution ever measured on the
MLX path (acceptance run A1: 704x448 x 241 frames, 160 s per panel, 13.5 GiB), so
derived sizes never exceed that area by default. Raising the cap is a follow-up gated
on a hardware measurement. LTX_MAX_AREA_CELLS lowers it instead, for a memory-
constrained host: a real Metal OOM during VAE decode on a 16GB M1 Pro/Max, at the
full 77-cell area derived from a portrait seed photo, is the hardware measurement
that gated this direction (2026-09-27) -- A1's 13.5 GiB peak was only ever measured
on a 48GB+ machine. Read at call time, not import time, so tests and callers can
change it without reloading (same pattern as z_image_skill.py's Z_IMAGE_HF_HOME).

Stdlib-only at import time: PIL is imported inside the functions that need it, so
bin/ltx-movie --dry-run and the offline tests can load this module without Pillow.
"""

import os

GRID_PX = 64            # ltx-2-mlx two-stage snap modulus (patchifiers.py snap_output_dimensions)
MIN_CELLS = 5           # 320 px minimum edge; stage-1 half-size edge 160 px = 5 latent cells
MAX_CELLS = 15          # 960 px maximum edge; with MIN_CELLS this bounds aspect to [1:3, 3:1]
MAX_AREA_CELLS = 77     # 704*448 / 64**2 -- the only MLX-measured area (acceptance run A1)
MIN_AREA_CELLS = 40     # 163,840 px = 0.52x of 704x448; resolution floor
PAD_TOLERANCE_PX = 8    # total residual pad (width deficit + height deficit) treated as "no bar"
SCALE_TOLERANCE_PCT = 3       # seed outpaint: a fit gap of at most 3% of an edge is cropped, not outpainted
DEFAULT_VIDEO_WIDTH = 704
DEFAULT_VIDEO_HEIGHT = 448


def _max_area_cells():
    """$LTX_MAX_AREA_CELLS if set, else the MAX_AREA_CELLS default. See the module
    docstring's "area cap" section."""
    override = os.environ.get("LTX_MAX_AREA_CELLS")
    return MAX_AREA_CELLS if override is None else int(override)


def load_oriented_rgb(path):
    """Open path, apply its EXIF orientation, and return it as an RGB image.

    Every exception (missing file, not an image, Pillow not importable) propagates
    to the caller, which owns the error message."""
    from PIL import Image, ImageOps
    with Image.open(path) as img:
        img.load()
        out = ImageOps.exif_transpose(img).convert("RGB")
    return out


def fit_pad_px(src_w, src_h, width, height):
    """(new_w, new_h, pad_px) for scaling src_w x src_h to FIT inside width x height
    with one uniform factor. pad_px is the total residual gap: the width deficit plus
    the height deficit. Pure."""
    s = min(width / src_w, height / src_h)
    new_w = min(width, max(1, round(src_w * s)))
    new_h = min(height, max(1, round(src_h * s)))
    return new_w, new_h, (width - new_w) + (height - new_h)


def derive_video_dims(src_w, src_h, max_area_cells=None, max_edge_cells=None):
    """(W, H, pad_px): the video geometry for a src_w x src_h seed. Pure and
    deterministic given the current $LTX_MAX_AREA_CELLS (see _max_area_cells()).
    max_area_cells / max_edge_cells, when given, replace that cap and MAX_CELLS: the
    caller's measured budget for a bigger host (bin/ltx-movie's autotune tier).

    Candidates are every (a, b) cell pair with MIN_CELLS <= a, b <= max edge cells and
    MIN_AREA_CELLS <= a*b <= the max area cells, at W = a*GRID_PX,
    H = b*GRID_PX. If any candidate leaves at most PAD_TOLERANCE_PX of residual pad,
    the largest area wins (ties: smaller pad, then larger a). Otherwise the smallest
    pad wins (ties: larger area, then larger a). Raises ValueError for a seed outside
    1:3 .. 3:1; exactly 3:1 and exactly 1:3 are accepted (integer comparison, no
    float rounding)."""
    if src_w * MIN_CELLS > src_h * MAX_CELLS or src_w * MAX_CELLS < src_h * MIN_CELLS:
        raise ValueError(
            "seed image is %dx%d (aspect ratio %.3f:1), outside the supported range 1:3 to "
            "3:1; supply a seed image whose width/height ratio is between 0.333 and 3.0"
            % (src_w, src_h, src_w / src_h))
    if max_area_cells is None:
        max_area_cells = _max_area_cells()
    if max_edge_cells is None:
        max_edge_cells = MAX_CELLS
    candidates = []
    for a in range(MIN_CELLS, max_edge_cells + 1):
        for b in range(MIN_CELLS, max_edge_cells + 1):
            if MIN_AREA_CELLS <= a * b <= max_area_cells:
                width, height = a * GRID_PX, b * GRID_PX
                pad = fit_pad_px(src_w, src_h, width, height)[2]
                candidates.append((a, b, width, height, pad))
    within = [c for c in candidates if c[4] <= PAD_TOLERANCE_PX]
    if within:
        best = min(within, key=lambda c: (-(c[0] * c[1]), c[4], -c[0]))
    else:
        best = min(candidates, key=lambda c: (c[4], -(c[0] * c[1]), -c[0]))
    return best[2], best[3], best[4]


def conform_plan(src_w, src_h, width, height):
    """The seed outpaint placement of a src_w x src_h seed on a width x height canvas (seed outpaint spec 2.1).
    Pure. Raises derive_video_dims's ValueError for a seed outside 1:3 .. 3:1. Returns
    {"action", "scaled", "crop", "offset", "bands", "extension_share"}:
      "none":     exactly the canvas aspect; scaled to [width, height], crop [0, 0, width, height].
      "scale":    each fit gap at most SCALE_TOLERANCE_PCT of its edge; scaled to cover the canvas, crop the
                  centred width x height box of the scaled image.
      "outpaint": scaled to fit ([fit_w, fit_h]) and placed at offset [x, y]; bands lists every non-empty band
                  as {"side": "top" | "bottom" | "left" | "right", "box": [x0, y0, x1, y1]}; the bands and the
                  placed seed tile the canvas exactly."""
    if src_w * MIN_CELLS > src_h * MAX_CELLS or src_w * MAX_CELLS < src_h * MIN_CELLS:
        raise ValueError(
            "seed image is %dx%d (aspect ratio %.3f:1), outside the supported range 1:3 to "
            "3:1; supply a seed image whose width/height ratio is between 0.333 and 3.0"
            % (src_w, src_h, src_w / src_h))
    if src_w * height == src_h * width:
        return {"action": "none", "scaled": [width, height], "crop": [0, 0, width, height], "offset": None,
                "bands": [], "extension_share": 0.0}
    fit_w, fit_h, _pad = fit_pad_px(src_w, src_h, width, height)
    dw, dh = width - fit_w, height - fit_h
    if 100 * dw <= SCALE_TOLERANCE_PCT * width and 100 * dh <= SCALE_TOLERANCE_PCT * height:
        s = max(width / src_w, height / src_h)
        sw, sh = max(width, round(src_w * s)), max(height, round(src_h * s))
        left, top = (sw - width) // 2, (sh - height) // 2
        return {"action": "scale", "scaled": [sw, sh], "crop": [left, top, left + width, top + height],
                "offset": None, "bands": [], "extension_share": 0.0}
    x, y = dw // 2, dh // 2
    bands = []
    if y > 0:
        bands.append({"side": "top", "box": [0, 0, width, y]})
    if y + fit_h < height:
        bands.append({"side": "bottom", "box": [0, y + fit_h, width, height]})
    if x > 0:
        bands.append({"side": "left", "box": [0, y, x, y + fit_h]})
    if x + fit_w < width:
        bands.append({"side": "right", "box": [x + fit_w, y, width, y + fit_h]})
    return {"action": "outpaint", "scaled": [fit_w, fit_h], "crop": None, "offset": [x, y], "bands": bands,
            "extension_share": round(1.0 - (fit_w * fit_h) / float(width * height), 4)}


def fit_letterbox(img, width, height):
    """img scaled to fit width x height (LANCZOS, one uniform factor) and pasted,
    centred, onto a black RGB width x height canvas. Never crops: the only non-image
    pixels are the residual gap fit_pad_px reports."""
    from PIL import Image
    new_w, new_h, _pad = fit_pad_px(img.width, img.height, width, height)
    resized = img.resize((new_w, new_h), Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", (width, height), (0, 0, 0))
    canvas.paste(resized, ((width - new_w) // 2, (height - new_h) // 2))
    return canvas
