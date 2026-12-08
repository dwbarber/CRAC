# CRAC Live Presentation Handoff (`gemini/presentation`)

- **Worktree:** `/home/ryab/Projects/CRAC-gemini-slides`
- **Branch:** `gemini/presentation` (stacked on `gemini/p3-partner-combined` `5298a99` + cherry-picked `ebe5d47` & `fcb6025`; committed locally only, not pushed, zero RTL changes)
- **Python environment:** single repo `.venv` (`/home/ryab/Projects/CRAC/.venv/bin/python`, `tomlkit==0.15.3` installed via `uv`)

## Files Created & Modified

### Created
- `slides/crac_slides.py` — presentation engine (`check`, `build`, `present`, `--dry-run`), Stage A+B static/hybrid (`CTRL=0x00FF0425`, backdrop quad, 96-copy PSRAM pool `0x110_0000..0x16F_FFFF`)/demo transitions, UV=1.0 clamping (`clamped_uvs`), multi-frame hybrid bounds checker, per-deck isolated output dirs (`slides/out/<stem>/`), and interactive presenter keyboard controls (`f`/`s`/`b`/`j`/`l`/`h`/custom `keys`).
- `slides/crac_models.py` — procedural low-poly model generator & OBJ exporter (`chip`, `psram`, `die`, `croc`, `pcb`, `torus`, `icosphere`, `cube`, `octahedron`, `text:<WORD>`).
- `slides/crac_tex.py` — 256×256 4bpp indexed PNG + 32 KiB raw RAM-B `.bin` texture converter.
- `slides/deck.toml` — 15-slide ECE574 presentation deck (`13:50` / `15:00`, Ryan `7:15` 52% / David `6:35` 48%), sourced strictly from verified repo `[sim]`/`[synth]`/`[measured]` reports.
- `slides/deck_dungeon.toml` — experimental deck copy created via `showcase_add.py` (`14:20` planned; original `deck.toml` untouched).
- `slides/diagrams/gen_diagrams.py` + `slides/diagrams/{arch_pipeline,mem_display,verif_flow,opt_compare}.png` — high-contrast 320×240-friendly palette-aligned diagrams.
- `slides/showcase/dungeon_walk.py` — Phase 5A hardware-rasterized first-person dungeon walkthrough (Stage A+B pre-clip + Stage C+ hardware `--near-clip`, WASD + collision + scripted walkthrough + UART `--dry-run`).
- `slides/showcase/rt_dungeon.py` + `slides/showcase/rt_dungeon.json` — Phase 5B **real hardware ray-traced dungeon** (11 merged corridor boxes = 132 tris, BVH2 2,144 B) driven through `tools/rt_render.py` on `rtl/rt/rt_unit.sv` + `compute_core` (Stage F `STAGE=6`).
- `slides/showcase/raycast_cpu.py` — Phase 5C optional host CPU DDA raycaster comparison (`320×240` 4bpp indexed + minimap + explicit `"CPU DDA (HOST) -> CRAC VGA"` banner + PORT3 streaming).
- `slides/test_presentation_suite.py` & `slides/showcase/test_phase5_demos.py` — automated regression suites.
- `slides/README.md` & `slides/HANDOFF.md` — Fish/Bash launch commands, docs, and AK 232 rehearsal checklist.

### Modified
- `slides/crac_editor.py` & `slides/crac_editor.html` — added `/api/models` endpoint and **CRAC 3D Model Browser** modal displaying cached CRAC golden-model thumbnails, triangle counts, texture badges, and one-click slide assignment.
- `slides/showcase_gallery.toml` — kept all 7 original entries intact and added 5 GPU capability slides (`showcase_flat_gouraud`, `showcase_shaders`, `showcase_multi_obj`, `showcase_tri_scale`, `showcase_rt_hw`) = 12 slides total.
- `.gitignore` — added `slides/out/` and `slides/assets/incoming/`.

## Exact Launch Commands (from repo root, Fish & Bash)

