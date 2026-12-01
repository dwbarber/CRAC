# CRAC Stage A Architecture & Implementation Overview

CRAC is a self-contained, fixed-function 3D triangle-rasterizer GPU (no CPU). At power-up, a hardware boot FSM copies a model image from QSPI flash into QSPI PSRAM, configures palette and shader registers, and starts real-time transform, Gouraud lighting, rasterization, pixel shading, and 640×480@60 Hz VGA scanout.

## 1. System Block Diagram

```
                  +-------------------------------------------------------------------+
                  |                            crac_top                               |
   Host CSR       |                                                                   |
  (SPI / UART) -->| M1 \                                        /--> P0 display_top   |---> VGA (hs_n, vs_n, rgb[5:0])
                  |     csr_arb ---> crac_csr ---> crac_core ----+--> P1 raster_top   |
   boot_fsm ----->| M0 /              |               |          +--> P2 boot/geom/   |
     (P2 @ boot)  |                   |               |          |       tri_feeder   |
                  |            0x200..0x224           |          +--> P3 port3_wc     |
   snes_pad ----->|          (geom + boot_status)     |          \--> P4 spare (ext)  |
  (latch/clk/dat) |                                   |                               |
                  |                              psram_ctrl (mem_init + split + PHY)  |
                  +-----------------------------------+-------------------------------+
                                                      |
                                         QSPI Bus (SCK, CS_N[2:0], SD[3:0])
                                        /             |             \
                                 W25Q128 Flash   APS6404L A     APS6404L B
                                    (CS0)          (CS1)          (CS2)
```

- **`rtl/chip/chip.sv` & `rtl/chip/crac_chip_core.sv`**: TSMC 180 nm pad ring (`tpd018nv` IO cells, DFT scan bypass, `rst_sync` per clock domain) + `spi_csr` host master tying off FPGA-only ports (`P4`, `0x240..0x3FF`).
- **`rtl/crac_top.sv`**: Integrates `csr_arb`, `boot_fsm`, `snes_pad`, and `crac_core`.
- **`rtl/crac_core.sv`**: Core GPU datapath integrating `crac_csr`, `psram_ctrl`, `display_top`, double-buffer swap logic, `sync_fifo` (8×32-bit raster FIFO), `geom_engine`, `tri_feeder`, `raster_top`, and `port3_wc`.

---

## 2. Clock Domains & CDC Boundaries

| Domain | Frequency | Source (Basys 3 MMCM) | Modules |
|---|---|---|---|
| `clk_core` | `50.000 MHz` | `1000 MHz / 20` (`CLKOUT1`) | CSRs, `psram_ctrl`, `boot_fsm`, `geom_engine`, `tri_feeder`, `raster_top`, `scanout_dma`, `snes_pad`, UART/SPI bridges |
| `clk_pix` | `25.157 MHz` | `1000 MHz / 39.75` (`CLKOUT0`, -0.07% vs 25.175 MHz) | `vga_timing`, `pix_out`, `palette` read side |

All clock-domain crossings are isolated to explicit primitives:
1. **Reset (`rtl/common/rst_sync.sv`)**: Asynchronous-assert, 2-flop synchronous-deassert per domain (`rst_core_n`, `rst_pix_n`).
2. **Scanout Pixel Data (`rtl/common/async_fifo.sv`)**: 64×8-bit FWFT dual-clock FIFO using Gray-coded pointers (`sync2`) from `clk_core` to `clk_pix`. `wr_level` gives a conservative write-side occupancy bound so scanout never overflows.
3. **Frame & Underrun Events (`rtl/common/pulse_sync.sv`)**: Toggle + `sync2` + XOR edge detect passing `frame_pix` (`vsync_evt`) and `underrun_pix` (`underrun_evt`) from `clk_pix` to `clk_core`.
4. **Quasi-static Controls (`rtl/common/sync2.sv`)**: 2-flop synchronizers for `scan_en` and `test_pattern` (`clk_core` -> `clk_pix`), and external inputs (`pad_data`, `spi_*`, `RsRx`, Basys 3 buttons/switches) into `clk_core`.
5. **Palette (`rtl/display/palette.sv`)**: 16×6-bit RGB222 registers written in `clk_core` and read combinationally in `clk_pix` (false-path quasi-static CDC updated at vsync).

---

