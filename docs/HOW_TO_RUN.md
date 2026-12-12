# How to Run CRAC GPU

This guide explains how to set up and run the CRAC GPU project locally—covering offline previews, RTL linting and simulation, end-to-end VGA frame verification, Vivado FPGA synthesis/programming for the Digilent Basys 3, and live hardware control over UART.

For architecture details, memory layout, and the CSR register map, see [docs/OVERVIEW.md](OVERVIEW.md).

---

## 1. Prerequisites & Local Environment Setup

### Required Tools

| Workflow | Tools Needed |
|---|---|
| **Offline previews & golden model** | Python 3 (3.12 recommended), `numpy`, `pillow` |
| **RTL lint & simulation** | GNU `make`, Icarus Verilog (`iverilog` / `vvp`), Verilator (`verilator`), Yosys (`yosys`), Python 3.12 with `cocotb>=1.9,<2.0`, `pytest`, `numpy`, `pillow` |
| **FPGA bitstream & programming** | AMD/Xilinx Vivado (targeting Artix-7 `xc7a35tcpg236-1` / Digilent Basys 3) |
| **Live board control (UART)** | Python 3 + `pyserial` |

### Python Virtual Environment

Create and activate a local Python 3.12 virtual environment in the repository root (Python 3.12 is recommended for `cocotb 1.9.x` compatibility):

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install "cocotb>=1.9,<2.0" pytest numpy pillow pyserial
```

If you prefer not to activate `.venv`, you can pass `PY=.venv/bin/python3` to `make` targets:

```bash
make test-fast PY=.venv/bin/python3
```

### Vivado Path (Linux / Windows)

Make sure `vivado` is on your `PATH` before running FPGA targets:

- **Linux:** `source /path/to/Vivado/<version>/settings64.sh`
- **Windows:** Open a Vivado command shell or add `<Vivado>\bin` to `PATH`.

Alternatively, override `VIVADO` directly on the `make` command line:

```bash
make bit TOP=top_gpu VIVADO=/path/to/Vivado/bin/vivado
```

---

## 2. Quick Start (No Hardware Needed)

You can render offline 640x480 previews using the Python golden model without any FPGA or RTL simulator.

### Bundled Models (`tools/load_model.py`)

Built-in targets: `suzanne`, `stage_b_demo`, `tex_showcase`, `cube`, `torus`, `combo`, `rings`, `icosphere`, `saturn`, `pyramid`, `helix`, `city`.
The model library in `assets/models/models.toml` adds the slide models by name (`gompei`, `aether`, `goat`, `crate`, `teapot`, ...); see `assets/models/README.md`.

```bash
# Smooth 16-shade RGB444 Suzanne with horizontal softening
python3 tools/load_model.py suzanne --ramp-shades 16 --rgb444 studio_444 --no-dither --soft-h --preview suz_vq.png --no-upload

# Textured model from the library (assets/models/models.toml)
python3 tools/load_model.py gompei --preview gompei.png --no-upload

# Procedural 4-object textured Stage B demo scene
python3 tools/load_model.py stage_b_demo --preview stage_b.png --no-upload
```

### Custom `.obj` / `.stl` / `.blend` Models (`tools/render_model.py`)

```bash
# Untextured custom mesh preview
python3 tools/render_model.py path/to/mesh.obj --ramp-shades 16 --rgb444 ocean_444 --no-dither --soft-h --preview preview.png --no-upload

