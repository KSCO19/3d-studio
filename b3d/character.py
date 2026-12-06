"""Procedural, rigged and animated stylized characters (metres, Z-up, facing -Y).

Pipeline:  spec (JSON/dict) -> skin-modifier body + head/eyes -> armature
           -> automatic weights -> action library (idle, walk, run, wave, jump)
           -> .blend / .glb / .fbx  (+ optional Cycles preview renders)

A character can also be posed and baked into a single watertight mesh
(see figurine()) so the same asset can go to a 3D printer.
"""
from __future__ import annotations

import math

import bmesh
import bpy
from mathutils import Matrix, Quaternion, Vector

from . import scene

# ----------------------------------------------------------------------------- spec

DEFAULT_SPEC = {
    "name": "Buddy",
    "height": 1.2,              # metres, top of head
    "head_size": 1.0,           # multiplier
    "body_width": 1.0,          # multiplier on torso girth
    "limb_thickness": 1.0,      # multiplier on arm/leg radius
    "arm_length": 1.0,
    "leg_length": 1.0,
    "colors": {
        "body": "#3FA7D6",
        "eyes": "#FFFFFF",
        "pupils": "#1B1B1B",
        "accent": "#F7C548",     # ears / antenna tip
    },
    "ears": "round",            # round | pointy | none
    "antenna": True,
    "animations": ["idle", "walk", "run", "wave", "jump"],
    "fps": 24,
}


def merge_spec(user: dict | None) -> dict:
    spec = {**DEFAULT_SPEC, **(user or {})}
    spec["colors"] = {**DEFAULT_SPEC["colors"], **((user or {}).get("colors") or {})}
    return spec


def _rgba(hexstr: str):
    h = hexstr.lstrip("#")
    srgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb]
    return (*lin, 1.0)


def material(name, hexcolor, roughness=0.5, emission=0.0):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = _rgba(hexcolor)
    bsdf.inputs["Roughness"].default_value = roughness
    if emission:
        bsdf.inputs["Emission Color"].default_value = _rgba(hexcolor)
        bsdf.inputs["Emission Strength"].default_value = emission
    mat.diffuse_color = _rgba(hexcolor)
    return mat


# ----------------------------------------------------------------------------- skeleton

def joints(spec) -> dict[str, Vector]:
    """Joint positions for a 1.2 m reference character, then scaled to spec height."""
    a, lg, hs = spec["arm_length"], spec["leg_length"], spec["head_size"]
    leg_drop = 0.48 * (lg - 1.0)           # longer legs raise the whole torso
    j = {
        "root": (0, 0, 0),
        "pelvis": (0, 0, 0.50),
        "spine": (0, 0, 0.64),
        "chest": (0, 0, 0.78),
        "neck": (0, 0, 0.87),
        "head": (0, 0, 0.93),
        "head_top": (0, 0, 0.93 + 0.32 * hs),
    }
    for side, sx in (("L", 1), ("R", -1)):
        j[f"shoulder.{side}"] = (0.12 * sx, 0, 0.80)
        j[f"elbow.{side}"] = (0.12 * sx + 0.14 * a * sx, 0.01, 0.80 - 0.11 * a)
        j[f"wrist.{side}"] = (0.12 * sx + 0.25 * a * sx, 0, 0.80 - 0.21 * a)
        j[f"hand.{side}"] = (0.12 * sx + 0.30 * a * sx, 0, 0.80 - 0.26 * a)
        j[f"hip.{side}"] = (0.085 * sx, 0, 0.47)
        j[f"knee.{side}"] = (0.09 * sx, -0.015, 0.47 - 0.21 * lg)
        j[f"ankle.{side}"] = (0.09 * sx, 0, 0.07)
        j[f"toe.{side}"] = (0.09 * sx, -0.11, 0.035)
    out = {}
    for k, (x, y, z) in j.items():
        if k not in ("root",) and not k.startswith(("knee", "ankle", "toe")):
            z += leg_drop
        out[k] = Vector((x, y, z))
    total = out["head_top"].z
    s = spec["height"] / total
    return {k: v * s for k, v in out.items()}


