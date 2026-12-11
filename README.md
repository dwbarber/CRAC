# CRAC GPU: `experimental` branch

Self-contained 3D triangle-rasterizer GPU (SystemVerilog) for the ECE574 tapeout (TSMC 180 nm, 2 x 2 mm),
prototyped on a Digilent Basys 3 with the Tiny Tapeout QSPI Pmod. See [docs/OVERVIEW.md](docs/OVERVIEW.md)
for the architecture and CSR map.

## What this branch is

`main` holds **Stage C**, the chip we intend to tape out: the base GPU plus screen-door transparency,
RGB444 output, perf counters, the 4x4 tiled texture cache and per-triangle mipmaps.

`experimental` is **everything else we built on top of it**. Every block is behind its own `*_EN`
parameter or a `STAGE` profile, off by default; with everything off the chip is bit-identical to Stage C.
These blocks are lint-clean and bit-exact against the Python golden model in simulation, and most run on
the Basys 3, but they are not tapeout-bound: all of them together are about 206 kGE [synth], over the area
we expect to fit.

### Changes compared to `main`

| Block | What it does | Enable | CSRs | Area [synth] |
|---|---|---|---|---|
| Near-plane clipping | Clips triangles against a Q8.8 near plane in the geometry engine (fly-through cameras) | `NEAR_CLIP_EN`, in `STAGE>=3` here | `GEOM_ZNEAR` 0x228 | not measured |
| Command processor | Ring buffer in PSRAM, fences, extended IRQ controller | `CMDPROC_EN`, `STAGE>=4` | 0x300..0x31C | +4.8 kGE |
| Host game | Python Pong driving the ring buffer (`tools/crac_game.py`) | software only | none | 0 |
| Croc host bridge | OBI-to-CSR bridge + async CDC for an RV32I host (simulation-only reference host, not on the chip) | `crac_croc_top` | none | +1.6 kGE (bridge) |
| Copy/fill engine | PSRAM DMA (COPY/FILL) through a 7-slot round-robin `client_mux`; boot `FLASH_COPY` from QSPI flash | `COPY_EN`, `STAGE>=4` | 0x320..0x32C | +4.6 kGE |
| Overlay plane | 1 or 2 bpp text/HUD plane mixed in at scanout | `OVERLAY_EN`, `STAGE>=4` | 0x3A4..0x3B0 | +5.0 (1 bpp) / +10.9 (2 bpp) kGE |
| Compute core | 16-bit shader-style compute dispatcher with a write-combining LSU (Mandelbrot, Life, blur) | `COMPUTE_EN`, `STAGE>=5` | 0x340.. | +19.1 kGE |
| 2-thread compute | Latency hiding for the compute core (Life 8x8: 1.31x, stall 74.5% to 0.4% [sim]) | `SHADER_MT_EN`, `STAGE>=5` | `COMP_CTRL[3]` | +4.4 kGE |
| Tensor MAC | Streaming int8 matrix-vector MAC (64 lanes, int32 acc); runs the stories260K toy LLM bit-exact | `TENSOR_EN`, `STAGE>=5` | 0x360..0x374 | +9.1 kGE |
| Ray-tracing unit | BVH2 traversal + fixed-point Moller-Trumbore; RT frame mode (raygen, shadows, shading) | `RT_EN`, `RT_FRAME_EN`, `STAGE=6` | 0x380..0x39C | +32.6 + 5.7 kGE |
| Second PSRAM bus | Independent QSPI bus to RAM B (1.99x concurrent bandwidth [sim]), +6 pads | `PSRAM_BUS2_EN`, `*_bus2` tops | none | +2.5 kGE |
| Software | `sw/libcrac` C driver, RV32I firmware and demos, `tools/` shader assembler/disassembler, BVH builder, mip chains, `.vox` importer, llama2 exporter | n/a | n/a | n/a |
| Performance models | `model/perf/`: arbiter, texture cache, bus 2, MAC quantization and RT fixed-point studies | n/a | n/a | n/a |
| Live slide deck | `slides/`: the class talk running on the board (static slides + live 3D demo slides, standalone flash deck, web editor) | `top_gpu SLIDES=1` | none | FPGA only |

Area numbers are the deltas on `crac_chip_core` measured per block when it was added (generic gate weights,
Yosys; not TSMC numbers).

