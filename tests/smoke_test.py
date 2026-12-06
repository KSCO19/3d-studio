"""End-to-end smoke test for b3d.  Run:  python tests/smoke_test.py [outdir]

Builds deliberately broken meshes and checks that `check` catches the problems
and `repair` fixes them; exercises every generator, the character pipeline,
the figurine path, auto-rigging and exports. Rendering is skipped unless
B3D_RENDER=1 (it is slow on CPU).
"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import b3d  # noqa: E402,F401  (imports bpy first, which registers bmesh)
import bmesh  # noqa: E402
import bpy  # noqa: E402

from b3d import character, formats, models, printcheck, scene  # noqa: E402

OUT = sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(prefix="b3d_")
os.makedirs(OUT, exist_ok=True)
failures = []


def expect(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        failures.append(msg)


def cube(name, loc=(0, 0, 0), size=20.0):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=size)
    bmesh.ops.translate(bm, vec=loc, verts=bm.verts)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    return scene.link(bpy.data.objects.new(name, me))


print("[1] broken mesh: hole + inverted normals")
scene.reset("mm")
ob = cube("holey")
bm = bmesh.new()
bm.from_mesh(ob.data)
bmesh.ops.delete(bm, geom=[bm.faces[:][0]], context="FACES_ONLY")
bmesh.ops.reverse_faces(bm, faces=bm.faces)
bm.to_mesh(ob.data)
bm.free()
r = printcheck.analyze(ob)
expect(r.boundary_edges == 4 and not r.ok, f"detects hole (boundary={r.boundary_edges})")
printcheck.repair(ob)
r = printcheck.analyze(ob)
expect(r.ok and not r.inverted_normals and r.boundary_edges == 0, "repair closes hole and fixes normals")
expect(abs(r.volume_cm3 - 8.0) < 0.01, f"volume 8.00 cm^3 (got {r.volume_cm3:.3f})")

print("[2] overlapping parts -> self-intersections -> voxel remesh")
scene.reset("mm")
a, b = cube("a"), cube("b", loc=(10, 5, 5))
j = scene.join([a, b], "overlap")
r = printcheck.analyze(j)
expect(r.self_intersections > 0, f"detects self-intersections ({r.self_intersections})")
printcheck.repair(j, remesh_voxel=0.5)
r = printcheck.analyze(j)
expect(r.ok and r.shells == 1, f"remesh fuses into one clean shell (issues={r.issues})")

print("[3] scale / bed checks")
scene.reset("mm")
ob = cube("tiny", size=0.05)
r = printcheck.analyze(ob)
expect(any("metres" in w for w in r.warnings), "warns about metre-scale model")
printcheck.scale_to(ob, 300)
r = printcheck.analyze(ob, bed=(220, 220, 250))
expect(not r.fits_bed, "flags model larger than the bed")

print("[4] generators + STL/3MF round-trip")
for kind, kw in [("nameplate", {"text": "FC"}), ("keychain", {"text": "7"}), ("base", {"text": "MVP"}),
                 ("vase", {"segments": 60, "rings": 40})]:
    scene.reset("mm")
    ob = models.GENERATORS[kind](**kw)
    printcheck.place_on_bed(ob)
    r = printcheck.analyze(ob)
    expect(r.ok, f"{kind} is print-ready {r.issues or ''}")
    for ext in ("stl", "3mf"):
        formats.export(os.path.join(OUT, f"{kind}.{ext}"), [ob])
    for ext in ("stl", "3mf"):
        scene.reset("mm")
        back = scene.import_any(os.path.join(OUT, f"{kind}.{ext}"))
        r2 = printcheck.analyze(scene.join(back, kind))
        expect(r2.ok and abs(r2.volume_cm3 - r.volume_cm3) <= 0.002 * r.volume_cm3,
               f"{kind}.{ext} round-trips ({r.volume_cm3:.3f} -> {r2.volume_cm3:.3f} cm^3, issues={r2.issues})")

print("[5] character: rig, weights, actions, exports")
scene.reset("m")
mesh, rig = character.build({"name": "Tester", "colors": {"body": "#E4572E"}})
groups = {g.name for g in mesh.vertex_groups}
expect({"head", "thigh.L", "forearm.R"} <= groups, "vertex groups for bones")
expect(all(bpy.data.actions.get(n) for n in ("idle", "walk", "run", "wave", "jump")), "5 actions created")
expect(len(rig.animation_data.nla_tracks) == 5, "actions stored on NLA tracks")
from b3d import animation  # noqa: E402
animation.set_action(rig, "walk")
bpy.context.scene.frame_set(1)
z0 = [v.co.copy() for v in mesh.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh().vertices][:50]
bpy.context.scene.frame_set(7)
z1 = [v.co.copy() for v in mesh.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh().vertices][:50]
expect(any((p - q).length > 1e-4 for p, q in zip(z0, z1)), "mesh deforms with the walk cycle")
for ext in ("glb", "fbx", "blend"):
    path = os.path.join(OUT, f"Tester.{ext}")
    formats.export(path, [mesh, rig])
    expect(os.path.getsize(path) > 10000, f"exported {ext}")

print("[6] figurine")
fig = character.figurine(mesh, rig, action="jump", height_mm=60)
r = printcheck.analyze(fig)
expect(r.ok and r.shells == 1, f"figurine is one print-ready shell {r.issues or ''}")
expect(abs(r.size_mm[2] - 60) < 6, f"figurine about 60 mm tall incl. base (got {r.size_mm[2]:.1f})")

print("[7] auto-rig an imported mesh")
scene.reset("m")
src = os.path.join(OUT, "Tester.glb")
obs = scene.import_any(src)
for o in list(bpy.context.scene.objects):
    if o.type == "ARMATURE":
        bpy.data.objects.remove(o)
m = scene.join([o for o in obs if o.name in bpy.data.objects], "Imported")
m.parent = None
m.modifiers.clear()
for g in list(m.vertex_groups):
    m.vertex_groups.remove(g)
_, rig2 = character.auto_rig(m)
expect(len(m.vertex_groups) >= 10, f"auto-rig created weights ({len(m.vertex_groups)} groups)")

print("[8] print-farm plate planning (4x Ender 3 V2)")
from b3d import plate  # noqa: E402
scene.reset("mm")
res = plate.plan([os.path.join(OUT, "keychain.stl") + ":10", os.path.join(OUT, "vase.stl") + ":2",
                  os.path.join(OUT, "base.stl") + ":3"], os.path.join(OUT, "plates"))
files = [pl["file"] for e in res["printers"] for pl in e["plates"]]
expect(len(res["printers"]) == 4 and all(e["plates"] for e in res["printers"]), "all 4 printers get work")
expect(sum(len(pl["parts"]) for e in res["printers"] for pl in e["plates"]) == 15, "all 15 parts placed")
for f in files:
    scene.reset("mm")
    obs = scene.import_any(os.path.join(OUT, "plates", f))
    xs = [(o.matrix_world @ v.co) for o in obs for v in o.data.vertices]
    inside = all(4.9 <= c.x <= 215.1 and 4.9 <= c.y <= 215.1 for c in xs)
    expect(inside, f"{f} stays inside the 220 mm bed margins")

if os.environ.get("B3D_RENDER"):
    print("[9] render")
    cli = [sys.executable, "-m", "b3d"]
    subprocess.run(cli + ["render", os.path.join(OUT, "vase.stl"), "-o", os.path.join(OUT, "vase.png"),
                          "--samples", "8", "--res", "256"], check=True, cwd=os.path.dirname(HERE))
    expect(os.path.exists(os.path.join(OUT, "vase.png")), "rendered still")

print(f"\noutputs in {OUT}")
if failures:
    print(f"{len(failures)} FAILED")
    sys.exit(1)
print("ALL PASSED")
