"""Keyframed action library for the b3d template rig.

Each action is a list of keys:  (frame, {bone: [(axis, degrees), ...]}, root_offset)
Rotations are about armature-space axes (X = character's left, -Y = forward,
Z = up), relative to the rest pose. Actions are pushed to NLA tracks so every
one of them is exported to glTF/FBX as a separate clip.
"""
from __future__ import annotations

import bpy
from mathutils import Quaternion, Vector

X, Y, Z = (1, 0, 0), (0, 1, 0), (0, 0, 1)


def _cycle(n, fn):
    return [fn(i) for i in range(n)]


def idle(h):
    def k(f, t):
        return (f, {
            "spine": [(X, -2 * t)], "chest": [(X, -2 * t)], "head": [(Z, 4 * t), (X, 2 * t)],
            "upper_arm.L": [(Y, -3 * t)], "upper_arm.R": [(Y, 3 * t)],
        }, (0, 0, -0.008 * h * abs(t)))
    return [k(1, 0), k(13, 1), k(25, 0), k(37, -1), k(49, 0)]


def _locomotion(h, frames, leg, knee, arm, bob, lean, elbow):
    half = frames // 2

    def pose(f, s):  # s = +1 left leg forward, -1 right leg forward, 0 passing
        return (f, {
            "thigh.L": [(X, -leg * s)], "thigh.R": [(X, leg * s)],
            "shin.L": [(X, knee * (1 if s < 0 else 0.25))], "shin.R": [(X, knee * (1 if s > 0 else 0.25))],
            "foot.L": [(X, 10 * s)], "foot.R": [(X, -10 * s)],
            "upper_arm.L": [(X, arm * s)], "upper_arm.R": [(X, -arm * s)],
            "forearm.L": [(X, -elbow)], "forearm.R": [(X, -elbow)],
            "hips": [(Z, 6 * s), (X, -lean)], "chest": [(Z, -8 * s)], "head": [(Z, 2 * s)],
        }, (0, 0, -bob * h if s else 0.0))

    def passing(f, s):
        return (f, {
            "thigh.L": [(X, -leg * 0.1 * s)], "thigh.R": [(X, leg * 0.1 * s)],
            "shin.L": [(X, knee * (1.3 if s > 0 else 0.1))], "shin.R": [(X, knee * (1.3 if s < 0 else 0.1))],
            "upper_arm.L": [(X, 0)], "upper_arm.R": [(X, 0)],
            "forearm.L": [(X, -elbow)], "forearm.R": [(X, -elbow)],
            "hips": [(X, -lean)],
        }, (0, 0, bob * 0.6 * h))

    q = half // 2
    return [pose(1, 1), passing(1 + q, 1), pose(1 + half, -1), passing(1 + half + q, -1), pose(1 + frames, 1)]


def walk(h):
    return _locomotion(h, 24, leg=28, knee=35, arm=22, bob=0.015, lean=3, elbow=10)


def run(h):
    return _locomotion(h, 16, leg=45, knee=80, arm=50, bob=0.04, lean=12, elbow=70)


def wave(h):
    up = {"upper_arm.R": [(Y, 80)], "head": [(Z, -8), (Y, 6)], "chest": [(Y, 4)]}

    def k(f, w):
        p = dict(up)
        p["forearm.R"] = [(Y, 30 + 25 * w)]
        p["hand.R"] = [(Y, 15 * w)]
        return (f, p, (0, 0, 0))
    rest = (1, {}, (0, 0, 0))
    keys = [rest, (8, {**up, "forearm.R": [(Y, 30)]}, (0, 0, 0))]
    keys += [k(12 + 8 * i, 1 if i % 2 == 0 else -1) for i in range(4)]
    keys += [(48, {**up, "forearm.R": [(Y, 30)]}, (0, 0, 0)), (56, {}, (0, 0, 0))]
    return keys