# Textured OBJ (requires 'vt' UVs and a 256x256 PNG/JPG texture)
python3 tools/render_model.py path/to/mesh.obj --texture path/to/tex.png --tex-jitter --soft-h --preview tex_preview.png --no-upload
```

### Visual-Quality Before/After Previews

Generate comparison images in `sim/frames/visual_quality/`:

```bash
python3 scripts/analysis/vq_preview.py --step all   # choices: 1, 2, 3, 45, all
```

### Golden Reference Artifacts

Generate `build/golden/` (reference framebuffers, test patterns, and Stage A flash images):

```bash
make golden
```

---

## 3. RTL Linting & Verification Suites

Run these commands from the repository root (Linux or WSL Ubuntu, with `.venv` activated).

### Static Lint & Parse Check

Checks Verilator `-Wall`, Icarus Verilog compile, and Yosys hierarchy parse across all RTL modules, the ASIC pad-ring top (`chip` / `crac_chip_core`), and all FPGA tops (`crac_m1_1_top`, `crac_fpga_top`, `top_raster`, `top_gpu`):

```bash
make lint
```

### Pytest / cocotb Test Groups

The test suite is split into disjoint `make` targets so you can run only what you need:

```bash
make test-fast            # Golden model + fast unit tests (pkg, sync2, async_fifo, div, shader, feeder, geom, tools, constraints, qpi_phy, psram smoke)
make test-mem             # PSRAM controller tests (tb/psram_ctrl)
make test-pixel           # Display, raster, fpga_top, simframe, top_raster, top_gpu
make test-system          # Full core and full FPGA system tests (tb/core, tb/fpga_full)
make test-chip            # ASIC pad-ring and Verilator full-chip tests (tb/chip, tb/vsim)
make vsim                 # Verilator full-chip frame tests only (tb/vsim)
make quick                # Fast subset skipping multi-minute frame/soak simulations
make test                 # Run the entire pytest suite
make test-gl              # Gate-level Yosys netlist raster test (long run, ~1 hour)
make psram-model-selftest # Run APS6404L third-party model regression in build/psram_model
```

You can also run any single test directory or file directly with `pytest`:

```bash
python3 -m pytest model/tests
python3 -m pytest tb/raster -k bayer2
```

---

## 4. End-to-End VGA Frame Simulation (`simframe`)

`simframe` compiles the RTL, renders scene `.txt` files from `assets/scenes/`, converts the simulator PPM output to PNG, renders the Python golden reference, and performs a pixel-exact diff.

### Linux / WSL Ubuntu

```bash
# Run all scenes in assets/scenes/*.txt and check pixel-exact match against golden PNGs
make framecheck-all

# Check a single scene
make framecheck SCENE=assets/scenes/one_tri.txt

# Simulate only (no diff) or generate golden PNGs only
make simframe    SCENE=assets/scenes/gradient.txt
make framegolden SCENE=assets/scenes/gradient.txt
```

### Optional `simframe` Variables

| Variable | Values | Default | Description |
|---|---|---|---|
| `SCENE` | path to `.txt` | `assets/scenes/one_tri.txt` | Scene description file |
| `MODE` | `backdoor`, `scanout`, `both` | `both` | `backdoor` = Icarus + APS6404L timing model; `scanout` = Verilator + `qspi_fake`; `both` = both runs |
| `SIM` | `auto`, `icarus`, `verilator` | `auto` | Simulator override |
| `FRAMES` | integer | `1` | Number of frames to capture |
| `CORNER` | `max`, `min` | `max` | Timing corner for APS6404L Icarus simulation |

Example with custom options:

```bash
make framecheck SCENE=assets/scenes/many.txt MODE=backdoor CORNER=min
```

Outputs are written to `sim/frames/<scene_name>/`:
- `fb_000.png` (320x240 backdoor framebuffer) & `frame_000.png` (640x480 VGA scanout)
- `golden_fb.png` & `golden.png`
- `diff_fb.png` & `diff.png` (mismatches highlighted in bright red)
- `sim_backdoor.log` / `sim_scanout.log`

### Windows PowerShell Wrapper (`scripts/windows/simframe.ps1`)

On Windows with WSL Ubuntu installed, use `scripts/windows/simframe.ps1` to forward directly to WSL `make`:

```powershell
.\scripts\windows\simframe.ps1 framecheck-all
.\scripts\windows\simframe.ps1 framecheck -Scene assets/scenes/one_tri.txt -Mode backdoor
.\scripts\windows\simframe.ps1 simframe -Scene assets/scenes/gradient.txt -Mode scanout -Frames 1
```

---

## 5. Building & Programming the FPGA (Digilent Basys 3)

### Hardware Setup

1. Plug the **Tiny Tapeout QSPI Pmod** (W25Q128 Flash + 2x APS6404L PSRAM) into Basys 3 Pmod header **JB**.
2. Set jumper **JP1** to **JTAG**.
3. Connect the **VGA** cable to a monitor (640x480@60).
4. Connect the **Micro-USB** cable to your PC (provides both JTAG programming and the 1 Mbaud USB-UART bridge) and power the board on.

> **Monitor Scaling Tip:** CRAC outputs native **640x480@60 (4:3)**. On 16:9 widescreen monitors, set the monitor OSD aspect ratio to **4:3** or **1:1** to avoid horizontal stretching.

### Build Bitstreams (Vivado Batch Mode)

Two FPGA top-levels are supported via `TOP=...`:
- `TOP=top_gpu` — Full 12-bit RGB444 GPU (geometry engine, object walker, 4 bpp textures, pixel shaders, boot FSM, 1 Mbaud UART CSR bridge, PRBS soak engine, button controls).
- `TOP=top_raster` — Standalone rasterizer + scanout driving 8 built-in ROM scenes (`fpga/basys3/scene_rom.sv`).

```bash
# Build full GPU bitstream -> build/vivado/top_gpu.bit
make bit TOP=top_gpu

