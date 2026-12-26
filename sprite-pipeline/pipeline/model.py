"""Step 3: turn the spec into meshes. Rest pose, character faces -Y, his left is +X."""
import numpy as np

from .geo import (Part, Profile, bezier, box, decal, ellipsoid, grid_faces, loop_tube, merge,
                  smoothstep, tube, unit)

MIRROR = np.array([-1.0, 1.0, 1.0])


def rigid(bone, v):
    return {bone: np.ones(len(v))}


def mirrored(p, s):
    """s = +1 keeps the left-hand part, s = -1 mirrors it to the right."""
    p = np.asarray(p, float)
    return p if s > 0 else p * MIRROR


def solid(name, mesh, mat, weights, group, smooth=True):
    v, f = mesh
    return Part(name, v, f, [mat] * len(f), weights if isinstance(weights, dict) else rigid(weights, v), group, smooth)


def sword_frame(spec):
    """Grip point, blade direction, flat normal and edge direction with the sword on the back."""
    s = spec["sword"]
    a = np.radians(s["angle_deg"])
    d = np.array([np.cos(a), 0.0, -np.sin(a)])         # pommel (his right, high) -> tip (his left, low)
    n = np.array([0.0, 1.0, 0.0])
    pommel = np.array(s["center"], float) - d * s["length"] / 2
    return {"pommel": pommel, "grip": pommel + d * (s["pommel_r"] * 1.6 + s["grip_len"] * 0.5), "dir": d, "normal": n}


def build_head(spec):
    h, parts = spec["head"], []
    prof = Profile(h["profile_z_rx_ry_cy_n"])
    parts.append(solid("face", prof.mesh(rows=36, cols=48), "skin", "head", "head"))
    parts.append(solid("nose", ellipsoid(prof.front(0, 32.3, -0.15), [0.5, 0.65, 0.55], 8, 12), "skin", "head", "head"))
    e, b, m = h["eye"], h["brow"], h["mouth"]
    for s, side in ((1, "L"), (-1, "R")):
        x = s * e["x"]
        parts += [
            solid(f"eye_white.{side}", decal(prof.front, x, e["z"], e["w"], e["h"], 0.10), "eye_white", "head", "head"),
            solid(f"iris.{side}", decal(prof.front, x - s * e["iris_shift"], e["z"], e["iris_w"], e["h"] * 0.96, 0.18),
                  "iris", "head", "head"),
            solid(f"lash.{side}", decal(prof.front, x - s * 0.1, e["z"] + e["h"] / 2 + e["lash_h"] * 0.15,
                                        e["w"] * 1.12, e["lash_h"], 0.26), "lash", "head", "head"),
            solid(f"brow.{side}", decal(prof.front, s * b["x"], b["z"], b["w"], b["h"], 0.2), "brow", "head", "head"),
        ]
        ear = h["ear"]
        c = prof.point(s * np.pi / 2, ear["z"]) + [s * 0.35, ear["y"], 0]
        parts.append(solid(f"ear.{side}", ellipsoid(c, ear["size"], 10, 16), "skin", "head", "ear"))
    parts.append(solid("mouth", decal(prof.front, 0, m["z"], m["w"], m["h"], 0.12), "mouth", "head", "head"))
    parts.append(solid("neck", tube([[0, .2, 25], [0, 0, 30.5]], 2.3), "skin", "neck", "neck"))

    # Headband: a flat ring that follows the skull, plus knot and tails.
    hb = spec["headband"]
    z = np.linspace(hb["z"][0], hb["z"][1], 7)
    th = np.linspace(0, 2 * np.pi, 48, endpoint=False)
    bulge = hb["offset"] * (0.72 + 0.28 * np.sin(np.linspace(0, np.pi, 7)))
    v = [prof.point(t, zz, o) for zz, o in zip(z, bulge) for t in th]
    parts.append(solid("headband", (np.array(v), grid_faces(7, 48)), "band", "head", "band"))
    az, zm = np.radians(hb["knot_azimuth"]), np.mean(hb["z"])
    knot = prof.point(az, zm, 1.0)
    parts.append(solid("band_knot", ellipsoid(knot, [1.35, 1.35, 1.5], 10, 16), "band", "head", "knot"))
    out = unit(knot * [1, 1, 0])
    for i, t in enumerate(hb["tails"]):
        path = bezier(knot, knot + out * 2.4 + [0, 0, 0.9], np.array(t["tip"], float), 12)
        k = np.linspace(0, 1, 12)
        v, f = tube(path, t["w"] / 2 * (0.5 + 0.6 * k), 0.32, 10, up=out, power=3)
        u = np.repeat(k, 10)
        w2 = smoothstep(u, 0.35, 0.75)
        parts.append(solid(f"band_tail.{i}", (v, f), "band", {"tail.1": 1 - w2, "tail.2": w2}, f"tail{i}"))
    return parts, prof


