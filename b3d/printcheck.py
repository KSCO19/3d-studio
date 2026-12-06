"""3D-print readiness: analysis report + automatic repair.

Units are millimetres (1 Blender unit = 1 mm).

Checks
  watertight     no boundary / non-manifold edges
  normals        consistent winding, pointing outward (positive volume)
  self-intersect no faces crossing each other
  degenerate     zero-area faces / zero-length edges
  loose          stray vertices/edges with no faces
  thin walls     sampled wall thickness below the nozzle-driven minimum
  overhangs      downward-facing area steeper than the support angle
  fits bed       bounding box inside the printer build volume
"""
from __future__ import annotations

import math
import random
from dataclasses import asdict, dataclass, field

import bmesh
import bpy
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree


@dataclass
class Report:
    name: str
    triangles: int = 0
    size_mm: tuple = (0.0, 0.0, 0.0)
    volume_cm3: float = 0.0
    surface_cm2: float = 0.0
    boundary_edges: int = 0
    non_manifold_edges: int = 0
    non_manifold_verts: int = 0
    loose_verts: int = 0
    loose_edges: int = 0
    degenerate_faces: int = 0
    inverted_normals: bool = False
    self_intersections: int = 0
    shells: int = 0
    thin_wall_samples: int = 0
    thin_wall_min_mm: float | None = None
    overhang_area_cm2: float = 0.0
    overhang_pct: float = 0.0
    fits_bed: bool = True
    bed_contact_cm2: float = 0.0
    estimate: dict = field(default_factory=dict)
    issues: list = field(default_factory=list)
    warnings: list = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.issues

    def to_dict(self) -> dict:
        d = asdict(self)
        d["ok"] = self.ok
        return d

    def pretty(self) -> str:
        sx, sy, sz = self.size_mm
        lines = [
            f"== {self.name} ==  {'PRINT-READY' if self.ok else 'NOT PRINT-READY'}",
            f"  size        {sx:.2f} x {sy:.2f} x {sz:.2f} mm   triangles {self.triangles}",
            f"  volume      {self.volume_cm3:.2f} cm^3   surface {self.surface_cm2:.2f} cm^2   shells {self.shells}",
            f"  manifold    boundary={self.boundary_edges} non-manifold edges={self.non_manifold_edges}"
            f" verts={self.non_manifold_verts}",
            f"  cleanup     loose verts={self.loose_verts} edges={self.loose_edges}"
            f" degenerate faces={self.degenerate_faces}",
            f"  normals     {'INVERTED' if self.inverted_normals else 'outward'}"
            f"   self-intersections {self.self_intersections}",
            f"  thin walls  {self.thin_wall_samples} samples"
            + (f" (min {self.thin_wall_min_mm:.2f} mm)" if self.thin_wall_min_mm is not None else ""),
            f"  overhangs   {self.overhang_area_cm2:.2f} cm^2 ({self.overhang_pct:.1f}% of surface)"
            f"   bed contact {self.bed_contact_cm2:.2f} cm^2",
        ]
        if self.estimate:
            e = self.estimate
            lines.append(f"  estimate    ~{e['grams']} g {e['material']} ({e['metres']} m), ~{e['hours']} h"
                         " at 15% infill (rough - slice for real numbers)")
        lines += [f"  ISSUE: {m}" for m in self.issues]
        lines += [f"  warn:  {m}" for m in self.warnings]
        return "\n".join(lines)


def _world_bmesh(ob) -> bmesh.types.BMesh:
    """World-space triangles exactly as the STL/3MF writers emit them."""
    from .formats import _triangles

    bpy.context.view_layer.update()
    _name, verts, tris = next(_triangles([ob]))
    me = bpy.data.meshes.new("_b3d_check")
    me.from_pydata(verts, [], tris)
    bm = bmesh.new()
    bm.from_mesh(me)
    bpy.data.meshes.remove(me)
    bm.normal_update()
    return bm


def _count_shells(bm) -> int:
    seen, shells = set(), 0
    for f in bm.faces:
        if f.index in seen:
            continue
        shells += 1
        stack = [f]
        seen.add(f.index)
        while stack:
            cur = stack.pop()
            for e in cur.edges:
                for nf in e.link_faces:
                    if nf.index not in seen:
                        seen.add(nf.index)
                        stack.append(nf)
    return shells


