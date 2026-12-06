"""Scene helpers shared by every tool: reset, units, import/export, objects."""
from __future__ import annotations

import contextlib
import os
import sys

import bpy


@contextlib.contextmanager
def quiet():
    """Silence Blender's C-level stdout chatter (keeps --json output clean)."""
    sys.stdout.flush()
    saved = os.dup(1)
    devnull = os.open(os.devnull, os.O_WRONLY)
    try:
        os.dup2(devnull, 1)
        yield
    finally:
        sys.stdout.flush()
        os.dup2(saved, 1)
        os.close(saved)
        os.close(devnull)


def reset(units: str = "mm") -> bpy.types.Scene:
    """Start from an empty scene.

    units="mm": 1 Blender unit = 1 millimetre (3D printing).
    units="m":  1 Blender unit = 1 metre (animation / film).
    """
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    us = scene.unit_settings
    us.system = "METRIC"
    if units == "mm":
        us.scale_length = 0.001
        us.length_unit = "MILLIMETERS"
    else:
        us.scale_length = 1.0
        us.length_unit = "METERS"
    return scene


def deselect_all() -> None:
    for ob in bpy.context.scene.objects:
        if ob.name in bpy.context.view_layer.objects:
            ob.select_set(False)


def activate(ob: bpy.types.Object, select_only: bool = True) -> None:
    if select_only:
        deselect_all()
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob


def link(ob: bpy.types.Object) -> bpy.types.Object:
    bpy.context.scene.collection.objects.link(ob)
    return ob


def mesh_objects(selected_only: bool = False) -> list[bpy.types.Object]:
    obs = bpy.context.selected_objects if selected_only else bpy.context.scene.objects
    return [o for o in obs if o.type == "MESH"]


def import_any(path: str) -> list[bpy.types.Object]:
    """Import STL / OBJ / PLY / GLB / GLTF / FBX / BLEND and return new mesh objects."""
    path = os.path.abspath(path)
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    with quiet():
        return _import_any(path)


def _import_any(path: str) -> list[bpy.types.Object]:
    ext = os.path.splitext(path)[1].lower()
    before = set(bpy.context.scene.objects)
    if ext == ".stl":
        bpy.ops.wm.stl_import(filepath=path)
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=path)
    elif ext == ".ply":
        bpy.ops.wm.ply_import(filepath=path)
    elif ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=path)
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=path)
    elif ext == ".3mf":
        from . import formats
        return formats.read_3mf(path)
    elif ext == ".blend":
        with bpy.data.libraries.load(path, link=False) as (src, dst):
            dst.objects = list(src.objects)
        for ob in dst.objects:
            if ob is not None:
                link(ob)
    else:
        raise ValueError(f"Unsupported file type: {ext}")
    return [o for o in bpy.context.scene.objects if o not in before and o.type == "MESH"]


def apply_all_modifiers(ob: bpy.types.Object) -> None:
    """Bake modifiers (and armature pose) into the mesh data."""
    dg = bpy.context.evaluated_depsgraph_get()
    ev = ob.evaluated_get(dg)
    mesh = bpy.data.meshes.new_from_object(ev, preserve_all_data_layers=True, depsgraph=dg)
    old = ob.data
    ob.modifiers.clear()
    ob.data = mesh
    if old.users == 0:
        bpy.data.meshes.remove(old)


def apply_transform(ob: bpy.types.Object) -> None:
    bpy.context.view_layer.update()  # location/rotation edits only reach matrix_world after an update
    ob.data.transform(ob.matrix_world)
    ob.matrix_world.identity()


def join(objects: list[bpy.types.Object], name: str = "Joined") -> bpy.types.Object:
    objects = [o for o in objects if o.type == "MESH"]
    if len(objects) == 1:
        objects[0].name = name
        return objects[0]
    activate(objects[0])
    for o in objects[1:]:
        o.select_set(True)
    with bpy.context.temp_override(active_object=objects[0], selected_editable_objects=objects):
        bpy.ops.object.join()
    objects[0].name = name
    return objects[0]


def save_blend(path: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    bpy.context.preferences.filepaths.save_version = 0  # no .blend1 backups
    bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(path), compress=True)