# (bone, head joint, tail joint, parent, deform)
BONES = [
    ("root", "root", None, None, False),
    ("hips", "pelvis", "spine", "root", True),
    ("spine", "spine", "chest", "hips", True),
    ("chest", "chest", "neck", "spine", True),
    ("neck", "neck", "head", "chest", True),
    ("head", "head", "head_top", "neck", True),
]
for _s in ("L", "R"):
    BONES += [
        (f"upper_arm.{_s}", f"shoulder.{_s}", f"elbow.{_s}", "chest", True),
        (f"forearm.{_s}", f"elbow.{_s}", f"wrist.{_s}", f"upper_arm.{_s}", True),
        (f"hand.{_s}", f"wrist.{_s}", f"hand.{_s}", f"forearm.{_s}", True),
        (f"thigh.{_s}", f"hip.{_s}", f"knee.{_s}", "hips", True),
        (f"shin.{_s}", f"knee.{_s}", f"ankle.{_s}", f"thigh.{_s}", True),
        (f"foot.{_s}", f"ankle.{_s}", f"toe.{_s}", f"shin.{_s}", True),
    ]


def build_armature(J, name="Rig"):
    arm = bpy.data.armatures.new(name)
    ob = scene.link(bpy.data.objects.new(name, arm))
    ob.show_in_front = True
    scene.activate(ob)
    bpy.ops.object.mode_set(mode="EDIT")
    eb = arm.edit_bones
    h = J["head_top"].z
    for bname, head, tail, parent, deform in BONES:
        b = eb.new(bname)
        b.head = J[head]
        b.tail = J[tail] if tail else J[head] + Vector((0, 0.12 * h, 0))
        b.roll = 0.0
        b.use_deform = deform
        if parent:
            b.parent = eb[parent]
            b.use_connect = parent not in ("root", "chest", "hips") and (b.head - eb[parent].tail).length < 1e-5
    bpy.ops.object.mode_set(mode="OBJECT")
    for pb in ob.pose.bones:
        pb.rotation_mode = "QUATERNION"
    return ob


# ----------------------------------------------------------------------------- mesh

def _sphere(name, center, radius, scale=(1, 1, 1), segs=32, rings=16):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=segs, v_segments=rings, radius=radius)
    bmesh.ops.scale(bm, vec=scale, verts=bm.verts)
    bmesh.ops.translate(bm, vec=center, verts=bm.verts)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    return scene.link(bpy.data.objects.new(name, me))


def _cone(name, base, tip, r, tip_ratio=0.15):
    d = tip - base
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=24, radius1=r, radius2=r * tip_ratio, depth=d.length)
    bmesh.ops.translate(bm, vec=(0, 0, d.length / 2), verts=bm.verts)
    rot = Vector((0, 0, 1)).rotation_difference(d.normalized()).to_matrix().to_4x4()
    bmesh.ops.transform(bm, matrix=Matrix.Translation(base) @ rot, verts=bm.verts)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    return scene.link(bpy.data.objects.new(name, me))


def build_body(J, spec):
    """Torso + limbs as one skin-modifier mesh (clean quads, good deformation)."""
    s = spec["height"] / 1.2
    bw, lt = spec["body_width"], spec["limb_thickness"]
    radii = {
        "pelvis": (0.15 * bw, 0.125 * bw), "spine": (0.17 * bw, 0.14 * bw),
        "chest": (0.145 * bw, 0.115 * bw), "neck": (0.07, 0.065), "head": (0.065, 0.06),
    }
    for side in ("L", "R"):
        radii.update({
            f"shoulder.{side}": (0.055 * lt, 0.055 * lt), f"elbow.{side}": (0.046 * lt, 0.046 * lt),
            f"wrist.{side}": (0.042 * lt, 0.042 * lt), f"hand.{side}": (0.058 * lt, 0.045 * lt),
            f"hip.{side}": (0.072 * lt, 0.072 * lt), f"knee.{side}": (0.06 * lt, 0.06 * lt),
            f"ankle.{side}": (0.055 * lt, 0.055 * lt), f"toe.{side}": (0.06 * lt, 0.045 * lt),
        })
    names = list(radii)
    idx = {n: i for i, n in enumerate(names)}
    edges = [("pelvis", "spine"), ("spine", "chest"), ("chest", "neck"), ("neck", "head")]  # neck reaches into the head
    for side in ("L", "R"):
        edges += [("chest", f"shoulder.{side}"), (f"shoulder.{side}", f"elbow.{side}"),
                  (f"elbow.{side}", f"wrist.{side}"), (f"wrist.{side}", f"hand.{side}"),
                  ("pelvis", f"hip.{side}"), (f"hip.{side}", f"knee.{side}"),
                  (f"knee.{side}", f"ankle.{side}"), (f"ankle.{side}", f"toe.{side}")]
    me = bpy.data.meshes.new("Body")
    me.from_pydata([J[n] for n in names], [(idx[a], idx[b]) for a, b in edges], [])
    ob = scene.link(bpy.data.objects.new(spec["name"] + "_Body", me))
    skin = ob.modifiers.new("skin", "SKIN")
    skin.use_smooth_shade = True
    skin.branch_smoothing = 0.6
    sv = me.skin_vertices[0].data
    for n, i in idx.items():
        sv[i].radius = (radii[n][0] * s, radii[n][1] * s)
    sv[idx["pelvis"]].use_root = True
    sub = ob.modifiers.new("subsurf", "SUBSURF")
    sub.levels = sub.render_levels = 2
    scene.apply_all_modifiers(ob)
    for p in ob.data.polygons:
        p.use_smooth = True
    return ob