def build_hair(spec):
    h, parts = spec["hair"], []
    c, r = np.array(h["cap"]["center"], float), np.array(h["cap"]["radii"], float)
    v, f = ellipsoid(c, r, 22, 40)
    # Lift the hairline above the band at the front, leave it long at the back.
    front = smoothstep(-(v[:, 1] - c[1]) / r[1], -0.15, 0.35)
    lo = 31.5 * (1 - front) + h["cap"]["front_cut_z"] * front
    low = v[:, 2] < lo
    v[low, 2] = lo[low]
    pull = np.where(low, 0.86, 1.0)
    v[:, 0] *= pull
    parts.append(solid("hair_cap", (v, f), "hair", "head", "hair"))
    for i, k in enumerate(h["clumps"]):
        az, el = np.radians(k["az"]), np.radians(k["el"])
        d = np.array([np.sin(az) * np.cos(el), -np.cos(az) * np.cos(el), np.sin(el)])
        root, tip = c + d * r * 0.86, np.array(k["tip"], float)
        mid = (root + tip) / 2
        mid = mid + unit((mid - c) / r) * k["lift"]
        n = 14
        path, t = bezier(root, mid, tip, n), np.linspace(0, 1, n)
        body = np.minimum(1, 0.62 + t * 1.6) * (1 - np.clip((t - 0.28) / 0.72, 0, 1) ** 1.5) + 0.03
        v, f = tube(path, k["w"] / 2 * body, k["t"] / 2 * body, 12, up=[unit((p - c) / r) for p in path], power=1.6)
        parts.append(solid(f"hair_clump.{i:02d}", (v, f), "hair", "head", f"hair{i}"))
    return parts


