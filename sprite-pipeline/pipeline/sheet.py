"""Step 6: pack frames into sheets, an engine-readable atlas and preview GIFs."""
import json

import numpy as np
from PIL import Image


def save_sheet(frames, path):
    """frames[row][col] -> one PNG, a row per direction."""
    Image.fromarray(np.concatenate([np.concatenate(r, 1) for r in frames], 0)).save(path, optimize=True)


def upscale(a, k):
    return np.repeat(np.repeat(a, k, 0), k, 1)


def on(a, bg):
    m = a[..., 3:] / 255
    return (a[..., :3] * m + np.array(bg) * (1 - m)).astype(np.uint8)


def save_gif(frames, path, fps, scale=6, bg=(74, 92, 62)):
    ims = [Image.fromarray(upscale(on(f, bg), scale)).convert("P", palette=Image.Palette.ADAPTIVE, colors=128) for f in frames]
    ims[0].save(path, save_all=True, append_images=ims[1:], duration=round(1000 / fps), loop=0, disposal=1)


def save_atlas(spec, path):
    a = {"name": spec["name"], "directions": list(spec["directions"]), "layout": "row = direction, column = frame",
         "animations": {n: {"image": f"{n}.png", "frame_width": v["cell"], "frame_height": v["cell"], "frames": v["frames"],
                            "fps": v["fps"], "loop": v["loop"], "pivot_px": v["pivot"]} for n, v in spec["animations"].items()}}
    path.write_text(json.dumps(a, indent=2) + "\n")
