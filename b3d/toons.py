"""Toon kit: turn everyday objects into rigged cartoon characters.

An object body (any mesh) gets a drawn-on style face (bulging eyes, pupils,
highlights, tube brows and mouth), rubber-hose arms and legs, round cartoon
hands with spread fingers and shoes, then one armature with rigid body
weights and automatic limb weights. Units: metres, Z up, facing -Y.
"""
from __future__ import annotations

import math

import bmesh
import bpy
from mathutils import Matrix, Vector

from . import scene
from .character import _sphere, material

INK = "#141414"


# ----------------------------------------------------------------------------- primitives

def box(name, size, center, bevel=0.0, segments=3):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=size, verts=bm.verts)
    bmesh.ops.translate(bm, vec=center, verts=bm.verts)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = scene.link(bpy.data.objects.new(name, me))
    if bevel:
        mod = ob.modifiers.new("bevel", "BEVEL")
        mod.width = bevel
        mod.segments = segments
        scene.apply_all_modifiers(ob)
    for p in ob.data.polygons:
        p.use_smooth = False
    return ob


def capsule(name, a, b, r, segs=16):
    """Stretched sphere between points a and b."""
    a, b = Vector(a), Vector(b)
    d = b - a
    ob = _sphere(name, (0, 0, 0), 1.0, scale=(r, r, d.length / 2 + r * 0.5), segs=segs, rings=8)
    rot = Vector((0, 0, 1)).rotation_difference(d.normalized()).to_matrix().to_4x4()
    ob.data.transform(Matrix.Translation((a + b) / 2) @ rot)
    return ob


def tube(name, points, radius, closed=False):
    """Poly-line tube (brows, mouths, outlines) converted to a mesh."""
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = radius
    cu.bevel_resolution = 4
    cu.use_fill_caps = True
    sp = cu.splines.new("POLY")
    sp.points.add(len(points) - 1)
    for p, co in zip(sp.points, points):
        p.co = (*co, 1.0)
    sp.use_cyclic_u = closed
    ob = scene.link(bpy.data.objects.new(name, cu))
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg), depsgraph=dg)
    bpy.data.objects.remove(ob)
    out = scene.link(bpy.data.objects.new(name, me))
    for p in out.data.polygons:
        p.use_smooth = True
    return out


def smooth_curve(points, samples=8):
    """Catmull-Rom through points, for curved brows and mouths."""
    pts = [Vector(p) for p in points]
    if len(pts) < 3:
        return [tuple(p) for p in pts]
    out = []
    ext = [pts[0]] + pts + [pts[-1]]
    for i in range(1, len(ext) - 2):
        p0, p1, p2, p3 = ext[i - 1], ext[i], ext[i + 1], ext[i + 2]
        for s in range(samples):
            t = s / samples
            out.append(tuple(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t
                                    + (-p0 + 3 * p1 - 3 * p2 + p3) * t ** 3)))
    out.append(tuple(pts[-1]))
    return out


# ----------------------------------------------------------------------------- face

def face(prefix, front_y, cx, eye_z, *, eye_gap, eye_r, look=(0.0, 0.0), brows=None, mouth=None,
         line=0.007):
    """Cartoon face drawn on the plane y = front_y (facing -Y).

    brows / mouth: lists of polylines in face space (x offset from cx, z), already shaped.
    Returns list of (material_key, object).
    """
    parts = []
    for side, sx in (("L", 1), ("R", -1)):
        c = Vector((cx + sx * eye_gap / 2, front_y, eye_z))
        white = _sphere(f"{prefix}_Eye.{side}", c, eye_r, scale=(0.9, 0.45, 1.1))
        parts.append(("eye", white))
        pc = c + Vector((look[0] * eye_r * 0.35, -eye_r * 0.42, look[1] * eye_r * 0.35 - eye_r * 0.05))
        parts.append(("ink", _sphere(f"{prefix}_Pupil.{side}", pc, eye_r * 0.5, scale=(1, 0.45, 1.1))))
        hc = pc + Vector((-eye_r * 0.18, -eye_r * 0.22, eye_r * 0.2))
        parts.append(("eye", _sphere(f"{prefix}_Glint.{side}", hc, eye_r * 0.14, scale=(1, 0.5, 1))))
    for i, poly in enumerate((brows or []) + (mouth or [])):
        pts = [(cx + x, front_y - line * 0.5, eye_z + z) for x, z in poly]   # z is relative to eye height
        parts.append(("ink", tube(f"{prefix}_Line{i}", pts, line)))
    return parts


# ----------------------------------------------------------------------------- limbs + rig

def limb_chain(name, pts, radius):
    """Rubber-hose limb through joint points using a skin modifier."""
    me = bpy.data.meshes.new(name)
    me.from_pydata([Vector(p) for p in pts], [(i, i + 1) for i in range(len(pts) - 1)], [])
    ob = scene.link(bpy.data.objects.new(name, me))
    skin = ob.modifiers.new("skin", "SKIN")
    skin.use_smooth_shade = True
    for i, sv in enumerate(me.skin_vertices[0].data):
        taper = 1.0 - 0.15 * i / max(1, len(pts) - 1)
        sv.radius = (radius * taper, radius * taper)
    me.skin_vertices[0].data[0].use_root = True
    sub = ob.modifiers.new("sub", "SUBSURF")
    sub.levels = 2
    scene.apply_all_modifiers(ob)
    return ob