def build_torso(spec):
    parts = []
    prof = Profile(spec["torso"]["profile_z_rx_ry_cy_n"])

    def spine_w(v):
        z = v[:, 2]
        a, b = smoothstep(z, 15.8, 18.6), smoothstep(z, 19.6, 22.6)
        return {"pelvis": 1 - a, "spine": a * (1 - b), "chest": a * b}

    m = prof.mesh(rows=30, cols=44)
    parts.append(solid("tunic", m, "tunic", spine_w(m[0]), "torso"))
    m = ellipsoid([0, 0.2, 14.4], [4.5, 3.5, 3.2], 14, 28)
    parts.append(solid("seat", m, "cloth", "pelvis", "legs"))

    # Skirt: one curved sheet from split edge to split edge, gold where it nears the hem or split.
    k = spec["skirt"]
    zt, zb = k["z"]
    rows, cols = 15, 73
    vo, vi, wt = [], [], []
    for r in range(rows):
        t = r / (rows - 1)
        rx = k["flare"][0] + (k["flare"][2] - k["flare"][0]) * t ** 0.8
        ry = k["flare"][1] + (k["flare"][3] - k["flare"][1]) * t ** 0.8
        gap = np.radians(k["gap_deg"][0] + (k["gap_deg"][1] - k["gap_deg"][0]) * t) / 2
        for th in np.linspace(gap, 2 * np.pi - gap, cols):
            fold = 1 + 0.035 * t * np.cos(th * 9)
            p = np.array([np.sin(th) * rx * fold, 0.2 - np.cos(th) * ry * fold, zt + (zb - zt) * t])
            vo.append(p)
            vi.append(p - unit([p[0] / rx ** 2, (p[1] - .2) / ry ** 2, 0]) * k["thickness"])
            wt.append((t, th))
    n = rows * cols
    v = np.array(vo + vi)
    f, mats = [], []
    trim_r = k["trim"] / ((zt - zb) / (rows - 1))
    seg = 2 * np.pi * (k["flare"][2] + k["flare"][3]) / 2 / cols
    trim_c = k["trim"] / seg
    for r in range(rows - 1):
        for c in range(cols - 1):
            a = r * cols + c
            gold = r >= rows - 1 - trim_r or min(c, cols - 2 - c) < trim_c
            q = (a, a + cols, a + cols + 1, a + 1)
            f += [q, tuple(i + n for i in q[::-1])]
            mats += ["gold" if gold else "tunic", "tunic"]
    for c in range(cols - 1):                                  # hem edge
        a = (rows - 1) * cols + c
        f.append((a, a + n, a + n + 1, a + 1)); mats.append("gold")
    for r in range(rows - 1):                                  # split edges
        for a, flip in ((r * cols, False), (r * cols + cols - 1, True)):
            q = (a, a + n, a + n + cols, a + cols)
            f.append(q[::-1] if flip else q); mats.append("gold")
    wt = np.array(wt + wt)
    t, th = wt[:, 0], np.mod(wt[:, 1], 2 * np.pi)
    down = smoothstep(t, 0.0, 0.45)
    left, front = smoothstep(np.sin(th), -0.35, 0.35), smoothstep(np.cos(th), -0.45, 0.45)
    w = {"pelvis": 1 - down, "skirt.FL": down * left * front, "skirt.FR": down * (1 - left) * front,
         "skirt.BL": down * left * (1 - front), "skirt.BR": down * (1 - left) * (1 - front)}
    parts.append(Part("skirt", v, f, mats, w, "skirt"))

    # Belt and buckle
    b = spec["belt"]
    m = prof.mesh(b["z"][0], b["z"][1], 6, 44, b["offset"])
    parts.append(solid("belt", m, "leather", "pelvis", "belt"))
    zc = np.mean(b["z"])
    fr = prof.front(0, zc, b["offset"])
    bw, bh = b["buckle"]
    bars = [box(fr + [0, -.25, s * (bh / 2 - .35)], [bw, .7, .75]) for s in (-1, 1)]
    bars += [box(fr + [s * (bw / 2 - .4), -.25, 0], [.8, .7, bh]) for s in (-1, 1)]
    parts.append(solid("buckle", merge(*bars), "buckle", "pelvis", "belt", smooth=False))

    # Crossed straps, each a closed loop over one shoulder and under the other arm.
    s = spec["straps"]
    zl, zh = s["z_low"], s["z_high"]
    for side, name, off in ((1, "baldric", 0.0), (-1, "stud_strap", 0.22)):
        th = np.linspace(0, 2 * np.pi, 72, endpoint=False)
        zz = (zl + zh) / 2 + (zh - zl) / 2 * side * np.sin(th) * 0.98
        path = [prof.point(t, z, s["offset"] + off) for t, z in zip(th, zz)]
        ups = [unit(prof.point(t, z, 1) - prof.point(t, z, 0) + [0, 0, 0.35 * smoothstep(z, 23.5, 25.5)])
               for t, z in zip(th, zz)]
        m = loop_tube(path, s["width"] / 2, 0.32, ups, 10, 3.2)
        parts.append(solid(name, m, "leather", spine_w(m[0]), "strap"))
        if side < 0:
            studs = []
            for t in np.radians([-42, -24, 40]):
                z = (zl + zh) / 2 + (zh - zl) / 2 * side * np.sin(t) * 0.98
                studs.append(ellipsoid(prof.point(t, z, s["offset"] + off + .3), [.62, .5, .62], 8, 12))
            m = merge(*studs)
            parts.append(solid("studs", m, "clasp", spine_w(m[0]), "strap"))
    cx, cz = s["clasp_at"]
    c = prof.front(cx, cz, s["offset"] + .75)
    m = box(c, [s["clasp"][0], .7, s["clasp"][1]], bevel=.3)
    parts.append(solid("clasp", m, "clasp", spine_w(m[0]), "strap", smooth=False))
    m = ellipsoid(c + [0, -.4, .1], [.5, .35, .5], 8, 12)
    parts.append(solid("clasp_gem", m, "cuff", spine_w(m[0]), "strap"))

    # Scarf: two fat uneven rolls
    for i, rg in enumerate(spec["scarf"]["rings"]):
        th = np.linspace(0, 2 * np.pi, 48, endpoint=False)
        path = np.array([[np.sin(t) * rg["rx"], .1 - np.cos(t) * rg["ry"],
                          rg["z"] + rg["tilt"] * np.cos(t) + .18 * np.sin(3 * t + i)] for t in th])
        ups = [unit([np.sin(t), -np.cos(t), .4]) for t in th]
        m = loop_tube(path, rg["r"], rg["r"] * .8, ups, 14, 2.4)
        parts.append(solid(f"scarf.{i}", m, "scarf", {"chest": np.full(len(m[0]), .75 - .35 * i),
                                                      "neck": np.full(len(m[0]), .25 + .35 * i)}, f"scarf{i}"))
    return parts


