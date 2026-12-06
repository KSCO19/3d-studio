"""Preview rendering: studio lighting, framing camera, stills, turntables, clips.

Uses Cycles on CPU by default so it works on headless servers without a GPU.
On a desktop with a GPU pass engine="BLENDER_EEVEE" for much faster previews.
"""
from __future__ import annotations

import glob
import math
import os
import shutil
import subprocess

import addon_utils
import bpy
from mathutils import Vector

from . import scene

DEVICE = os.environ.get("B3D_DEVICE", "auto")   # auto | gpu | cpu  (CLI: --device)


def use_gpu(device: str | None = None) -> str:
    """Point Cycles at the best GPU backend available (OptiX > CUDA > HIP > Metal > oneAPI).
    Returns "GPU (<backend>: <names>)" or "CPU"."""
    device = (device or DEVICE).lower()
    if device == "cpu":
        return "CPU"
    addon_utils.enable("cycles", default_set=True)
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for backend in ("OPTIX", "CUDA", "HIP", "METAL", "ONEAPI"):
        try:
            prefs.compute_device_type = backend
        except TypeError:
            continue
        prefs.refresh_devices()
        gpus = [d for d in prefs.devices if d.type == backend]
        if gpus:
            for d in prefs.devices:
                d.use = d.type == backend
            return f"GPU ({backend}: {', '.join(d.name for d in gpus)})"
    if device == "gpu":
        raise RuntimeError("--device gpu requested but Cycles found no supported GPU")
    return "CPU"


def _bounds(objects):
    dg = bpy.context.evaluated_depsgraph_get()
    pts = []
    for ob in objects:
        if ob.type != "MESH":
            continue
        ev = ob.evaluated_get(dg)
        pts += [ev.matrix_world @ Vector(c) for c in ev.bound_box]
    mn = Vector([min(p[i] for p in pts) for i in range(3)])
    mx = Vector([max(p[i] for p in pts) for i in range(3)])
    return mn, mx


def setup(objects, *, engine="CYCLES", samples=None, res=(800, 800), bg="#20242B",
          ground=True, default_color="#C9CED6", margin=1.35, view=(-35, 20)):
    """Add camera, lights, ground and world framed around `objects`."""
    sc = bpy.context.scene
    if engine == "CYCLES":
        addon_utils.enable("cycles", default_set=True)
        sc.render.engine = "CYCLES"
        dev = use_gpu()
        sc.cycles.device = "GPU" if dev.startswith("GPU") else "CPU"
        # GPU: film-quality default; CPU: quick preview default
        sc.cycles.samples = samples or (256 if sc.cycles.device == "GPU" else 32)
        sc.cycles.use_denoising = True
        if sc.cycles.device == "GPU" and "OPTIX" in dev:
            sc.cycles.denoiser = "OPTIX"          # denoise on the GPU too (default OIDN runs on CPU)
        print(f"render: Cycles on {dev}, {sc.cycles.samples} samples, {res[0]}x{res[1]}")
    else:
        sc.render.engine = engine
    sc.render.resolution_x, sc.render.resolution_y = res
    sc.render.film_transparent = False
    sc.view_settings.view_transform = "AgX"

    from .character import _rgba, material
    world = bpy.data.worlds.new("b3d_world")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = _rgba(bg)
    world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.6
    sc.world = world

    default_mat = material("b3d_default", default_color, roughness=0.55)
    for ob in objects:
        if ob.type == "MESH" and not any(s.material for s in ob.material_slots):
            ob.data.materials.append(default_mat)

    mn, mx = _bounds(objects)
    center = (mn + mx) / 2
    size = max((mx - mn).length, 1e-6)

    if ground:
        bpy.ops.mesh.primitive_plane_add(size=size * 20, location=(center.x, center.y, mn.z))
        g = bpy.context.active_object
        g.name = "b3d_ground"
        g.data.materials.append(material("b3d_ground", bg, roughness=0.9))

    cam_data = bpy.data.cameras.new("b3d_cam")
    cam_data.lens = 50
    cam_data.clip_start = size * 0.01
    cam_data.clip_end = size * 100
    cam = scene.link(bpy.data.objects.new("b3d_cam", cam_data))
    sc.camera = cam
    yaw, pitch = map(math.radians, view)
    fov = 2 * math.atan(36 / (2 * cam_data.lens))
    dist = (size * margin / 2) / math.tan(fov / 2)
    cam.location = center + Vector((math.sin(yaw) * math.cos(pitch), -math.cos(yaw) * math.cos(pitch),
                                    math.sin(pitch))) * dist
    cam.rotation_euler = (center - cam.location).to_track_quat("-Z", "Y").to_euler()

    for name, energy, off, sz in (("key", 220, (-1.0, -1.2, 1.6), 0.6), ("fill", 60, (1.4, -0.8, 0.6), 1.0),
                                  ("rim", 160, (0.5, 1.5, 1.4), 0.4)):
        ld = bpy.data.lights.new("b3d_" + name, "AREA")
        ld.energy = energy * size * size
        ld.size = size * sz
        lo = scene.link(bpy.data.objects.new("b3d_" + name, ld))
        lo.location = center + Vector(off) * size
        lo.rotation_euler = (center - lo.location).to_track_quat("-Z", "Y").to_euler()
    return cam, center, dist


