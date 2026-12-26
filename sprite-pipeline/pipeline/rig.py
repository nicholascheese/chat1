"""Steps 3-4 inside Blender: meshes, materials, armature, skinning, baked keyframes, export."""
import bpy
import numpy as np
from mathutils import Matrix

from . import anim, model


def srgb_to_linear(h):
    c = np.array([int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)])
    return np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4)


class Character:
    def __init__(self, spec):
        self.spec, self.u = spec, spec["meters_per_unit"]
        bpy.ops.wm.read_factory_settings(use_empty=True)
        self.scene = bpy.context.scene
        self.scene.name = spec["name"]
        self.mat_index = {m: i + 1 for i, m in enumerate(spec["materials"])}
        self.groups = {}
        self.meshes, self.fx = [], []
        self._materials()
        self._armature()
        for p in model.build(spec):
            self.meshes.append(self._mesh(p))

    def _materials(self):
        for name, m in self.spec["materials"].items():
            mat = bpy.data.materials.new(name)
            mat.use_nodes = True
            mat.pass_index = self.mat_index[name]
            bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
            col = srgb_to_linear(m["ramp"][-2] if len(m["ramp"]) > 2 else m["ramp"][-1])
            bsdf.inputs["Base Color"].default_value = (*col, 1)
            bsdf.inputs["Roughness"].default_value = .45 if m.get("specular") else .9
            mat.diffuse_color = (*col, 1)

    def _armature(self):
        self.sk = anim.skeleton(self.spec)
        data = bpy.data.armatures.new("rig")
        self.arm = bpy.data.objects.new(self.spec["name"], data)
        self.scene.collection.objects.link(self.arm)
        bpy.context.view_layer.objects.active = self.arm
        bpy.ops.object.mode_set(mode="EDIT")
        for name, (h, t, parent) in self.sk.items():
            b = data.edit_bones.new(name)
            b.head, b.tail = h * self.u, t * self.u
            if parent:
                b.parent = data.edit_bones[parent]
        bpy.ops.object.mode_set(mode="OBJECT")
        self.rest = {b.name: b.matrix_local.copy() for b in data.bones}
        for b in self.arm.pose.bones:
            b.rotation_mode = "QUATERNION"

    def _object(self, name, verts, faces, mats, group, smooth=True):
        me = bpy.data.meshes.new(name)
        me.from_pydata((np.asarray(verts) * self.u).tolist(), [], [list(f) for f in faces])
        names = list(dict.fromkeys(mats))
        for m in names:
            me.materials.append(bpy.data.materials[m])
        me.polygons.foreach_set("material_index", [names.index(m) for m in mats])
        me.polygons.foreach_set("use_smooth", [smooth] * len(me.polygons))
        me.validate()
        ob = bpy.data.objects.new(name, me)
        self.scene.collection.objects.link(ob)
        ob.pass_index = self.groups.setdefault(group, len(self.groups) + 1)
        ob.parent = self.arm
        return ob

    def _mesh(self, p):
        ob = self._object(p.name, p.verts, p.faces, p.mats, p.group or p.name, p.smooth)
        # Make winding consistent so normals (and lighting) are right whatever the primitive did.
        import bmesh
        bm = bmesh.new()
        bm.from_mesh(ob.data)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(ob.data)
        bm.free()
        total = sum(p.weights.values())
        if not np.allclose(total, 1, atol=1e-3):
            raise ValueError(f"{p.name}: bone weights do not sum to 1")
        for bone, w in p.weights.items():
            if bone not in self.sk:
                raise KeyError(f"{p.name}: unknown bone {bone}")
            g = ob.vertex_groups.new(name=bone)
            for i in np.nonzero(w > 1e-4)[0]:
                g.add([int(i)], float(w[i]), "REPLACE")
        mod = ob.modifiers.new("rig", "ARMATURE")
        mod.object = self.arm
        return ob

    def bake(self):
        """One action per animation, one key per sprite frame."""
        self.actions = {}
        for name, a in self.spec["animations"].items():
            act = bpy.data.actions.new(name)
            act.use_fake_user = True
            self.arm.animation_data_create().action = act
            prev = {}
            for i in range(a["frames"] + (1 if a["loop"] else 0)):          # repeat frame 0 so loops close
                pose = anim.pose(self.spec, name, i % a["frames"])
                P = {b: Matrix.Translation(pos * self.u) @ Matrix(D.tolist()).to_4x4() @ self.rest[b].to_3x3().to_4x4()
                     for b, (pos, D) in pose.items()}
                for b, (_, _, parent) in self.sk.items():
                    rel = self.rest[parent].inverted() @ self.rest[b] if parent else self.rest[b]
                    basis = (P[parent] @ rel).inverted() @ P[b] if parent else rel.inverted() @ P[b]
                    pb = self.arm.pose.bones[b]
                    q = basis.to_quaternion()
                    if b in prev and prev[b].dot(q) < 0:
                        q.negate()
                    prev[b] = q
                    pb.location, pb.rotation_quaternion = basis.to_translation(), q
                    pb.keyframe_insert("location", frame=i + 1)
                    pb.keyframe_insert("rotation_quaternion", frame=i + 1)
            self.actions[name] = act
        self._smears()

    def _smears(self):
        for i in anim.SMEAR:
            v, f, m = anim.smear_mesh(self.spec, i)
            ob = self._object(f"fx_smear.{i}", v, f, m, "fx")
            ob.hide_render = ob.hide_viewport = True
            self.fx.append((i, ob))

    def show(self, name, i, yaw):
        act = self.actions[name]
        ad = self.arm.animation_data
        ad.action = act
        if getattr(ad, "action_slot", 1) is None and act.slots:
            ad.action_slot = act.slots[0]
        for k, ob in self.fx:
            ob.hide_render = not (name == "attack" and k == i)
        self.arm.rotation_euler = (0, 0, np.radians(yaw))
        self.scene.frame_set(i + 1)

    def export(self, out):
        self.show("idle", 0, 0)
        # Push every action to its own NLA track: opens cleanly in Blender and exports as named glTF clips.
        ad = self.arm.animation_data
        for name, act in self.actions.items():
            tr = ad.nla_tracks.new()
            tr.name = name
            tr.strips.new(name, 1, act)
            tr.mute = True
        bpy.ops.wm.save_as_mainfile(filepath=str(out / f"{self.spec['name']}.blend"), compress=True)
        for m in ("steel", "blade"):
            nt = bpy.data.materials[m].node_tree
            next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED").inputs["Metallic"].default_value = .6
        for ob in self.meshes + [self.arm]:
            ob.select_set(True)
        self.scene.render.fps = 12
        bpy.ops.export_scene.gltf(filepath=str(out / f"{self.spec['name']}.glb"), use_selection=True,
                                  export_animation_mode="NLA_TRACKS", export_yup=True)
