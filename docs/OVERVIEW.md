# CRAC GPU Architecture Overview (`visual-quality` Experimental Branch)

CRAC is a self-contained fixed-function 3D triangle-rasterizer GPU chip (no CPU) targeting TSMC 180 nm (ASIC) and Digilent Basys 3 (`xc7a35tcpg236-1`) + Tiny Tapeout QSPI Pmod (W25Q128 flash + 2x APS6404L PSRAM).

The `visual-quality` branch builds on the full multi-object / 4 bpp textured pipeline with experimental image-quality controls (`RASTER_OPT`, `DISP_OPT`, `PALETTE_LO0`, 12-bit RGB444 palette support, and 4/8/16 hue-shifting ramps). All new controls reset to `0`, keeping default behavior bit-exact with the base design.

---

## 1. Top-Level Block Diagram

```
                  +--------------------------------------------------+
  SPI (ASIC)  --> | csr_arb (m0=boot_fsm > m1=host) -> crac_csr      |
  UART (FPGA)     +--------------------------------------------------+
                         | CTRL, palette, shader, RASTER_OPT, DISP_OPT
                         v
  +----------+    +--------------+    +------------+    +------------+
  | boot_fsm |    | obj_walker   |    | geom_engine|    | tri_feeder |
  | (P2 boot)|    | (P2 table)   |    | (P2 mesh)  |    | (P2 bake)  |
  +----------+    +--------------+    +------------+    +------------+
                         |                   |                 |
                         +-------------------+--------+--------+
                                                      v (32-bit records)
                                              +--------------+
                                              | sync_fifo(8) |
                                              +--------------+
                                                      |
  +---------------------------------------------------+
  v
+------------+   tex_req   +------------+ (P4)   +-------------------------+
| raster_top | ----------> | tex_fetch  | -----> | psram_ctrl (5-port arb) |
| (P1, Z+FB) |             | (1B cache) |        |  P0: scanout_dma        |
+------------+             +------------+        |  P1: raster_top         |
                                                 |  P2: boot/walker/geom   |
  +----------------------------------------------+  P3: port3_wc (16B WC)  |
  | (P0, clk_core)                               |  P4: tex_fetch / soak   |
  v                                              +-------------------------+
+-------------+   64x8 async_fifo   +---------+            | QSPI / QPI
| scanout_dma | ------------------> | pix_out | ---> VGA 640x480@60
+-------------+     (CDC)           | palette |      (RGB222 ASIC / RGB444 FPGA)
                                    +---------+
```

## 2. Clock Domains & CDC Boundaries

| Domain | Frequency | Logic |
|---|---|---|
| `clk_core` | 50.000 MHz | CSRs, `psram_ctrl`, `qpi_phy`, `boot_fsm`, `obj_walker`, `geom_engine`, `tri_feeder`, `raster_top`, `tex_fetch`, `scanout_dma`, `snes_pad` |
| `clk_pix` | 25.157 MHz (Basys 3 MMCM `1000 / 39.75`, VGA nominal 25.175 MHz) | `vga_timing`, `pix_out`, FIFO read side |

CDC crossings in `display_top.sv`:
1. **Pixel stream (`clk_core` -> `clk_pix`)**: `async_fifo` (`64 x 8` bit, Gray-coded pointers, FWFT). `scanout_dma` uses the conservative write-side `wr_level` so overflow is impossible.
2. **Events (`clk_pix` -> `clk_core`)**: `pulse_sync` toggle synchronizers for `vsync_evt` (frame start, buffer swap) and `underrun_evt`.
3. **Controls (`clk_core` -> `clk_pix`)**: 2-flop `sync2` for `scan_en`, `test_pattern`, `scanline_en`, and `soft_h_en`; `palette` writes are quasi-static (host updates at vsync, read combinationally in `clk_pix`).

---

## 3. Unified 25-Bit Memory Map & PSRAM Layout

Address bit `[24]` selects flash (`0`) vs PSRAM (`1`); bit `[23]` selects PSRAM A (`0`, CS1) vs PSRAM B (`1`, CS2):

