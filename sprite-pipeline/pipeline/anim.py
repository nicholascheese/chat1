"""Step 4b: poses as pure maths. pose(spec, anim, i) -> {bone: (head position, 3x3 rotation from rest)}.

Legs and the sword arm are solved with two-bone IK, so feet plant and the hand really holds the grip.
Forward is -Y, so a forward swing of a hanging limb is a negative rotation about X.
"""
import numpy as np

from .geo import unit
from .model import mirrored, sword_frame

TAU = 2 * np.pi


def rx(a): c, s = np.cos(a), np.sin(a); return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])
def ry(a): c, s = np.cos(a), np.sin(a); return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
def rz(a): c, s = np.cos(a), np.sin(a); return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


def euler(x=0, y=0, z=0):
    """Degrees. x: + leans back, - leans forward. y: + tilts to his left. z: + turns to his left."""
    return rz(np.radians(z)) @ ry(np.radians(y)) @ rx(np.radians(x))


def skeleton(spec):
    """Ordered {bone: (head, tail, parent)} in rest pose."""
    a, g, k = spec["arms"], spec["legs"], spec["skirt"]
    P = lambda *p: np.array(p, float)
    b = {
        "root": (P(0, 0, 0), P(0, 0, 4), None),
        "pelvis": (P(0, .3, 15), P(0, .3, 18), "root"),
        "spine": (P(0, .3, 18), P(0, .3, 21.5), "pelvis"),
        "chest": (P(0, .3, 21.5), P(0, .2, 26), "spine"),
        "neck": (P(0, .2, 26), P(0, 0, 29), "chest"),
        "head": (P(0, 0, 29), P(0, 0, 44), "neck"),
    }
    hb = spec["headband"]
    az = np.radians(hb["knot_azimuth"])
    knot = P(7.4 * np.sin(az), -7.4 * np.cos(az), np.mean(hb["z"]))
    tip = np.mean([t["tip"] for t in hb["tails"]], 0)
    b["tail.1"] = (knot, (knot + tip) / 2, "head")
    b["tail.2"] = ((knot + tip) / 2, tip, "tail.1")
    for s, d in ((1, "L"), (-1, "R")):
        sh, el, wr = (mirrored(a[n], s) for n in ("shoulder", "elbow", "wrist"))
        hip, kn, an, toe = (mirrored(g[n], s) for n in ("hip", "knee", "ankle", "toe"))
        b[f"shoulder.{d}"] = (P(s * 1.5, .3, 25.2), sh, "chest")
        b[f"upper_arm.{d}"] = (sh, el, f"shoulder.{d}")
        b[f"forearm.{d}"] = (el, wr, f"upper_arm.{d}")
        b[f"hand.{d}"] = (wr, wr - P(0, 0, a["hand_len"]), f"forearm.{d}")
        b[f"thigh.{d}"] = (hip, kn, "pelvis")
        b[f"shin.{d}"] = (kn, an, f"thigh.{d}")
        b[f"foot.{d}"] = (an, toe, f"shin.{d}")
        for f, y in (("F", -1), ("B", 1)):
            b[f"skirt.{f}{d}"] = (P(s * 2.6, y * 2.6 + .2, k["z"][0]), P(s * 3.6, y * 4 + .2, k["z"][1]), "pelvis")
    fr = sword_frame(spec)
    b["sword"] = (fr["grip"], fr["grip"] + fr["dir"] * 12, "root")
    return b


def frame(x, hint):
    """Orthonormal frame with first axis x and second axis as close to hint as possible."""
    x = unit(x)
    y = unit(np.asarray(hint, float) - x * np.dot(hint, x))
    return np.stack([x, y, np.cross(x, y)], 1)


class Solver:
    def __init__(self, spec):
        self.spec, self.sk = spec, skeleton(spec)
        self.out = {"root": (np.zeros(3), np.eye(3))}

    def rest(self, b): return self.sk[b][0]

    def fk(self, b, local=np.eye(3), move=(0, 0, 0)):
        """Attach b to its parent, with an extra rotation expressed in rest axes."""
        pp, pd = self.out[self.sk[b][2]]
        pos = pp + pd @ (self.rest(b) - self.rest(self.sk[b][2])) + np.asarray(move, float)
        self.out[b] = (pos, pd @ local)
        return self.out[b]

    def ik(self, upper, lower, end, target, pole):
        """Two-bone IK: put the head of `end` at target, bending towards pole."""
        start, _ = self.fk(upper)
        r0, r1, r2 = self.rest(upper), self.rest(lower), self.rest(end)
        l1, l2 = np.linalg.norm(r1 - r0), np.linalg.norm(r2 - r1)
        v = np.asarray(target, float) - start
        d = np.clip(np.linalg.norm(v), abs(l1 - l2) + .3, (l1 + l2) * .999)
        v = unit(v)
        k = (l1 ** 2 - l2 ** 2 + d ** 2) / (2 * d)
        side = unit(np.asarray(pole, float) - v * np.dot(pole, v))
        mid = start + v * k + side * np.sqrt(max(l1 ** 2 - k ** 2, 0))
        tip = start + v * d
        # Rest pole: arms bend back, legs bend forward, matching the callers' poles.
        rp = np.array([0, 1.0, 0]) if "arm" in upper else np.array([0, -1.0, 0])
        bend = lambda x: x
        self.out[upper] = (start, frame(mid - start, bend(side)) @ frame(r1 - r0, rp).T)
        self.out[lower] = (mid, frame(tip - mid, side) @ frame(r2 - r1, rp).T)
        return tip