def cartoon_hand(name, wrist, direction, r, fingers=3, spread_deg=55, up=Vector((0, 0, 1))):
    """Round black hand with spread fingers pointing along `direction`."""
    d = Vector(direction).normalized()
    palm = Vector(wrist) + d * r * 0.9
    parts = [_sphere(name + "_palm", palm, r, scale=(1, 0.8, 1))]
    side = d.cross(Vector((0, 1, 0)))
    if side.length < 1e-3:
        side = d.cross(up)
    side.normalize()
    for i in range(fingers):
        t = (i / (fingers - 1) - 0.5) if fingers > 1 else 0.0
        ang = math.radians(spread_deg) * t
        fd = (d * math.cos(ang) + side * math.sin(ang)).normalized()
        a = palm + fd * r * 0.7
        parts.append(capsule(f"{name}_finger{i}", a, a + fd * r * 1.5, r * 0.28))
    thumb = (d * 0.3 - side * 0.0 + Vector((0, -1, 0)) * 0.9).normalized()
    parts.append(capsule(name + "_thumb", palm + thumb * r * 0.6, palm + thumb * r * 1.5, r * 0.3))
    return parts


def shoe(name, ankle, r):
    a = Vector(ankle)
    return _sphere(name, a + Vector((0, -r * 0.6, -r * 0.35)), r, scale=(0.95, 1.6, 0.65))


def build_rig(name, J, body_bottom, body_top):
    """Armature: root > hips (rigid body) > arms/legs, template bone names."""
    arm = bpy.data.armatures.new(name)
    ob = scene.link(bpy.data.objects.new(name, arm))
    ob.show_in_front = True
    scene.activate(ob)
    bpy.ops.object.mode_set(mode="EDIT")
    eb = arm.edit_bones
    root = eb.new("root")
    root.head, root.tail = (0, 0, 0), (0, 0.15, 0)
    root.use_deform = False
    hips = eb.new("hips")
    hips.head, hips.tail = body_bottom, body_top
    hips.parent = root
    chains = []
    for s in ("L", "R"):
        chains += [(f"upper_arm.{s}", f"shoulder.{s}", f"elbow.{s}", "hips"),
                   (f"forearm.{s}", f"elbow.{s}", f"wrist.{s}", f"upper_arm.{s}"),
                   (f"hand.{s}", f"wrist.{s}", f"hand.{s}", f"forearm.{s}"),
                   (f"thigh.{s}", f"hip.{s}", f"knee.{s}", "root"),   # legs stay planted when the body leans
                   (f"shin.{s}", f"knee.{s}", f"ankle.{s}", f"thigh.{s}"),
                   (f"foot.{s}", f"ankle.{s}", f"toe.{s}", f"shin.{s}")]
    for bname, h, t, parent in chains:
        b = eb.new(bname)
        b.head, b.tail = J[h], J[t]
        b.roll = 0.0
        b.parent = eb[parent]
        b.use_connect = parent not in ("hips", "root")
    bpy.ops.object.mode_set(mode="OBJECT")
    for pb in ob.pose.bones:
        pb.rotation_mode = "QUATERNION"
    return ob


def assemble(name, rig, rigid, limbs, hands, shoes):
    """Weights: rigid parts -> hips, hands -> hand.X, shoes -> foot.X, limbs -> automatic.
    rigid/hands/shoes: lists of (material, object) or dict side -> list."""
    limb_ob = scene.join([o for _m, o in limbs], name + "_limbs")
    limb_ob.data.materials.append(limbs[0][0])
    scene.deselect_all()
    limb_ob.select_set(True)
    rig.select_set(True)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.parent_set(type="ARMATURE_AUTO")
    pieces = [limb_ob]

    def bind(objs, group):
        for mat, o in objs:
            o.data.materials.clear()
            o.data.materials.append(mat)
            vg = o.vertex_groups.new(name=group)
            vg.add(range(len(o.data.vertices)), 1.0, "REPLACE")
            pieces.append(o)
    bind(rigid, "hips")
    for side, objs in hands.items():
        bind(objs, f"hand.{side}")
    for side, objs in shoes.items():
        bind(objs, f"foot.{side}")
    mesh = scene.join(pieces, name)
    mesh.data.validate()
    from .character import _dedupe_materials
    _dedupe_materials(mesh)
    mesh.parent = rig
    if not any(m.type == "ARMATURE" for m in mesh.modifiers):
        mod = mesh.modifiers.new("Armature", "ARMATURE")
        mod.object = rig
    return mesh


def limbs_and_joints(J, mats, prefix, arm_r, leg_r, hand_r, shoe_r):
    """Create arm/leg tubes, hands and shoes for joints J. Returns (limbs, hands, shoes)."""
    limbs, hands, shoes = [], {}, {}
    for s in ("L", "R"):
        limbs.append((mats["limb"], limb_chain(f"{prefix}_arm.{s}",
                                               [J[f"shoulder.{s}"], J[f"elbow.{s}"], J[f"wrist.{s}"]], arm_r)))
        limbs.append((mats["limb"], limb_chain(f"{prefix}_leg.{s}",
                                               [J[f"hip.{s}"], J[f"knee.{s}"], J[f"ankle.{s}"]], leg_r)))
        d = (J[f"wrist.{s}"] - J[f"elbow.{s}"]).normalized()
        hands[s] = [(mats["ink"], o) for o in cartoon_hand(f"{prefix}_hand.{s}", J[f"wrist.{s}"], d, hand_r)]
        shoes[s] = [(mats["shoe"], shoe(f"{prefix}_shoe.{s}", J[f"ankle.{s}"], shoe_r))]
    return limbs, hands, shoes


def common_materials(prefix):
    return {
        "eye": material(f"{prefix}_eye", "#FAFAF5", roughness=0.15),
        "ink": material(f"{prefix}_ink", INK, roughness=0.35),
        "limb": material(f"{prefix}_limb", "#1E1E1E", roughness=0.5),
        "shoe": material(f"{prefix}_shoe", "#262626", roughness=0.3),
    }