**Removed:** the front-end animation controller (`anim_ctrl`: pad scene select, flipbook, bounce, UV
scroll). It cost about 4 kGE and didn't add much on the board (the UV scroll showed a texture band), so
it is gone from both branches. CSRs 0x1E8..0x1F8 stay reserved. The old code is in the `archive/addon/06-animation` tag.

**Open issues:** Croc/GPU reset contract (R2-1); fence IRQ race (R7-2); `CP_CTRL.rst_ptrs` during a burst (R7-3);
per-triangle LOD latch (R6-1). Genus has not been run on Stages D-F.

**Old branches:** the `addon/*`, `stage-*`, `sw/*`, `dev` and other working branches were folded into this
one; their final states are kept as `archive/<branch>` tags.

## Prerequisites

- **RTL simulation & lint (WSL Ubuntu):** Icarus Verilog 12, Verilator 5.020, Yosys 0.33, Python 3 with `cocotb>=1.9,<2.0 pytest numpy pillow`.
- **FPGA synthesis & programming (Windows):** Vivado 2025.1 targeting `xc7a35tcpg236-1` (Digilent Basys 3).
- **Live board control (Windows/Linux):** Python 3 + `pyserial` (`pip install pyserial`).

## Repository Tools & Scripts

| File / Target | Purpose |
|---|---|
| `Makefile` | Top-level lint, pytest groups (`test-fast`, `test-mem`, `test-pixel`, `test-system`, `test-chip`, `test-gl`), `vsim`, `golden`, `simframe`/`framecheck*`, and Vivado `project`/`bit`/`prog`/`reports` targets |
| `scripts/windows/simframe.ps1` | PowerShell wrapper forwarding `simframe`, `framegolden`, `framecheck`, and `framecheck-all` to WSL Ubuntu `make` |
| `scripts/simframe.py` | End-to-end VGA frame capture (`backdoor` Icarus+APS6404L or `scanout` Verilator+`qspi_fake`) and golden comparison |
| `scripts/ref_raster.py` | Renders a scene `.txt` via the Python golden model into `golden_fb.png` (320x240) and `golden.png` (640x480) |
| `scripts/framediff.py` | Pixel-exact image diff generator (`diff.png` / `diff_fb.png`) |
| `scripts/ppm2png.py` | Converts simulator PPM frame dumps to PNG |
| `scripts/gen_scene_rom.py` | Generates `fpga/basys3/scene_rom.sv` from the 8 scenes in `assets/scenes/` |
| `scripts/analysis/vq_preview.py` | Renders before/after visual-quality comparison previews (`sim/frames/visual_quality/`) |
| `scripts/analysis/b0_report.py` | Runs Python arbiter and 4 bpp texture-cache bandwidth simulations |
| `fpga/scripts/create_project.tcl` | Vivado batch script creating a GUI `.xpr` in `build/vivado/` for `TOP=top_raster\|top_gpu` |
| `fpga/scripts/build.tcl` | Vivado non-project synth/place/route/bitstream flow (`build/reports/<TOP>/` + `.bit`) |
| `fpga/scripts/program.tcl` | Vivado hardware manager bitstream programmer for Basys 3 |
| `tools/load_model.py` | Self-contained loader/previewer for bundled `suzanne`, `mario`, `stage_b_demo`, and 9 built-in procedural models with all visual-quality knobs |
| `tools/render_model.py` | General-purpose loader/previewer for custom `.obj`/`.stl`/`.blend` files (and `--texture` / `--stage-b-demo`) |
| `tools/crac_uart.py` | 1 Mbaud UART CSR bridge client (`ids`, `status`, `rd`/`wr`, `soak`, `sweep`, `shader`, `upload-model`, `flash-image`, `demo`, `geom`, `pose`) |
| `tools/make_golden.py` | Generates `build/golden/` reference frames and flash images |
| `tools/gen_sin_rom.py` | Regenerates `rtl/geom/sin_rom.sv` from `model/cracmodel/geom.py` |
| `tools/fetch_third_party.sh` | Fetches optional upstream reference repositories into `third_party/` |

## Chip iterations (STAGE profiles)

