"""Book & Pencil - the dynamic duo, built from the hand-drawn sketch.

The angry hardcover book (zigzag mouth, shaking fist) and the worried
pencil (frown, eraser feet end, sharpened tip), both rigged with
idle / walk / wave / jump / argue clips, placed on a desk and rendered.

    python projects/book_and_pencil/build.py --out out/book_and_pencil            # preview (fast)
    python projects/book_and_pencil/build.py --out out/book_and_pencil --final    # GPU film quality
    python projects/book_and_pencil/build.py --out out/book_and_pencil --clip     # + animated argue shot
"""
from __future__ import annotations

import argparse
import math
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

import b3d  # noqa: E402,F401  (imports bpy first)
import bmesh  # noqa: E402
import bpy  # noqa: E402
from mathutils import Vector  # noqa: E402

from b3d import animation, formats, render, scene, toons  # noqa: E402
from b3d.character import _rgba, material  # noqa: E402

X, Y, Z = (1, 0, 0), (0, 1, 0), (0, 0, 1)

# ----------------------------------------------------------------------------- materials


def node_material(name, base, *, rough=0.5, metallic=0.0, bands=None, noise=None):
    """Principled material with optional procedural bands (page edges / wood grain) or noise."""
    mat = material(name, base, roughness=rough)
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Metallic"].default_value = metallic
    if bands or noise:
        coord = nt.nodes.new("ShaderNodeTexCoord")
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].color = _rgba(base)
        ramp.color_ramp.elements[1].color = _rgba((bands or noise)[1])
        if bands:
            tex = nt.nodes.new("ShaderNodeTexWave")
            tex.bands_direction = bands[0]
            tex.inputs["Scale"].default_value = bands[2]
            tex.inputs["Distortion"].default_value = bands[3] if len(bands) > 3 else 0.0
        else:
            tex = nt.nodes.new("ShaderNodeTexNoise")
            tex.inputs["Scale"].default_value = noise[0]
        nt.links.new(coord.outputs["Object"], tex.inputs["Vector"])
        nt.links.new(tex.outputs["Fac"], ramp.inputs["Fac"])
        nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    return mat


# ----------------------------------------------------------------------------- the book

