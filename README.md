# b3d: Blender tools for 3D printing and animated characters

Scripted, headless Blender (5.3, via the `bpy` Python module). It covers two jobs:

1. **3D-print-ready files.** It checks a mesh for print problems, repairs it, scales it in
   millimetres and exports STL or 3MF. It also generates parametric printables.
2. **Animated characters for films and shorts.** It builds procedural characters with a rig and
   skin weights, plus a library of clips (idle, walk, run, wave, jump). It exports them to
   `.blend`, `.glb` and `.fbx`, and renders preview stills and clips.

It also connects the two jobs: `figurine` poses a character and bakes it into one watertight solid
on a base, ready to print.

## Setup (Ubuntu / Linux, macOS)

```bash
git clone https://github.com/<you>/3d-studio.git ~/3d-studio
cd ~/3d-studio
./setup.sh                 # creates .venv with Blender 5.3's Python module
.venv/bin/python -m b3d --help
```

`setup.sh` needs Python 3.13, because that's the only version Blender's `bpy` module is built for.
If your system doesn't have it (Ubuntu 24.04 ships 3.12), the script installs
[uv](https://docs.astral.sh/uv/) and uses it to download 3.13 automatically. Nothing else on your
system changes.

On Windows, install Python 3.13 and run
`py -3.13 -m venv .venv && .venv\Scripts\pip install -r requirements.txt`.

* **GPU rendering:** when Cycles finds a GPU, every render uses it automatically. It tries NVIDIA
  OptiX and CUDA first, then AMD HIP, Apple Metal and Intel oneAPI. GPU renders default to 256
  samples and CPU renders to 32. Override with `--device cpu|gpu` and `--samples N`.
* `ffmpeg` is optional. It is used to encode `.mp4` and `.gif` clips. Without it, you still get the
  PNG frames.
* If you already have the Blender app installed, you can run the same CLI inside it:
  `blender -b --python-expr "import sys; sys.path.insert(0, '.'); import b3d.cli as c; c.main()" -- check model.stl`
  (run it from the repo folder)

## Commands

| Command | What it does |
|---|---|
| `check FILE` | Writes a print-readiness report: watertight/manifold, normals, self-intersections, degenerate and loose geometry, wall thickness, overhangs, build-volume fit, volume and surface area. Exit code is 0 only when the file is print-ready. Add `--json` for machine-readable output. |
| `repair FILE -o OUT.stl\|.3mf` | Merges doubles, removes degenerate and loose geometry, fills holes, makes normals point outward and triangulates. `--remesh 0.3` voxel-remeshes the mesh into a single shell, which fixes overlaps and self-intersections. Also takes `--scale-to`, `--units-m`, `--hollow` and `--join`. |
| `plate PART[:QTY] ... -o DIR` | Plans a job across the print farm (4× Ender 3 V2 by default). Splits parts across printers so they finish together, packs each printer's parts onto centred build plates, and writes `printerN_plateM.3mf` plus `plan.md` with estimated hours and grams. |
| `printers` | Lists printer profiles. |
| `make KIND -o OUT` | Builds a parametric printable: `nameplate`, `keychain`, `base` or `vase`. Set parameters with `--set text="GOAL!"` or with `--params '{...}'`. |
| `character [--spec JSON] -o DIR` | Builds a rigged, animated character and exports it as `.blend`, `.glb` and `.fbx`. `--preview` renders a still. `--clip walk --clip jump` renders clips. |
| `figurine [--spec JSON] --pose wave --height 80 -o fig.3mf` | Poses the character, fuses it into one watertight solid on a round base (`--base-text` engraves the base) and exports it. |
| `rig MESH -o OUT.glb` | Approximate auto-rig for an existing humanoid mesh (A or T pose, facing -Y). It fits the template skeleton, then binds the mesh with automatic weights and adds the clip library. |
| `render FILE -o OUT.png` | Renders a studio-lit still. Use `--turntable -o spin.mp4` for a 360° spin instead. |

Supported inputs are STL, OBJ, PLY, GLB/GLTF, FBX, 3MF and BLEND.

### Examples

```bash
PY=.venv/bin/python
$PY -m b3d check  part.stl --bed 256x256x256 --min-wall 0.8
$PY -m b3d repair scan.obj --remesh 0.3 --scale-to 120 --axis z -o scan_fixed.3mf
$PY -m b3d make nameplate --set text="FC ROSTER" -o out/nameplate.3mf --preview out/nameplate.png
$PY -m b3d make vase --set twist_deg=120 --set lobes=5 -o out/vase.stl
$PY -m b3d character --spec examples/mascot.json -o out/kicker --preview --clip run --clip-format gif
$PY -m b3d figurine  --spec examples/mascot.json --pose jump --height 90 --base-text KICKER -o out/kicker.3mf
$PY -m b3d render out/kicker.3mf --turntable -o out/kicker_spin.mp4
```

## Characters

A character is described by a small JSON spec (see `examples/`). Any field you leave out takes its
default from `b3d/character.py:DEFAULT_SPEC`.

```json
{ "name": "Kicker", "height": 1.4, "head_size": 1.1, "body_width": 1.05, "leg_length": 1.15,
  "colors": { "body": "#E4572E", "pupils": "#14213D", "accent": "#FFC914" },
  "ears": "pointy", "antenna": false, "animations": ["idle", "walk", "run", "wave", "jump"] }
```

* **Units:** metres, Z up, the character faces -Y. That is Blender's front view and the glTF
  convention.
* **Rig:** 18 deforming bones (`hips`, `spine`, `chest`, `neck`, `head`, plus `upper_arm`, `forearm`,
  `hand`, `thigh`, `shin` and `foot` for `.L`/`.R`) under a `root` bone that carries the vertical
  motion. Arms and legs use automatic heat weights. The head, eyes and ears are bound rigidly to
  `head`.
* **Animation:** each clip is its own Action on its own NLA track, so glTF and FBX export every
  clip by name. The walk and run clips are in-place loops, as game engines and NLA blending expect.
  Add new clips in `b3d/animation.py`: a clip is a short list of
  `(frame, {bone: [(axis, degrees)]}, root_offset)` keys.
* **For films and shorts:** open the `.blend` in Blender. From there, layer clips in the NLA editor,
  block out a shot with the camera from `render.setup`, or replace the template rig with
  [Rigify](https://docs.blender.org/manual/en/latest/addons/rigging/rigify/) when you need a
  production rig with IK and face controls.

## Your printers: 4× Creality Ender 3 V2 (FDM)

Every print command defaults to the `ender3v2` profile in `b3d/printers.py`:

- **Build volume:** 220 × 220 × 250 mm. Parts are kept 5 mm from the bed edge, so the usable area is 210 × 210 mm.
- **Nozzle:** 0.4 mm. Walls thinner than 0.8 mm (two perimeters) are flagged.
- **Supports:** overhangs steeper than 45° are flagged. Unsupported bridges should stay under 10 mm.
- **Materials:** PLA (the default), PETG and TPU. TPU prints slowly through the Bowden extruder.
- **Bed contact:** tall parts with little contact with the bed get a brim or base warning.

`check` and `plate` also give rough filament and time estimates (15% infill). They're for planning
only: slice for real numbers.

```bash
# 12 keychains, 4 nameplates and 2 vases spread over all 4 printers:
.venv/bin/python -m b3d plate out/keychain.stl:12 out/nameplate.stl:4 out/vase.stl:2 -o out/job1
cat out/job1/plan.md
```

To add another printer, add an entry to `PROFILES` in `b3d/printers.py` and pass `--printer NAME`.

## 3D printing notes

* 1 Blender unit is 1 mm in all print commands. The STL and 3MF writers bake modifiers and
  transforms, and 3MF keeps separate parts as separate objects.
* `check` analyses the exact triangles that get exported. Any problem it reports is a problem your
  slicer would see too.
* Errors (not print-ready): open edges, non-manifold geometry, inverted normals, self-intersections,
  zero-area faces, or a model that doesn't fit the bed.
  Warnings: thin walls, overhangs over 5%, several shells, or a model that looks like it was
  modelled in metres.
* The figurine path fuses everything with a voxel remesh, not booleans. The default voxel size is
  height/300. Large boolean n-gons are the most common cause of "non-manifold after slicing".

## Tests

```bash
.venv/bin/python tests/smoke_test.py            # B3D_RENDER=1 to include a render
```

The tests build broken meshes (holes, flipped normals, overlapping parts, metre-scale models) and
assert that `check` catches each problem and `repair` fixes it. They also run every generator
through an STL/3MF round-trip, and check the character rig, weights and clips, the figurine and
the auto-rig.

## Interactive Blender (optional)

These tools are headless and scriptable, so they run on servers and in CI. If you want to drive a
live Blender window on your own computer from Claude, add a Blender MCP server, for example the
community project [`blender-mcp`](https://github.com/ahujasid/blender-mcp). Point it at
`b3d` by running `import b3d` from Blender's Python console, with this repo's folder on `sys.path`.