def build_arm(spec, s):
    a, side, parts = spec["arms"], "L" if s > 0 else "R", []
    sh, el, wr = (mirrored(a[k], s) for k in ("shoulder", "elbow", "wrist"))
    r0, r1, r2 = a["r"]
    n = 22
    t = np.linspace(0, 1, n)
    path = np.where(t[:, None] < .55, sh + (el - sh) * (t[:, None] / .55), el + (wr - el) * ((t[:, None] - .55) / .45))
    path[1:-1] = (path[:-2] + 2 * path[1:-1] + path[2:]) / 4
    rad = np.interp(t, [0, .22, .5, .62, .78, 1], [r0 * .92, r0 * 1.06, r1 * .93, r1 * 1.02, r1 * .98, r2])
    v, f = tube(path, rad, segs=18)
    w = np.repeat(smoothstep(t, .45, .65), 18)
    parts.append(solid(f"arm.{side}", (v, f), "skin", {f"upper_arm.{side}": 1 - w, f"forearm.{side}": w}, f"arm{side}"))

    d = unit(wr - el)
    b0, b1 = el + (wr - el) * .34, wr + d * .15
    k = np.linspace(0, 1, 8)[:, None]
    R0, R1 = a["bracer_r"]
    parts.append(solid(f"bracer.{side}", tube(b0 + (b1 - b0) * k, np.linspace(R0, R1, 8), segs=18), "leather",
                       f"forearm.{side}", f"bracer{side}"))
    parts.append(solid(f"bracer_cuff.{side}", tube(b0 + d * np.array([[-.45], [-.3], [.55], [.7]]),
                                                   [R0 * .95, R0 * 1.14, R0 * 1.12, R0 * .95], segs=18),
                       "cuff", f"forearm.{side}", f"bracer{side}"))

    # Hand: loose fist. Fingers curl round the front-back axis so it can also hold the sword.
    hand = [ellipsoid(wr + [s * .1, 0, -1.55], [1.35, 1.75, 1.75], 12, 18, 2.6)]
    for i, y in enumerate((-1.3, -.45, .4, 1.2)):
        L = 1 - .07 * abs(i - 1.2)
        pts = wr + np.array([[s * 1.05, y, -1.9], [s * 1.25, y, -3.1 * L], [s * .35, y, -3.95 * L],
                             [-s * .8, y, -3.5 * L], [-s * 1.0, y, -2.5]])
        hand.append(tube(pts, [.42, .5, .5, .48, .36], segs=10, up=(0, 1, 0)))
    hand.append(tube(wr + np.array([[-s * .5, -1.2, -.7], [-s * .95, -2.0, -1.7], [-s * .7, -1.95, -2.9]]),
                     [.5, .56, .42], segs=10, up=(0, 1, .3)))
    parts.append(solid(f"hand.{side}", merge(*hand), "skin", f"hand.{side}", f"hand{side}"))

    p = a["pauldron"]
    c, rr = mirrored(p["center"], s), np.array(p["radii"])
    dome = ellipsoid([0, 0, 0], rr, 14, 28, 2.1, zmin=-.12)
    ring = loop_tube([[np.cos(q) * rr[0] * 1.02, np.sin(q) * rr[1] * 1.02, -.55] for q in np.linspace(0, 2 * np.pi, 32, endpoint=False)],
                     .62, .42, [[np.cos(q), np.sin(q), 0] for q in np.linspace(0, 2 * np.pi, 32, endpoint=False)], 10, 2.4)
    ang = np.radians(24) * s
    rot = np.array([[np.cos(ang), 0, -np.sin(ang)], [0, 1, 0], [np.sin(ang), 0, np.cos(ang)]])
    for nm, (v, f) in (("pauldron", dome), ("pauldron_rim", ring)):
        v = v @ rot + c
        parts.append(solid(f"{nm}.{side}", (v, f), "steel", f"shoulder.{side}", f"pauldron{side}"))
    return parts


