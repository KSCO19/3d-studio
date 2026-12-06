"""b3d command line.

Run with the bpy module:      python -m b3d <command> ...
or inside a Blender install:  blender -b --python-expr "import b3d.cli as c; c.main()" -- <command> ...
"""
from __future__ import annotations

import argparse
import json
import os
import sys


def _bed(s):
    parts = [float(p) for p in s.lower().split("x")]
    if len(parts) != 3:
        raise argparse.ArgumentTypeError("bed must look like 220x220x250")
    return tuple(parts)


def _load_spec(path):
    if not path:
        return {}
    with open(path) as f:
        return json.load(f)


def cmd_check(a):
    from . import printcheck, scene

    scene.reset("mm")
    obs = scene.import_any(a.input)
    reports = []
    for ob in obs:
        r = printcheck.analyze(ob, min_wall=a.min_wall, overhang_deg=a.overhang, bed=a.bed,
                               printer=a.printer, material=a.material)
        reports.append(r)
        if not a.json:
            print(r.pretty())
    if a.json:
        print(json.dumps([r.to_dict() for r in reports], indent=2))
    return 0 if all(r.ok for r in reports) else 1


def cmd_repair(a):
    from . import formats, printcheck, scene

    scene.reset("mm")
    obs = scene.import_any(a.input)
    if a.join or a.remesh:
        obs = [scene.join(obs, os.path.splitext(os.path.basename(a.input))[0])]
    for ob in obs:
        if a.units_m:
            printcheck.scale_to(ob, 1000.0 * max(ob.dimensions), "max")
        if a.scale_to:
            printcheck.scale_to(ob, a.scale_to, a.axis)
        stats = printcheck.repair(ob, remesh_voxel=a.remesh)
        if a.hollow:
            printcheck.hollow(ob, a.hollow)
        printcheck.place_on_bed(ob)
        print(f"repaired {ob.name}: {stats}")
        print(printcheck.analyze(ob, min_wall=a.min_wall, bed=a.bed, printer=a.printer,
                                material=a.material).pretty())
    print("wrote", formats.export(a.output, obs))
    return 0


def cmd_make(a):
    from . import formats, models, printcheck, scene

    scene.reset("mm")
    params = json.loads(a.params) if a.params else {}
    for kv in a.set or []:
        k, v = kv.split("=", 1)
        try:
            params[k] = json.loads(v)
        except json.JSONDecodeError:
            params[k] = v
    ob = models.GENERATORS[a.kind](**params)
    printcheck.place_on_bed(ob)
    print(printcheck.analyze(ob, min_wall=a.min_wall, bed=a.bed, printer=a.printer,
                              material=a.material).pretty())
    print("wrote", formats.export(a.output, [ob]))
    if a.preview:
        from . import render
        render.setup([ob], samples=a.samples, res=(a.res, a.res))
        print("preview", render.still(a.preview))
    return 0


def cmd_character(a):
    from . import animation, character, formats, render, scene

    scene.reset("m")
    spec = character.merge_spec(_load_spec(a.spec))
    if a.name:
        spec["name"] = a.name
    if a.color:
        spec["colors"]["body"] = a.color
    mesh, rig = character.build(spec)
    os.makedirs(a.outdir, exist_ok=True)
    stem = os.path.join(a.outdir, spec["name"])
    animation.set_action(rig, spec["animations"][0] if spec["animations"] else None)
    for ext in a.formats.split(","):
        print("wrote", formats.export(f"{stem}.{ext.strip().lstrip('.')}", [mesh, rig]))
    if a.preview or a.clip:
        render.setup([mesh], samples=a.samples, res=(a.res, a.res), view=(-30, 8))
        if a.preview:
            animation.set_action(rig, None)
            print("preview", render.still(f"{stem}_preview.png", frame=1))
        for clip in a.clip or []:
            animation.set_action(rig, clip)
            print("clip", render.animation(f"{stem}_{clip}.{a.clip_format}", step=a.step))
    return 0