## 3. Unified QSPI Address & PSRAM Memory Map

All memory clients issue 25-bit unified addresses (`rtl/pkg/crac_mem_pkg.sv`):

| Address Range | Device | Chip Select | Access & Commands |
|---|---|---|---|
| `0x000_0000 .. 0x0FF_FFFF` | W25Q128 Flash (16 MB) | `CS0` (`cs_n[0]`) | Read-only on mem ports (`EBh` quad if `SR2.QE=1`, else `0Bh` 1-bit). Programmed via `RAW_CTRL`. |
| `0x100_0000 .. 0x17F_FFFF` | APS6404L PSRAM A (8 MB) | `CS1` (`cs_n[1]`) | QPI reads (`EBh`, 6 dummy cycles) and QPI writes (`38h`). |
| `0x180_0000 .. 0x1FF_FFFF` | APS6404L PSRAM B (8 MB) | `CS2` (`cs_n[2]`) | QPI reads (`EBh`, 6 dummy cycles) and QPI writes (`38h`). |

Default PSRAM RAM A buffer layout (`MEM_RAMA_BASE = 0x100_0000`):

| Region | RAM A Offset | Unified Address | Stride / Size | Purpose |
|---|---|---|---|---|
| `FB0` | `0x00000` | `0x100_0000` | 256 B/row (160 B used) × 240 rows (`0xF000` B) | Double-buffered 320×240 4 bpp color buffer 0 (even `x` in low nibble) |
| `FB1` | `0x10000` | `0x101_0000` | 256 B/row (160 B used) × 240 rows (`0xF000` B) | Double-buffered 320×240 4 bpp color buffer 1 |
| `Z8` | `0x20000` | `0x102_0000` | 512 B/row (320 B used) × 240 rows | 8-bit depth buffer (`0` = near, `0xFF` = far) |
| Models / Bakes | `0x40000+` | `0x104_0000 .. 0x107_BFFF` | Up to `0x3_C000` B (240 KiB) | Uploaded / booted 32 B model triangles or baked raster records |

---

## 4. 5-Port PSRAM Controller & QPI PHY (`rtl/psram_ctrl/`)

- **Mem-Port Protocol**: Valid/ready request (`req_valid`, `req_ready`, `req_we`, `req_addr[24:0]`, `req_len[7:0]` = bytes − 1 up to 256 B), streaming `wdata`/`wready`, `rdata`/`rvalid` (no read back-pressure), and single-cycle `done` pulse.
- **Burst Splitter (`mem_port_split.sv`)**: Transparent when idle (`c_req_ready = !busy && s_req_ready`), splitting bursts into `<= cap_eff` sub-bursts (`cap_max = 32` B at `sck_div = 1, 2`, keeping `CE#` low `< 8 us`) and clamping PSRAM sub-bursts to never cross 1 KiB page boundaries.
- **Arbiter (`psram_ctrl.sv`)**: Arbitrates per sub-burst across 5 ports:
  - **`P0`**: `scanout_dma` (read-only, **strict top priority**)
  - **`P1`**: `raster_top` (read/write, round-robin)
  - **`P2`**: `boot_fsm` until `boot_done`, then `geom_engine` or `tri_feeder` (round-robin)
  - **`P3`**: `port3_wc` 16 B write-combining host port (round-robin)
  - **`P4`**: Spare external port (round-robin; connected to `prbs_soak` on Basys 3)
- **Power-Up Initializer (`mem_init.sv`)**: Waits `>= 150 us` (`T_PU_US = 160`), issues flash reset (`66h`/`99h`) + `40 us` wait, reads flash JEDEC (`9Fh`), `SR1` (`05h`), `SR2` (`35h`), resets RAM A & B (`66h`/`99h`), reads MFID/KGD (`9Fh`), switches RAM A & B to QPI (`35h`), and asserts `mem_ready`.
- **QPI PHY (`qpi_phy.sv`)**: Executes `CMD -> ADDR -> MODE -> DUMMY -> DATA` descriptors in SPI mode 0 (`SCK = clk_core / (2 * sck_div)`). Outputs change on SCK fall; `sd_i` is captured on both `posedge clk_core` (`in_p`) and `negedge clk_core` (`in_n`) and selected by `sample_dly` (half-core-clock taps `0..15`). `CS#` releases `>= 1` core clock after the final SCK fall and capture, followed by `cs_gap` idle cycles.