def build_book():
    W, D, H, z0, ct = 0.42, 0.11, 0.56, 0.24, 0.014
    m = toons.common_materials("Book")
    m.update({
        "cover": node_material("Book_cover", "#D32F2F", rough=0.5, noise=(120.0, "#B71C1C")),
        "spine": node_material("Book_spine", "#8E1B1B", rough=0.5),
        "pages": node_material("Book_pages", "#F3EAD3", rough=0.8, bands=("Z", "#D9CDB0", 900.0)),
        "gold": node_material("Book_gold", "#D4A93C", rough=0.3, metallic=1.0),
    })
    zc = z0 + H / 2
    rigid = [
        (m["cover"], toons.box("Book_front", (W, ct, H), (0, -D / 2 + ct / 2, zc), bevel=0.004)),
        (m["cover"], toons.box("Book_back", (W, ct, H), (0, D / 2 - ct / 2, zc), bevel=0.004)),
        (m["spine"], toons.box("Book_spine", (ct * 1.6, D, H), (W / 2 - ct * 0.8, 0, zc), bevel=0.006)),
        (m["pages"], toons.box("Book_pages", (W - ct * 1.6 - 0.008, D - 2 * ct, H - 0.024),
                               ((0.008 - ct * 1.6) / 2, 0, zc), bevel=0.002)),
    ]
    for i, zz in enumerate((z0 + 0.06, z0 + H - 0.06)):           # gold bands on the spine
        rigid.append((m["gold"], toons.box(f"Book_band{i}", (ct * 1.7, D * 1.01, 0.012), (W / 2 - ct * 0.8, 0, zz))))

    front = -D / 2 - 0.001
    cx, ez = -0.015, z0 + H * 0.70
    brows = [toons.smooth_curve([(0.025, 0.052), (0.08, 0.085), (0.135, 0.112)]),        # angry: inner ends low
             toons.smooth_curve([(-0.025, 0.052), (-0.08, 0.085), (-0.135, 0.112)])]
    mz = -H * 0.30
    zig = [(-0.13 + i * 0.0433, mz + (0.028 if i % 2 else -0.0)) for i in range(7)]       # zigzag mouth
    rigid += toons.face("Book", front, cx, ez, eye_gap=0.15, eye_r=0.055, look=(0.6, -0.2),
                        brows=brows, mouth=[zig], line=0.008)
    rigid = [(m[k] if isinstance(k, str) else k, o) for k, o in rigid]

    J = {}
    zs = z0 + H * 0.58
    for s, sx in (("L", 1), ("R", -1)):
        J[f"shoulder.{s}"] = Vector((sx * (W / 2 + 0.004), 0, zs))
        J[f"elbow.{s}"] = Vector((sx * (W / 2 + 0.12), 0, zs - 0.09))
        J[f"wrist.{s}"] = Vector((sx * (W / 2 + 0.21), 0, zs - 0.17))
        J[f"hand.{s}"] = Vector((sx * (W / 2 + 0.27), 0, zs - 0.22))
        J[f"hip.{s}"] = Vector((sx * 0.10, 0, z0 + 0.01))
        J[f"knee.{s}"] = Vector((sx * 0.11, -0.01, z0 * 0.55))
        J[f"ankle.{s}"] = Vector((sx * 0.115, 0, 0.045))
        J[f"toe.{s}"] = Vector((sx * 0.115, -0.09, 0.02))
    rig = toons.build_rig("Book_Rig", J, (0, 0, z0), (0, 0, z0 + H))
    limbs, hands, shoes = toons.limbs_and_joints(J, m, "Book", arm_r=0.017, leg_r=0.021, hand_r=0.04, shoe_r=0.05)
    mesh = toons.assemble("Book", rig, rigid, limbs, hands, shoes)
    return mesh, rig


# ----------------------------------------------------------------------------- the pencil

def hex_radius(a, apothem):
    return apothem / math.cos(((a % (math.pi / 3)) - math.pi / 6))


