#!/usr/bin/env python3
"""Recover true pixels from an upscaled pixel-art screenshot.

  python extract_reference.py shot.png X0 Y0 X1 Y1 out.png

The crop is in screenshot pixels. The grid pitch and phase are found from edge periodicity, then each
cell becomes one pixel (median of its middle, which ignores JPEG fringes). Cut the background out by
hand afterwards and save the trimmed RGBA result as reference/target_native.png.
"""
import sys

import numpy as np
from PIL import Image


def fit(gradient, start, lo=2.0, hi=24.0):
    """The pitch at which edges line up best, and where the first line falls."""
    pos = np.arange(len(gradient)) + start + 1
    pitches = np.arange(lo, hi, .005)
    z = np.array([(gradient * np.exp(2j * np.pi * pos / p)).sum() for p in pitches])
    good = np.nonzero(abs(z) > .85 * abs(z).max())[0]
    k = good[abs(z[good]).argmax()]
    return pitches[k], (np.angle(z[k]) / (2 * np.pi) * pitches[k]) % pitches[k], abs(z[k]) / gradient.sum()


def main():
    src, (x0, y0, x1, y1), out = sys.argv[1], map(int, sys.argv[2:6]), sys.argv[6]
    im = np.asarray(Image.open(src).convert("RGB")).astype(float)
    crop = im[y0:y1, x0:x1]
    px, ox, sx = fit(abs(np.diff(crop, axis=1)).sum((0, 2)), x0)
    py, oy, sy = fit(abs(np.diff(crop, axis=0)).sum((1, 2)), y0)
    print(f"grid {px:.2f} x {py:.2f} screenshot pixels, confidence {min(sx, sy):.2f} (below 0.3 is doubtful)")
    ex = ox + px * np.arange(np.ceil((x0 - ox) / px), np.floor((x1 - ox) / px) + 1)
    ey = oy + py * np.arange(np.ceil((y0 - oy) / py), np.floor((y1 - oy) / py) + 1)
    m = min(px, py) * .25
    cells = [[np.median(im[round(a + m):max(round(b - m), round(a + m) + 1), round(c + m):max(round(d - m), round(c + m) + 1)]
                        .reshape(-1, 3), 0) for c, d in zip(ex, ex[1:])] for a, b in zip(ey, ey[1:])]
    Image.fromarray(np.array(cells).astype(np.uint8)).save(out)
    print(f"{out}: {len(ex) - 1} x {len(ey) - 1} pixels")


if __name__ == "__main__":
    main()
