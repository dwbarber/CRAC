# Task: render the Gompei model on CRAC (slides tool)

Render a textured low-poly goat head on CRAC through `slides/` (`crac_slides.py`, `deck.toml`). The talk is today, so get it working first and polish later.

## Files in this bundle
| File | What it is |
|---|---|
| `gompei.obj` | 128 triangles (31 front, 31 back, 66 sides), closed, CCW from outside, units mm (~37.6 × 27.5 × 6.35), centred, +Z = front (the side where "WPI" reads correctly). `vt = (u/256, 1 - v/256)`; no vt is exactly 0 or 1, so the `% 1.0` wrap in `image.load_obj_uv` is harmless. |
| `gompei_tex.bin` | 256×256 4bpp, 32 KiB, row-major, 128 B per row, even u in the low nibble. **Use this one, not the PNG.** |
| `gompei_tex.png` | RGB preview of the same texture (needs quantizing if you feed it to `crac_tex.py from-image`). |
| `gompei_mesh.json` | Ground truth: every triangle with `pos` and `uv_u8_8` (u8.8, v down), plus `palette_rgb222`. |
| `gompei_preview.gif/.png` | Approximate 320×240 render (Claude's own rasterizer, **not** the golden model). Use it only to check orientation. |
| `make_gompei_tex.py`, `preview.py` | Regenerate the files from the Thingiverse STL (thing 1611943). |

## Texture conventions (they match the repo)
- Texel = ramp*4 + level. `TEX_4BPP_SHADE` outputs `ramp*4 + ((level + light) >> 1)`, so contrasts are 2 levels apart.
- Ramp 0 = grey (white face, shadow band, chin). Ramp 1 = crimson (horns, ears, outline, seams, chevron, "WPI", side walls). Ramps 2 and 3 are unused, so the texture fits the slides tool's **default ramp order (grey, red, gold, blue)**.
- Side walls all point at one solid crimson patch (UV 212.5, 232.5), so only lighting shades them.
- Exact palette if you want it: `palette6 = [0, 21, 42, 63, 16, 32, 48, 53, 20, 36, 56, 61, 1, 2, 7, 27]` (grey, crimson, gold, blue; `(r<<4)|(g<<2)|b`).

## Steps
1. Copy the files where `deck.toml` resolves model paths (e.g. `slides/assets/gompei/`).
2. Add the model to a slide. Copy `box`, `size` and `spin` from an existing hybrid slide; see `deck_snippet.toml`.
   - **Hybrid slide:** leave out `palette6` so the slide text keeps the default ramps. The Gompei still reads correctly under the default red ramp.
   - **Demo slide:** `palette6` above is fine.
   - Start with `rot = [0, 0]`.
3. Run `python3 slides/crac_slides.py build` and look at the Gompei slide in `out/chip/`:
   - "WPI" must be **upright and not mirrored**, crimson on a white face.
   - **Upside down** → the loader doesn't flip v. Rewrite `vt` as `(u/256, v/256)` from `gompei_mesh.json` (or drop the `1 -`).
   - **Mirrored, or the plain back is showing** → try `rot = [0, 128]`.
   - `build` must give no warning about drawing outside the box (trails).
4. Run `python3 slides/crac_slides.py present --dry-run`, then on the board press `f` on that slide for fps. 128 triangles is small next to Suzanne's 968.
5. Put a small credit on the slide: "Gompei mesh: kylecorry31 (Thingiverse 1611943), CC BY".

## Don't
- Don't swap in the official WPI athletics logo art. This texture is an original design on purpose.
- Don't change RTL for this. Don't use `assets/models/mario_*`.
- Report results as [sim] / [measured]. Don't claim a board result that didn't happen.