```fish
# Slide editor (http://127.0.0.1:8765/)
.venv/bin/python slides/crac_editor.py

# Check & build main deck + showcase gallery (isolated out/ dirs)
.venv/bin/python slides/crac_slides.py check --bounds slides/deck.toml
.venv/bin/python slides/crac_slides.py build slides/deck.toml
.venv/bin/python slides/crac_slides.py build slides/showcase_gallery.toml

# Dry-run & live Basys 3 presentation
.venv/bin/python slides/crac_slides.py present slides/deck.toml --dry-run
.venv/bin/python slides/crac_slides.py present slides/deck.toml -p /dev/ttyUSB1
.venv/bin/python slides/crac_slides.py present slides/showcase_gallery.toml -p /dev/ttyUSB1

# Hardware-rasterized first-person dungeon (add --near-clip on Stage C+)
.venv/bin/python slides/showcase/dungeon_walk.py -p /dev/ttyUSB1 --near-clip

# Real hardware ray-traced dungeon (Stage F / STAGE=6 Basys 3 bitstream)
.venv/bin/python tools/rt_render.py --port /dev/ttyUSB1 --scene slides/showcase/rt_dungeon.json --region 0,0,160,120

# CPU DDA comparison (host rendered -> CRAC VGA)
.venv/bin/python slides/showcase/raycast_cpu.py -p /dev/ttyUSB1
```

## Tests Executed & Real Results `[sim]`

| Test / Command | Result |
|---|---|
| `.venv/bin/python slides/test_crac_editor.py` | **5/5 OK** |
| `.venv/bin/python slides/showcase/test_showcase.py` | **4/4 OK** |
| `.venv/bin/python -m pytest -v slides/test_presentation_suite.py` | **7 passed**, 0 failed |
| `.venv/bin/python -m pytest -v slides/showcase/test_phase5_demos.py` | **9 passed**, 0 failed |
| `crac_editor.py` live HTTP smoke (`/`, `/api/load`, `/api/models`, `/api/preview` golden) | **PASS** (15 slides, 14 model browser thumbs) |
| `crac_slides.py check --bounds` (`deck.toml`, `showcase_gallery.toml`, `deck_dungeon.toml`) | **CHECK OK**, 0 model spills across 8 rotation angles, 0 box overlaps |
| `crac_slides.py build` (`deck.toml` + `showcase_gallery.toml`) | **BUILT** `slides/out/deck/CRAC_slides.pdf` (15 pp) & `slides/out/showcase_gallery/CRAC_showcase_gallery.pdf` (12 pp) |
| `crac_slides.py present --dry-run` (`deck.toml` + `showcase_gallery.toml`) | **DRY-RUN OK** (`1,228,804 B` / 29 transitions; `798,724 B` / 13 transitions) |
| `tools/load_model.py` / `render_model.py --no-upload --preview` (all 6 showcase models) | **6/6 PASS** |
| `tools/rt_render.py --sim --scene slides/showcase/rt_dungeon.json --region 0,0,32,24` | **PASS** (`ovf=0`, **0/768 px diff** vs golden model) |
| `slides/showcase/dungeon_walk.py --walkthrough` (Stage A+B + Stage C+ `--near-clip`) | **6/6 frames PASS**, 0 rejected tris, `--dry-run` OK |
| `slides/showcase/raycast_cpu.py --dry-run` | **PASS** (61,440 B `pack_fb_4bpp` to FB0) |

## Known Issues, Missing Inputs & Hardware Rehearsal Required
- **Original archives absent:** `CRAC_slides_tool.zip`, `CRAC_slides_draft.pdf`, and `Project Presentation.pdf` were not present on disk, so `crac_slides.py`, `crac_models.py`, `crac_tex.py`, and `deck.toml` were reconstructed cleanly to satisfy the exact API of `crac_editor.py`, `showcase_add.py`, and `test_showcase.py`.
- **Slide 13 (`layout`) TODO:** Intentionally left as `TODO: insert Ryan/David-approved non-NDA layout plot` to avoid disclosing TSMC NDA material.
- **Physical Basys 3 hardware not yet connected:** All UART/PSRAM/RT tests above are golden-model / byte-level emulator / dry-run `[sim]` checks — **not** physical FPGA board runs. Before tomorrow's talk:
  1. Flash your target bitstream (`STAGE=0` Stage A+B, or `make bit TOP=top_gpu STAGE=6` + `make prog` for live hardware RT + `NEAR_CLIP_EN` + `perf_counters`).
  2. Run `crac_slides.py present slides/deck.toml -p /dev/ttyUSB1`, walk all 15 slides forward & backward, and press `f` on live slides to verify real FPGA FPS and 0 underruns.
  3. On a Stage F bitstream, test `tools/rt_render.py --port /dev/ttyUSB1 --scene slides/showcase/rt_dungeon.json --region 0,0,160,120` and `dungeon_walk.py -p /dev/ttyUSB1 --near-clip`.
