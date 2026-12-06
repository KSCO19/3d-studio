"""Parametric, print-ready generators (millimetres).

Every generator returns a single watertight mesh object resting on Z=0.
"""
from __future__ import annotations

import math

import bmesh
import bpy

from . import scene


def _mesh_from_bmesh(bm, name):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    return scene.link(bpy.data.objects.new(name, me))


def _to_mesh(ob):
    """Convert a curve/text object into a mesh object (replacing it)."""
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg), depsgraph=dg)
    new = scene.link(bpy.data.objects.new(ob.name + "_mesh", me))
    new.matrix_world = ob.matrix_world
    bpy.data.objects.remove(ob)
    return new


def _boolean(target, other, op="UNION"):
    mod = target.modifiers.new("b3d_bool", "BOOLEAN")
    mod.operation = op
    mod.solver = "MANIFOLD"
    mod.object = other
    scene.apply_all_modifiers(target)
    bpy.data.objects.remove(other)
    return target


def rounded_box(x, y, z, radius=2.0, name="Box"):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=(x, y, z), verts=bm.verts)
    bmesh.ops.translate(bm, vec=(0, 0, z / 2), verts=bm.verts)
    ob = _mesh_from_bmesh(bm, name)
    if radius > 0:
        bev = ob.modifiers.new("bevel", "BEVEL")
        bev.width = min(radius, x / 2 - 0.01, y / 2 - 0.01, z / 2 - 0.01)
        bev.segments = 6
        bev.limit_method = "ANGLE"
        scene.apply_all_modifiers(ob)
    return ob


def cylinder(radius, height, segments=96, name="Cylinder"):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=segments, radius1=radius, radius2=radius, depth=height)
    bmesh.ops.translate(bm, vec=(0, 0, height / 2), verts=bm.verts)
    return _mesh_from_bmesh(bm, name)


def text_solid(text, size=10.0, depth=2.0, font=None, align="CENTER", name="Text"):
    cu = bpy.data.curves.new(name, "FONT")
    cu.body = text
    cu.size = size
    cu.extrude = depth / 2
    cu.align_x = align
    cu.align_y = "CENTER"
    cu.resolution_u = 4
    if font:
        cu.font = bpy.data.fonts.load(font)
    ob = scene.link(bpy.data.objects.new(name, cu))
    ob.location.z = depth / 2
    ob = _to_mesh(ob)
    scene.apply_transform(ob)
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-4)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(ob.data)
    bm.free()
    return ob


def _bbox(ob):
    co = [ob.matrix_world @ v.co for v in ob.data.vertices]
    return [min(c[i] for c in co) for i in range(3)], [max(c[i] for c in co) for i in range(3)]


def nameplate(text="FC ROSTER", text_size=12.0, text_height=2.0, base_height=3.0,
              margin=6.0, radius=3.0, font=None, engrave=False):
    """Desk/locker nameplate: rounded base with raised (or engraved) lettering."""
    txt = text_solid(text, size=text_size, depth=text_height + 0.5, font=font)
    mn, mx = _bbox(txt)
    w, h = mx[0] - mn[0] + 2 * margin, mx[1] - mn[1] + 2 * margin
    base = rounded_box(w, h, base_height, radius=radius, name="Nameplate")
    cx, cy = (mn[0] + mx[0]) / 2, (mn[1] + mx[1]) / 2
    txt.location = (-cx, -cy, base_height - (text_height if engrave else 0.5))
    scene.apply_transform(txt)
    return _boolean(base, txt, "DIFFERENCE" if engrave else "UNION")


def keychain(text="FC", text_size=10.0, thickness=3.0, text_height=1.2, hole=4.0, font=None):
    """Keychain tag with a reinforced ring hole on the left."""
    txt = text_solid(text, size=text_size, depth=text_height + 0.5, font=font)
    mn, mx = _bbox(txt)
    tw, th = mx[0] - mn[0], mx[1] - mn[1]
    w, h = tw + 8 + hole * 2.5, th + 8
    tag = rounded_box(w, h, thickness, radius=min(h / 2 - 0.1, 5.0), name="Keychain")
    hx = -w / 2 + hole * 1.25
    cut = cylinder(hole / 2, thickness * 3, name="hole")
    cut.location = (hx, 0, -thickness)
    scene.apply_transform(cut)
    _boolean(tag, cut, "DIFFERENCE")
    txt.location = (-(mn[0] + mx[0]) / 2 + hole * 1.25, -(mn[1] + mx[1]) / 2, thickness - 0.5)
    scene.apply_transform(txt)
    return _boolean(tag, txt, "UNION")


def figure_base(diameter=40.0, height=4.0, text=None, chamfer=1.0):
    """Round display base for figurines, optional engraved front text on top."""
    bm = bmesh.new()
    r = diameter / 2
    bmesh.ops.create_cone(bm, cap_ends=True, segments=128, radius1=r, radius2=r - chamfer, depth=height)
    bmesh.ops.translate(bm, vec=(0, 0, height / 2), verts=bm.verts)
    base = _mesh_from_bmesh(bm, "Base")
    if text:
        size = min(diameter * 0.16, 9.0)   # strokes stay wider than 2 nozzle widths
        txt = text_solid(text, size=size, depth=1.5)
        mn, mx = _bbox(txt)
        txt.location = (-(mn[0] + mx[0]) / 2, -r * 0.62 - (mn[1] + mx[1]) / 2, height - 0.6)
        scene.apply_transform(txt)
        _boolean(base, txt, "DIFFERENCE")
    return base


def vase(height=120.0, radius=35.0, twist_deg=90.0, lobes=6, lobe_depth=0.12, wall=1.6, floor=2.4,
         segments=180, rings=120):
    """Twisted, lobed vase built as one closed solid: outer wall, inner wall, rim and floor."""
    def r_at(t, a):
        prof = radius * (0.75 + 0.35 * math.sin(math.pi * (0.15 + 0.85 * t)) - 0.15 * t)
        return prof * (1 + lobe_depth * math.cos(lobes * (a + math.radians(twist_deg) * t)))

    bm = bmesh.new()

    def ring(t, z, inset):
        row = []
        for j in range(segments):
            a = 2 * math.pi * j / segments
            rr = r_at(t, a) - inset
            row.append(bm.verts.new((rr * math.cos(a), rr * math.sin(a), z)))
        return row

    def bridge(lo, hi, flip=False):
        for j in range(segments):
            k = (j + 1) % segments
            quad = (lo[j], lo[k], hi[k], hi[j])
            bm.faces.new(tuple(reversed(quad)) if flip else quad)

    outer = [ring(i / rings, i / rings * height, 0.0) for i in range(rings + 1)]
    t0 = floor / height
    inner = [ring(t0 + (1 - t0) * i / rings, floor + (height - floor) * i / rings, wall) for i in range(rings + 1)]
    for i in range(rings):
        bridge(outer[i], outer[i + 1])
        bridge(inner[i], inner[i + 1], flip=True)
    bridge(outer[-1], inner[-1], flip=True)              # rim
    bm.faces.new(list(reversed(outer[0])))               # underside
    bm.faces.new(list(inner[0]))                         # inner floor
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return _mesh_from_bmesh(bm, "Vase")


GENERATORS = {
    "nameplate": nameplate,
    "keychain": keychain,
    "base": figure_base,
    "vase": vase,
}
