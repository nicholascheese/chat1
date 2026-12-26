"""Step 5b: the "filter". Turns data passes into pixel art. Pure numpy, no Blender.

For every sprite pixel: vote for one material, average the light over the winning samples only,
snap it to that material's colour ramp, then ink outlines from the silhouette and depth steps.
"""
import numpy as np

from .geo import unit


def hex_rgb(h):
    return np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)], np.uint8)


def neighbours(a, fill):
    """Yield a shifted so that out[y, x] is the up/down/left/right neighbour of (y, x)."""
    for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        b = np.full_like(a, fill)
        h, w = a.shape[:2]
        b[max(0, -dy):h - max(0, dy), max(0, -dx):w - max(0, dx)] = a[max(0, dy):h - max(0, -dy), max(0, dx):w - max(0, -dx)]
        yield b


def pixelate(spec, p, scale, pitch, line_width=1):
    """Filter only the occupied part of the cell; most of it is empty."""
    H, W = (d // scale for d in p["alpha"].shape)
    ys, xs = np.nonzero(p["alpha"] > .5)
    pad = line_width + 1
    y0, x0 = max(ys.min() // scale - pad, 0), max(xs.min() // scale - pad, 0)
    y1, x1 = min(ys.max() // scale + pad + 1, H), min(xs.max() // scale + pad + 1, W)
    out = np.zeros((H, W, 4), np.uint8)
    crop = {k: v[y0 * scale:y1 * scale, x0 * scale:x1 * scale] for k, v in p.items()}
    out[y0:y1, x0:x1] = _pixelate(spec, crop, scale, pitch, line_width)
    return out


def _pixelate(spec, p, scale, pitch, line_width):
    st, mats = spec["style"], list(spec["materials"].items())
    H, W = (d // scale for d in p["mat"].shape)
    block = lambda a: a.reshape(H, scale, W, scale, *a.shape[2:]).swapaxes(1, 2).reshape(H, W, scale * scale, *a.shape[2:])

    L = unit(st["light_dir"])
    V = np.array([0, -np.cos(pitch), np.sin(pitch)])
    half = unit(L + V)
    n = p["normal"]
    ndl = n @ L
    light = st["ambient"] * (.5 + .5 * ndl) + (1 - st["ambient"]) * (
        st["fill_shadow"] * np.clip(p["light"], 0, 1) + (1 - st["fill_shadow"]) * np.clip(ndl, 0, 1))
    spec_hi = np.clip(n @ half, 0, 1) ** 18

    mat, grp, dep = block(p["mat"]), block(p["group"]), block(p["depth"])
    light, spec_hi = block(light), block(spec_hi)
    mat = np.where(block(p["alpha"]) > .5, mat, 0)

    votes = np.stack([(mat == k + 1).sum(-1) * m.get("priority", 1.0) for k, (_, m) in enumerate(mats)], -1)
    win = votes.argmax(-1) + 1
    solid = (mat > 0).mean(-1) >= st["coverage"]
    win[~solid] = 0

    sel = (mat == win[..., None]) & solid[..., None]
    cnt = np.maximum(sel.sum(-1), 1)
    lum, hi = (light * sel).sum(-1) / cnt, (spec_hi * sel).sum(-1) / cnt
    depth = np.where(solid, np.where(sel, dep, 0).sum(-1) / cnt, 1e6)
    # Group of the winning material: take it from the nearest winning sample.
    group = np.take_along_axis(grp, np.where(sel, dep, 1e9).argmin(-1)[..., None], -1)[..., 0] * solid

    rgb, tone = np.zeros((H, W, 3), np.uint8), np.zeros((H, W), int)
    line = np.zeros((H, W, 3), np.uint8)
    line[:] = hex_rgb(st["outline"])
    for k, (_, m) in enumerate(mats):
        here = win == k + 1
        if not here.any():
            continue
        v = lum + hi * m.get("specular", 0)
        ramp = np.array([hex_rgb(h) for h in m["ramp"]])
        tone[here] = np.digitize(v[here], m["cuts"])
        rgb[here] = ramp[tone[here]]
        if "line" in m:
            line[here] = hex_rgb(m["line"])

    # Ink between parts: the farther pixel goes dark where another part passes clearly in front of it.
    fx = [k for k, (nm, _) in enumerate(mats, 1) if nm.startswith("fx")]
    keep = np.isin(win, [k for k, (_, m) in enumerate(mats, 1) if m.get("priority", 1) >= 1.45] + fx)
    ink = np.zeros((H, W), bool)
    d = st["ink_depth"]                                         # keyed by the material of the part in front
    limit = np.array([1e9] + [1e9 if nm.startswith("fx") else d.get(nm, d["default"]) for nm, _ in mats])
    crease = np.array([1e9] + [m.get("crease", 1e9) for _, m in mats])
    soft = np.zeros((H, W), bool)
    for g2, d2, w2 in zip(neighbours(group, 0), neighbours(depth, 1e6), neighbours(win, 0)):
        other, step = solid & (g2 > 0) & (g2 != group), depth - d2
        ink |= other & (w2 != win) & (step > limit[w2])
        ink |= other & (w2 == win) & (step > np.maximum(limit[w2], 3.0))
        soft |= other & (w2 == win) & (step > crease[w2])       # clump over clump: one shade down, not ink
    ink &= ~keep
    for k, (_, m) in enumerate(mats, 1):
        t = soft & ~ink & (win == k)
        if t.any():
            ramp = np.array([hex_rgb(h) for h in m["ramp"]])
            rgb[t] = ramp[np.maximum(tone[t] - 1, 0)]
    rgb[ink] = line[ink]

    # Silhouette: one pixel outside the shape, tinted by the part it surrounds. FX stay unlined.
    body = solid & ~np.isin(win, fx)
    alpha = solid.copy()
    for _ in range(line_width):
        grow = np.zeros((H, W), bool)
        for b2, l2 in zip(neighbours(body, False), neighbours(line, 0)):
            t = b2 & ~body & ~grow
            rgb[t], line[t] = l2[t], l2[t]
            grow |= t
        body |= grow
        alpha |= grow
    return np.dstack([rgb, alpha.astype(np.uint8) * 255])
