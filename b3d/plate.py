"""Print-farm planning: spread parts across printers, pack build plates, export one 3MF per plate.

1. Every part (with its quantity) is checked and gets a rough time estimate.
2. Parts are assigned to printers longest-first (LPT), so all printers finish
   at about the same time.
3. Each printer's parts are packed onto as few plates as possible with shelf
   packing (5 mm gaps, rotated 90 degrees when that fits better).
4. Each plate is written as printerN_plateM.3mf in bed coordinates (0..220 mm),
   plus plan.md / plan.json summarising who prints what.
"""
from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass

import bpy
from mathutils import Matrix

from . import formats, printcheck, printers, scene


@dataclass
class Part:
    name: str
    obj: bpy.types.Object
    w: float
    d: float
    h: float
    grams: float
    hours: float
    rotated: bool = False
    x: float = 0.0
    y: float = 0.0


def _footprint(ob):
    co = [v.co for v in ob.data.vertices]
    return (max(c.x for c in co) - min(c.x for c in co), max(c.y for c in co) - min(c.y for c in co),
            max(c.z for c in co) - min(c.z for c in co))


def load_parts(specs, printer, material):
    """specs: ["file.stl", "other.3mf:4"] -> list[Part] (one per copy), report list."""
    parts, reports = [], []
    for spec in specs:
        path, qty = spec, 1
        head, sep, tail = spec.rpartition(":")
        if sep and tail.isdigit():
            path, qty = head, int(tail)
        obs = scene.import_any(path)
        if not obs:
            raise ValueError(f"{path}: no mesh found")
        base = os.path.splitext(os.path.basename(path))[0]
        ob = scene.join(obs, base)
        scene.apply_transform(ob)
        printcheck.place_on_bed(ob)
        r = printcheck.analyze(ob, printer=printer, material=material)
        reports.append((base, qty, r))
        w, d, h = _footprint(ob)
        for i in range(qty):
            o = ob if i == 0 else ob.copy()
            if i:
                scene.link(o)
            o.name = f"{base}_{i + 1}" if qty > 1 else base
            parts.append(Part(o.name, o, w, d, h, r.estimate["grams"], r.estimate["hours"]))
    return parts, reports


def assign(parts, n_printers):
    """Longest-processing-time-first assignment. Returns list of part lists."""
    loads = [[0.0, i, []] for i in range(n_printers)]
    for p in sorted(parts, key=lambda p: -p.hours):
        tgt = min(loads, key=lambda L: (L[0], L[1]))
        tgt[0] += p.hours
        tgt[2].append(p)
    return [L[2] for L in sorted(loads, key=lambda L: L[1])]


def pack(parts, bed_w, bed_d, gap=5.0):
    """Shelf packing. Returns list of plates (each a list of placed Parts)."""
    plates = []
    todo = sorted(parts, key=lambda p: -max(p.w, p.d))
    while todo:
        placed, shelf_y, shelf_h, x, left = [], 0.0, 0.0, 0.0, []
        for p in todo:
            fitted = False
            for rot in (False, True):
                w, d = (p.d, p.w) if rot else (p.w, p.d)
                if w > bed_w or d > bed_d:
                    continue
                if x + w <= bed_w and shelf_y + d <= bed_d:              # same shelf
                    p.rotated, p.x, p.y = rot, x, shelf_y
                    x += w + gap
                    shelf_h = max(shelf_h, d)
                    fitted = True
                    break
                ny = shelf_y + shelf_h + gap                              # new shelf
                if w <= bed_w and ny + d <= bed_d:
                    shelf_y, shelf_h, x = ny, d, 0.0
                    p.rotated, p.x, p.y = rot, 0.0, shelf_y
                    x = w + gap
                    fitted = True
                    break
            (placed if fitted else left).append(p)
        if not placed:
            raise ValueError(f"part(s) too big for the bed: {', '.join(p.name for p in left)}")
        plates.append(placed)
        todo = left
    return plates


