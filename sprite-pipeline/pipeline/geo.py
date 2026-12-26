"""Mesh primitives. Everything is plain numpy so shapes can be reasoned about without Blender."""
from dataclasses import dataclass, field

import numpy as np
from scipy.interpolate import PchipInterpolator


@dataclass
class Part:
    """One mesh object: vertices, faces, a material per face, bone weights per vertex, an outline group."""
    name: str
    verts: np.ndarray
    faces: list
    mats: list                      # material name for each face
    weights: dict = field(default_factory=dict)   # bone name -> (N,) array
    group: str = ""                 # parts sharing a group get no ink line between them
    smooth: bool = True


def unit(v):
    v = np.asarray(v, float)
    return v / (np.linalg.norm(v) + 1e-12)


def grid_faces(rows, cols, closed=True, flip=False):
    """Quads for a rows x cols lattice of vertices (closed = columns wrap round)."""
    faces = []
    for r in range(rows - 1):
        for c in range(cols if closed else cols - 1):
            a, b = r * cols + c, r * cols + (c + 1) % cols
            q = (a, b, b + cols, a + cols)
            faces.append(q[::-1] if flip else q)
    return faces


class Profile:
    """A body of revolution-ish shape: superellipse cross-sections stacked along Z."""

    def __init__(self, rows):
        rows = np.array(rows, float)
        self.z0, self.z1 = rows[0, 0], rows[-1, 0]
        self._f = PchipInterpolator(rows[:, 0], rows[:, 1:])

    def at(self, z):
        return self._f(np.clip(z, self.z0, self.z1))

    def point(self, theta, z, off=0.0):
        """theta 0 = front (-Y), +90deg = his left (+X). off pushes outward along the horizontal normal."""
        rx, ry, cy, n = self.at(z)
        s, c = np.sin(theta), np.cos(theta)
        x = rx * np.sign(s) * abs(s) ** (2 / n)
        y = -ry * np.sign(c) * abs(c) ** (2 / n)
        nrm = unit([x / rx ** 2, y / ry ** 2, 0])
        return np.array([x + nrm[0] * off, cy + y + nrm[1] * off, z])

    def front(self, x, z, off=0.0):
        """Project (x, z) onto the front surface. Used for facial features."""
        rx, ry, cy, n = self.at(z)
        u = min(abs(x) / rx, 0.985)
        y = -ry * (1 - u ** n) ** (1 / n)
        nrm = unit([x / rx ** 2, y / ry ** 2, 0])
        return np.array([x + nrm[0] * off, cy + y + nrm[1] * off, z])

    def mesh(self, z0=None, z1=None, rows=24, cols=40, off=0.0):
        z0, z1 = self.z0 if z0 is None else z0, self.z1 if z1 is None else z1
        th = np.linspace(0, 2 * np.pi, cols, endpoint=False)
        v = [self.point(t, z, off) for z in np.linspace(z0, z1, rows) for t in th]
        f = grid_faces(rows, cols)
        f += [tuple(range(cols))[::-1], tuple((rows - 1) * cols + i for i in range(cols))]
        return np.array(v), f


def bezier(p0, p1, p2, n):
    t = np.linspace(0, 1, n)[:, None]
    return (1 - t) ** 2 * p0 + 2 * (1 - t) * t * p1 + t ** 2 * p2


def tube(path, ra, rb=None, segs=16, up=(0, 1, 0), power=2.0, caps=True):
    """Sweep a superellipse along a path. ra = half-size across, rb = half-size along `up`."""
    path = np.asarray(path, float)
    n = len(path)
    ra = np.broadcast_to(ra, n).astype(float)
    rb = ra if rb is None else np.broadcast_to(rb, n).astype(float)
    ups = np.broadcast_to(np.asarray(up, float), (n, 3))
    tan = np.gradient(path, axis=0)
    th = np.linspace(0, 2 * np.pi, segs, endpoint=False)
    s = np.sign(np.sin(th)) * abs(np.sin(th)) ** (2 / power)
    c = np.sign(np.cos(th)) * abs(np.cos(th)) ** (2 / power)
    v = []
    for i in range(n):
        t = unit(tan[i])
        u = unit(ups[i] - t * np.dot(ups[i], t))
        side = np.cross(t, u)
        v.append(path[i] + np.outer(c * ra[i], side) + np.outer(s * rb[i], u))
    f = grid_faces(n, segs)
    if caps:
        f += [tuple(range(segs))[::-1], tuple((n - 1) * segs + i for i in range(segs))]
    return np.concatenate(v), f