`crac_top` takes `STAGE` (`crac_pkg::STAGE_C/D/E/F`); every named stage turns on its features on top of the
individual `*_EN` parameters and is a superset of the previous one. `STAGE = 0` (default) changes nothing.
The tops pass it through: `crac_chip_core`, `chip_rgb444`, `chip_rgb444_bus2`, `crac_croc_top` and the
Basys 3 `top_gpu` (`make bit TOP=top_gpu STAGE=3`). `make lint` checks every stage.
The area and Basys 3 figures below were measured before the animation controller was removed (about
4 kGE and a few hundred LUTs lower now).

### Stage C: "Polished pixels" (`STAGE=3`, pad ring `chip_rgb444 #(.STAGE(3))`), the version on `main`
Same fixed-function GPU with a better image, faster texturing and visibility into performance:
screen-door transparency (`SCREENDOOR` 0x16C), RGB444 output (+6 pads), perf counters (0x1C0..0x1E4),
4x4 tiled texture cache (`RASTER_OPT[2]`), per-triangle mipmaps (`MIP_CTRL` 0x3A0). On this branch Stage C
also turns on near-plane clipping.

- Demo: `image.stage_c_scene()`: textured cube, pyramid and chip slab with 4-level mip chains, a receding
  mipmapped floor (LOD 0..3) and a screen-door glass slab, on the full chip:
  `pytest tb/vsim/test_chip_vsim.py -k stage_c` (bit-exact with the golden model, 0 underruns; the tiled
  cache cuts texel stall from 3.76M to 2.15M clocks over two frames, 1.18x raster time [sim]).
- Area: `crac_chip_core` 112.1 kGE, 8,728 flops (base 97.8 kGE) [synth, Yosys realistic gate set].
- Basys 3 (`make bit TOP=top_gpu STAGE=3`): 11,035 LUT, 8,627 FF, WNS +0.642 ns at 50 MHz [measured].

### Stage D: "Driven GPU" (`STAGE=4`, `crac_croc_top #(.STAGE(4))`)
Stage C plus the command-processor ring buffer, the copy/fill engine and a 1 bpp text overlay. The chip has
no on-chip CPU: an external host drives the CSRs (on the Basys 3, a PC through the UART bridge). The Croc
(RV32I) host top `crac_croc_top` with C firmware through `sw/libcrac` is a simulation-only reference host and
is not part of the chip.

- Demo: `sw/demos/stage_d.c`, Pong with a score and frame HUD drawn through the copy engine and perf counters
  read every frame: `pytest tb/fw_demo -k stage_d` (bit-exact, 467,244 raster clocks for the last frame [sim]).
- Area: `crac_chip_core` 128.2 kGE, 10,495 flops [synth]; the simulation-only Croc host would add about
  32 kGE plus about 1.6 kGE for the bridge (est., not in the chip).
- Basys 3 (`make bit TOP=top_gpu STAGE=4`): 12,131 LUT, 9,824 FF, 3 DSP, WNS +1.369 ns at 50 MHz [measured].

### Stage E: "Compute & AI" (`STAGE=5`)
Stage D plus the compute core with 2-thread latency hiding (`COMP_CTRL[3]`) and the int8 tensor MAC.

- Demos: `sw/demos/mandel_zoom_e.c` (Mandelbrot zoom) and `story_e.c` (int8 text generator), with 1 bpp
  captions: `pytest tb/fw_demo -k _e` (both bit-exact; Mandelbrot 1,282,010 core clocks with 2 threads,
  1,378,010 with one [sim]).
- 2-thread compute resets off (`COMP_CTRL[3]` = 0); firmware sets bit 3 of `COMP_CTRL` (0x340) with or before `GO`
  while the compute core is idle.
- Area: `crac_chip_core` 159.9 kGE, 12,786 flops [synth] (about 193 kGE if the Croc host were added, est.).
- Basys 3 (`make bit TOP=top_gpu STAGE=5`): 15,569 LUT, 12,123 FF, 4 DSP, WNS +0.884 ns at 50 MHz [measured].

### Stage F (`STAGE=6`, pad ring `chip_rgb444_bus2`)
Stage E plus the ray-tracing unit with RT frame mode, the overlay back at 2 bpp and the second PSRAM bus
(`PSRAM_BUS2_EN`, the `*_bus2` tops).

