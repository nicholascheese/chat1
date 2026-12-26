#!/usr/bin/env python3
"""Spec -> 3D model -> rig -> animation -> pixel sprites -> sheets.

  python build.py characters/hero               full build
  python build.py characters/hero --preview     only the comparison against the reference (seconds)
  python build.py characters/hero --anim walk   only some animations
"""
import argparse
import json
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
import os

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
from pipeline import sheet                                       # noqa: E402
from pipeline.pixelate import pixelate                           # noqa: E402
from pipeline.render import Camera                               # noqa: E402
from pipeline.rig import Character                               # noqa: E402


@contextmanager
def quiet():
    """Blender prints a line per render from C; hide it."""
    sys.stdout.flush()
    old, null = os.dup(1), os.open(os.devnull, os.O_WRONLY)
    os.dup2(null, 1)
    try:
        yield
    finally:
        sys.stdout.flush()
        os.dup2(old, 1)
        os.close(old)
        os.close(null)


def comparison(folder, out, ours, clean):
    """Reference sprite | our sprite | the same model without pixelation."""
    ref_png, bg = folder / "reference" / "target_native.png", (74, 92, 62)
    panels = [sheet.on(sheet.upscale(ours, 12), bg), sheet.on(clean, bg)]
    if ref_png.exists():
        ref = np.asarray(Image.open(ref_png).convert("RGBA"))
        pad = np.zeros((64, 64, 4), np.uint8)
        pad[58 - ref.shape[0]:58, 15:15 + ref.shape[1]] = ref
        panels.insert(0, sheet.on(sheet.upscale(pad, 12), bg))
    Image.fromarray(np.concatenate(panels, 1)).save(out / "comparison.png")
    print("comparison.png")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("character", type=Path)
    ap.add_argument("--preview", action="store_true")
    ap.add_argument("--anim", nargs="*")
    ap.add_argument("--serial", action="store_true", help="one process instead of one per animation")
    a = ap.parse_args()
    spec = json.loads((a.character / "spec.json").read_text())
    out = a.character / "output"
    out.mkdir(exist_ok=True)

    # Animations are independent, so render each in its own process.
    kids = []
    if not (a.preview or a.anim or a.serial):
        kids = [subprocess.Popen([sys.executable, __file__, str(a.character), "--anim", n]) for n in spec["animations"]]

    with quiet():
        char = Character(spec)
        char.bake()
        cam = Camera(char)
    ss = spec["style"]["supersample"]

    def sprite(name, i, yaw, cell, pivot):
        with quiet():
            p = cam.shoot(name, i, yaw, cell, pivot, ss)
        return pixelate(spec, p, ss, cam.pitch)

    def cel(yaw, name="idle", i=0, k=12):
        """The same filter with no pixelation: a clean cel-shaded view of the model."""
        with quiet():
            p = cam.shoot(name, i, yaw, 64, (32, 56), k)
        return pixelate(spec, p, 1, cam.pitch, line_width=3)

    # Side by side with the reference sprite, at true sprite scale.
    if not a.anim:
        r = spec["reference_view"]
        ours = sprite(r["animation"], r["frame"], r["yaw_deg"], 64, (32, 56))
        Image.fromarray(ours).save(out / "reference_view.png")
        comparison(a.character, out, ours, cel(r["yaw_deg"]))
    if a.preview:
        return
    bg = (74, 92, 62)
    if not a.anim:
        views = [sheet.on(cel(y), bg) for y in (0, 45, 90, 180, 270)]
        Image.fromarray(np.concatenate(views, 1)).save(out / "model_turnaround.png")
        print("model_turnaround.png")
    for name, an in spec["animations"].items():
        if kids or (a.anim and name not in a.anim):
            continue
        rows = [[sprite(name, i, yaw, an["cell"], an["pivot"]) for i in range(an["frames"])] for yaw in spec["directions"].values()]
        sheet.save_sheet(rows, out / f"{name}.png")
        grid = [np.concatenate([np.concatenate([rows[d][i] for d in half], 1) for half in ((0, 1, 2, 3), (4, 5, 6, 7))], 0)
                for i in range(an["frames"])]
        sheet.save_gif(grid, out / f"{name}.gif", an["fps"], scale=4 if an["cell"] <= 64 else 2)
        print(f"{name}.png  {an['frames']} frames x {len(rows)} directions")
    sheet.save_atlas(spec, out / "atlas.json")
    if not a.anim:
        with quiet():
            char.export(out)
        print(f"{spec['name']}.blend, {spec['name']}.glb")
    if any([k.wait() for k in kids]):
        sys.exit("an animation failed to render")


if __name__ == "__main__":
    main()