# Inspect timing, slice utilization, and DRC summary (full reports in build/reports/top_gpu/)
make reports TOP=top_gpu

# Program Basys 3 over USB-JTAG
make prog TOP=top_gpu
```

For the standalone rasterizer:

```bash
make bit TOP=top_raster
make reports TOP=top_raster
make prog TOP=top_raster
```

### Optional: Create a Vivado GUI Project

If you want to inspect the design interactively in the Vivado IDE:

```bash
make project TOP=top_gpu
# Opens build/vivado/top_gpu/top_gpu.xpr in Vivado
```

### Basys 3 Board Controls & Status LEDs

#### `top_gpu`
- **Buttons & Switches:**
  - `btnC` — Reset (reboots from QSPI Flash @ 0 if a valid boot image is flashed; otherwise displays color bars)
  - `sw[0]` — Force hardware color bars
  - `btnU / btnD / btnL / btnR` — Rotate model X/Y (when `sw[1]=0`), or adjust zoom/light (when `sw[1]=1`)
  - `sw[2]` — Toggle auto-spin
  - `sw[3]` — Reset pose
- **LEDs (`led[7:0]`):**
  - `led[7]` Heartbeat blink | `led[6]` Frame-done toggle | `led[5]` MMCM clock locked | `led[4]` PRBS soak error
  - `led[3]` RAM A KGD OK (`0x5D`) | `led[2]` `boot_done` | `led[1]` `mem_ready` | `led[0]` Display underrun

#### `top_raster`
- **Buttons & Switches:**
  - `btnC` — Reset
  - `sw[2:0]` — Select built-in scene `0..7` (`one_tri`, `shared_edge`, `many`, `border`, `gradient`, `clip`, `degenerate`, `clear`)
  - `sw[3]` — Hardware color bars
  - `sw[4]` — QSPI SCK divider: `0` = 25 MHz, `1` = 12.5 MHz
  - `sw[8:5]` — `sample_dly` tap (`0` uses default `3`)
- **LEDs (`led[7:0]`):**
  - `led[7]` Heartbeat | `led[6]` Active front buffer | `led[5]` MMCM locked | `led[4]` Sticky underrun
  - `led[3]` RAM A KGD OK | `led[2]` `mem_ready` | `led[1]` Scene done | `led[0]` Raster busy

---

## 6. Live Hardware Control & Model Uploading (UART @ 1 Mbaud)

After programming `top_gpu.bit`, identify your Basys 3 USB-UART port:
- **Linux:** typically `/dev/ttyUSB1` (sometimes `/dev/ttyUSB0`; check with `ls /dev/ttyUSB*`).
- **Windows:** check Device Manager under *Ports (COM & LPT)* (e.g., `COM3`).

Replace `<PORT>` below with your serial port (e.g. `/dev/ttyUSB1` or `COM3`).

### Step 1: Verify QSPI Pmod & Board Health (`tools/crac_uart.py`)

```bash
# Read Flash JEDEC (expect EF4018) and PSRAM A/B IDs (expect KGD 5D)
python3 tools/crac_uart.py -p <PORT> ids

# Check CTRL/STATUS, live FPS, underruns, and raster cycles
python3 tools/crac_uart.py -p <PORT> status

# Inspect geometry engine status, pose, boot status, and triangle counts
python3 tools/crac_uart.py -p <PORT> geom

# Optional: run a PSRAM PRBS soak test and SCK_DIV x SAMPLE_DLY timing sweep
python3 tools/crac_uart.py -p <PORT> soak --ram B --secs 5
python3 tools/crac_uart.py -p <PORT> sweep --secs 4
```

### Step 2: Upload 3D Models Live to PSRAM

```bash
# Bundled Suzanne (smooth 16-shade RGB444, no dither, horizontal softening)
python3 tools/load_model.py suzanne -p <PORT> --ramp-shades 16 --rgb444 studio_444 --no-dither --soft-h

# Textured model from the library
python3 tools/load_model.py gompei -p <PORT> --tex-jitter --soft-h

