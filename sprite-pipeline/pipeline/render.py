"""Step 5a: the "camera". Cycles writes data passes (material, group, normal, depth, light), not a picture."""
import os
import tempfile

import bpy
import numpy as np
import OpenEXR
from mathutils import Vector


class Camera:
    def __init__(self, char):
        self.c, self.scene = char, char.scene
        s, st = self.scene, char.spec["style"]
        self.pitch = np.radians(char.spec["camera"]["pitch_deg"])
        cam = bpy.data.cameras.new("sprite_cam")
        cam.type = "ORTHO"
        self.cam = bpy.data.objects.new("sprite_cam", cam)
        s.collection.objects.link(self.cam)
        s.camera = self.cam
        sun = bpy.data.lights.new("key", "SUN")
        sun.energy, sun.angle = np.pi, 0
        self.sun = bpy.data.objects.new("key", sun)
        self.sun.rotation_euler = Vector(st["light_dir"]).to_track_quat("Z", "Y").to_euler()
        s.collection.objects.link(self.sun)

        s.render.engine = "CYCLES"
        s.cycles.device = "CPU"
        s.cycles.samples = 1
        s.cycles.use_adaptive_sampling = False
        s.cycles.use_denoising = False
        s.cycles.max_bounces = 0
        s.cycles.pixel_filter_type = "BOX"
        s.cycles.filter_width = .01
        s.render.film_transparent = True
        s.render.use_persistent_data = True
        s.render.resolution_percentage = 100
        vl = s.view_layers[0]
        vl.use_pass_z = vl.use_pass_normal = vl.use_pass_diffuse_direct = True
        vl.use_pass_object_index = vl.use_pass_material_index = True
        im = s.render.image_settings
        if hasattr(im, "media_type"):
            im.media_type = "MULTI_LAYER_IMAGE"
        im.file_format = "OPEN_EXR_MULTILAYER"
        im.color_depth = "32"
        im.exr_codec = "NONE"
        self.tmp = os.path.join(tempfile.mkdtemp(prefix="sprite_"), "f.exr")

    def shoot(self, name, i, yaw, cell, pivot, scale):
        """One frame at cell*scale pixels. pivot = pixel in the cell where the ground point sits."""
        s, u, p = self.scene, self.c.u, self.pitch
        self.c.show(name, i, yaw)
        s.render.resolution_x = s.render.resolution_y = cell * scale
        self.cam.data.ortho_scale = cell * u
        fwd = Vector((0, np.cos(p), -np.sin(p)))
        up = Vector((0, np.sin(p), np.cos(p)))
        centre = Vector((1, 0, 0)) * ((cell / 2 - pivot[0]) * u) + up * ((pivot[1] - cell / 2) * u)
        self.cam.location = centre - fwd * 10
        self.cam.data.clip_end = 40
        self.cam.rotation_euler = (np.pi / 2 - p, 0, 0)
        s.render.filepath = self.tmp
        bpy.ops.render.render(write_still=True)
        return self._read(cell * scale)

    def _read(self, n):
        ch = {k: v for part in OpenEXR.File(self.tmp, separate_channels=True).parts for k, v in part.channels.items()}

        def get(*ends):
            for k, v in ch.items():
                if any(k.endswith(e) for e in ends):
                    return np.asarray(v.pixels, np.float32).reshape(n, n)
            raise KeyError(f"{ends} not in {list(ch)}")
        return {
            "mat": np.rint(get("Material Index.X", "IndexMA.X", "Material Index.V")).astype(int),
            "group": np.rint(get("Object Index.X", "IndexOB.X", "Object Index.V")).astype(int),
            "depth": get("Depth.Z", "Depth.V") / self.c.u,
            "normal": np.stack([get(f"Normal.{a}") for a in "XYZ"], -1),
            "light": get("Diffuse Direct.R", "DiffDir.R"),
            "alpha": get("Combined.A"),
        }
