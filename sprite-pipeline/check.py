#!/usr/bin/env python3
"""Sanity checks on built output. python check.py characters/hero [--model]"""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

folder = Path(sys.argv[1])
spec, out, bad = json.loads((folder / "spec.json").read_text()), folder / "output", []


def check(ok, msg):
    print(("ok    " if ok else "FAIL  ") + msg)
    if not ok:
        bad.append(msg)


if "--model" in sys.argv:                     # does the exported model load, with every clip and the full rig?
    import bpy
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(out / f"{spec['name']}.glb"))
    acts = {a.name.split("_" + spec["name"])[0] for a in bpy.data.actions}
    check(set(spec["animations"]) <= acts, f"glb has clips {sorted(acts)}")
    arm = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    check(len(arm) == 1, f"glb has one armature ({len(arm[0].data.bones) if arm else 0} bones)")
    me = [o for o in bpy.data.objects if o.type == "MESH" and o.parent in arm]
    tris = sum(len(p.vertices) - 2 for o in me for p in o.data.polygons)
    check(len(me) > 30, f"glb has {len(me)} skinned meshes, {tris} triangles")
else:
    pal = {spec["style"]["outline"]}
    for m in spec["materials"].values():
        pal |= set(m["ramp"]) | {m.get("line", spec["style"]["outline"])}
    for name, a in spec["animations"].items():
        c, im = a["cell"], np.asarray(Image.open(out / f"{name}.png"))
        check(im.shape == (c * len(spec["directions"]), c * a["frames"], 4), f"{name}: sheet size {im.shape[1]}x{im.shape[0]}")
        fr = im.reshape(-1, c, a["frames"], c, 4).swapaxes(1, 2)
        al = fr[..., 3]
        edge = al[..., 0, :].any() or al[..., -1, :].any() or al[..., :, 0].any() or al[..., :, -1].any()
        check(not edge, f"{name}: nothing touches a cell edge")
        check(set(np.unique(al)) <= {0, 255}, f"{name}: no half-transparent pixels")
        cols = {"#%02x%02x%02x" % tuple(p) for p in np.unique(fr[al > 0][:, :3], axis=0)}
        check(cols <= pal, f"{name}: {len(cols)} colours, all from the spec")
        low = np.array([[np.nonzero(f.any(1))[0].max() for f in d] for d in al])
        print(f"      {name}: lowest pixel per direction, spread over frames: {np.ptp(low, 1).tolist()}")
sys.exit(1 if bad else 0)
