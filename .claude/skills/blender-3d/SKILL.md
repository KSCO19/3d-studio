---
name: blender-3d
description: Create 3D models with Blender. Use for 3D-print-ready files (STL/3MF, printability checks, mesh repair, nameplates, keychains, vases, figurines) and for rigged, animated characters for films and shorts (GLB/FBX/.blend, walk/run/wave/jump clips, preview renders and turntables).
---

# Blender 3D tools (`b3d`)

A headless Blender 5.3 toolkit (`bpy` module). The full docs are in `README.md`.

## Setup (once per machine or session)

```bash
./setup.sh                 # makes .venv with bpy (Python 3.13; fetched via uv if missing)
PY=.venv/bin/python        # run commands from the repo root
```

## Pick the command

- **"Is this printable?"** Run `$PY -m b3d check FILE [--bed 256x256x256] [--json]`. Exit code 0 means print-ready.
- **Fix a model for printing:** run `$PY -m b3d repair FILE -o OUT.3mf`. Add `--remesh 0.3` for overlapping or self-intersecting parts. Add `--scale-to MM --axis z` to resize, and `--units-m` if the model was made in metres.
- **Make a printable from parameters:** run `$PY -m b3d make {nameplate|keychain|base|vase} --set key=value -o OUT`.
- **Make an animated character:** write a spec JSON (copy `examples/mascot.json`), then run `$PY -m b3d character --spec S.json -o out/NAME --preview --clip walk`.
- **Turn a character into a printed figure:** run `$PY -m b3d figurine --spec S.json --pose wave --height 80 -o fig.3mf`.
- **Rig an existing humanoid mesh:** run `$PY -m b3d rig MESH -o rigged.glb`. The fit is approximate.
- **Plan a batch across the 4 printers:** run `$PY -m b3d plate a.stl:12 b.3mf:4 -o out/jobN`, then read `out/jobN/plan.md`.
- **Show the result:** run `$PY -m b3d render FILE -o shot.png`, or `--turntable -o spin.mp4`.

## The user's printers

The user has 4× Creality Ender 3 V2 FDM printers: 220×220×250 mm, 0.4 mm nozzle, PLA by default.
That's the default profile. Design for it:

- Use walls of at least 0.8 mm and text strokes or grooves of at least 0.8 mm.
- Keep overhangs at 45° or less. Prefer flat bottoms.
- Split anything bigger than 210 mm.

## Rules

- Print units are millimetres (1 BU = 1 mm). Character units are metres, Z up, facing -Y.
- Always run `check` on a print file before calling it ready, and report its issues and warnings.
- Look at the rendered PNG before describing what a model looks like.
- Rendering uses the GPU automatically (Cycles with OptiX or CUDA) when one is present. The user's desktop has an RTX 3090 Ti (24 GB), where the default is 256 samples. On a cloud machine it falls back to CPU, so pass `--samples 16 --res 500` there for quick looks.
- Booleans that leave large n-gons can export as non-manifold. Prefer a voxel remesh (`--remesh`) to fuse parts.
- Put new parametric models in `b3d/models.py` (register them in `GENERATORS`) and new clips in `b3d/animation.py` (`LIBRARY`). Then run `$PY tests/smoke_test.py`.
- Don't commit outputs (`out/`, renders, `.blend`, `.stl`) unless the user asks.
