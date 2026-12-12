# CRAC: a 3D triangle-rasterizer GPU (ECE574, WPI)

CRAC is a self-contained fixed-function 3D GPU in SystemVerilog, built for the ECE574 tapeout (TSMC 180 nm,
2 x 2 mm) and prototyped on a Digilent Basys 3 with the Tiny Tapeout QSPI Pmod. There is no CPU: a boot FSM
copies a model from QSPI flash into QSPI PSRAM, and fixed-function hardware transforms, Gouraud-lights,
rasterizes, textures and pixel-shades it into a 320x240 4 bpp framebuffer, shown as 640x480 VGA. A SNES
gamepad drives the camera. See [docs/OVERVIEW.md](docs/OVERVIEW.md) for the architecture and CSR map.

## Stage C, the tapeout version

This branch is **Stage C ("polished pixels")**: the Stage B GPU (multi-object scenes, 4 bpp textures,
visual-quality options) plus

| Feature | Control | What it does |
|---|---|---|
| Screen-door transparency | `SCREENDOOR` 0x16C | Ordered-dither see-through triangles without a blend unit |
| RGB444 output | `PAL_RGB_BITS=12`, pad ring `chip_rgb444` (+6 pads) | 12-bit palette entries instead of 6-bit |
| Performance counters | 0x1C0..0x1E4 | Raster, geometry, texel-stall, shader and per-port memory busy cycles |
| 4x4 tiled texture cache | `RASTER_OPT[2]` | Texel blocks instead of rows; rotated textures stall far less |
| Per-triangle mipmaps | `MIP_CTRL` 0x3A0 | LOD 0..3 per triangle from the UV gradients |

`crac_top #(.STAGE(3))` (and every top above it: `crac_chip_core`, `chip_rgb444`, the Basys 3 `top_gpu`)
turns all of them on; `STAGE=0` keeps the individual `*_EN` parameters, all off by default, and is
bit-identical to Stage B. The tapeout pad ring `chip_rgb444` defaults to `STAGE=3`, so it builds Stage C with no
parameter override; `crac_chip_core` and `crac_top` default to `STAGE=0`.

- Demo: `image.stage_c_scene()`: textured cube, pyramid and chip slab with 4-level mip chains, a receding
  mipmapped floor and a screen-door glass slab, bit-exact against the golden model on the full chip with
  0 underruns: `pytest tb/vsim/test_chip_vsim.py -k stage_c` [sim].
- Area: `crac_chip_core` at `STAGE=3`, RGB444: 107.9 kGE, 8,500 flops; base (`STAGE=0`): 97.9 kGE, 7,783 flops
  [synth, Yosys realistic gate set, not TSMC].

## Branches

| Branch | What |
|---|---|
| `main` | This: Stage C, the version we tape out |
| `experimental` | Everything we built beyond Stage C, each block behind a parameter: near-plane clipping, command processor, copy/fill DMA and boot flash copy, overlay plane, compute core (2-thread), int8 tensor MAC, ray-tracing unit with RT frame mode, a second PSRAM bus, the C driver/firmware/toolchain, performance models and the live slide deck. Its README lists every block with area and status. |
| `stage-a`, `stage-b`, `visual-quality` | Earlier milestones, unchanged |

The animation controller (add-on 06) was removed from both branches. The old working branches (`addon/*`,
`stage-c`..`stage-f`, `sw/*`, `dev`, ...) were folded into `experimental`; their final states are kept as
`archive/<branch>` tags.

## Prerequisites

- **Simulation and lint:** Icarus Verilog 12+, Verilator 5.020+, Yosys 0.33+, Python 3 with
  `cocotb>=1.9,<2.0 pytest numpy pillow`.
- **FPGA:** Vivado 2025.1 for `xc7a35tcpg236-1` (Digilent Basys 3).
- **Board control:** Python 3 + `pyserial`.

## Repository layout

| Path | What |
|---|---|
| `rtl/` | Chip RTL: `pkg/`, `psram_ctrl/`, `display/`, `raster/`, `feeder/`, `geom/`, `boot/`, `pad/`, `csr/`, `common/`, `chip/` (pad rings), `crac_core.sv`, `crac_top.sv` |
| `model/` | Bit-exact Python golden model (`cracmodel/`) and its tests |
| `tb/` | One folder per cocotb/pytest bench; `tb/common/` helpers, `tb/models/` simulation models |
| `sim/verilator/` | Full-chip Verilator harnesses |
| `fpga/` | Basys 3: tops in `basys3/`, constraints in `basys3/constraints/`, Vivado scripts in `scripts/`, UART bridge, soak |
| `syn/asic/` | CDC constraints for Genus/Innovus |
| `scripts/` | Simulation and frame flow (`simframe`, `ref_raster`, `framediff`); `analysis/` one-off studies; `windows/` PowerShell wrapper |
| `tools/` | Host tools you run against the board or for assets |
| `assets/` | Models, textures and the test scenes (`assets/scenes/`) |
| `third_party/psram_model/` | APS6404L timing model (read-only) |