def jump(h):
    crouch = {"thigh.L": [(X, -45)], "thigh.R": [(X, -45)], "shin.L": [(X, 80)], "shin.R": [(X, 80)],
              "foot.L": [(X, -35)], "foot.R": [(X, -35)], "hips": [(X, -15)],
              "upper_arm.L": [(X, 35)], "upper_arm.R": [(X, 35)]}
    air = {"thigh.L": [(X, -20)], "thigh.R": [(X, -10)], "shin.L": [(X, 40)], "shin.R": [(X, 25)],
           "foot.L": [(X, 20)], "foot.R": [(X, 20)],
           "upper_arm.L": [(Y, -110)], "upper_arm.R": [(Y, 110)], "head": [(X, -10)]}
    return [
        (1, {}, (0, 0, 0)),
        (8, crouch, (0, 0, -0.12 * h)),
        (14, {"upper_arm.L": [(Y, -90)], "upper_arm.R": [(Y, 90)], "foot.L": [(X, 30)], "foot.R": [(X, 30)]},
         (0, 0, 0.05 * h)),
        (22, air, (0, 0, 0.35 * h)),
        (30, {"thigh.L": [(X, -15)], "thigh.R": [(X, -15)], "shin.L": [(X, 20)], "shin.R": [(X, 20)],
              "upper_arm.L": [(Y, -40)], "upper_arm.R": [(Y, 40)]}, (0, 0, 0.04 * h)),
        (34, crouch, (0, 0, -0.10 * h)),
        (44, {}, (0, 0, 0)),
    ]


LIBRARY = {"idle": idle, "walk": walk, "run": run, "wave": wave, "jump": jump}


def _apply_pose(rig, pose, root_off):
    from .character import quat_world

    for pb in rig.pose.bones:
        pb.rotation_quaternion = Quaternion()
        pb.location = Vector()
        pb.scale = Vector((1, 1, 1))
    for bone, rots in pose.items():
        pb = rig.pose.bones.get(bone)
        if pb is None:
            continue
        q = Quaternion()
        for axis, deg in rots:
            q = quat_world(pb, axis, deg) @ q
        pb.rotation_quaternion = q
    root = rig.pose.bones["root"]
    # root bone points +Y in rest; convert armature-space offset to bone space
    m = root.bone.matrix_local.to_3x3()
    root.location = m.inverted() @ Vector(root_off)


def make_action(rig, name, keys):
    rig.animation_data_create()
    act = bpy.data.actions.new(name)
    act.use_fake_user = True
    rig.animation_data.action = act
    for frame, pose, root_off in keys:
        _apply_pose(rig, pose, root_off)
        for pb in rig.pose.bones:
            pb.keyframe_insert("rotation_quaternion", frame=frame, group=pb.name)
        rig.pose.bones["root"].keyframe_insert("location", frame=frame, group="root")
    act["b3d_loop"] = name in ("idle", "walk", "run")
    return act


def add_library(rig, names, fps=24):
    h = rig.data.bones["head"].tail_local.z
    ad = rig.animation_data_create()
    for name in names:
        if name not in LIBRARY:
            raise ValueError(f"unknown animation '{name}' (have: {', '.join(LIBRARY)})")
        act = make_action(rig, name, LIBRARY[name](h))
        ad.action = None
        track = ad.nla_tracks.new()
        track.name = name
        start = int(act.frame_range[0])
        strip = track.strips.new(name, start, act)
        strip.name = name
        track.mute = True
    for pb in rig.pose.bones:
        pb.rotation_quaternion = Quaternion()
        pb.location = Vector()
    if names:
        set_action(rig, names[0])


def set_action(rig, name):
    """Make one action active (for rendering/posing) and set the scene range to it."""
    ad = rig.animation_data_create()
    if not name:
        ad.action = None
        return
    act = bpy.data.actions.get(name)
    if act is None:
        raise ValueError(f"no action named '{name}'")
    for t in ad.nla_tracks:
        t.mute = True
    ad.action = act
    if len(act.slots) and ad.action_slot is None:
        ad.action_slot = act.slots[0]
    sc = bpy.context.scene
    f0, f1 = act.frame_range
    sc.frame_start = int(f0)
    sc.frame_end = int(f1) - (1 if act.get("b3d_loop") else 0)   # loop: skip duplicate last frame
    sc.frame_set(sc.frame_start)