def solve(spec, p):
    """p holds the pose parameters; see the animations below for what they mean."""
    S = Solver(spec)
    S.fk("pelvis", euler(*p.get("pelvis_rot", (0, 0, 0))), p.get("pelvis", (0, 0, 0)))
    S.fk("spine", euler(*p.get("spine", (0, 0, 0))))
    S.fk("chest", euler(*p.get("chest", (0, 0, 0))))
    S.fk("neck", euler(*p.get("neck", (0, 0, 0))))
    S.fk("head", euler(*p.get("head", (0, 0, 0))))
    sway = p.get("tails", (0, 0))
    S.fk("tail.1", euler(sway[0], sway[1], 0))
    S.fk("tail.2", euler(sway[0] * 1.2, sway[1] * 1.2, 0))

    thigh = {}
    for s, d in ((1, "L"), (-1, "R")):
        # Legs
        f = p["foot"][d]
        an = S.rest(f"foot.{d}")
        pos = np.array([s * f.get("x", an[0] * s), an[1] + f.get("y", 0), an[2] + f.get("lift", 0)])
        rot = euler(z=s * f.get("out", 8)) @ euler(x=f.get("pitch", 0))
        # Pitch about the ball of the foot (heel up) or the heel (toe up) rather than the ankle.
        piv = np.array([0, -3.2, -an[2]]) if f.get("pitch", 0) > 0 else np.array([0, 1.6, -an[2]])
        flat = euler(z=s * f.get("out", 8))
        pos = pos + flat @ piv - rot @ piv
        tip = S.ik(f"thigh.{d}", f"shin.{d}", f"foot.{d}", pos, euler(z=s * f.get("out", 8)) @ [0, -1, 0])
        S.out[f"foot.{d}"] = (tip, rot)
        v = S.out[f"shin.{d}"][0] - S.out[f"thigh.{d}"][0]
        thigh[d] = np.degrees(np.arctan2(-v[1], -v[2]))          # + = forward
        # Arms
        S.fk(f"shoulder.{d}", euler(*p.get(f"shoulder_{d}", (0, 0, 0))))
        a = p.get(f"arm_{d}")
        if a:
            S.fk(f"upper_arm.{d}", euler(-a.get("swing", 0), -s * a.get("out", 0), s * a.get("twist", 0)))
            S.fk(f"forearm.{d}", euler(-a.get("bend", 0)))
            S.fk(f"hand.{d}", euler(-a.get("hand", 0)))
    fr = sword_frame(spec)
    if "grip" in p:                                             # sword in the right hand
        g, B = np.array(p["grip"], float), unit(p["blade"])
        sh = S.out["shoulder.R"][0]
        K = frame(B, p.get("knuckle", g - sh))[:, 1]
        Dh = frame(B, K) @ frame([0, -1, 0], [0, 0, -1]).T      # rest hand: grip axis -Y, knuckles -Z
        wr = S.rest("hand.R")
        gl = np.array([0, 0, -2.5])                             # centre of the fist
        tip = S.ik("upper_arm.R", "forearm.R", "hand.R", g - Dh @ gl, p.get("elbow", (-1, .4, -.5)))
        S.out["hand.R"] = (tip, Dh)
        S.out["sword"] = (tip + Dh @ gl, frame(B, K) @ frame(fr["dir"], np.cross(fr["dir"], fr["normal"])).T)
    else:                                                       # sword rides on the back
        cp, cd = S.out["chest"]
        S.out["sword"] = (cp + cd @ (S.rest("sword") - S.rest("chest")), cd)
    kick = p.get("skirt", 0)
    for s, d in ((1, "L"), (-1, "R")):
        fwd, back = max(thigh[d], 0), max(-thigh[d], 0)
        S.fk(f"skirt.F{d}", euler(-fwd * .95 + kick * .3, 0, 0))
        S.fk(f"skirt.B{d}", euler(back * .6 + kick, 0, 0))
    return S.out