## Tools & scripts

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
| `tools/load_model.py` | Self-contained loader/previewer for `suzanne`, `stage_b_demo`, `tex_showcase`, 9 built-in procedural models and the model library (`assets/models/models.toml`) with all visual-quality knobs |
| `tools/render_model.py` | General-purpose loader/previewer for custom `.obj`/`.stl`/`.blend` files (and `--texture` / `--stage-b-demo`) |
| `tools/crac_uart.py` | 1 Mbaud UART CSR bridge client (`ids`, `status`, `rd`/`wr`, `soak`, `sweep`, `shader`, `upload-model`, `flash-image`, `demo`, `geom`, `pose`) |
| `tools/make_golden.py` | Generates `build/golden/` reference frames and flash images |
| `tools/gen_sin_rom.py` | Regenerates `rtl/geom/sin_rom.sv` from `model/cracmodel/geom.py` |
| `tools/export_obj.py` | Writes the procedural built-in models as `.obj` files (the flat files in `assets/models/`) |
| `tools/make_gifs.py` | Renders looping Stage A rotation GIFs with the golden model (no board) |
| `tools/slideshow.py` | Shows a PDF or a folder of images on the CRAC display: 16-color preview window or PNGs, and playback on the Basys 3 over UART |
| `tools/crac_asm.py`, `tools/crac_disasm.py` | Pixel-shader assembler / disassembler (`tools/shaders/*.s`) |
| `tools/crac_mip.py` | 4 bpp mip-chain generator for textures |
| `tools/tex_demo.py` | Texture showcase scene |
| `tools/fetch_third_party.sh` | Fetches optional upstream reference repositories into `third_party/` |

## Simulation & verification (Linux or WSL Ubuntu)

```bash
make lint             # Verilator -Wall, Icarus compile, and Yosys parse across all RTL/chip/FPGA tops
make test-fast        # Fast unit & model tests (model, pkg, sync2, async_fifo, div, shader, feeder, geom, phy, etc.)
make test-pixel       # Display, raster, fpga_top, simframe, top_raster, and top_gpu tests
make framecheck-all   # Simulates all assets/scenes/*.txt and compares against golden PNGs
```

Additional test targets: `make test-mem`, `make test-system`, `make test-chip`, `make vsim`, `make test`, `make test-gl`.
The Stage C demo on the full chip: `pytest tb/vsim/test_chip_vsim.py -k stage_c`.

## Vivado FPGA flow (Basys 3)

```bash
make bit TOP=top_gpu STAGE=3   # Stage C bitstream (12-bit RGB444 GPU)
make bit TOP=top_gpu       # Stage B features only
make prog TOP=top_gpu      # Program xc7a35t over USB-JTAG
make reports TOP=top_gpu   # Print timing, slice utilization, and DRC summary
make bit TOP=top_raster    # Optional standalone rasterizer-only bitstream
```

## Loading models

`tools/load_model.py` works out of the box with the models in `assets/models/` (see [assets/models/README.md](assets/models/README.md) for the full library, textured ones included):

```bash
# Smooth 16-shade RGB444 Suzanne with horizontal softening (offline PNG preview)
python3 tools/load_model.py suzanne --ramp-shades 16 --rgb444 studio_444 --no-dither --soft-h --preview suz_vq.png --no-upload

# Textured WPI Gompei from the model library (offline PNG preview)
python3 tools/load_model.py gompei --preview gompei.png --no-upload

# Upload live to Basys 3 over UART (adjust COM port as needed)
python3 tools/load_model.py suzanne -p COM3 --ramp-shades 16 --rgb444 studio_444 --no-dither --soft-h
python3 tools/load_model.py gompei -p COM3 --tex-jitter --soft-h

# Burn a boot image to QSPI Flash @ 0 (press btnC on Basys 3 to boot)
python3 tools/load_model.py gompei -p COM3 --flash
```

Additional visual-quality flags (`load_model.py` and `render_model.py`):
`--ramp-shades 4|8|16`, `--rgb444 studio_444|sunset_444|ocean_444|cool_warm_444`, `--palette default|saturn|sunset|ocean|neon|cool_warm_8|sunset_16|ocean_16|studio_16`, `--bayer2`, `--tex-jitter`, `--soft-h`, `--scanlines`, `--dither` / `--no-dither`, `--shader fog|pattern|wave|zbands|off`, `--no-spin`.

Custom external meshes can also be loaded via `tools/render_model.py`:

```bash
python3 tools/render_model.py path/to/mesh.obj -p COM3 --ramp-shades 16 --rgb444 ocean_444 --no-dither --soft-h
```

## Slides on the display

`tools/slideshow.py` turns a PDF (or a folder of PNG/JPG pages) into 320x240 16-color framebuffers, the
same format scanout reads, and shows them on the CRAC display:

```bash
python3 tools/slideshow.py talk.pdf --preview           # window: the slides exactly as the monitor shows them
python3 tools/slideshow.py talk.pdf --out build/slides  # same, as 640x480 PNGs
python3 tools/slideshow.py talk.pdf -p COM3             # preload into PSRAM and play on the Basys 3 (arrow keys)
```

Each slide gets its own 16-entry palette (RGB444; `--rgb222` for the 6-bit chip, `--dither` for photos).
Showing a slide stops the raster and points `FB0_BASE`/`FB1_BASE` at it, so no RTL is involved. Quitting
restores the framebuffer bases. PDF pages need poppler's `pdftoppm`.

## Basys 3 board controls

- **`top_gpu`:** `btnC` = reset; `sw[0]` = hardware color bars; `btnU/D/L/R` = rotate X/Y (or zoom/light when `sw[1]=1`); `sw[2]` = toggle auto-spin; `sw[3]` = reset pose. QSPI Pmod plugs into **JB**; USB-UART runs at **1 Mbaud**.
- **`top_raster`:** `sw[2:0]` = scene `0..7`; `sw[3]` = color bars; `sw[4]` = `25 MHz` (`0`) / `12.5 MHz` (`1`) SCK; `sw[8:5]` = `sample_dly` tap.
- **Monitor Scaling Tip:** CRAC outputs native **640x480@60 (4:3)**. On widescreen 16:9 monitors, switch the display's aspect-ratio OSD setting to **4:3** or **1:1** to avoid horizontal stretching.