def analyze(ob, *, min_wall: float | None = None, overhang_deg: float | None = None,
            bed=None, wall_samples: int = 2000, printer: str | None = None,
            material: str = "PLA") -> Report:
    """Analyse printability. Defaults come from the printer profile (Ender 3 V2)."""
    from . import printers

    prof = printers.get(printer)
    min_wall = prof["min_wall"] if min_wall is None else min_wall
    overhang_deg = prof["overhang_deg"] if overhang_deg is None else overhang_deg
    bed = printers.usable_bed(prof) if bed is None else bed
    bm = _world_bmesh(ob)
    bm.faces.ensure_lookup_table()
    bm.verts.index_update()
    bm.faces.index_update()
    r = Report(name=ob.name)

    if not bm.faces:
        r.issues.append("object has no faces")
        bm.free()
        return r

    r.triangles = sum(len(f.verts) - 2 for f in bm.faces)
    xs = [v.co.x for v in bm.verts]
    ys = [v.co.y for v in bm.verts]
    zs = [v.co.z for v in bm.verts]
    r.size_mm = (max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs))
    zmin = min(zs)

    r.boundary_edges = sum(1 for e in bm.edges if e.is_boundary)
    r.non_manifold_edges = sum(1 for e in bm.edges if not e.is_manifold and not e.is_boundary and e.link_faces)
    r.non_manifold_verts = sum(1 for v in bm.verts if v.link_faces and not v.is_manifold)
    r.loose_verts = sum(1 for v in bm.verts if not v.link_edges)
    r.loose_edges = sum(1 for e in bm.edges if e.is_wire)
    r.degenerate_faces = sum(1 for f in bm.faces if f.calc_area() < 1e-8)
    r.shells = _count_shells(bm)

    area = sum(f.calc_area() for f in bm.faces)
    r.surface_cm2 = area / 100.0
    vol = bm.calc_volume(signed=True)
    r.volume_cm3 = abs(vol) / 1000.0
    r.inverted_normals = vol < 0

    # Self-intersections: overlapping triangle pairs that share no vertex.
    bvh = BVHTree.FromBMesh(bm, epsilon=0.0)
    hits = 0
    for a, b in bvh.overlap(bvh):
        if a < b:
            va = {v.index for v in bm.faces[a].verts}
            if not va.intersection(v.index for v in bm.faces[b].verts):
                hits += 1
    r.self_intersections = hits

    # Thin walls: shoot rays inward from face centres; distance to the
    # opposite surface approximates local wall thickness.
    faces = list(bm.faces)
    rng = random.Random(1)
    if len(faces) > wall_samples:
        faces = rng.sample(faces, wall_samples)
    thin, tmin = 0, None
    for f in faces:
        if f.calc_area() < 1e-8:
            continue
        n = f.normal
        origin = f.calc_center_median() - n * 1e-3
        loc, _nrm, idx, dist = bvh.ray_cast(origin, -n)
        if loc is None or idx == f.index:
            continue
        dist += 1e-3
        if tmin is None or dist < tmin:
            tmin = dist
        if dist < min_wall:
            thin += 1
    r.thin_wall_samples = thin
    r.thin_wall_min_mm = tmin

    # Overhangs: faces pointing downward more steeply than the support angle,
    # ignoring faces resting on the bed.
    limit = -math.cos(math.radians(overhang_deg))
    oh = 0.0
    for f in bm.faces:
        if f.normal.z < limit and f.calc_center_median().z > zmin + 0.2:
            oh += f.calc_area()
    r.overhang_area_cm2 = oh / 100.0
    r.overhang_pct = 100.0 * oh / area if area else 0.0

    r.bed_contact_cm2 = sum(f.calc_area() for f in bm.faces
                            if f.normal.z < -0.99 and f.calc_center_median().z < zmin + 0.05) / 100.0
    r.estimate = printers.estimate(r.volume_cm3, r.surface_cm2, prof, material)

    bed_sorted = sorted(bed[:2])
    r.fits_bed = (sorted(r.size_mm[:2])[0] <= bed_sorted[0] and sorted(r.size_mm[:2])[1] <= bed_sorted[1]
                  and r.size_mm[2] <= bed[2])

    # Verdict
    if r.boundary_edges:
        r.issues.append(f"{r.boundary_edges} open (boundary) edges - mesh has holes")
    if r.non_manifold_edges or r.non_manifold_verts:
        r.issues.append("non-manifold geometry")
    if r.inverted_normals:
        r.issues.append("normals point inward")
    if r.self_intersections:
        r.issues.append(f"{r.self_intersections} self-intersecting face pairs")
    if r.degenerate_faces:
        r.issues.append(f"{r.degenerate_faces} zero-area faces")
    if not r.fits_bed:
        r.issues.append(f"does not fit build volume {bed[0]:g}x{bed[1]:g}x{bed[2]:g} mm")
    if r.loose_verts or r.loose_edges:
        r.warnings.append("loose vertices/edges (ignored by slicers, removed by repair)")
    if r.shells > 1:
        r.warnings.append(f"{r.shells} separate shells (fine if intentional; repair --remesh fuses them)")
    if thin:
        r.warnings.append(f"{thin} sampled spots thinner than {min_wall} mm")
    if r.overhang_pct > 5:
        r.warnings.append(f"{r.overhang_pct:.0f}% of surface overhangs >{overhang_deg:g} deg - enable supports or reorient")
    if r.bed_contact_cm2 < 1.0 and r.size_mm[2] > 20:
        r.warnings.append(f"only {r.bed_contact_cm2:.2f} cm^2 touches the bed for a {r.size_mm[2]:.0f} mm tall part"
                          " - add a brim or a base, or reorient")
    if r.size_mm[2] > 3 * max(min(r.size_mm[:2]), 1e-6):
        r.warnings.append("tall and narrow - may wobble or snap; consider a brim or printing slower")
    if max(r.size_mm) < 5:
        r.warnings.append("model is under 5 mm - was it modelled in metres? try --scale-to")
    bm.free()
    return r