# ---------------------------------------------------------------- animations

def idle(i, n):
    t = i / n
    br = np.sin(TAU * t)                                        # breath
    lag = np.sin(TAU * (t - .18))
    return {
        "pelvis": (-.3, 0, -.25 - .22 * (1 - br) / 2), "pelvis_rot": (0, 0, 0),
        "spine": (0, 0, 0), "chest": (1.0 * br, 0, 0), "head": (-1.2 * br + 3, 0, 0),
        "shoulder_L": (0, -1.5 * br, 0), "shoulder_R": (0, 1.5 * br, 0),
        "arm_L": {"swing": 2 + lag, "out": 1 + 1.2 * br, "bend": 10 + 2 * lag},
        "arm_R": {"swing": 5 + lag, "out": 5 + 1.2 * br, "bend": 16 + 2 * lag},
        "foot": {"L": {"x": 4.2, "y": .9, "out": 24}, "R": {"x": 4.9, "y": -2.2, "out": 16}},
        "tails": (5 * lag, 5 * lag), "skirt": 1.2 * lag,
    }


def step(p, stride, lift, stance, toe_off, strike):
    """Foot path for one leg at phase p. Returns y offset (- = forward), lift, pitch (+ = heel up)."""
    p %= 1
    if p < stance:
        u = p / stance
        return {"y": -stride + 2 * stride * u, "lift": 0,
                "pitch": -strike * max(0, 1 - u * 5) + toe_off * max(0, (u - .62) / .38) ** 1.3}
    u = (p - stance) / (1 - stance)
    e = u * u * (3 - 2 * u)
    return {"y": stride - 2 * stride * e, "lift": lift * np.sin(np.pi * min(u * 1.12, 1)) ** 1.1,
            "pitch": toe_off * (1 - u) ** 1.4 - strike * u ** 3}


def gait(i, n, stride, lift, stance, toe_off, strike, bob, drop, lean, arm, bend, twist, bob_phase, wind, x):
    t = i / n
    c = np.cos(TAU * t)                                         # +1 when the left foot lands in front
    L = {**step(t, stride, lift, stance, toe_off, strike), "x": x, "out": 6}
    R = {**step(t + .5, stride, lift, stance, toe_off, strike), "x": x, "out": 6}
    b = np.cos(2 * TAU * (t - bob_phase))
    sw = np.cos(TAU * (t - .06))
    lag = np.cos(2 * TAU * (t - bob_phase - .14))
    return {
        "pelvis": (.35 * np.sin(TAU * t), 0, -drop + bob * b), "pelvis_rot": (-lean * .4, 0, -twist * .6 * c),
        "spine": (-lean * .3, 0, twist * .5 * c), "chest": (-lean * .3, 0, twist * 1.1 * c),
        "neck": (lean * .4, 0, -twist * .5 * c), "head": (lean * .45 + 1.2 * lag, 0, -twist * .5 * c),
        "arm_L": {"swing": -arm * sw + lean * .3, "out": 7, "bend": bend + arm * .35 * max(-sw, 0)},
        "arm_R": {"swing": arm * sw + lean * .3, "out": 7, "bend": bend + arm * .35 * max(sw, 0)},
        "foot": {"L": L, "R": R},
        "tails": (wind + 8 * lag, 6 * np.sin(TAU * t)), "skirt": wind * .35 + 3 * lag,
    }


def walk(i, n):
    return gait(i, n, stride=4.8, lift=2.6, stance=.58, toe_off=34, strike=16, bob=-.55, drop=.95, lean=4, arm=26,
                bend=18, twist=6, bob_phase=0, wind=10, x=3.0)


def run(i, n):
    return gait(i, n, stride=6.2, lift=5.4, stance=.38, toe_off=52, strike=10, bob=-1.0, drop=1.2, lean=17, arm=52,
                bend=72, twist=11, bob_phase=.17, wind=34, x=2.6)