def cmd_figurine(a):
    from . import character, formats, printcheck, render, scene

    scene.reset("m")
    spec = character.merge_spec(_load_spec(a.spec))
    spec["animations"] = sorted(set(spec["animations"]) | ({a.pose} if a.pose else set()))
    mesh, rig = character.build(spec)
    fig = character.figurine(mesh, rig, action=a.pose, frame=a.frame, height_mm=a.height,
                             voxel_mm=a.voxel, base=not a.no_base, base_text=a.base_text)
    sc = bpy_scene()
    sc.unit_settings.scale_length = 0.001
    sc.unit_settings.length_unit = "MILLIMETERS"
    r = printcheck.analyze(fig, bed=a.bed, printer=a.printer, material=a.material)
    print(r.pretty())
    print("wrote", formats.export(a.output, [fig]))
    if a.preview:
        render.setup([fig], samples=a.samples, res=(a.res, a.res), view=(-30, 15))
        print("preview", render.still(a.preview))
    return 0 if r.ok else 1


def cmd_rig(a):
    from . import animation, character, formats, scene

    scene.reset("m")
    obs = scene.import_any(a.input)
    mesh = scene.join(obs, os.path.splitext(os.path.basename(a.input))[0])
    mesh, rig = character.auto_rig(mesh, _load_spec(a.spec))
    animation.set_action(rig, "idle")
    print("wrote", formats.export(a.output, [mesh, rig]))
    return 0


def cmd_render(a):
    from . import render, scene

    scene.reset("mm")
    obs = scene.import_any(a.input)
    if a.turntable:
        print("wrote", render.turntable(obs, a.output, frames=a.frames, samples=a.samples, res=(a.res, a.res)))
    else:
        render.setup(obs, samples=a.samples, res=(a.res, a.res))
        print("wrote", render.still(a.output))
    return 0


def cmd_plate(a):
    from . import plate, scene

    scene.reset("mm")
    res = plate.plan(a.parts, a.outdir, printer=a.printer, n_printers=a.printers, material=a.material,
                     gap=a.gap)
    print(plate.render_md(res))
    print("wrote", os.path.join(os.path.abspath(a.outdir), "plan.md"))
    return 0 if all(c["ok"] for c in res["checks"]) else 1


def cmd_printers(a):
    from . import printers

    for key, p in printers.PROFILES.items():
        x, y, z = p["bed"]
        print(f"{key:10s} {p['label']}: {x:g}x{y:g}x{z:g} mm, {p['nozzle']} mm nozzle, x{p['count']} printers,"
              f" materials {', '.join(p['materials'])}")
    return 0


def bpy_scene():
    import bpy
    return bpy.context.scene


