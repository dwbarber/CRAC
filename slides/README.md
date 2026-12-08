# CRAC Live Presentation System & GPU Showcase

Self-contained presentation builder, browser slide editor (**CRAC Slide Studio**), GPU showcase gallery, and live Basys 3 UART presenter for the CRAC ECE574 presentation (Wednesday, December 9, 2026 — AK 232).

All commands work from the **repository root** in **Fish**, **Bash**, or **Zsh** using the single repository virtualenv `.venv/bin/python` (no separate `slides/.venv` needed).

## Quick Launch Commands (Fish & Bash compatible)

```fish
# 1. Open visual slide editor (http://127.0.0.1:8765/)
.venv/bin/python slides/crac_editor.py
.venv/bin/python slides/crac_editor.py slides/showcase_gallery.toml

# 2. Check timing, assets, hybrid text overlap & multi-frame 3D bounding boxes
.venv/bin/python slides/crac_slides.py check --bounds slides/deck.toml
.venv/bin/python slides/crac_slides.py check --bounds slides/showcase_gallery.toml

# 3. Build chip PNGs, 4bpp FB binaries & backup PDF (isolated output dirs!)
.venv/bin/python slides/crac_slides.py build slides/deck.toml
.venv/bin/python slides/crac_slides.py build slides/showcase_gallery.toml

# 4. Dry-run UART preload & all static/hybrid/demo transitions (no board needed)
.venv/bin/python slides/crac_slides.py present slides/deck.toml --dry-run
.venv/bin/python slides/crac_slides.py present slides/showcase_gallery.toml --dry-run

# 5. Present LIVE on the Basys 3 FPGA (replace /dev/ttyUSB1 with your UART port)
.venv/bin/python slides/crac_slides.py present slides/deck.toml -p /dev/ttyUSB1
.venv/bin/python slides/crac_slides.py present slides/showcase_gallery.toml -p /dev/ttyUSB1

# 6. Create an experimental deck copy with showcase models (original deck.toml untouched)
.venv/bin/python slides/showcase_add.py --list
.venv/bin/python slides/showcase_add.py --geometry starfighter --add dungeon --output slides/deck_dungeon.toml

# 7. Procedural models & 4bpp texture tools
.venv/bin/python slides/crac_models.py list
.venv/bin/python slides/crac_models.py export chip -o slides/out/chip.obj
.venv/bin/python slides/crac_tex.py slides/showcase/crate.png -o slides/out/crate_idx.png --bin slides/out/crate.bin

# 8. Dungeon & Ray Tracing demos
#   (A) Hardware-rasterized first-person dungeon (Stage A+B, or --near-clip on Stage C+)
.venv/bin/python slides/showcase/dungeon_walk.py --walkthrough --out-dir slides/out/dungeon_walk
.venv/bin/python slides/showcase/dungeon_walk.py --dry-run
.venv/bin/python slides/showcase/dungeon_walk.py -p /dev/ttyUSB1          # add --near-clip on Stage C+

#   (B) REAL HARDWARE ray-traced dungeon on CRAC rt_unit (requires Stage F / STAGE=6 bitstream)
.venv/bin/python slides/showcase/rt_dungeon.py
.venv/bin/python tools/rt_render.py --dry-run --scene slides/showcase/rt_dungeon.json --region 0,0,80,60
.venv/bin/python tools/rt_render.py --port /dev/ttyUSB1 --scene slides/showcase/rt_dungeon.json --region 0,0,160,120

#   (C) CPU DDA raycaster comparison (CPU-rendered, CRAC-displayed via PORT3)
.venv/bin/python slides/showcase/raycast_cpu.py --out slides/out/raycast_cpu.png
.venv/bin/python slides/showcase/raycast_cpu.py --dry-run
.venv/bin/python slides/showcase/raycast_cpu.py -p /dev/ttyUSB1

# 9. Run all automated presentation & showcase tests
.venv/bin/python slides/test_crac_editor.py
.venv/bin/python slides/showcase/test_showcase.py
.venv/bin/python -m pytest -v slides/test_presentation_suite.py slides/showcase/test_phase5_demos.py
```

## Installation & Dependencies

Uses the existing repo `.venv` (`numpy`, `pillow`, `pyserial`, `pytest`, plus `tomlkit` installed via `uv pip install --python .venv/bin/python tomlkit`). No external services or extra PDF libraries are required — multi-page PDFs are written directly via Pillow at 1280×960 (144 DPI).

## Isolated Output Directories

Each deck writes to its own folder under `slides/out/<deck_stem>/` so building the showcase gallery never overwrites the main presentation's assets:
- Main presentation (`slides/deck.toml`): `slides/out/deck/` + `slides/out/CRAC_slides.pdf`
- Showcase gallery (`slides/showcase_gallery.toml`): `slides/out/showcase_gallery/` + `slides/out/CRAC_showcase_gallery.pdf`
- Editor backups: `slides/out/editor-backups/`
- Model Browser thumbnails: `slides/out/model-thumbs/`