def _place(p, ox, oy):
    """Move a part's footprint so its min corner sits at (ox, oy) on the bed."""
    rot = Matrix.Rotation(math.pi / 2, 4, "Z") if p.rotated else Matrix.Identity(4)
    co = [rot @ v.co for v in p.obj.data.vertices]
    mnx, mny = min(c.x for c in co), min(c.y for c in co)
    p.obj.matrix_world = Matrix.Translation((ox - mnx, oy - mny, 0.0)) @ rot


def plan(specs, outdir, printer=None, n_printers=None, material="PLA", gap=5.0):
    prof = printers.get(printer)
    n = n_printers or prof["count"]
    bx, by, _ = printers.usable_bed(prof)
    m = prof["margin"]
    parts, reports = load_parts(specs, printer, material)
    too_big = [p.name for p in parts if min(p.w, p.d) > min(bx, by) or max(p.w, p.d) > max(bx, by)
               or p.h > prof["bed"][2]]
    if too_big:
        raise ValueError(f"too big for {prof['label']} ({bx:g}x{by:g}x{prof['bed'][2]:g} mm usable): "
                         f"{', '.join(too_big)} - scale down or split the model")
    os.makedirs(outdir, exist_ok=True)
    result = {"printer": prof["label"], "material": material.upper(), "printers": []}
    for i, group in enumerate(assign(parts, n), start=1):
        entry = {"printer": i, "plates": [], "hours": 0.0, "grams": 0.0}
        if group:
            for j, plate_parts in enumerate(pack(group, bx, by, gap), start=1):
                # centre the group on the bed (the middle is usually the most level spot)
                used_w = max(p.x + (p.d if p.rotated else p.w) for p in plate_parts)
                used_d = max(p.y + (p.w if p.rotated else p.d) for p in plate_parts)
                cx, cy = m + (bx - used_w) / 2, m + (by - used_d) / 2
                for p in plate_parts:
                    _place(p, cx + p.x, cy + p.y)
                path = os.path.join(outdir, f"printer{i}_plate{j}.3mf")
                formats.write_3mf(path, [p.obj for p in plate_parts])
                hrs = round(sum(p.hours for p in plate_parts), 2)
                g = round(sum(p.grams for p in plate_parts), 1)
                entry["plates"].append({"file": os.path.basename(path), "parts": [p.name for p in plate_parts],
                                        "hours": hrs, "grams": g})
                entry["hours"] = round(entry["hours"] + hrs, 2)
                entry["grams"] = round(entry["grams"] + g, 1)
        result["printers"].append(entry)
    result["finish_hours"] = max(e["hours"] for e in result["printers"])
    result["total_grams"] = round(sum(e["grams"] for e in result["printers"]), 1)
    result["checks"] = [{"part": name, "qty": q, "ok": r.ok, "issues": r.issues, "warnings": r.warnings}
                        for name, q, r in reports]
    with open(os.path.join(outdir, "plan.json"), "w") as f:
        json.dump(result, f, indent=2)
    with open(os.path.join(outdir, "plan.md"), "w") as f:
        f.write(render_md(result))
    return result


def render_md(res):
    out = [f"# Print plan - {res['printer']} x{len(res['printers'])}, {res['material']}", "",
           f"All printers done in about **{res['finish_hours']} h**, "
           f"about **{res['total_grams']} g** of filament in total. "
           "These are rough estimates: slice each plate for real numbers.", "",
           "| Printer | Plate file | Parts | Est. hours | Est. grams |", "|---|---|---|---|---|"]
    for e in res["printers"]:
        if not e["plates"]:
            out.append(f"| {e['printer']} | (idle) | | | |")
        for pl in e["plates"]:
            out.append(f"| {e['printer']} | {pl['file']} | {', '.join(pl['parts'])} | {pl['hours']} | {pl['grams']} |")
    out += ["", "## Part checks", ""]
    for c in res["checks"]:
        status = "print-ready" if c["ok"] else "NOT print-ready"
        out.append(f"- **{c['part']}** x{c['qty']}: {status}")
        out += [f"  - issue: {m}" for m in c["issues"]]
        out += [f"  - warning: {m}" for m in c["warnings"]]
    return "\n".join(out) + "\n"