---

## 5. Boot FSM (`rtl/boot/boot_fsm.sv`)

Owns arbiter port `P2` and CSR master `M0` until `boot_done`:
1. Waits for `mem_ready`.
2. Reads the 64 B header at flash `0x000_0000`:
   - `0x00`: magic `"CRAC"` (`0x4341_5243` LE)
   - `0x04`: `version` (`1`), `flags` (`[0]=1` geometry model, `0` baked raster records), `ntri` (`u16`, `<= 4095`)
   - `0x08`: `size` (`u32` payload bytes `<= 0x3_C000`)
   - `0x0C`: `dist` (`u16` Q8.8), `shader_len` (`u8`, clamped to `32`)
   - `0x10..0x1F`: 16×6-bit RGB222 palette entries
   - `0x20..0x3F`: 32 B pixel shader program
3. Programs `PALETTE0..15`, `SHADER_PROG0..7`, and `SHADER_LEN`.
4. Copies payload (4 B at a time) from flash `0x40` to PSRAM `0x104_0000` (`TRI_DEFAULT`).
5. Writes `NTRI`, `DIST`, and `CTRL` (`0x00FF_0435` for geometry or `0x00FF_0035` for feeder). On header errors (`1`=magic, `2`=version, `3`=size, `4`=ntri), sets `CTRL = 0x00FF_003C` (`test_pattern=1`, `run=0`) and still raises `boot_done` so host UART/SPI stays usable.

---

## 6. Geometry Engine (`rtl/geom/geom_engine.sv`, `sin_rom.sv`) & M1 Feeder (`rtl/feeder/tri_feeder.sv`)

### 32 B Model Triangle Layout (`MODEL_BASE + 32 * idx`)
- Bytes `0..17`: `v0, v1, v2` (`x, y, z` signed `Q8.8`, 16-bit LE)
- Bytes `18..26`: `n0, n1, n2` (`x, y, z` signed `Q1.7`, 8-bit)
- Byte `27` (`attr0`): `{dither, gouraud, ramp_log2[1:0], pal_base[3:0]}`
- Byte `28` (`attr1`): `{6'b0, two_sided, shader}` (`29..31` reserved)

### Geometry Engine Pipeline
Per frame (`S_POSE -> S_MAT -> S_TRI/S_READ -> S_CALC -> S_DIV1/S_DIV2 -> S_EMIT -> S_EOF`):
- **Pose Update**: Applies `snes_pad` inputs (D-pad rotate X/Y, A/B zoom `640..4096`, L/R light azimuth, Select toggles `spin_en`, Start resets pose) followed by signed 8-bit `SPIN` steps.
- **Matrix & Lighting**: Reads `sin_rom.sv` (65-entry quarter-wave table, signed `Q1.14`) to build `M = Rx(ax) * Ry(ay)` and light vector `L` (elevation `0.6`, `|L| = 1`).
- **Transform & Projection**: Uses a shared 18×18 signed MAC (`>>> 14` for vertices + `cam_dist`, `>>> 7` for normals, `>>> 14` for `dot(N, L)`). Intensity is `min(255, 46 + ((max(dot,0) * 209) >> 14))`. Triangles with any vertex `tz < 256` (near plane `1.0`) are rejected. Surviving vertices are projected via `raster_div` (`(tx*4160)/tz` and `(ty*4160)/tz` into `s11.4` centered at `(160, 120)`), quantized to `u0.16` depth `(tz - 512) << 6`, and pushed as 7-word `OP_TRI` records + `OP_END_FRAME` into the 8×32-bit raster FIFO.

### M1 Triangle Feeder (`tri_feeder.sv`)
When `CTRL[10] (geom_en) == 0` and `CTRL[1] (scene_owner) == 0`, streams baked 32-bit raster records from `FEED_BASE` in 16 B reads when `rf_free >= 4`, supporting `OP_END_FRAME` (`pause`, `step`, `next_anim`, `restart`) and `OP_END_ANIM` looping.

---

## 7. Rasterizer, Pixel Shader & Bayer Dither (`rtl/raster/`)

