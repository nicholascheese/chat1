# Sprite pipeline

Text spec -> 3D model -> rig -> animation -> pixel-art sprite sheets, all from code.

```
pip install -r requirements.txt               # includes Blender as a Python module (Python 3.13)
python build.py characters/hero               # everything, about 30 seconds
python build.py characters/hero --preview     # only output/comparison.png, about 2 seconds
python check.py characters/hero               # sheet checks; add --model to check the glb instead
```

| File in `characters/hero/output/` | What it is |
| --- | --- |
| `idle.png` `walk.png` `run.png` `attack.png` | Sprite sheets. Row = direction (S, SE, E, NE, N, NW, W, SW), column = frame |
| `atlas.json` | Cell size, frame count, fps, loop flag and ground pivot for each sheet |
| `*.gif` | Previews of all eight directions |
| `hero.blend` / `hero.glb` | The rigged model with all four animations |
| `comparison.png` | Reference sprite, our sprite, the model unpixelated |
| `model_turnaround.png` | Clean views of the model |

To change the character, edit `characters/hero/spec.json` and rebuild. Don't paint on the outputs, they are overwritten.

How the stages fit together: `pipeline/model.py` (shapes), `anim.py` (skeleton, IK, poses), `rig.py` (Blender
armature, skinning, export), `render.py` (camera and data passes), `pixelate.py` (the 2D look), `sheet.py` (packing).