def build_leg(spec, s):
    g, side, parts = spec["legs"], "L" if s > 0 else "R", []
    hip, kn, an, toe = (mirrored(g[k], s) for k in ("hip", "knee", "ankle", "toe"))
    cuff_z = 6.3
    n = 24
    z = np.linspace(hip[2] + 1.0, cuff_z - .5, n)
    zs = [an[2], kn[2], hip[2], hip[2] + 1.5]
    path = np.stack([np.interp(z, zs, [an[i], kn[i], hip[i], hip[i]]) for i in (0, 1)] + [z], 1)
    r = g["trouser_r"]
    rad = Pch([cuff_z - .5, cuff_z + .3, kn[2] - .4, 11.5, hip[2] + 1.0], [r[3] * .84, r[3], r[2], r[1], r[0]])(z)
    v, f = tube(path, rad, segs=22)
    w = smoothstep(-v[:, 2], -kn[2] - 1.6, -kn[2] + 1.4)
    h = smoothstep(v[:, 2], hip[2] - 1.2, hip[2] + 1.0) * .5
    parts.append(solid(f"trouser.{side}", (v, f), "cloth",
                       {"pelvis": h, f"thigh.{side}": (1 - w) * (1 - h), f"shin.{side}": w * (1 - h)}, f"leg{side}"))

    b0, b1 = g["boot_r"]
    shaft = tube(np.linspace([an[0], an[1] - .2, cuff_z], [an[0], an[1], 1.6], 8), np.linspace(b0, b1, 8), segs=18)
    parts.append(solid(f"boot_shaft.{side}", shaft, "boot", f"shin.{side}", f"boot{side}"))
    c = g["cuff_r"]
    cuff = tube(np.array([[an[0], an[1] - .2, zz] for zz in (cuff_z + .35, cuff_z + .2, cuff_z - 1.7, cuff_z - 1.95)]),
                [c * .86, c, c * .98, c * .84], segs=18)
    parts.append(solid(f"boot_cuff.{side}", cuff, "boot_cuff", f"shin.{side}", f"cuff{side}"))
    heel = np.array([an[0] - s * .1, an[1] + 1.7, 1.5])
    t = np.linspace(0, 1, 14)
    path = heel + (np.array([toe[0], toe[1], 1.35]) - heel) * t[:, None]
    env = np.sqrt(np.clip(1 - (2 * t - 1) ** 6, 0.05, 1))
    wx = np.interp(t, [0, .35, .72, 1], [1.75, 1.8, 2.35, 1.9]) * env
    hz = np.interp(t, [0, .3, .6, 1], [2.0, 2.1, 1.75, 1.15]) * env
    v, f = tube(path, wx, hz, 18, up=(0, 0, 1), power=2.5)
    v[:, 2] = np.maximum(v[:, 2], 0.0)
    parts.append(solid(f"boot_foot.{side}", (v, f), "boot", f"foot.{side}", f"boot{side}"))
    return parts


def Pch(x, y):
    from scipy.interpolate import PchipInterpolator
    return PchipInterpolator(x, y)


def build_sword(spec):
    s, fr = spec["sword"], sword_frame(spec)
    d, n, p = fr["dir"], fr["normal"], fr["pommel"]
    e = np.cross(d, n)                                      # edge direction
    parts = [solid("sword_pommel", ellipsoid(p, [s["pommel_r"]] * 3, 10, 14), "clasp", "sword", "sword")]
    g0 = p + d * s["pommel_r"] * .8
    g1 = g0 + d * s["grip_len"]
    k = np.linspace(0, 1, 25)
    parts.append(solid("sword_grip", tube(g0 + (g1 - g0) * k[:, None], .82 + .1 * np.cos(k * 2 * np.pi * 6), segs=12, up=n),
                       "grip", "sword", "sword"))
    gl = s["guard_len"] / 2
    k = np.linspace(-1, 1, 15)
    path = g1 + e * (k * gl)[:, None] + d * (.7 * k ** 2)[:, None]
    parts.append(solid("sword_guard", tube(path, .46 + .24 * abs(k) ** 3, .55, 12, up=n, power=2.8), "guard", "sword", "sword"))
    # Blade: hexagonal section (bevel, flat, bevel) with a real point.
    L = s["length"] - (np.dot(g1 - p, d))
    w, t = s["blade_w"] / 2, s["blade_t"] / 2
    v = []
    for a, k in ((0, .92), (.12, 1.0), (.88, .96), (.94, .74)):
        for ew, nt in ((1, 0), (.45, 1), (-.45, 1), (-1, 0), (-.45, -1), (.45, -1)):
            v.append(g1 + d * L * a + e * w * k * ew + n * t * nt)
    f = grid_faces(4, 6)
    v.append(g1 + d * L)
    f += [(18 + i, 18 + (i + 1) % 6, 24) for i in range(6)] + [tuple(range(6))[::-1]]
    parts.append(solid("sword_blade", (np.array(v), f), "blade", "sword", "sword", smooth=False))
    return parts


def build(spec):
    parts, _ = build_head(spec)
    parts += build_hair(spec) + build_torso(spec)
    for s in (1, -1):
        parts += build_arm(spec, s) + build_leg(spec, s)
    return parts + build_sword(spec)