- **Frame Flow (`raster_top.sv`)**: Waits for `run && swap_ack`, clears active back-buffer rows (`FB0`/`FB1` 160 B/row, `Z8` 320 B/row) if enabled in `CTRL`, consumes `OP_TRI` records from the raster FIFO until `OP_END_FRAME`, asserts `frame_done` (triggering vsync swap in `crac_core`), and waits for `swap_ack`.
- **Triangle Setup (`raster_top.sv` + `raster_div.sv`)**: Computes signed `area2`, culls back faces (`area2 < 0` with `cull_back=1`) or swaps `v1/v2` for two-sided triangles, clamps screen bounding box to `320×240`, evaluates top-left fill-rule edge biases (`0` if `dy < 0 || (dy == 0 && dx > 0)`, else `-1`), and divides Z/I gradients via `raster_div` (`FB = 12` fractional bits).
- **Span Walker & Dither**: Walks rows `ymin..ymax` at 1 px/clk, collecting up to 16 covered pixels per span. Color index is quantized to `L = 2^(ramp_log2 + 1)` levels with optional 4×4 Bayer ordered dither (`bayer4[y&3][x&3] * 16 + 8` vs `128`) added to `I8 * (L - 1)` before adding `pal_base`.
- **Span Memory Ops**: Issues `Z` read (`z_test`) -> pass mask -> color read-modify-write prep (skipped when a solid span aligns to byte boundaries) -> `Z` write (`z_write`) -> color write.
- **Pixel Shader (`shader_core.sv`)**: Scalar 8-bit ISA (1 instr/clk, up to `SHADER_LEN <= 32`) running across each 16-pixel span in parallel with span Z reads. Registers `r0..r3`, 1-bit `mask`, and inputs `shade`, `x`, `y`, `z8`, `tri_id`, `frame` (`u`/`v`/`texel` tied to `0` in Stage A).

---

## 8. Display Scanout, Palette & VGA (`rtl/display/`)

- **`scanout_dma.sv` (`P0`)**: Restarts on `vsync_evt` (`frame_evt`), latches `front_base`, and fetches 480 VGA lines (`row = line[8:1]`, 160 B/row at 256 B stride) whenever `fifo_level + inflight <= wm` and `64 - level - inflight >= n` (`n = min(chunk, row_left)`).
- **`vga_timing.sv`**: Standard 640×480@60 Hz raster counters (`800 × 525` total: H active `640`, FP `16`, sync `96` neg, BP `48`; V active `480`, FP `10`, sync `2` neg, BP `33`).
- **`pix_out.sv` + `palette.sv`**: Pops 1 byte every 4 VGA clocks (2× horizontal upscale, even `x` in low nibble `[3:0]`, odd `x` in `[7:4]`), tracks underrun debt so late bytes stay aligned, supports `CTRL.test_pattern` hardware color bars + checkerboard, maps 4-bit index through the 16×6-bit RGB222 palette, and registers `hs_n`, `vs_n`, `de`, `rgb[5:0]`.

---

## 9. SNES Gamepad & CSR Map

### `snes_pad.sv`
Polls every `50,000` core cycles (`1 ms` at 50 MHz) with `HALF = 150` (`3 us`). Outputs active-high `btn[11:0] = {R, L, X, A, Right, Left, Down, Up, Start, Select, Y, B}` and `present = &raw[15:12]`.

### Host Masters & CSR Map (`0x000..0x224`)
- **ASIC Host (`spi_csr.sv`)**: Mode-0 SPI slave (`SCK <= f_core / 8`). Write = 6 bytes; read = 2 header bytes then `0x00` wait bytes, `0xA5` marker, and 4-byte `rdata`.
- **FPGA Host (`uart_csr_bridge.sv`)**: 1 Mbaud 8N1 binary bridge (`'W' a0 a1 d0..d3 -> 'K'`, `'R' a0 a1 -> d0..d3`).

