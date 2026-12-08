# CRAC Stage F: Ray Tracing Unit & Dual PSRAM Bus (ECE574, WPI)

3D triangle-rasterizer, compute, and ray-tracing GPU (SystemVerilog) targeting TSMC 180 nm ASIC and Digilent Basys 3 + Tiny Tapeout QSPI Pmod (12-bit RGB444 FPGA).

Built on Stage E, **Stage F (`STAGE=6`)** adds the hardware ray-tracing unit (`RT_EN`), RT frame output (`RT_FRAME_EN`), 2 bpp hardware overlay (`OVL_BPP=2`), and the second PSRAM bus (`PSRAM_BUS2_EN` via `crac_chip_core_bus2` / `chip_rgb444_bus2`). See [docs/OVERVIEW.md](docs/OVERVIEW.md) for the full architecture and CSR map.

## Prerequisites

- **RTL simulation & lint (WSL Ubuntu):** Icarus Verilog 12, Verilator 5.020, Yosys 0.33, Python 3 with `cocotb>=1.9,<2.0 pytest numpy pillow`.
- **FPGA synthesis & programming (Windows):** Vivado 2025.1 targeting `xc7a35tcpg236-1` (Digilent Basys 3).
- **Live board control (Windows/Linux):** Python 3 + `pyserial` (`pip install pyserial`).

## Repository Tools & Scripts

| File / Target | Purpose |
|---|---|
| `Makefile` | Top-level lint, pytest groups (`test-fast`, `test-mem`, `test-pixel`, `test-system`, `test-chip`, `test-gl`), `vsim`, `golden`, `simframe`/`framecheck*`, and Vivado `project`/`bit`/`prog`/`reports` targets |
| `simframe.ps1` | PowerShell wrapper forwarding `simframe`, `framegolden`, `framecheck`, and `framecheck-all` to WSL Ubuntu `make` |
| `scripts/simframe.py` | End-to-end VGA frame capture (`backdoor` Icarus+APS6404L or `scanout` Verilator+`qspi_fake`) and golden comparison |
| `scripts/ref_raster.py` | Renders a scene `.txt` via the Python golden model into `golden_fb.png` (320x240) and `golden.png` (640x480) |
| `scripts/framediff.py` | Pixel-exact image diff generator (`diff.png` / `diff_fb.png`) |
| `scripts/ppm2png.py` | Converts simulator PPM frame dumps to PNG |
| `scripts/gen_scene_rom.py` | Generates `fpga/basys3/scene_rom.sv` from the 8 scenes in `tests/scenes/` |
| `scripts/vq_preview.py` | Renders before/after visual-quality comparison previews (`sim/frames/visual_quality/`) |
| `scripts/b0_report.py` | Runs Python arbiter and 4 bpp texture-cache bandwidth simulations |
| `scripts/create_project.tcl` | Vivado batch script creating a GUI `.xpr` in `build/vivado/` for `TOP=top_raster\|top_gpu` |
| `scripts/build.tcl` | Vivado non-project synth/place/route/bitstream flow (`build/reports/<TOP>/` + `.bit`) |
| `scripts/program.tcl` | Vivado hardware manager bitstream programmer for Basys 3 |
| `tools/load_model.py` | Self-contained loader/previewer for bundled `suzanne`, `mario`, `stage_b_demo`, and 9 built-in procedural models with all visual-quality knobs |
| `tools/render_model.py` | General-purpose loader/previewer for custom `.obj`/`.stl`/`.blend` files (and `--texture` / `--stage-b-demo`) |
| `tools/crac_uart.py` | 1 Mbaud UART CSR bridge client (`ids`, `status`, `rd`/`wr`, `soak`, `sweep`, `shader`, `upload-model`, `flash-image`, `demo`, `geom`, `pose`) |
| `tools/make_golden.py` | Generates `build/golden/` reference frames and flash images |
| `tools/gen_sin_rom.py` | Regenerates `rtl/geom/sin_rom.sv` from `model/cracmodel/geom.py` |
| `tools/fetch_third_party.sh` | Fetches optional upstream reference repositories into `third_party/` |

## Chip iterations (STAGE profiles)

`crac_top` takes `STAGE` (`crac_pkg::STAGE_C/D/E/F`); every named stage turns on its features on top of the individual `*_EN` parameters and is a superset of the previous one. `STAGE = 0` (default) changes nothing.

### Stage C: "Polished pixels" (`STAGE=3`, pad ring `chip_rgb444 #(.STAGE(3))`)
Screen-door transparency (`SCREENDOOR` 0x16C), RGB444 output (+6 pads), perf counters (0x1C0..0x1E4), 4x4 tiled texture cache (`RASTER_OPT[2]`), per-triangle mipmaps (`MIP_CTRL` 0x3A0), and the animation controller (`ANIM_EN`).

### Stage D: Command Processor, Copy Engine, Overlay & Croc MCU (`STAGE=4`)
Ring-buffer command processor (`CMDPROC_EN`), DMA / flash copy engine (`COPY_EN`), 1 bpp hardware overlay (`OVERLAY_EN`, `OVL_BPP=1`), and Croc RISC-V MCU integration (`crac_croc_top`).

### Stage E: Compute, Multi-Threaded Shader & Tensor Core (`STAGE=5`)
Shader compute mode (`COMPUTE_EN`), multi-threaded shader execution (`SHADER_MT_EN`), and streaming int8 tensor MAC (`TENSOR_EN`).

### Stage F: Ray Tracing Unit & Dual PSRAM Bus (`STAGE=6`)
Added on top of Stage E:
- Hardware ray-tracing unit (`RT_EN`) and RT frame output (`RT_FRAME_EN`)
- 2 bpp hardware overlay (`OVL_BPP=2`)
- Second PSRAM bus (`PSRAM_BUS2_EN` via `crac_chip_core_bus2` / `chip_rgb444_bus2`)
- Stage F demos: RT scene firmware and BVH2 batch out of RAM B on the second PSRAM bus

## Simulation & Verification (WSL Ubuntu)

```bash
make lint             # Verilator -Wall, Icarus compile, and Yosys parse across all RTL/chip/FPGA tops
make test-fast        # Fast unit & model tests (model, pkg, sync2, async_fifo, div, shader, feeder, geom, phy, etc.)
make test-pixel       # Display, raster, fpga_top, simframe, top_raster, and top_gpu tests
make framecheck-all   # Simulates all tests/scenes/*.txt and compares against golden PNGs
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