- Demo: `sw/demos/rt_scene.c` on the Stage F profile: `pytest tb/fw_rt` (RT frame and overlay bit-exact,
  815,010 core clocks [sim]); `pytest tb/rt -k ram_b_bus2` runs the BVH2 batch from RAM B on bus 2.
- Area: `crac_chip_core_bus2` 205.6 kGE, 16,448 flops [synth].
- Basys 3 (`make bit TOP=top_gpu STAGE=6`): 19,275 LUT (93% of the xc7a35t), 15,048 FF, 11 DSP,
  WNS +0.527 ns at 50 MHz [measured].

## Simulation & Verification (WSL Ubuntu)

```bash
make lint             # Verilator -Wall, Icarus compile, and Yosys parse across all RTL/chip/FPGA tops
make test-fast        # Fast unit & model tests (model, pkg, sync2, async_fifo, div, shader, feeder, geom, phy, etc.)
make test-pixel       # Display, raster, fpga_top, simframe, top_raster, and top_gpu tests
make framecheck-all   # Simulates all assets/scenes/*.txt and compares against golden PNGs
```

Additional test targets: `make test-mem`, `make test-system`, `make test-chip`, `make vsim`, `make test`, `make test-gl`.

## Vivado FPGA Flow (Windows / Basys 3)

```bash
make bit TOP=top_gpu       # Synthesize, place, route, and generate bitstream for full 12-bit RGB444 GPU
make prog TOP=top_gpu      # Program xc7a35t over USB-JTAG
make reports TOP=top_gpu   # Print timing, slice utilization, and DRC summary
make bit TOP=top_raster    # Optional standalone rasterizer-only bitstream
```

## Loading Models & Visual-Quality Examples

`tools/load_model.py` works out of the box using bundled assets in `assets/models/` (`suzanne.obj`, `mario_body.obj`, `mario_decals.obj`, `mario_tex.png`):

```bash
# Smooth 16-shade RGB444 Suzanne with horizontal softening (offline PNG preview)
python3 tools/load_model.py suzanne --ramp-shades 16 --rgb444 studio_444 --no-dither --soft-h --preview suz_vq.png --no-upload

# Bundled 2-object textured Mario scene (offline PNG preview)
python3 tools/load_model.py mario --preview mario_vq.png --no-upload

# Upload live to Basys 3 over UART (adjust COM port as needed)
python3 tools/load_model.py suzanne -p COM3 --ramp-shades 16 --rgb444 studio_444 --no-dither --soft-h
python3 tools/load_model.py mario -p COM3 --tex-jitter --soft-h

# Burn a boot image to QSPI Flash @ 0 (press btnC on Basys 3 to boot)
python3 tools/load_model.py mario -p COM3 --flash
```

Additional visual-quality flags (`load_model.py` and `render_model.py`):
`--ramp-shades 4|8|16`, `--rgb444 studio_444|sunset_444|ocean_444|cool_warm_444`, `--palette default|saturn|sunset|ocean|neon|cool_warm_8|sunset_16|ocean_16|studio_16`, `--bayer2`, `--tex-jitter`, `--soft-h`, `--scanlines`, `--dither` / `--no-dither`, `--shader fog|pattern|wave|zbands|off`, `--no-spin`.

Custom external meshes can also be loaded via `tools/render_model.py`:

```bash
python3 tools/render_model.py path/to/mesh.obj -p COM3 --ramp-shades 16 --rgb444 ocean_444 --no-dither --soft-h
```

## Basys 3 Board Controls & Monitor Tip

- **`top_gpu`:** `btnC` = reset; `sw[0]` = hardware color bars; `btnU/D/L/R` = rotate X/Y (or zoom/light when `sw[1]=1`); `sw[2]` = toggle auto-spin; `sw[3]` = reset pose. QSPI Pmod plugs into **JB**; USB-UART runs at **1 Mbaud**.
- **`top_raster`:** `sw[2:0]` = scene `0..7`; `sw[3]` = color bars; `sw[4]` = `25 MHz` (`0`) / `12.5 MHz` (`1`) SCK; `sw[8:5]` = `sample_dly` tap.
- **Monitor Scaling Tip:** CRAC outputs native **640x480@60 (4:3)**. On widescreen 16:9 monitors, switch the display's aspect-ratio OSD setting to **4:3** or **1:1** to avoid horizontal stretching.