def build_pencil():
    A = 0.085                       # apothem of the hexagon (front face is flat, facing -Y)
    R = A / math.cos(math.pi / 6)
    z0, z_ferrule, z_body, z_sharp, z_top = 0.24, 0.33, 0.40, 0.95, 1.14
    m = toons.common_materials("Pencil")
    m.update({
        "yellow": node_material("Pencil_yellow", "#FFB300", rough=0.35),
        "wood": node_material("Pencil_wood", "#E7C397", rough=0.7, bands=("Z", "#D4A774", 60.0, 4.0)),
        "lead": node_material("Pencil_lead", "#2E2E33", rough=0.4, metallic=0.3),
        "eraser": node_material("Pencil_eraser", "#EE8FA3", rough=0.85),
        "metal": node_material("Pencil_metal", "#C9CCD1", rough=0.25, metallic=1.0),
    })
    rigid = []

    # hexagonal body + sharpened cone, as one loft with per-face materials
    N, rings = 60, 36
    bm = bmesh.new()
    loops = []
    zs = [z_body] + [z_sharp + (z_top - z_sharp) * i / rings for i in range(rings)]
    for z in zs:
        t = 0.0 if z <= z_sharp else (z - z_sharp) / (z_top - z_sharp)
        ring = []
        for k in range(N):
            ang = 2 * math.pi * k / N
            w = min(1.0, t / 0.12)                              # hexagon blends into a round cone
            rr = ((1 - w) * hex_radius(ang, A) + w * A * 1.02) * (1 - t)
            ring.append(bm.verts.new((rr * math.cos(ang), rr * math.sin(ang), z)))
        loops.append((t, ring))
    tip = bm.verts.new((0, 0, z_top))
    bottom_cap = bm.faces.new([v for v in reversed(loops[0][1])])
    bottom_cap.material_index = 0

    def mat_index(t, ang):
        if t >= 0.80:
            return 2                                              # graphite
        teeth = 14
        u = (ang * teeth / (2 * math.pi)) % 1.0
        edge = 0.06 + 0.16 * abs(u - 0.5) * 2                     # zigzag paint line (as drawn)
        return 0 if t < edge else 1

    for (t0, r0), (t1, r1) in zip(loops[:-1], loops[1:]):
        for k in range(N):
            kk = (k + 1) % N
            f = bm.faces.new((r0[k], r0[kk], r1[kk], r1[k]))
            f.material_index = mat_index((t0 + t1) / 2 if t0 > 0 or t1 > 0 else 0, 2 * math.pi * (k + 0.5) / N)
            if t1 == 0.0 or (t0 == 0.0 and t1 == 0.0):
                f.material_index = 0
    for k in range(N):
        f = bm.faces.new((loops[-1][1][k], loops[-1][1][(k + 1) % N], tip))
        f.material_index = 2
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new("Pencil_body")
    bm.to_mesh(me)
    bm.free()
    for mat in (m["yellow"], m["wood"], m["lead"]):
        me.materials.append(mat)
    body = scene.link(bpy.data.objects.new("Pencil_body", me))
    rigid.append((None, body))

    # ferrule (metal band with ridges) and eraser
    bmf = bmesh.new()
    bmesh.ops.create_cone(bmf, cap_ends=True, segments=48, radius1=R * 0.98, radius2=R * 0.98,
                          depth=z_body - z_ferrule + 0.01)
    bmesh.ops.translate(bmf, vec=(0, 0, (z_ferrule + z_body) / 2), verts=bmf.verts)
    mef = bpy.data.meshes.new("Pencil_ferrule")
    bmf.to_mesh(mef)
    bmf.free()
    for p in mef.polygons:
        p.use_smooth = True
    rigid.append((m["metal"], scene.link(bpy.data.objects.new("Pencil_ferrule", mef))))
    for i, zz in enumerate((z_ferrule + 0.018, z_ferrule + 0.035, z_ferrule + 0.052)):
        pts = [(R * 0.995 * math.cos(2 * math.pi * k / 48), R * 0.995 * math.sin(2 * math.pi * k / 48), zz)
               for k in range(48)]
        rigid.append((m["metal"], toons.tube(f"Pencil_ridge{i}", pts, 0.0035, closed=True)))
    bme = bmesh.new()
    bmesh.ops.create_cone(bme, cap_ends=True, segments=48, radius1=R * 0.9, radius2=R * 0.9,
                          depth=z_ferrule - z0 + 0.01)
    bmesh.ops.translate(bme, vec=(0, 0, (z0 + z_ferrule) / 2 - 0.004), verts=bme.verts)
    mee = bpy.data.meshes.new("Pencil_eraser")
    bme.to_mesh(mee)
    bme.free()
    er = scene.link(bpy.data.objects.new("Pencil_eraser", mee))
    bev = er.modifiers.new("round", "BEVEL")
    bev.width, bev.segments = 0.018, 5
    scene.apply_all_modifiers(er)
    for p in er.data.polygons:
        p.use_smooth = True
    rigid.append((m["eraser"], er))

    # face on the flat front facet (worried brows, wrinkle, frown)
    ez = 0.80
    brows = [toons.smooth_curve([(0.012, 0.05), (0.035, 0.044), (0.06, 0.03)]),          # worried: inner ends up
             toons.smooth_curve([(-0.012, 0.05), (-0.035, 0.044), (-0.06, 0.03)]),
             [(-0.011, 0.085), (0.0, 0.07), (0.011, 0.085)]]                             # the little "v" crease
    frown = [toons.smooth_curve([(-0.034, -0.115), (0.0, -0.093), (0.034, -0.115)])]
    rigid += toons.face("Pencil", -A - 0.001, 0.0, ez, eye_gap=0.066, eye_r=0.03, look=(-0.7, 0.1),
                        brows=brows, mouth=frown, line=0.0055)
    rigid = [(m[k] if isinstance(k, str) else k, o) for k, o in rigid]

    J = {}
    zs_ = 0.66
    for s, sx in (("L", 1), ("R", -1)):
        J[f"shoulder.{s}"] = Vector((sx * (A + 0.002), 0, zs_))
        J[f"elbow.{s}"] = Vector((sx * (A + 0.11), 0, zs_ - 0.08))
        J[f"wrist.{s}"] = Vector((sx * (A + 0.19), 0, zs_ - 0.15))
        J[f"hand.{s}"] = Vector((sx * (A + 0.24), 0, zs_ - 0.19))
        J[f"hip.{s}"] = Vector((sx * 0.045, 0, z0 + 0.012))
        J[f"knee.{s}"] = Vector((sx * 0.055, -0.01, z0 * 0.55))
        J[f"ankle.{s}"] = Vector((sx * 0.06, 0, 0.04))
        J[f"toe.{s}"] = Vector((sx * 0.06, -0.08, 0.018))
    rig = toons.build_rig("Pencil_Rig", J, (0, 0, z0), (0, 0, z_top))
    limbs, hands, shoes = toons.limbs_and_joints(J, m, "Pencil", arm_r=0.0135, leg_r=0.017, hand_r=0.033,
                                                 shoe_r=0.042)
    # body keeps its own 3 materials: bind it separately so assemble() doesn't overwrite them
    body_pair = [p for p in rigid if p[1] is body][0]
    rigid.remove(body_pair)
    vg = body.vertex_groups.new(name="hips")
    vg.add(range(len(body.data.vertices)), 1.0, "REPLACE")
    mesh = toons.assemble("Pencil", rig, rigid, limbs, hands, shoes)
    mesh = _merge_keep_materials(mesh, body)
    return mesh, rig


