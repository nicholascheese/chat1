---
name: character-sprites
description: Create or change a game character as animated pixel-art sprite sheets by going through a 3D model (text spec, Blender model in code, rig, animation, pixel filter, sheets). Use when asked to make, replicate, restyle, re-pose or animate a sprite character, or to change anything about the hero in sprite-pipeline/.
---

# Character sprites through 3D

The code is in `sprite-pipeline/`. Read its README for commands and outputs. The spec is the source of truth:
**change `spec.json` first, then rebuild**. Never edit outputs by hand.

## Changing an existing character
1. Edit `characters/<name>/spec.json`: the prose in `description` and the numbers that implement it.
   Colours, proportions, hair clumps, light, ink and camera are all there.
2. `python build.py characters/<name> --preview`, then **look at** `output/comparison.png`. Repeat until right.
3. Full build, then `check.py` with and without `--model` (run the two in parallel).
4. Look at every sheet, enlarged. Checks do not catch a hidden eye or a collapsed shoulder.

New shapes (cape, shield, long hair) go in `pipeline/model.py` as a `Part` with bone weights that sum to 1.
New motions go in `pipeline/anim.py`, plus an entry in the spec's `animations`.

## Making a new character from a picture
1. `extract_reference.py` recovers the true pixels of a screenshot. Cut out the background, save it as
   `reference/target_native.png`, and take each material's colour ramp from it.
2. Copy the hero's spec. Work in sprite pixels (1 unit = 1 pixel), and measure heights from the reference.
3. Set `reference_view.yaw_deg` to the way the reference faces, then iterate with `--preview`.
   Fix in this order: silhouette, proportions, colour values, ink lines, small features.
4. The builder makes chibi humanoids. Other body plans need new code in `model.py` and `anim.py`.

An image model can supply extra views if one is available. It is optional: `model_turnaround.png` does that job.

## What makes it read as pixel art
- Vote for one material per pixel, then shade. Averaging colours gives mush.
- Snap light to a short ramp for each material. Only spec colours may appear, and alpha is on or off.
- Small features vanish in the vote, so give them `priority` above 1 (eyes 1.7).
- Ink is one pixel outside the silhouette. Inside, `ink_depth` sets the depth step that earns a line, keyed by the
  material in front. Too low and thin parts are swallowed. `crease` darkens same-material overlaps instead.
- Cast shadows can hide the face. Lower that material's `cuts` rather than moving the light.
- A swing plane that contains the camera direction makes the blade and its trail vanish. Tilt it.
- Armour over a joint that turns a lot should follow one bone. Blended weights make it collapse.