def build_head_parts(J, spec):
    """Head, eyes, ears, antenna. Returned as rigid parts bound to the head bone."""
    s = spec["height"] / 1.2
    hs = spec["head_size"]
    r = 0.165 * hs * s
    c = J["head"] + Vector((0, 0, r * 0.62))
    parts = [("body", _sphere("Head", c, r, scale=(1.08, 0.98, 0.95), segs=48, rings=24))]
    for side, sx in (("L", 1), ("R", -1)):
        er = r * 0.27
        eye_c = c + Vector((sx * r * 0.36, -r * 0.80, r * 0.12))
        parts.append(("eyes", _sphere(f"Eye.{side}", eye_c, er, scale=(1, 0.7, 1.15))))
        parts.append(("pupils", _sphere(f"Pupil.{side}", eye_c + Vector((0, -er * 0.55, 0)), er * 0.52,
                                        scale=(1, 0.6, 1.1))))
        if spec["ears"] == "round":
            parts.append(("accent", _sphere(f"Ear.{side}", c + Vector((sx * r * 0.95, 0, r * 0.45)), r * 0.3,
                                            scale=(0.5, 1, 1))))
        elif spec["ears"] == "pointy":
            base = c + Vector((sx * r * 0.7, 0, r * 0.55))
            parts.append(("accent", _cone(f"Ear.{side}", base, base + Vector((sx * r * 0.35, 0, r * 0.55)), r * 0.25)))
    if spec["antenna"]:
        top = c + Vector((0, 0, r * 0.9))
        tip = top + Vector((0, 0.02 * s, r * 0.7))
        parts.append(("body", _cone("Antenna", top - Vector((0, 0, r * 0.1)), tip, r * 0.08, tip_ratio=0.7)))
        parts.append(("accent", _sphere("AntennaTip", tip, r * 0.14)))
    return parts


# ----------------------------------------------------------------------------- build

def build(spec: dict | None = None):
    """Create a fully rigged character in the current scene. Returns (mesh_ob, rig_ob)."""
    spec = merge_spec(spec)
    J = joints(spec)
    rig = build_armature(J, spec["name"] + "_Rig")
    body = build_body(J, spec)
    mats = {k: material(f"{spec['name']}_{k}", v, roughness=0.15 if k in ("eyes", "pupils") else 0.45)
            for k, v in spec["colors"].items()}
    body.data.materials.append(mats["body"])

    # Automatic (heat) weights for the soft body.
    scene.deselect_all()
    body.select_set(True)
    rig.select_set(True)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.parent_set(type="ARMATURE_AUTO")

    # Rigid head parts: one material each, 100% weight on the head bone.
    parts = []
    for mat_key, ob in build_head_parts(J, spec):
        ob.data.materials.append(mats[mat_key])
        vg = ob.vertex_groups.new(name="head")
        vg.add(range(len(ob.data.vertices)), 1.0, "REPLACE")
        parts.append(ob)
    mesh = scene.join([body] + parts, name=spec["name"])
    mesh.data.validate()
    mesh.parent = rig
    if not any(m.type == "ARMATURE" for m in mesh.modifiers):
        mod = mesh.modifiers.new("Armature", "ARMATURE")
        mod.object = rig
    # Merge material slots that the join duplicated.
    _dedupe_materials(mesh)

    fps = spec["fps"]
    bpy.context.scene.render.fps = fps
    from . import animation
    animation.add_library(rig, spec["animations"], fps=fps)
    rig["b3d_spec"] = str(spec)
    return mesh, rig