def _merge_keep_materials(mesh, extra):
    """Join `extra` (which brings its own material slots) into the rigged `mesh`."""
    from b3d.character import _dedupe_materials

    joined = scene.join([mesh, extra], mesh.name)
    _dedupe_materials(joined)
    return joined


# ----------------------------------------------------------------------------- acting

def _frames(base, n, every, fn):
    """Keys every `every` frames: base pose merged with fn(i)."""
    keys = []
    for i, f in enumerate(range(1, n + 1, every)):
        pose = {k: list(v) for k, v in base.items()}
        extra, root = fn(i, f)
        for k, v in extra.items():
            pose[k] = pose.get(k, []) + v
        keys.append((f, pose, root))
    return keys


def book_argue(h):
    base = {"upper_arm.L": [(Y, -118)], "upper_arm.R": [(Y, -12), (X, 10)], "forearm.R": [(Y, -75)],
            "hand.R": [(Y, -20)], "hips": [(Y, 7), (X, -4)]}

    def fn(i, f):
        shake = -45 if i % 2 else -5
        hop = 0.06 * h if f in (21, 45) else 0.0
        knees = {} if hop else {"thigh.L": [(X, -8)], "thigh.R": [(X, -8)], "shin.L": [(X, 14)], "shin.R": [(X, 14)]}
        return {"forearm.L": [(Y, shake)], **knees}, (0, 0, hop)
    return _frames(base, 73, 4, fn)