| Offset | Name | Access | Description |
|---|---|---|---|
| `0x000` | `ID` | RO | `0x4352_4143` (`"CRAC"`) |
| `0x004` | `VERSION` | RO | `0x0002_0000` |
| `0x008` | `CTRL` | RW | `[0] run`, `[1] scene_owner`, `[2] scanout_en`, `[3] test_pattern`, `[4] clear_color_en`, `[5] clear_z_en`, `[6] feed_pause`, `[7] step` (W1P), `[8] next_anim` (W1P), `[9] feed_restart` (W1P), `[10] geom_en`, `[15:12] clear_color`, `[23:16] clear_z` |
| `0x00C` | `STATUS` | RO | `[0] mem_ready`, `[1] raster_busy`, `[2] front`, `[3] swap_pending`, `[4] underrun_sticky`, `[5] rfifo_full`, `[6] flash_qe`, `[7] boot_done`, `[8] geom_busy` |
| `0x010` / `0x014` | `IRQ_STATUS` / `IRQ_EN` | RW1C / RW | `[0] vsync`, `[1] frame_done`, `[2] underrun` |
| `0x018`..`0x024` | `FRAME_COUNT`, `VSYNC_COUNT`, `UNDERRUN_COUNT`, `RASTER_CYCLES` | RO | Performance & frame counters |
| `0x030`..`0x038` | `ID_FLASH`, `ID_RAM`, `FLASH_SR` | RO | Power-up JEDEC (`EF4018`), PSRAM MFID/KGD (`0D5D`), flash `SR2/SR1` |
| `0x040`..`0x050` | `SCK_DIV`, `SAMPLE_DLY`, `BURST_CAP`, `SCANOUT_CFG`, `CS_GAP` | RW | QPI timing, `{cap_eff, burst_cap}`, `{scan_wm, scan_chunk}`, inter-CS gap |
| `0x060`..`0x070` | `FB0_BASE`, `FB1_BASE`, `Z_BASE`, `FEED_BASE`, `FEED_CFG` | RW | Memory base addresses (`FEED_CFG[0]` disables quad flash read) |
| `0x080`..`0x08C` | `PORT3_ADDR`, `PORT3_WDATA`, `PORT3_RDATA`, `PORT3_CTRL` | RW | 16 B write-combining host memory port (`PORT3_CTRL[0]` flush) |
| `0x0A0` | `RASTER_PUSH` | WO | Direct push to 8-word raster FIFO when `CTRL.scene_owner=1` |
| `0x0C0`..`0x0FC` | `PALETTE0..15` | WO | 16×6-bit RGB222 LUT entries |
| `0x100`..`0x110` | `RAW_CTRL`, `RAW_OP`, `RAW_ADDR`, `RAW_TX`, `RAW_RX` | RW | Raw 1-bit/4-bit QSPI descriptor engine |
| `0x140`..`0x160` | `SHADER_PROG0..7`, `SHADER_LEN` | RW | 32-byte shader program + active length (`0..32`) |
| `0x200` | `GEOM_CTRL` | RW | `[0] spin_en`, `[1] pad_en` |
| `0x204`..`0x214` | `MODEL_BASE`, `NTRI`, `DIST`, `POSE`, `SPIN` | RW | Geometry buffer base, triangle count, Q8.8 dist, `{al, ay, ax}` pose & spin |
| `0x218`..`0x224` | `PAD`, `GEOM_STAT`, `GEOM_CYCLES`, `BOOT_STATUS` | RO | Gamepad state, `{rejected, emitted}`, geometry clocks, `{err[3:0], 3'b0, done}` |
| `0x300`..`0x318` | `SOAK_*` (FPGA only) | RW / RO | `prbs_soak` control, base, size, burst, passes, errors, first bad address |

---

## 10. Basys 3 Wrappers (`fpga/basys3/`)

- **`top_gpu.sv`** (constraints: `constraints/basys3.xdc`): Full Stage A GPU (`crac_top`) + `clocks` MMCM + QSPI Pmod on `JB` + 1 Mbaud USB-UART (`id_banner` + `uart_csr_bridge`) + `btn_to_snes` virtual gamepad (`btnU/D/L/R`, `sw[3:1]`) + `prbs_soak` on `P4`. `sw[0]` forces color bars; `btnC` resets.
- **`top_raster.sv`** (constraints: `constraints/basys3_raster.xdc`): Standalone `raster_top` + `display_top` + `psram_ctrl` driven by `scene_rom.sv` (8 baked scenes selectable via `sw[2:0]`), `sw[3]` color bars, `sw[4]` SCK 25/12.5 MHz, `sw[8:5]` `sample_dly` override.
- **`crac_fpga_top.sv`** / **`crac_m1_1_top.sv`**: Legacy bring-up tops (`crac_fpga_top` wires an external SNES pad on `JB` and QSPI Pmod on `JA`; `crac_m1_1_top` displays a BRAM `mem_rom` framebuffer).