def loop_tube(path, ra, rb, ups, segs=12, power=2.0):
    """Like tube(), but the path is a closed loop."""
    path, ups = np.asarray(path, float), np.asarray(ups, float)
    n = len(path)
    tan = np.roll(path, -1, 0) - np.roll(path, 1, 0)
    th = np.linspace(0, 2 * np.pi, segs, endpoint=False)
    s = np.sign(np.sin(th)) * abs(np.sin(th)) ** (2 / power)
    c = np.sign(np.cos(th)) * abs(np.cos(th)) ** (2 / power)
    v = []
    for i in range(n):
        t = unit(tan[i])
        u = unit(ups[i] - t * np.dot(ups[i], t))
        v.append(path[i] + np.outer(c * ra, np.cross(t, u)) + np.outer(s * rb, u))
    f = []
    for r in range(n):
        r2 = (r + 1) % n
        for k in range(segs):
            k2 = (k + 1) % segs
            f.append((r * segs + k, r * segs + k2, r2 * segs + k2, r2 * segs + k))
    return np.concatenate(v), f


def ellipsoid(center, radii, rows=14, cols=24, power=2.0, zmin=-1.0):
    """zmin > -1 cuts the bottom off (in unit-sphere terms), e.g. 0 gives a dome."""
    lat = np.linspace(np.arcsin(zmin) if zmin > -1 else -np.pi / 2 + 0.05, np.pi / 2 - 0.05, rows)
    th = np.linspace(0, 2 * np.pi, cols, endpoint=False)
    e = 2 / power
    sp = lambda a: np.sign(a) * abs(a) ** e
    v = [[sp(np.cos(l)) * sp(np.cos(t)), sp(np.cos(l)) * sp(np.sin(t)), sp(np.sin(l))] for l in lat for t in th]
    f = grid_faces(rows, cols)
    f += [tuple(range(cols))[::-1], tuple((rows - 1) * cols + i for i in range(cols))]
    return np.array(v) * radii + np.asarray(center, float), f


def box(center, size, axes=np.eye(3), bevel=0.25):
    """Chamfered box: 24 vertices, reads as metalwork once shaded."""
    h = np.asarray(size, float) / 2
    b = min(bevel, h.min() * 0.9)
    v, idx = [], {}
    for sx in (-1, 1):
        for sy in (-1, 1):
            for sz in (-1, 1):
                for a in range(3):
                    p = np.array([sx, sy, sz]) * (h - b)
                    p[a] = (sx, sy, sz)[a] * h[a]
                    idx[(sx, sy, sz, a)] = len(v)
                    v.append(p)
    f = []
    for a in range(3):
        u, w = (a + 1) % 3, (a + 2) % 3
        for s in (-1, 1):
            def k(su, sw, ax):
                q = [0, 0, 0]; q[a], q[u], q[w] = s, su, sw
                return idx[(*q, ax)]
            q = [k(-1, -1, a), k(1, -1, a), k(1, 1, a), k(-1, 1, a)]
            f.append(tuple(q if s > 0 else q[::-1]))
    for a in range(3):                        # edge chamfers, running along axis a
        u, w = (a + 1) % 3, (a + 2) % 3
        for su in (-1, 1):
            for sw in (-1, 1):
                def k(sa, ax):
                    q = [0, 0, 0]; q[a], q[u], q[w] = sa, su, sw
                    return idx[(*q, ax)]
                q = [k(-1, u), k(1, u), k(1, w), k(-1, w)]
                f.append(tuple(q if su * sw < 0 else q[::-1]))
    for sx in (-1, 1):
        for sy in (-1, 1):
            for sz in (-1, 1):
                q = [idx[(sx, sy, sz, a)] for a in range(3)]
                f.append(tuple(q if sx * sy * sz > 0 else q[::-1]))
    return np.array(v) @ np.asarray(axes, float) + np.asarray(center, float), f


def decal(surface, cx, cz, w, h, off, power=2.6, rings=4, segs=24):
    """A thin patch hugging `surface(x, z, off)`: eyes, brows, mouth."""
    v = [surface(cx, cz, off)]
    th = np.linspace(0, 2 * np.pi, segs, endpoint=False)
    for r in range(1, rings + 1):
        for t in th:
            s, c = np.sin(t), np.cos(t)
            x = np.sign(c) * abs(c) ** (2 / power) * w / 2 * r / rings
            z = np.sign(s) * abs(s) ** (2 / power) * h / 2 * r / rings
            v.append(surface(cx + x, cz + z, off))
    f = [(0, 1 + k, 1 + (k + 1) % segs) for k in range(segs)]
    for r in range(rings - 1):
        for k in range(segs):
            a, b = 1 + r * segs + k, 1 + r * segs + (k + 1) % segs
            f.append((a, a + segs, b + segs, b))
    return np.array(v), f


def merge(*meshes):
    v, f, n = [], [], 0
    for mv, mf in meshes:
        v.append(mv)
        f += [tuple(i + n for i in q) for q in mf]
        n += len(mv)
    return np.concatenate(v), f


def smoothstep(x, a, b):
    t = np.clip((np.asarray(x, float) - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)