def _dedupe_materials(ob):
    names = []
    remap = {}
    for i, slot in enumerate(ob.material_slots):
        m = slot.material
        if m and m.name in names:
            remap[i] = names.index(m.name)
        else:
            remap[i] = len(names)
            names.append(m.name if m else None)
    if len(names) == len(ob.material_slots):
        return
    for p in ob.data.polygons:
        p.material_index = remap[p.material_index]
    mats = [bpy.data.materials.get(n) for n in names]
    ob.data.materials.clear()
    for m in mats:
        ob.data.materials.append(m)


def auto_rig(mesh_ob, spec: dict | None = None):
    """Fit the template skeleton to an imported humanoid mesh (A/T-pose, facing -Y)
    by its bounding box, bind with automatic weights and add the action library.
    Approximate - good for blocking/previs; use Rigify for production rigs."""
    spec = merge_spec(spec)
    scene.apply_transform(mesh_ob)
    co = [v.co for v in mesh_ob.data.vertices]
    mn = Vector([min(c[i] for c in co) for i in range(3)])
    mx = Vector([max(c[i] for c in co) for i in range(3)])
    spec["height"] = mx.z - mn.z
    J = joints(spec)
    width_ref = abs(J["hand.L"].x - J["hand.R"].x)
    sx = (mx.x - mn.x) / width_ref if width_ref else 1.0
    cx, cy = (mn.x + mx.x) / 2, (mn.y + mx.y) / 2
    for k, v in J.items():
        J[k] = Vector(((v.x * sx if k.startswith(("shoulder", "elbow", "wrist", "hand")) else v.x) + cx,
                       v.y + cy, v.z + mn.z))
    rig = build_armature(J, mesh_ob.name + "_Rig")
    scene.deselect_all()
    mesh_ob.select_set(True)
    rig.select_set(True)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.parent_set(type="ARMATURE_AUTO")
    from . import animation
    animation.add_library(rig, spec["animations"], fps=spec["fps"])
    return mesh_ob, rig


def figurine(mesh_ob, rig, action: str | None = "wave", frame: int | None = None,
             height_mm: float = 80.0, voxel_mm: float | None = None, base: bool = True,
             base_text: str | None = None):
    """Pose the character, bake it into ONE watertight, printable solid (mm units)."""
    from . import animation, models, printcheck

    animation.set_action(rig, action)
    if action and frame is None:
        act = bpy.data.actions.get(action)
        frame = int(sum(act.frame_range) / 2) if act else 1
    bpy.context.scene.frame_set(frame or 1)

    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(mesh_ob.evaluated_get(dg), depsgraph=dg)
    me.transform(mesh_ob.matrix_world)
    fig = scene.link(bpy.data.objects.new(mesh_ob.name + "_Figurine", me))
    for ob in (mesh_ob, rig):
        ob.hide_render = True
        ob.hide_set(True)

    printcheck.scale_to(fig, height_mm, axis="z")
    voxel = voxel_mm or max(0.15, height_mm / 300.0)
    printcheck.repair(fig, remesh_voxel=voxel)
    printcheck.place_on_bed(fig)

    if base:
        co = [v.co for v in fig.data.vertices]
        span = max(max(c.x for c in co) - min(c.x for c in co), max(c.y for c in co) - min(c.y for c in co))
        b = models.figure_base(diameter=max(span * 1.15, height_mm * 0.5), height=max(3.0, height_mm * 0.05),
                               text=base_text)
        top = max(v.co.z for v in b.data.vertices)
        fig.location.z = top - 0.8          # sink feet into the base so they fuse
        scene.apply_transform(fig)
        # Fuse with one voxel remesh rather than a boolean: booleans leave huge
        # n-gons on the base top that slicers can triangulate into non-manifold edges.
        fig = scene.join([b, fig], mesh_ob.name + "_Figurine")
        printcheck.repair(fig, remesh_voxel=voxel)
    printcheck.place_on_bed(fig)
    return fig


def quat_world(pb, axis, deg) -> Quaternion:
    """Rotation about an armature-space axis, expressed in the bone's local space."""
    m = pb.bone.matrix_local.to_3x3()
    q = Quaternion(Vector(axis), math.radians(deg))
    return (m.inverted() @ q.to_matrix() @ m).to_quaternion()