def _clean(ob, merge_dist, fill_holes, stats):
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    nv = len(bm.verts)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=merge_dist)
    stats["merged_verts"] = stats.get("merged_verts", 0) + nv - len(bm.verts)
    # Triangulate with the "beauty" rule (avoids sliver triangles), then drop
    # anything still zero-area, so the exported triangles are exactly these.
    bmesh.ops.triangulate(bm, faces=bm.faces[:], quad_method="BEAUTY", ngon_method="BEAUTY")
    nf = len(bm.faces)
    bmesh.ops.dissolve_degenerate(bm, edges=bm.edges[:], dist=merge_dist)
    bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 3], quad_method="BEAUTY",
                          ngon_method="BEAUTY")
    stats["degenerate_removed"] = stats.get("degenerate_removed", 0) + max(0, nf - len(bm.faces))
    loose_v = [v for v in bm.verts if not v.link_faces]
    loose_e = [e for e in bm.edges if not e.link_faces]
    stats["removed_loose"] = stats.get("removed_loose", 0) + len(loose_v) + len(loose_e)
    bmesh.ops.delete(bm, geom=loose_e, context="EDGES")
    bmesh.ops.delete(bm, geom=[v for v in loose_v if v.is_valid], context="VERTS")
    if fill_holes:
        boundary = [e for e in bm.edges if e.is_boundary]
        if boundary:
            res = bmesh.ops.holes_fill(bm, edges=boundary, sides=0)
            bmesh.ops.triangulate(bm, faces=res["faces"], quad_method="BEAUTY", ngon_method="BEAUTY")
            stats["filled_holes"] = stats.get("filled_holes", 0) + len(res["faces"])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if bm.calc_volume(signed=True) < 0:
        bmesh.ops.reverse_faces(bm, faces=bm.faces)
    bm.to_mesh(ob.data)
    bm.free()


def repair(ob, *, merge_dist: float = 1e-4, remesh_voxel: float | None = None,
           fill_holes: bool = True) -> dict:
    """Fix common problems in place. Returns counts of what changed.

    Merges duplicate vertices, removes degenerate faces and loose geometry,
    fills holes, makes normals consistent and outward, and triangulates.

    remesh_voxel (mm): rebuild the surface as a single watertight shell with a
    voxel remesh. Fixes self-intersections, overlapping parts and holes at the
    cost of sharp detail smaller than the voxel size.
    """
    from . import scene

    scene.apply_all_modifiers(ob)
    scene.apply_transform(ob)
    stats = {}
    _clean(ob, merge_dist, fill_holes, stats)
    if remesh_voxel:
        mod = ob.modifiers.new("b3d_remesh", "REMESH")
        mod.mode = "VOXEL"
        mod.voxel_size = remesh_voxel
        mod.adaptivity = 0.0
        scene.apply_all_modifiers(ob)
        stats["remesh_voxel_mm"] = remesh_voxel
        _clean(ob, merge_dist, fill_holes, stats)
    ob.data.update()
    return stats


def place_on_bed(ob, center: bool = True) -> None:
    """Drop the object so it rests on Z=0, centred on the origin in XY."""
    from . import scene

    scene.apply_transform(ob)
    co = [v.co for v in ob.data.vertices]
    mn = Vector((min(c.x for c in co), min(c.y for c in co), min(c.z for c in co)))
    mx = Vector((max(c.x for c in co), max(c.y for c in co), max(c.z for c in co)))
    off = Vector((-(mn.x + mx.x) / 2 if center else 0, -(mn.y + mx.y) / 2 if center else 0, -mn.z))
    ob.data.transform(Matrix.Translation(off))
    ob.data.update()


def scale_to(ob, size_mm: float, axis: str = "max") -> float:
    """Uniformly scale so the given axis (x/y/z/max) measures size_mm. Returns factor."""
    from . import scene

    scene.apply_transform(ob)
    co = [v.co for v in ob.data.vertices]
    dims = [max(c[i] for c in co) - min(c[i] for c in co) for i in range(3)]
    cur = max(dims) if axis == "max" else dims["xyz".index(axis)]
    if cur <= 0:
        return 1.0
    f = size_mm / cur
    ob.data.transform(Matrix.Scale(f, 4))
    ob.data.update()
    return f


def hollow(ob, wall_mm: float = 2.0) -> None:
    """Hollow a solid (for resin printing / saving filament) with an inner shell."""
    from . import scene

    mod = ob.modifiers.new("b3d_shell", "SOLIDIFY")
    mod.thickness = wall_mm
    mod.offset = -1.0
    mod.use_even_offset = True
    scene.apply_all_modifiers(ob)