def pencil_argue(h):
    base = {"upper_arm.L": [(Y, -62)], "upper_arm.R": [(Y, 55), (X, -35)], "forearm.R": [(Y, 55)],
            "hips": [(Y, 9), (X, 4)]}

    def fn(i, f):
        tremble = 2.5 if i % 2 else -2.5
        wave = -35 if (i // 2) % 2 else 5
        return {"hips": [(Z, tremble)], "forearm.L": [(Y, wave)]}, (0, 0, 0)
    return _frames(base, 73, 3, fn)


def toon_idle(h):
    def k(f, s):
        return (f, {"hips": [(Y, 3 * s)], "upper_arm.L": [(Y, -4 * s)], "upper_arm.R": [(Y, -4 * s)]},
                (0, 0, -0.01 * h * abs(s)))
    return [k(1, 0), k(13, 1), k(25, 0), k(37, -1), k(49, 0)]


def add_clips(rig, prefix, clips, loops=("idle", "walk", "run")):
    h = max(b.tail_local.z for b in rig.data.bones)
    ad = rig.animation_data_create()
    for name, fn in clips.items():
        act = animation.make_action(rig, f"{prefix}_{name}", fn(h))
        act["b3d_loop"] = name in loops
        ad.action = None
        tr = ad.nla_tracks.new()
        tr.name = act.name
        tr.strips.new(act.name, int(act.frame_range[0]), act)
        tr.mute = True


# ----------------------------------------------------------------------------- set dressing

def desk_scene(objs, res, samples):
    cam, center, dist = render.setup(objs, samples=samples, res=res, view=(-8, 7), margin=1.3,
                                     bg="#3B4250")
    bpy.data.objects["b3d_ground"].location.z = 0.0          # floor exactly under the feet
    g = bpy.data.objects["b3d_ground"]
    g.data.materials.clear()
    g.data.materials.append(node_material("Desk_wood", "#6B3F20", rough=0.45, noise=(3.0, "#4E2C14")))
    try:
        bpy.context.scene.view_settings.look = "AgX - Punchy"     # cartoon-friendly contrast
    except TypeError:
        pass
    cam.data.dof.use_dof = True
    cam.data.dof.focus_distance = dist
    cam.data.dof.aperture_fstop = 4.0
    # a pair of extra props on the desk for scale: a closed notebook lying flat behind them
    prop = toons.box("Prop_notebook", (0.5, 0.36, 0.03), (0.15, 0.55, 0.015), bevel=0.004)
    prop.data.materials.append(node_material("Prop_cover", "#2F5D8A", rough=0.6))
    return cam


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="out/book_and_pencil")
    ap.add_argument("--final", action="store_true", help="1920x1080, full samples (use on a GPU)")
    ap.add_argument("--clip", action="store_true", help="also render the animated argue shot")
    ap.add_argument("--step", type=int, default=1)
    a = ap.parse_args(argv)
    out = os.path.abspath(a.out)
    os.makedirs(out, exist_ok=True)
    res, samples = ((1920, 1080), None) if a.final else ((960, 540), 24)

    scene.reset("m")
    book, book_rig = build_book()
    pencil, pencil_rig = build_pencil()
    for rig, prefix, extra in ((book_rig, "Book", book_argue), (pencil_rig, "Pencil", pencil_argue)):
        lib = {"idle": toon_idle, "walk": animation.walk, "wave": animation.wave, "jump": animation.jump,
               "argue": extra}
        add_clips(rig, prefix, lib)

    # export each character on its own (all clips), then stage the duo
    for mesh, rig in ((book, book_rig), (pencil, pencil_rig)):
        print("wrote", formats.export(os.path.join(out, f"{mesh.name}.glb"), [mesh, rig]))
    book_rig.location, book_rig.rotation_euler = (-0.34, 0, 0), (0, 0, math.radians(14))
    pencil_rig.location, pencil_rig.rotation_euler = (0.36, 0.04, 0), (0, 0, math.radians(-18))
    animation.set_action(book_rig, "Book_argue")
    animation.set_action(pencil_rig, "Pencil_argue")
    sc = bpy.context.scene
    sc.frame_start, sc.frame_end = 1, 72
    desk_scene([book, pencil], res, samples)
    scene.save_blend(os.path.join(out, "BookAndPencil.blend"))
    print("wrote", os.path.join(out, "BookAndPencil.blend"))
    print("hero", render.still(os.path.join(out, "hero.png"), frame=13))
    if a.clip:
        sc.frame_start, sc.frame_end = 1, 72
        print("clip", render.animation(os.path.join(out, "argue.mp4"), step=a.step))


if __name__ == "__main__":
    main()