| Unified Address | Device | Contents |
|---|---|---|
| `0x000_0000` .. `0x0FF_FFFF` | W25Q128 Flash (`CS0`, 16 MB, RO on ports) | Boot image (v1 or v2) at offset `0x0` |
| `0x100_0000` .. `0x100_FFFF` | APS6404L RAM A (`CS1`) | `FB0_DEFAULT`: 320x240 4 bpp (256 B/row stride, 160 B used) |
| `0x101_0000` .. `0x101_FFFF` | APS6404L RAM A (`CS1`) | `FB1_DEFAULT`: 320x240 4 bpp (double-buffered front/back) |
| `0x102_0000` .. `0x103_DFFF` | APS6404L RAM A (`CS1`) | `Z_DEFAULT`: 320x240 8 bpp Z-buffer (512 B/row stride, 320 B used) |
| `0x103_E000` .. `0x103_E1FF` | APS6404L RAM A (`CS1`) | `TABLE0_DEFAULT`: 512 B double-buffered object table 0 (16 x 32 B) |
| `0x103_E200` .. `0x103_E3FF` | APS6404L RAM A (`CS1`) | `TABLE1_DEFAULT`: 512 B double-buffered object table 1 (16 x 32 B) |
| `0x104_0000` .. `0x107_BFFF` | APS6404L RAM A (`CS1`) | `TRI_DEFAULT` / `MODEL_DEFAULT`: 32 B untextured / 48 B textured triangles or baked words |
| `0x180_0000` .. `0x1FF_FFFF` | APS6404L RAM B (`CS2`, 8 MB) | `TEX_DEFAULT`: 256x256 4 bpp textures (128 B/row, 32 KiB each) |

### PSRAM Controller (`psram_ctrl`, `mem_port_split`, `mem_init`, `qpi_phy`)
- `mem_init` waits >= 150 us after reset, resets/reads JEDEC + SR1/SR2 from flash (`66h`, `99h`, `9Fh`, `05h`, `35h`), resets/probes RAM A/B (`66h`, `99h`, `9Fh`), and switches both PSRAMs to QPI (`35h`) before asserting `mem_ready`.
- `mem_port_split` splits requests up to 256 B into `tCEM`-safe (`cap_eff`, 32 B at 25/12.5 MHz SCK) and 1 KiB page-safe sub-bursts.
- Arbiter gives **P0 (`scanout_dma`) strict top priority** and serves **P1..P4 round-robin** per sub-burst.
- `qpi_phy` runs SPI mode 0 at `SCK = clk_core / (2 * sck_div)` with dual-edge input capture indexed by `sample_dly` (`0..15` half-core-cycles).

---

## 4. Geometry, Object Table, and Rasterizer Pipeline

### 4.1 Boot FSM (`boot_fsm`)
Supports v1 (single model or baked records) and v2 (up to 16 object table entries + up to 255 x 32 KiB textures) images at flash offset `0x0`, copying header palette/shader to CSRs and table/models/textures to PSRAM before asserting `boot_done`. On invalid magic/version/bounds, `boot_fsm` sets `CTRL.test_pattern` (color bars) and records `BOOT_STATUS.err`.

### 4.2 Object Table & Walker (`obj_reg_block`, `obj_walker`, `geom_engine`)
- `obj_reg_block` holds an 8-word (32 B) shadow bank (`CSR_OBJ_W0..W7`, `0x240..0x25C`) and an active bank. When `!walker_en`, shadow latches into active on vsync; when `walker_en` (`OBJ_CTRL[11]`), `obj_walker` streams entries directly from `TABLE_BASE0` or `TABLE_BASE1` (`table_sel_cur`, flipped at vsync).
- Between objects, `obj_walker` waits for the raster FIFO and `raster_top` to drain so `obj_tex_base` updates cleanly per object, then hands P2 to `geom_engine` and emits one `OP_END_FRAME` at the end of the scene.
- `geom_engine` maintains pose (`ax, ay, al`), applies `snes_pad` and auto-spin (`spin_tick`), computes `Rx(ax)*Ry(ay)` from the 65-entry Q1.14 `sin_rom`, scales by Q8.8 `obj_scale`, translates by `obj_pos` + `cam_dist`, projects (`4160 / tz`, focal 260 px, s11.4 screen coords), computes Gouraud intensity (`46 + max(dot,0)*209>>14`), and emits 7-word (untextured) or 10-word (UV) records.

