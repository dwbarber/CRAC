# CRAC Stage A GPU (ECE574, WPI)

Self-contained fixed-function 3D triangle-rasterizer GPU in SystemVerilog (no CPU), targeting TSMC 180 nm ASIC and Digilent Basys 3 FPGA + Tiny Tapeout QSPI Pmod (`W25Q128` flash + 2× `APS6404L` PSRAM).

At power-up a boot FSM loads a 3D model image from QSPI flash into PSRAM; hardware transforms, Gouraud-lights, rasterizes (Z-buffered + Bayer dithered), and pixel-shades triangles into a 320×240 4 bpp double-buffered framebuffer, scanned out 2× to 640×480@60 Hz VGA with SNES/button gamepad control. See [docs/OVERVIEW.md](docs/OVERVIEW.md) for the full architecture and CSR reference.

## Prerequisites

- **Simulation & Lint (WSL Ubuntu)**:
  - Icarus Verilog 12 (`iverilog`), Verilator 5.020, Yosys 0.33
  - Python 3 with `cocotb>=1.9,<2.0`, `pytest`, `numpy`, `pillow`
- **FPGA Build & Programming (Windows)**:
  - Vivado 2025.1 (`C:\Xilinx\2025.1\Vivado\bin`) for Basys 3 (`xc7a35tcpg236-1`)
- **Board Host Tools (Windows / Python)**:
  - Python 3 with `numpy`, `pillow`, `pyserial`

## Repository Tools & Scripts

| File | Purpose |
|---|---|
| `Makefile` | Lint (`lint`), cocotb/pytest groups (`test-fast`, `test-mem`, `test-pixel`, `test-system`, `test-chip`, `test`), Verilator full-chip (`vsim`), `simframe`/`framecheck-all`, `golden`, Vivado (`project`, `bit`, `prog`, `reports`), `clean` |
| `simframe.ps1` | PowerShell wrapper forwarding `simframe`, `framegolden`, `framecheck`, `framecheck-all` into WSL Ubuntu |
| `scripts/simframe.py` | End-to-end RTL frame runner: simulates scenes in Icarus+APS6404L (`backdoor`) and Verilator+`qspi_fake` (`scanout`), converts PPM->PNG, and diffs against golden |
| `scripts/ref_raster.py` | Renders `.txt` scene files through the Python golden model (`cracmodel.raster`) into `golden.png`, `golden_fb.png`, and `golden.idx` |
| `scripts/framediff.py` | Pixel-exact PNG comparator generating `diff.png` and mismatch coordinates/counts |
| `scripts/ppm2png.py` | Converts `.ppm` frame captures to `.png` and summarizes top colors |
| `scripts/gen_scene_rom.py` | Generates `fpga/basys3/scene_rom.sv` from the 8 scenes in `tests/scenes/` for `top_raster` |
| `scripts/create_project.tcl` | Creates a Vivado project (`build/vivado/<TOP>/<TOP>.xpr`) for `top_raster` or `top_gpu` |
| `scripts/build.tcl` | Non-project Vivado synth/place/route, reports (`build/reports/<TOP>/`), and bitstream (`build/vivado/<TOP>.bit`) |
| `scripts/program.tcl` | Programs `xc7a35t` on Basys 3 via Vivado Hardware Manager |
| `tools/load_model.py` | Uploads or previews bundled `suzanne` (`assets/models/suzanne.obj`), all 9 built-in models, or any `.obj`/`.stl` |
| `tools/render_model.py` | General `.obj`/`.stl` or built-in model uploader and golden previewer |
| `tools/crac_uart.py` | 1 Mbaud UART CSR host CLI (`ids`, `status`, `rd`/`wr`, `soak`, `sweep`, `shader`, `upload-model`, `flash-image`, `demo`, `geom`, `pose`) |
| `tools/make_golden.py` | Generates M1 test framebuffer and Stage A reference frames/images in `build/golden/` |
| `tools/gen_sin_rom.py` | Regenerates `rtl/geom/sin_rom.sv` from `cracmodel.geom.QSIN` |
| `tools/fetch_third_party.sh` | Optional script to clone external read-only reference repositories into `third_party/` |

## Verification Commands (WSL Ubuntu)

```bash
source ~/crac-tools/env.sh
make lint             # Verilator -Wall, Icarus compile, Yosys parse across all RTL/chip/FPGA tops
make test-fast        # Golden model, packages, CDC, divider, shader, feeder, geometry, PHY, smoke tests
make test-pixel       # Display, rasterizer, FPGA wrappers, simframe, top_raster, top_gpu
make framecheck-all   # Pixel-exact check of all 8 scenes (backdoor Icarus+APS6404L & scanout Verilator)
```

From PowerShell on Windows, you can also run frame checks directly:

```powershell
.\simframe.ps1 framecheck-all
```

## Vivado Build & Program (Basys 3)

Run from a shell with Vivado 2025.1 in `PATH` (`TOP=top_gpu` for the full GPU or `TOP=top_raster` for standalone rasterizer):

```bash
make bit TOP=top_gpu       # synthesize, route, write reports & build/vivado/top_gpu.bit
make reports TOP=top_gpu   # print timing/utilization/DRC summary
make prog TOP=top_gpu      # program Basys 3 over JTAG
make project TOP=top_gpu   # optional: generate Vivado .xpr project
```

## Loading & Previewing 3D Models (`tools/load_model.py`)

Supports bundled `suzanne` (`assets/models/suzanne.obj`), 9 built-in models (`cube`, `torus`, `combo`, `rings`, `icosphere`, `saturn`, `pyramid`, `helix`, `city`), or any `.obj`/`.stl` file (`<= 4095` triangles):

```bash
# Golden 640x480 PNG preview offline (no board required)
python tools/load_model.py suzanne --preview suzanne.png --no-upload
python tools/load_model.py saturn --shader fog --palette sunset --preview saturn.png --no-upload

# Live upload to PSRAM over Basys 3 USB-UART (takes < 0.5 s)
python tools/load_model.py suzanne -p COM3 --color blue --shader fog
python tools/load_model.py helix -p COM3 --palette neon --shader wave

# Program permanently to QSPI Flash @ 0 (boots automatically on reset / power-up)
python tools/load_model.py suzanne -p COM3 --flash
```

## Basys 3 Board Controls (`top_gpu`)

- **Pmod JB**: Tiny Tapeout QSPI Pmod (`CS0`, `SD0`, `SD1`, `SCK`, `SD2`, `SD3`, `CS1`, `CS2`).
- **`btnC`**: Reset (re-runs `boot_fsm` from Flash offset 0).
- **`btnU` / `btnD` / `btnL` / `btnR`**:
  - `sw[1] = 0`: Rotate model X (`btnU`/`btnD`) and Y (`btnL`/`btnR`).
  - `sw[1] = 1`: Zoom in/out (`btnU`/`btnD`) and move light azimuth (`btnL`/`btnR`).
- **`sw[0]`**: Force VGA hardware color-bar test pattern.
- **`sw[2]`**: Toggle auto-spin (Select edge).
- **`sw[3]`**: Reset pose to default (Start).
- **`led[7:0]`**: `[0]` underrun seen, `[1]` `mem_ready`, `[2]` `boot_done`, `[3]` RAM A ID OK (`0x5D`), `[4]` soak error, `[5]` MMCM locked, `[6]` frame toggle, `[7]` heartbeat.
- **Monitor Scaling Tip**: Output is native 4:3 `640×480@60 Hz`. On 16:9 monitors, set display aspect/scaling to **4:3** or **1:1** in the monitor OSD so spheres and Suzanne appear circular rather than stretched.