def build_parser():
    p = argparse.ArgumentParser(prog="b3d", description="Blender tools for 3D printing and animated characters")
    sub = p.add_subparsers(dest="cmd", required=True)

    def print_opts(sp):
        sp.add_argument("--printer", default="ender3v2", help="printer profile (default: ender3v2)")
        sp.add_argument("--material", default="PLA", help="PLA / PETG / TPU (for estimates)")
        sp.add_argument("--min-wall", type=float, help="override minimum wall thickness mm (profile: 0.8)")
        sp.add_argument("--bed", type=_bed, help="override build volume mm, e.g. 256x256x256")

    def render_opts(sp):
        sp.add_argument("--samples", type=int, help="render samples (default: 256 on GPU, 32 on CPU)")
        sp.add_argument("--device", choices=["auto", "gpu", "cpu"], default="auto",
                        help="render device (auto picks an NVIDIA/AMD/Apple GPU when present)")
        sp.add_argument("--res", type=int, default=800)

    s = sub.add_parser("check", help="analyse a mesh for 3D-print problems")
    s.add_argument("input")
    s.add_argument("--overhang", type=float, help="support angle (profile: 45)")
    s.add_argument("--json", action="store_true")
    print_opts(s)
    s.set_defaults(fn=cmd_check)

    s = sub.add_parser("repair", help="fix a mesh and export STL/3MF")
    s.add_argument("input")
    s.add_argument("-o", "--output", required=True)
    s.add_argument("--remesh", type=float, help="voxel remesh size mm: forces one watertight shell")
    s.add_argument("--scale-to", type=float, help="target size in mm")
    s.add_argument("--axis", default="max", choices=["x", "y", "z", "max"])
    s.add_argument("--units-m", action="store_true", help="input was modelled in metres; convert to mm")
    s.add_argument("--hollow", type=float, help="hollow with this wall thickness mm (resin)")
    s.add_argument("--join", action="store_true", help="join all parts into one object")
    print_opts(s)
    s.set_defaults(fn=cmd_repair)

    s = sub.add_parser("make", help="generate a parametric printable")
    from .models import GENERATORS
    s.add_argument("kind", choices=sorted(GENERATORS))
    s.add_argument("-o", "--output", required=True)
    s.add_argument("--params", help='JSON, e.g. \'{"text": "GOAL"}\'')
    s.add_argument("--set", action="append", metavar="KEY=VALUE", help="single parameter (repeatable)")
    s.add_argument("--preview", help="also render a PNG")
    print_opts(s)
    render_opts(s)
    s.set_defaults(fn=cmd_make)

    s = sub.add_parser("character", help="build a rigged, animated character")
    s.add_argument("--spec", help="character JSON (see examples/)")
    s.add_argument("--name")
    s.add_argument("--color", help="body colour hex")
    s.add_argument("-o", "--outdir", default="out")
    s.add_argument("--formats", default="blend,glb,fbx")
    s.add_argument("--preview", action="store_true", help="render a still PNG")
    s.add_argument("--clip", action="append", help="render an animation clip (repeatable)")
    s.add_argument("--clip-format", default="mp4", choices=["mp4", "gif", "png"])
    s.add_argument("--step", type=int, default=1, help="render every Nth frame")
    render_opts(s)
    s.set_defaults(fn=cmd_character)

    s = sub.add_parser("figurine", help="pose a character and export a print-ready figurine")
    s.add_argument("--spec")
    s.add_argument("--pose", default="wave", help="action to pose from (idle/walk/run/wave/jump)")
    s.add_argument("--frame", type=int)
    s.add_argument("--height", type=float, default=80.0, help="figure height mm")
    s.add_argument("--voxel", type=float, help="remesh voxel mm (default height/300)")
    s.add_argument("--no-base", action="store_true")
    s.add_argument("--base-text")
    s.add_argument("-o", "--output", required=True)
    s.add_argument("--preview")
    print_opts(s)
    render_opts(s)
    s.set_defaults(fn=cmd_figurine)

    s = sub.add_parser("plate", help="split parts across the print farm and export one 3MF per plate")
    s.add_argument("parts", nargs="+", help="model files, optionally with a quantity: part.stl:4")
    s.add_argument("-o", "--outdir", default="out/plates")
    s.add_argument("--printers", type=int, help="number of printers (profile: 4)")
    s.add_argument("--printer", default="ender3v2")
    s.add_argument("--material", default="PLA")
    s.add_argument("--gap", type=float, default=5.0, help="mm between parts")
    s.set_defaults(fn=cmd_plate)

    s = sub.add_parser("printers", help="list printer profiles")
    s.set_defaults(fn=cmd_printers)

    s = sub.add_parser("rig", help="auto-rig an existing humanoid mesh (approximate)")
    s.add_argument("input")
    s.add_argument("--spec")
    s.add_argument("-o", "--output", required=True)
    s.set_defaults(fn=cmd_rig)

    s = sub.add_parser("render", help="render a still or turntable of any model")
    s.add_argument("input")
    s.add_argument("-o", "--output", required=True, help=".png still, or .mp4/.gif with --turntable")
    s.add_argument("--turntable", action="store_true")
    s.add_argument("--frames", type=int, default=48)
    render_opts(s)
    s.set_defaults(fn=cmd_render)
    return p


def main(argv=None):
    if argv is None:
        argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    args = build_parser().parse_args(argv)
    if getattr(args, "device", None):
        from . import render
        render.DEVICE = args.device
    return args.fn(args)