### 4.3 Rasterizer, Shader, and 4 bpp Texture Cache (`raster_top`, `shader_core`, `tex_fetch`)
- `raster_top` clears color/Z rows, solves 12-bit fractional Z/I/U/V planes with `raster_div`, walks 16-pixel spans using top-left edge rules, and issues minimal Z-read / color-RMW / Z-write / color-write bursts.
- `shader_core` executes up to 32 instructions (`SHADER_PROG0..7`, `SHADER_LEN`) at 1 instruction/clock per covered pixel (`shade`, `x`, `y`, `z8`, `tri_id`, `frame`, `u`, `v`, `texel`).
- For textured spans (`UV_EN && TEX_EN && uv_on && shade_en`), `raster_top` runs `tex_fetch` on P4 only for pixels passing Z-test. `tex_fetch` maps `(tex_base, u, v)` to `tex_base + {v, u[7:1]}` (even `u` in low nibble) and caches the last 1-byte read, invalidating on `frame_clear`.

---

## 5. Visual-Quality Extensions (Experimental)

1. **4 / 8 / 16 Hue-Shifting Ramps (`ramp_log2`)**:
   `raster_top` maps `i8p` onto `2^(ramp_log2 + 1)` levels (`4`, `8`, or `16` shades per ramp). Multi-hue 8-shade (`cool_warm_8`) and 16-shade (`sunset_16`, `ocean_16`, `studio_16`) palettes trade multiple color ramps for smooth single-material shading without dithering noise.
2. **2x2 Bayer Ordered Dither (`CSR_RASTER_OPT[0]`, `0x164`)**:
   Selects a lighter 2x2 Bayer matrix (`{0, 2, 3, 1}` scaled by 64 + 32) instead of the default 4x4 Bayer matrix (`0..15` * 16 + 8), reducing coarse 4x4 stipple patterns.
3. **Ordered Sub-Texel Texture Jitter (`CSR_RASTER_OPT[1]`, `0x164`)**:
   Before truncating `u16/v16` (`Q8.8`) to integer `u8/v8` texel coordinates, `raster_top` adds an ordered 4x4 Bayer sub-texel offset in `[-0.5, +0.4375]` texel (`(bayer * 16 + 8) - 128`) with uncorrelated `(y, x)` and `(y^2, x^1)` phases. This softens nearest-neighbor texel edges with **0 extra PSRAM reads** and **0 extra `tex_fetch` latency**.
4. **Parameterized RGB444 Palette (`PAL_RGB_BITS = 6 | 12`, `CSR_PALETTE_LO0 0x180..0x1BC`)**:
   - `palette.sv` and `pix_out.sv` parameterize output color depth via `PAL_RGB_BITS`:
     - **FPGA (`top_gpu`, `top_raster`)**: `PAL_RGB_BITS = 12` (drives all 12 Basys 3 VGA DAC bits `{R[3:0], G[3:0], B[3:0]}`). `PALETTE0..15` (`0x0C0..0x0FC`) holds the high 2 bits per channel `{R3,R2,G3,G2,B3,B2}`; `PALETTE_LO0..15` (`0x180..0x1BC`) holds the low 2 bits `{R1,R0,G1,G0,B1,B0}`.
     - **ASIC (`chip.sv`, `crac_chip_core.sv`)**: remains at `PAL_RGB_BITS = 6` (RGB222) and ignores `PALETTE_LO0`.
   - Writing `PALETTE0 + 4*i` clears `pal_lo[i]` to `0` so legacy 6-bit RGB222 palette uploads expand cleanly (`pal6_to_12`) without stale low bits.
