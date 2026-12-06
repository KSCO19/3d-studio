# Book & Pencil

Two characters from a hand-drawn sketch, built as rigged, animated 3D characters:

- **Book:** an angry red hardcover with cream pages, a gold-banded spine, angry brows, a zigzag mouth and a shaking fist.
- **Pencil:** a worried yellow pencil with a sharpened wood tip, a zigzag paint edge, a silver ferrule and a pink eraser, plus worried brows, a little crease and a frown.

Things the sketch didn't show were filled in: rubber-hose legs and shoes, and the colours.

## Build and render

Run these from the repo root:

```bash
.venv/bin/python projects/book_and_pencil/build.py --out out/book_and_pencil                   # quick preview
.venv/bin/python projects/book_and_pencil/build.py --out out/book_and_pencil --final --clip    # GPU, 1080p, plus the argue shot
```

## Outputs

| File | What it is |
|---|---|
| `Book.glb`, `Pencil.glb` | Each character with 5 clips: idle, walk, wave, jump and argue. |
| `BookAndPencil.blend` | The desk scene with both characters staged and the argue shot animated (frames 1–72). |
| `hero.png` | A still of the duo. |
| `argue.mp4` | The animated shot (only with `--clip`). |

The characters are built with `b3d/toons.py`. Edit the colours, face shapes and poses in `build.py`.