# Hand-keyed greatsword cut: reach, draw, wind up, three frames of swing, hold, recover, sheathe.
ATTACK = [
    dict(grip=None, blade=None, elbow=(-1, -.2, .6), chest=(2, 0, -10), pelvis=(-.4, .3, -.6), head=(0, 0, 10), lean=0, R=-2.2, L=.9),
    dict(grip=(-10.5, .5, 36.5), blade=(.42, .72, -.42), elbow=(-1, .2, .3), chest=(5, 0, -18), pelvis=(-.6, .9, -.8), head=(-3, 0, 14), lean=2, R=-2.0, L=1.0),
    dict(grip=(-9.5, 1.5, 38), blade=(-.35, .72, .62), elbow=(-1, .5, .2), chest=(8, 0, -24), pelvis=(-.8, 1.5, -1.4), head=(-6, 0, 20), lean=3, R=-1.6, L=.6),
    dict(grip=(-9.5, -5.5, 32), blade=(-.80, -.25, .53), elbow=(-1, .3, 0), chest=(-6, 0, -4), pelvis=(-.2, -1.0, -1.4), head=(2, 0, 4), lean=-6, R=-2.4, L=-3.2, liftL=1.6),
    dict(grip=(-1.0, -11.0, 23), blade=(.35, -.90, -.23), elbow=(-1, .2, -.4), chest=(-14, 0, 18), pelvis=(.4, -3.0, -2.6), head=(8, 0, -14), lean=-9, R=1.2, L=-6.0),
    dict(grip=(4.5, -9.5, 15.5), blade=(.88, -.30, -.33), elbow=(-.6, -.2, -1), chest=(-16, 0, 32), pelvis=(.8, -3.4, -3.2), head=(10, 0, -24), lean=-10, R=2.2, L=-6.0),
    dict(grip=(5.2, -8.6, 15.0), blade=(.93, -.14, -.33), elbow=(-.6, -.2, -1), chest=(-15, 0, 35), pelvis=(.8, -3.2, -3.3), head=(9, 0, -26), lean=-9, R=2.2, L=-6.0),
    dict(grip=(-6.5, -6.0, 26), blade=(-.35, -.30, .88), elbow=(-1, .3, -.4), chest=(-3, 0, 6), pelvis=(.1, -1.2, -1.4), head=(2, 0, -4), lean=-3, R=0, L=-2.4),
    dict(grip=(-11.0, 2.0, 35.5), blade=(.50, .58, -.55), elbow=(-1, 0, .5), chest=(3, 0, -12), pelvis=(-.3, .2, -.6), head=(-1, 0, 10), lean=0, R=-1.6, L=.6),
]
# The swing plane is tilted so that no camera direction sees it edge-on.
SMEAR = {4: (3, 4), 5: (4, 5)}                                  # frame: (blade pose from, to)


def attack(i, n, spec):
    k = ATTACK[i]
    fr = sword_frame(spec)
    c = k["chest"]
    return {
        "pelvis": k["pelvis"], "pelvis_rot": (k["lean"] * .4, 0, c[2] * .25), "spine": (c[0] * .4, 0, c[2] * .35),
        "chest": (c[0] * .6, 0, c[2] * .5), "head": k["head"],
        "grip": fr["grip"] if k["grip"] is None else k["grip"], "blade": fr["dir"] if k["blade"] is None else k["blade"],
        "elbow": k["elbow"], "shoulder_R": (0, [16, 20, 22, 14, 0, 0, 0, 8, 18][i], 0),
        "arm_L": {"swing": 14 - c[2] * 1.3, "out": 16 + abs(c[2]) * .5, "bend": 40},
        "foot": {"L": {"x": 4.0, "y": k["L"], "out": 14, "lift": k.get("liftL", 0)},
                 "R": {"x": 4.6, "y": k["R"], "out": 20, "pitch": max(0, k["R"]) * 9}},
        "tails": ([4, 8, 14, -10, 30, 22, 8, -6, 2][i], [2, 6, 10, -6, -18, -16, -6, 4, 2][i]), "skirt": [0, 2, 4, 6, 14, 10, 4, 0, 0][i],
    }


def pose(spec, name, i):
    n = spec["animations"][name]["frames"]
    p = attack(i, n, spec) if name == "attack" else {"idle": idle, "walk": walk, "run": run}[name](i, n)
    return solve(spec, p)


def smear_mesh(spec, i, steps=18):
    """Crescent swept by the outer blade between two attack frames."""
    a, b = (pose(spec, "attack", k)["sword"] for k in SMEAR[i])
    d0 = sword_frame(spec)["dir"]
    da, db = a[1] @ d0, b[1] @ d0
    ang = np.arccos(np.clip(np.dot(da, db), -1, 1))
    L = spec["sword"]["length"] - spec["sword"]["grip_len"] * .6 - 1.5
    v = []
    for t in np.linspace(0, .97, steps):
        d = unit((np.sin((1 - t) * ang) * da + np.sin(t * ang) * db) / np.sin(ang))
        g = a[0] + (b[0] - a[0]) * t
        w = .55 * t ** 1.3
        v += [g + d * L * (1 - w), g + d * L * (1 - w * .4), g + d * L]
    f, m = [], []
    for k in range(3 * (steps - 1)):
        if k % 3 < 2:
            f.append((k, k + 1, k + 4, k + 3))
            m.append(("fx", "fx_core")[k % 3])
    return np.array(v), f, m