5. **Display Post-Processing (`CSR_DISP_OPT 0x168`)** (`PAL_RGB_BITS == 12`):
   - `DISP_OPT[0]` (`scanline_en`): scales odd VGA lines (`vc1[0] == 1`) by `5/8` (`62.5%`, shift-and-add `(c + (c << 2)) >> 3`) in 12-bit mode (or blanks odd lines in 6-bit mode).
   - `DISP_OPT[1]` (`soft_h_en`): on odd VGA X pixels (`hc1_b0 == 1`, non-test-pattern), averages the current palette RGB444 value with the right source pixel (`(cur + next) >> 1`, clamped at `x == 319`), softening 2x horizontal nearest-neighbor edges at zero memory cost.

---

## 6. CSR Register Map Summary

| Address | Name | Description |
|---|---|---|
| `0x000` / `0x004` | `ID` / `VERSION` | `"CRAC"` (`0x43524143`) / `0x00020000` |
| `0x008` / `0x00C` | `CTRL` / `STATUS` | `[0] run, [1] scene_owner, [2] scanout_en, [3] test_pattern, [4] clear_c, [5] clear_z, [6..9] feeder, [10] geom_en, [15:12] clear_col, [23:16] clear_z` |
| `0x010`..`0x024` | `IRQ_*`, counters | `IRQ_STATUS`, `IRQ_EN`, `FRAME_COUNT`, `VSYNC_COUNT`, `UNDERRUN_COUNT`, `RASTER_CYCLES` |
| `0x030`..`0x038` | `ID_FLASH`, `ID_RAM`, `FLASH_SR` | Boot power-up JEDEC / PSRAM IDs / flash status (RO) |
| `0x040`..`0x050` | PHY & scanout cfg | `SCK_DIV`, `SAMPLE_DLY`, `BURST_CAP`, `SCANOUT_CFG`, `CS_GAP` |
| `0x060`..`0x070` | Memory bases | `FB0_BASE`, `FB1_BASE`, `Z_BASE`, `FEED_BASE`, `FEED_CFG` |
| `0x080`..`0x08C` | Port 3 host bridge | `PORT3_ADDR`, `PORT3_WDATA`, `PORT3_RDATA`, `PORT3_CTRL` |
| `0x0A0` | `RASTER_PUSH` | Direct 32-bit raster FIFO write (`CTRL.scene_owner=1`) |
| `0x0C0`..`0x0FC` | `PALETTE0..15` | 16 x 6-bit RGB222 `{R3,R2,G3,G2,B3,B2}` (WO; clears `pal_lo[i]`) |
| `0x100`..`0x110` | `RAW_CTRL..RAW_RX` | Raw SPI/QPI PHY descriptor engine |
| `0x140`..`0x160` | `SHADER_PROG0..7`, `SHADER_LEN` | 32-byte pixel shader program + length (`0..32`) |
| `0x164` | `RASTER_OPT` | `[0]` `bayer2_en`, `[1]` `tex_jitter_en` (default `0`) |
| `0x168` | `DISP_OPT` | `[0]` `scanline_en`, `[1]` `soft_h_en` (default `0`) |
| `0x180`..`0x1BC` | `PALETTE_LO0..15` | 16 x 6-bit RGB444 low bits `{R1,R0,G1,G0,B1,B0}` (WO; `PAL_RGB_BITS=12`) |
| `0x200`..`0x224` | Geometry & boot | `GEOM_CTRL`, `MODEL_BASE`, `NTRI`, `DIST`, `POSE`, `SPIN`, `PAD`, `GEOM_STAT`, `GEOM_CYCLES`, `BOOT_STATUS` |
| `0x240`..`0x26C` | Object table & walker | `OBJ_W0..W7`, `OBJ_CTRL`, `TABLE_BASE0`, `TABLE_BASE1`, `TEX_BASE` |
| `0x300`..`0x318` | FPGA PRBS soak (P4) | `SOAK_CTRL`, `SOAK_BASE`, `SOAK_SIZE`, `SOAK_BURST`, `SOAK_PASSES`, `SOAK_ERRORS`, `SOAK_FIRST_ERR` |