# Built-in 4-object Stage B textured demo
python3 tools/load_model.py stage_b_demo -p <PORT>

# Custom .obj / .stl / .blend model
python3 tools/render_model.py path/to/mesh.obj -p <PORT> --ramp-shades 16 --rgb444 ocean_444 --no-dither --soft-h

# Custom textured .obj model
python3 tools/render_model.py path/to/mesh.obj --texture path/to/tex.png -p <PORT> --tex-jitter --soft-h
```

### Step 3: Burn a Boot Image to QSPI Flash (Optional)

Add `--flash` to write the image permanently to W25Q128 Flash at offset `0`. Afterward, press **`btnC`** on the Basys 3 to boot directly from flash with no PC connected:

```bash
python3 tools/load_model.py gompei -p <PORT> --flash
```

### Visual-Quality Flags (`load_model.py` & `render_model.py`)

- `--ramp-shades 4|8|16` — Shades per color ramp (`4` default, `8` = 2 ramps, `16` = 1 full ramp)
- `--rgb444 studio_444|sunset_444|ocean_444|cool_warm_444` — 12-bit RGB444 FPGA palette preset
- `--palette default|saturn|sunset|ocean|neon|cool_warm_8|sunset_16|ocean_16|studio_16` — 6-bit RGB222 palette preset
- `--bayer2` — Enable lighter 2x2 Bayer ordered dither (`RASTER_OPT[0]`)
- `--tex-jitter` — Enable ordered sub-texel UV jitter (`RASTER_OPT[1]`)
- `--soft-h` — Enable odd-X horizontal neighbor averaging (`DISP_OPT[1]`)
- `--scanlines` — Enable 5/8 brightness odd-line scanlines (`DISP_OPT[0]`)
- `--dither` / `--no-dither` — Force dithering on or off
- `--shader fog|pattern|wave|zbands|off` — Pixel shader program
- `--no-spin` — Disable auto-spin

### Other `crac_uart.py` Commands

```bash
python3 tools/crac_uart.py -p <PORT> demo --secs 6 --loops 1       # Cycle built-in 3D animations
python3 tools/crac_uart.py -p <PORT> shader fog                    # Load a live pixel shader
python3 tools/crac_uart.py -p <PORT> pose off                      # Stop auto-spin ('pose on' to resume)
python3 tools/crac_uart.py -p <PORT> pose 24 0 229 --dist 4.0      # Set static pose (AX AY AL, 0..255)
python3 tools/crac_uart.py -p <PORT> rd CTRL                       # Read any CSR by name or hex address
python3 tools/crac_uart.py -p <PORT> wr CTRL 0x00FF0435            # Write any CSR
```

---

## 7. Utility Scripts & Cleanup

| Command | Purpose |
|---|---|
| `python3 scripts/analysis/b0_report.py` | Run Python arbiter & 4 bpp texture-cache bandwidth simulations |
| `python3 scripts/gen_scene_rom.py` | Regenerate `fpga/basys3/scene_rom.sv` after modifying `assets/scenes/*.txt` |
| `python3 tools/gen_sin_rom.py` | Regenerate `rtl/geom/sin_rom.sv` from `model/cracmodel/geom.py` |
| `tools/fetch_third_party.sh` | Optionally fetch read-only upstream reference repositories into `third_party/` |
| `make clean` | Remove `build/`, `sim_build/`, `results.xml`, `.pytest_cache/`, and `sim/frames/` |

---

## 8. Troubleshooting

- **`cocotb` / `pytest` import or Python version errors:** Ensure you are using the Python 3.12 virtual environment (`source .venv/bin/activate` or `PY=.venv/bin/python3`) with `cocotb>=1.9,<2.0`.
- **`vivado: command not found`:** Source Vivado's `settings64.sh` (Linux) or pass `VIVADO=/full/path/to/vivado` to `make`.
- **No JTAG hardware target in `make prog`:** Check the USB cable, power switch, `JP1=JTAG`, and Xilinx cable drivers (`install_digilent.sh` / udev rules on Linux).
- **Permission denied on `/dev/ttyUSB*` (Linux):** Add your user to the `dialout` or `uucp` group (depending on distro) and re-login: `sudo usermod -aG dialout $USER`.
- **PSRAM IDs read `00` or `FF`:** Confirm the QSPI Pmod is seated properly in **JB** (pins 1–4 and 7–10) and run `python3 tools/crac_uart.py -p <PORT> sweep` to verify QPI capture timing (`SAMPLE_DLY`).
