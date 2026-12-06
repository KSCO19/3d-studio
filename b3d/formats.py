"""Print-format writers (binary STL, 3MF) that bake modifiers and world transforms.

Written in plain Python so output is deterministic and does not depend on
operator context. 1 Blender unit is written as 1 millimetre.
"""
from __future__ import annotations

import os
import struct
import zipfile
from xml.sax.saxutils import escape

import bpy


def _triangles(objects):
    """Yield (name, verts[list of xyz], tris[list of (a,b,c)]) per object, world space."""
    dg = bpy.context.evaluated_depsgraph_get()
    for ob in objects:
        ev = ob.evaluated_get(dg)
        mesh = ev.to_mesh()
        mesh.calc_loop_triangles()
        mw = ob.matrix_world
        verts = [tuple(mw @ v.co) for v in mesh.vertices]
        tris = [tuple(t.vertices) for t in mesh.loop_triangles]
        ev.to_mesh_clear()
        yield ob.name, verts, tris


def write_stl(path: str, objects) -> int:
    """Binary STL, all objects merged. Returns triangle count."""
    records = []
    for _name, verts, tris in _triangles(objects):
        for a, b, c in tris:
            va, vb, vc = verts[a], verts[b], verts[c]
            ux, uy, uz = (vb[i] - va[i] for i in range(3))
            wx, wy, wz = (vc[i] - va[i] for i in range(3))
            n = (uy * wz - uz * wy, uz * wx - ux * wz, ux * wy - uy * wx)
            ln = (n[0] ** 2 + n[1] ** 2 + n[2] ** 2) ** 0.5 or 1.0
            records.append(struct.pack("<12fH", n[0] / ln, n[1] / ln, n[2] / ln, *va, *vb, *vc, 0))
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "wb") as f:
        f.write(b"b3d binary STL (units: mm)".ljust(80, b" "))
        f.write(struct.pack("<I", len(records)))
        f.writelines(records)
    return len(records)


_CT = """<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
 <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
 <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>
</Types>"""
_RELS = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
 <Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>
</Relationships>"""


def write_3mf(path: str, objects) -> int:
    """3MF (millimetres), one <object> per Blender object so slicers keep parts separate."""
    parts, items, total = [], [], 0
    for i, (name, verts, tris) in enumerate(_triangles(objects), start=1):
        v = "".join(f'<vertex x="{x:.5f}" y="{y:.5f}" z="{z:.5f}"/>' for x, y, z in verts)
        t = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in tris)
        parts.append(
            f'<object id="{i}" type="model" name="{escape(name, {chr(34): "&quot;"})}">'
            f"<mesh><vertices>{v}</vertices><triangles>{t}</triangles></mesh></object>"
        )
        items.append(f'<item objectid="{i}"/>')
        total += len(tris)
    model = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<model unit="millimeter" xml:lang="en-US" '
        'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">'
        '<metadata name="Application">b3d blender-tools</metadata>'
        f'<resources>{"".join(parts)}</resources><build>{"".join(items)}</build></model>'
    )
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", _CT)
        z.writestr("_rels/.rels", _RELS)
        z.writestr("3D/3dmodel.model", model)
    return total


def read_3mf(path: str):
    """Minimal 3MF reader (core spec meshes, build transforms ignored)."""
    import xml.etree.ElementTree as ET

    ns = {"m": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"}
    with zipfile.ZipFile(path) as z:
        name = next(n for n in z.namelist() if n.lower().endswith(".model"))
        root = ET.fromstring(z.read(name))
    out = []
    for obj in root.iterfind(".//m:object", ns):
        mesh_el = obj.find("m:mesh", ns)
        if mesh_el is None:
            continue
        verts = [(float(v.get("x")), float(v.get("y")), float(v.get("z")))
                 for v in mesh_el.iterfind("m:vertices/m:vertex", ns)]
        tris = [(int(t.get("v1")), int(t.get("v2")), int(t.get("v3")))
                for t in mesh_el.iterfind("m:triangles/m:triangle", ns)]
        me = bpy.data.meshes.new(obj.get("name") or "3mf_part")
        me.from_pydata(verts, [], tris)
        me.update()
        ob = bpy.data.objects.new(me.name, me)
        bpy.context.scene.collection.objects.link(ob)
        out.append(ob)
    return out


def export(path: str, objects) -> str:
    """Export by extension: .stl .3mf .obj .ply .glb .gltf .fbx .blend"""
    from . import scene

    ext = os.path.splitext(path)[1].lower()
    path = os.path.abspath(path)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    if ext == ".stl":
        n = write_stl(path, objects)
        return f"{path} ({n} triangles)"
    if ext == ".3mf":
        n = write_3mf(path, objects)
        return f"{path} ({n} triangles)"
    if ext == ".blend":
        scene.save_blend(path)
        return path
    scene.deselect_all()
    for o in objects:
        o.select_set(True)
    if objects:
        bpy.context.view_layer.objects.active = objects[0]
    if ext == ".obj":
        bpy.ops.wm.obj_export(filepath=path, export_selected_objects=True)
    elif ext == ".ply":
        bpy.ops.wm.ply_export(filepath=path, export_selected_objects=True)
    elif ext in (".glb", ".gltf"):
        bpy.ops.export_scene.gltf(filepath=path, use_selection=True,
                                  export_format="GLB" if ext == ".glb" else "GLTF_SEPARATE",
                                  export_animation_mode="NLA_TRACKS")
    elif ext == ".fbx":
        bpy.ops.export_scene.fbx(filepath=path, use_selection=True, add_leaf_bones=False,
                                 bake_anim=True, bake_anim_use_nla_strips=True,
                                 bake_anim_use_all_actions=False)
    else:
        raise ValueError(f"Unsupported export type: {ext}")
    return path