def still(path, frame=None):
    sc = bpy.context.scene
    if frame is not None:
        sc.frame_set(frame)
    sc.render.image_settings.file_format = "PNG"
    sc.render.filepath = os.path.abspath(path)
    os.makedirs(os.path.dirname(sc.render.filepath) or ".", exist_ok=True)
    bpy.ops.render.render(write_still=True)
    return sc.render.filepath


def turntable(objects, out_path, frames=48, fps=24, **setup_kw):
    """Spin the camera 360 degrees around the objects and encode a clip."""
    cam, center, _ = setup(objects, **setup_kw)
    pivot = scene.link(bpy.data.objects.new("b3d_pivot", None))
    pivot.location = center
    cam.parent = pivot
    cam.location = cam.location - center
    pivot.rotation_euler = (0, 0, 0)
    pivot.keyframe_insert("rotation_euler", frame=1)
    pivot.rotation_euler = (0, 0, 2 * math.pi)
    pivot.keyframe_insert("rotation_euler", frame=frames + 1)
    _linear(pivot)
    sc = bpy.context.scene
    sc.frame_start, sc.frame_end = 1, frames
    return animation(out_path, fps=fps)


def _linear(ob):
    from bpy_extras import anim_utils

    ad = ob.animation_data
    cb = anim_utils.action_get_channelbag_for_slot(ad.action, ad.action_slot)
    for fc in cb.fcurves:
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"


def animation(out_path, fps=None, step=1):
    """Render scene frame range to PNGs, then encode .mp4 / .gif with ffmpeg if available."""
    sc = bpy.context.scene
    fps = fps or sc.render.fps
    base, ext = os.path.splitext(os.path.abspath(out_path))
    frames_dir = base + "_frames"
    os.makedirs(frames_dir, exist_ok=True)
    for old in glob.glob(os.path.join(frames_dir, "*.png")):
        os.remove(old)
    sc.render.image_settings.file_format = "PNG"
    n = 0
    for f in range(sc.frame_start, sc.frame_end + 1, step):
        sc.frame_set(f)
        sc.render.filepath = os.path.join(frames_dir, f"f_{n:04d}.png")
        bpy.ops.render.render(write_still=True)
        n += 1
    ff = shutil.which("ffmpeg")
    if not ff or ext.lower() not in (".mp4", ".gif"):
        return frames_dir
    src = os.path.join(frames_dir, "f_%04d.png")
    rate = str(fps / step)
    if ext.lower() == ".gif":
        vf = "split[a][b];[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=sierra2_4a"
        cmd = [ff, "-y", "-loglevel", "error", "-framerate", rate, "-i", src, "-vf", vf, "-loop", "0", base + ext]
    else:
        cmd = [ff, "-y", "-loglevel", "error", "-framerate", rate, "-i", src, "-c:v", "libx264",
               "-pix_fmt", "yuv420p", "-crf", "18", base + ext]
    subprocess.run(cmd, check=True)
    return base + ext
