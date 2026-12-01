# CRAC Stage B: Self-Contained 3D Rasterizer GPU (ECE574, WPI)

Self-contained fixed-function 3D GPU in SystemVerilog (TSMC 180 nm ASIC target + Digilent Basys 3 `xc7a35tcpg236-1` FPGA prototype, no CPU). Supports power-up QSPI flash boot (v1 single-object and v2 multi-object scenes), 3D transform and Gouraud lighting, multi-object table walking (`<=16` objects), 4 bpp texture mapping with a 1-byte P4 cache, programmable per-pixel shaders, 320×240 4 bpp double-buffered PSRAM framebuffers, 640×480@60 VGA scanout, and SNES gamepad input.

See [docs/OVERVIEW.md](docs/OVERVIEW.md) for the full architecture, memory map, and CSR reference.

## Prerequisites

- **Simulation / Lint (WSL Ubuntu):** Icarus Verilog 12, Verilator 5.020, Yosys 0.33, Python 3 with `cocotb>=1.9,<2.0`, `pytest`, `numpy`, `Pillow`
- **FPGA Build / Programming (Windows):** Vivado 2025.1 (`vivado` / `vivado.bat` on `PATH`)
- **Live Board Control (Windows/WSL):** `pyserial` (`pip install pyserial`)

## Repo Scripts & Tools

| Entry Point | Purpose |
|---|---|
| `Makefile` | Top-level WSL targets: `lint`, `test`, `test-fast`, `test-mem`, `test-pixel`, `test-system`, `test-chip`, `test-gl`, `vsim`, `golden`, `simframe`, `framegolden`, `framecheck`, `framecheck-all`, `project`, `bit`, `prog`, `reports`, `clean` |
| `simframe.ps1` | PowerShell wrapper forwarding `simframe`, `framegolden`, `framecheck`, and `framecheck-all` to WSL `make` |
| `scripts/simframe.py` | Runs RTL VGA frame capture (`backdoor` Icarus + APS6404L timing model or `scanout` Verilator + `qspi_fake`), golden render, and pixel-exact diff |
| `scripts/ref_raster.py` | Converts `tests/scenes/*.txt` into bit-exact golden `320x240` / `640x480` PNGs via `cracmodel.raster` |
| `scripts/framediff.py` | Pixel-by-pixel PNG comparator producing `diff.png` and exit status |
| `scripts/ppm2png.py` | Converts simulator `.ppm` frames to `.png` and summarizes color counts |
| `scripts/gen_scene_rom.py` | Generates `fpga/basys3/scene_rom.sv` from `tests/scenes/*.txt` for `top_raster` |
| `scripts/b0_report.py` | Analytical Stage B arbiter & UV-cache performance report on `cracmodel` |
| `scripts/create_project.tcl` | Creates a Vivado `.xpr` project in `build/vivado/` for `top_gpu` or `top_raster` |
| `scripts/build.tcl` | Non-project Vivado synth/place/route/bitstream flow writing `build/reports/<top>/` |
| `scripts/program.tcl` | Programs `xc7a35t_0` over JTAG with the built bitstream |
| `tools/load_model.py` | Self-contained loader/previewer for `suzanne`, `mario`, `stage_b_demo`, built-in models, and custom `.obj`/`.stl` meshes |
| `tools/render_model.py` | CLI uploader/previewer for custom `.obj`/`.stl` meshes, built-ins, and `--stage-b-demo` |
| `tools/crac_uart.py` | 1 Mbaud USB-UART CSR host (`ids`, `status`, `rd`/`wr`, `soak`, `sweep`, `upload-model`, `flash-image`, `demo`, `flip-table`, `geom`, `pose`) |
| `tools/make_golden.py` | Generates `build/golden/` test framebuffer, hardware color bars, and reference boot images |
| `tools/gen_sin_rom.py` | Regenerates `rtl/geom/sin_rom.sv` from `cracmodel.geom.QSIN` |
| `tools/fetch_third_party.sh` | Optional helper to clone reference third-party repositories (e.g. Digilent XDC) |

## Simulation & Verification

Run inside WSL Ubuntu (after sourcing your tool environment):

```bash
make lint             # Verilator -Wall, Icarus compile, Yosys hierarchy check across all RTL/chip/FPGA tops
make test-fast        # Fast unit/model/pkg/geom/phy/smoke tests
make test-pixel       # Display, raster, simframe, top_raster, and top_gpu tests
make framecheck-all   # Pixel-exact VGA/framebuffer regression across all tests/scenes/*.txt
```

From Windows PowerShell, `.\simframe.ps1 framecheck-all` runs the full `simframe` check inside WSL.

## Vivado FPGA Build & Programming

```bash
make bit TOP=top_gpu     # Build bitstream + timing/utilization/DRC reports in build/reports/top_gpu/
make reports TOP=top_gpu # Print timing/utilization/DRC summary
make prog TOP=top_gpu    # Program connected Basys 3 (xc7a35t_0)
```

Replace `TOP=top_gpu` with `TOP=top_raster` for the standalone `scene_rom` rasterizer wrapper.

## Loading Models (`tools/load_model.py`)

Bundled models in `assets/models/` (`suzanne.obj`, `mario_body.obj`, `mario_decals.obj`, `mario.mtl`, `mario_tex.png`) require no external downloads:

```bash
# Offline 640x480 golden previews
python3 tools/load_model.py suzanne --preview /tmp/suz_b.png --no-upload
python3 tools/load_model.py mario --preview /tmp/mario_b.png --no-upload
python3 tools/load_model.py stage_b_demo --preview /tmp/demo_b.png --no-upload

# Live upload to Basys 3 PSRAM over USB-UART (Windows COM3)
python tools/load_model.py suzanne -p COM3 --color green
python tools/load_model.py mario -p COM3
python tools/load_model.py stage_b_demo -p COM3

# Built-in procedural models (cube, torus, combo, rings, icosphere, saturn, pyramid, helix, city)
python tools/load_model.py rings -p COM3 --shader fog --palette sunset
python tools/load_model.py torus -p COM3 --flash   # burn to QSPI Flash @ 0 (press btnC to boot)
```

## Basys 3 Controls & Monitor Tip

- **`top_gpu` controls**:
  - `btnC`: asynchronous reset
  - `sw[0]`: force hardware VGA color bars (`CTRL.test_pattern`)
  - `sw[1]=0` + `btnU/D/L/R`: rotate model X/Y
  - `sw[1]=1` + `btnU/D/L/R`: zoom in/out (`btnU`/`btnD`) and rotate light azimuth (`btnL`/`btnR`)
  - `sw[2]`: toggle auto-spin on rising edge (SNES `Select`)
  - `sw[3]`: reset pose to defaults (SNES `Start`)
- **Monitor scaling tip**: CRAC outputs standard `640×480 @ 60 Hz` VGA (doubled from `320×240`). Set your VGA monitor/capture card aspect mode to **4:3** or **1:1** (rather than 16:9 stretch) for square pixels.