## Slide Modes & Hardware Compatibility (No RTL Changes)

| Mode | PSRAM Allocation | Hardware Control | Behavior |
|---|---|---|---|
| **Static** | 1 × 64 KiB slot in `0x110_0000..0x16F_FFFF` | `FB0=FB1=slot`, `CTRL=0x00FF0004` | Rasterizer stopped; VGA scans preloaded 320×240 4bpp slide |
| **Hybrid (`model3d`)** | 2 × 64 KiB slots (double-buffered) | `CTRL=0x00FF0425` (`clear_c=0, clear_z=1`) | Static text preserved; unlit black backdrop quad (`z8=0xFE`) clears only `model_box` while `obj_walker` spins the live 3D model |
| **Demo (`demo`)** | Restores default `FB0=0x100_0000`, `FB1=0x101_0000` | `CTRL=0x00FF0435` | Full-screen Stage A/B live 3D scene (`flat_vs_gouraud`, `stage_b`, shaders, multi-object textures) |

Maximum deck capacity: **96 framebuffer copies** (`0x110_0000..0x16F_FFFF`, 6 MiB in RAM A). RAM B (`0x180_0000..0x1FF_FFFF`) holds up to 256 × 32 KiB 4bpp textures. Exact `UV=1.0` coordinates are clamped to `255.0` in `clamped_uvs()` to avoid Q8.8 wrap-to-0.

## Presenter Keyboard Controls

| Key | Action |
|---|---|
| `Enter` / `n` | Next slide |
| `p` | Previous slide |
| `g N` | Jump to slide `N` |
| `r` | Reload current slide |
| `f` | Print live measured FPS, underrun count, `GEOM_STAT`/`GEOM_CYCLES`, and Stage C+ `perf_counters` (if present) |
| `s` | Cycle pixel shader (`off` → `fog` → `wave` → `pattern` → `zbands`) |
| `b` / `j` | Toggle 2×2 Bayer dither (`RASTER_OPT[0]`) / sub-texel texture jitter (`RASTER_OPT[1]`) |
| `l` / `h` | Toggle scanlines (`DISP_OPT[0]`) / horizontal soft filter (`DISP_OPT[1]`) |
| `1`, `2`, … | Per-slide custom `keys` action (e.g. swap live model) |
| `q` | Quit presenter |

## Raycasting & Hardware Ray Tracing Modes

1. **Hardware Rasterized First-Person Dungeon (`slides/showcase/dungeon_walk.py`):** Renders the 10×10 maze on CRAC's hardware triangle pipeline (`geom_engine` + `raster_top`) using host inverse-camera transforms + collision detection. Works on **Stage A+B** (host near-clip) or **Stage C+** (`--near-clip` enables P2 hardware near-plane clipping via `CSR_GEOM_CTRL[2]`).
2. **Hardware Ray-Traced Dungeon (`slides/showcase/rt_dungeon.py` + `tools/rt_render.py`):** Runs **real BVH2 + Möller–Trumbore hardware ray tracing + hardware shadow rays** on `rtl/rt/rt_unit.sv` + `compute_core`. Requires a **Stage F (`STAGE=6`)** Basys 3 bitstream (`make bit TOP=top_gpu STAGE=6`; verified `19,275` LUTs = 93%, WNS `+0.527 ns` `[measured]`).
3. **CPU DDA Raycaster (`slides/showcase/raycast_cpu.py`):** Clearly labeled **CPU-rendered, CRAC-displayed** (host Python DDA pushed to CRAC framebuffer over PORT3) for side-by-side comparison.

## Hardware Rehearsal Checklist (AK 232 Pre-Talk)

1. Confirm which Basys 3 bitstream is loaded (`STAGE=0` Stage A+B, or `STAGE=6` Stage F if demoing live hardware RT + `perf_counters` + `NEAR_CLIP_EN`).
2. Verify serial port (`ls /dev/ttyUSB*`) and run `.venv/bin/python tools/crac_uart.py -p /dev/ttyUSB1 ids` (confirm W25Q128 + 2× APS6404L respond cleanly).
3. Run `.venv/bin/python slides/crac_slides.py present slides/deck.toml -p /dev/ttyUSB1` (~12 s preload at 1 Mbaud).
4. Step forward and backward through all 15 slides; verify every transition (`static` ↔ `hybrid` ↔ `demo`) leaves zero trails or corrupted text.
5. Press `f` on slides 1, 2, 4, 5, 6, 7, 8, 13, 15 to record real live FPGA FPS and confirm `underruns = 0`.
6. Check slide 13 (`layout`) TODO: add a Ryan/David-approved non-NDA layout image only if cleared; never show TSMC DRC/PDK internals.
7. Keep `slides/out/CRAC_slides.pdf` open in a backup viewer and test VGA adapter/projector resolution (`640×480 @ 60 Hz`) in AK 232.
8. For Q&A: keep `slides/showcase_gallery.toml`, `dungeon_walk.py`, and (on Stage F) `tools/rt_render.py --scene slides/showcase/rt_dungeon.json` ready in a second terminal tab.
