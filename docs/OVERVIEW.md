# CRAC Stage B Architecture Overview

CRAC is a self-contained 3D triangle-rasterizer GPU (SystemVerilog, TSMC 180 nm ASIC target + Digilent Basys 3 FPGA prototype) with no CPU. At power-up, a hardware boot FSM loads a scene image from QSPI flash into QSPI PSRAM; a geometry engine and multi-object walker transform, light, and project triangles into screen-space records; a fixed-function rasterizer with 4 bpp texture cache and programmable pixel shader renders into a double-buffered 320×240 4 bpp framebuffer; and VGA scanout doubles it to 640×480@60.

## Block Diagram

```
crac_chip_core (ASIC) / top_gpu (Basys 3 FPGA)
 └─ crac_top
     ├─ boot_fsm ── CSR master 0 + P2 until boot_done (flash v1/v2 image loader)
     ├─ host (spi_csr / uart_csr_bridge) ── CSR master 1 ──► csr_arb ──► crac_csr + 0x200..0x26C
     ├─ snes_pad ── 12-bit buttons + presence ──► geom_engine
     └─ crac_core
         ├─ psram_ctrl (P0 scanout > P1..P4 round-robin, per-port splitter, qpi_phy, mem_init)
         ├─ display_top (scanout_dma @ clk_core -> 64 B async_fifo -> pix_out + palette @ clk_pix)
         ├─ obj_reg_block + obj_walker (<=16 objects on P2) ──► geom_engine ──┐
         ├─ tri_feeder (baked record streamer on P2) ─────────────────────────┼─► 8x32b sync_fifo
         ├─ RASTER_PUSH CSR (when CTRL.scene_owner = 1) ──────────────────────┘       │
         └─ raster_top (Z/I/U/V planes, Bayer dither, shader_core) ◄──────────────────┘
             └─ tex_fetch (1-byte last-read 4 bpp cache on P4)
```

## Clock Domains & CDC

| Domain | Frequency | Logic |
|---|---|---|
| `clk_core` | 50.000 MHz | `psram_ctrl`, `qpi_phy`, `boot_fsm`, `obj_walker`, `geom_engine`, `tri_feeder`, `raster_top`, `tex_fetch`, `scanout_dma`, CSRs |
| `clk_pix` | 25.157 MHz (25.175 nom.) | `vga_timing` (800×525 total, 640×480 active @ 60 Hz), `pix_out` |

Cross-domain crossings in `rtl/display/display_top.sv`:
- **Scanout FIFO (`async_fifo`)**: 64×8-bit dual-clock FWFT FIFO with Gray-coded pointers; `wr_level` uses the 2-flop synchronized read pointer so `DEPTH - wr_level` is a safe upper bound.
- **Frame & underrun events (`pulse_sync`)**: single-cycle `clk_pix` pulses (`vs_start`, underrun) crossed into `clk_core` via toggle synchronizers.
- **Control & palette**: `scan_en` and `test_pattern` cross via `sync2`; `palette` (16×6-bit RGB222 LUT) is written in `clk_core` during blanking and read combinationally in `clk_pix`.

## Unified Memory Map & PSRAM Layout

25-bit unified address space (`rtl/pkg/crac_mem_pkg.sv`):

| Base Address | Device | Capacity | Notes |
|---|---|---|---|
| `0x000_0000` | W25Q128 QSPI Flash (CS0) | 16 MiB | Read-only via memory ports (`EBh` quad / `0Bh` 1-bit); write via `RAW_CTRL` |
| `0x100_0000` | APS6404L PSRAM A (CS1) | 8 MiB | Framebuffers, Z-buffer, object tables, models/bakes |
| `0x180_0000` | APS6404L PSRAM B (CS2) | 8 MiB | 256×256 4 bpp textures (32 KiB each) |

PSRAM sub-allocations (`RAM A` / `RAM B`):

| Region | Address | Stride / Size | Format |
|---|---|---|---|
| `FB0_DEFAULT` | `0x100_0000` (`0x00000`) | 256 B/row (160 B used), 64 KiB slot | 320×240 4 bpp color (even `x` in low nibble `[3:0]`) |
| `FB1_DEFAULT` | `0x101_0000` (`0x10000`) | 256 B/row (160 B used), 64 KiB slot | Double-buffered color framebuffer |
| `Z_DEFAULT` | `0x102_0000` (`0x20000`) | 512 B/row (320 B used), 128 KiB slot | 320×240 8-bit Z-buffer |
| `TABLE0_DEFAULT` | `0x103_E000` (`0x3E000`) | 512 B (16 × 32 B) | Double-buffered Stage B object table slot 0 |
| `TABLE1_DEFAULT` | `0x103_E200` (`0x3E200`) | 512 B (16 × 32 B) | Double-buffered Stage B object table slot 1 |
| `TRI_DEFAULT` | `0x104_0000+` (`0x40000+`) | up to 240 KiB (`0x3C000`) | 32 B untextured / 48 B textured triangles or baked records |
| `TEX_DEFAULT` | `0x180_0000+` | 128 B/row, 32 KiB/texture | 256×256 4 bpp textures (even `u` in `[3:0]`); base = `0x180_0000 + (tex_base_u16 << 7)` |

## 5-Port PSRAM Controller & QPI PHY

- **Arbiter (`psram_ctrl`)**: Port 0 (`scanout_dma`) holds strict top priority; Ports 1..4 (`raster_top`, `boot_fsm`/`obj_walker`/`geom_engine`/`tri_feeder`, `port3_wc`, `tex_fetch`/spare) arbitrate round-robin per sub-burst.
- **Burst splitter (`mem_port_split`)**: Splits <=256 B client requests into `<= cap_eff` sub-bursts that never cross a 1 KiB PSRAM page boundary. At 50 MHz `clk_core` and 25/12.5 MHz SCK, `cap_eff` defaults to 32 B to satisfy `tCEM <= 8 us`.
- **QPI PHY (`qpi_phy`)**: Mode-0 QSPI/QPI engine (`EBh` read with 6 dummy cycles, `38h` QPI write). Generates `SCK = clk_core / (2 * max(sck_div, 1))`, so `SCK_DIV = 0` is clamped to `1` (**25 MHz SCK ceiling** at 50 MHz `clk_core` on Basys 3). Dual-edge input capture selects posedge/negedge tap `sample_dly` (0..15) and enforces `CS#` high >= `cs_gap + 1` core clocks.
- **Power-up (`mem_init`)**: Waits >=150 us (`T_PU_US=160`), resets flash (`66h`/`99h` + >=30 us), reads flash JEDEC/SR1/SR2, resets and reads IDs from RAM A/B (`9Fh`), switches both PSRAMs to QPI (`35h`), and asserts `mem_ready`.
- **Host port (`port3_wc`)**: Buffers up to 16 contiguous bytes from `PORT3_WDATA` into a single burst write; flushes on non-contiguous address, buffer full, `PORT3_CTRL.flush`, or before `PORT3_RDATA` reads.

## Boot FSM (v1 & v2)

`rtl/boot/boot_fsm.sv` owns P2 and CSR master 0 until `boot_done`:
1. Reads the 64 B header at flash `0x00`: checks `"CRAC"` magic (`err=1`), version `1` or `2` (`err=2`), payload `<= 0x3C000` (`err=3`), and `ntri <= 4095` (v1) or `1 <= obj_count <= 16` (v2) (`err=4`).
2. Loads the 16×6-bit palette (`0x0C0..0x0FC`) and up to 32-byte shader (`0x140..0x160`).
3. For **v2** images: copies the 512 B object table from flash `0x40` to `TABLE0_DEFAULT` (`0x103_E000`), copies model payloads from `0x240` to `0x104_0000`, copies `ntex × 32 KiB` textures to `TEX_DEFAULT` (`0x180_0000`), and enables `TABLE_BASE0` + `OBJ_CTRL` (`walker_en=1, obj_block_en=1`).
4. For **v1** images: copies payload from `0x40` to `0x104_0000` and programs `NTRI`/`DIST` (geometry) or starts `tri_feeder`.
5. Sets `CTRL = 0x00FF_0435` (or `0x00FF_003C` color bars on header error) and raises `boot_done`.

## Geometry Engine, Object Block & Object Walker

- **`obj_reg_block` (`rtl/geom/obj_reg_block.sv`)**: Stores an 8×32-bit object entry (`0x240..0x25C`). When `walker_en = 0`, shadow registers latch into active registers on vsync. When `walker_en = 1`, `obj_walker` streams active entries directly.
- **`obj_walker` (`rtl/geom/obj_walker.sv`)**: Reads up to 16 32 B entries from `TABLE_BASE0` or `TABLE_BASE1` (selected by vsync-latched `TABLE_SEL`), skips entries with `!visible || ntri == 0`, hands P2 to `geom_engine` per object, drains the raster FIFO between objects, and pushes one `OP_END_FRAME` at frame end.
- **`geom_engine` (`rtl/geom/geom_engine.sv`)**: Updates pose from `SPIN` and `snes_pad`, builds `M = Rx(ax)Ry(ay)` using the 65-entry quarter-wave `sin_rom` (Q1.14), reads 32 B untextured or 48 B UV textured model triangles, applies directional Gouraud lighting (`ambient 0.18 + 0.82 * max(N·L, 0)`), applies per-object `scale` (Q8.8) and `(pos_x, pos_y, pos_z)` translation, rejects near-plane triangles (`tz < 256`), projects `sx = 2560 + tdiv(tx*4160, tz)` / `sy = 1920 - tdiv(ty*4160, tz)` (`s11.4`), and emits 7-word (`has_uv=0`) or 10-word (`has_uv=1`) records.

## Rasterizer, 4 bpp Texel Cache & Pixel Shader

- **`raster_top` (`rtl/raster/raster_top.sv`)**: Clears color/Z when enabled, reads 7-word or 10-word records from the 8-deep raster FIFO, swaps `v1/v2` when `!cull_back` and `area2 < 0`, sets up edge equations (top-left tie-breaker bias) and Z/I/U/V attribute planes (`FB=12` fractional bits) using a shared 18×18 multiplier and `raster_div`, applies 4×4 Bayer dithering, walks up to 16 covered pixels per span, and performs `Z read -> pass mask -> color read (only if holes or partial byte) -> Z write -> color write`.
- **`tex_fetch` (`rtl/raster/tex_fetch.sv`)**: Services `raster_top` per passing pixel on arbiter port P4 (`TEX_EN=1, UV_EN=1`). Maps `(tex_base, u[7:0], v[7:0])` to `tex_base + {10'd0, v, u[7:1]}` (even `u` in low nibble `[3:0]`, odd `u` in high nibble `[7:4]`), holding a **1-byte last-read cache** invalidated on `frame_clear` (eliminating redundant PSRAM fetches for adjacent pixel pairs sharing a byte).
- **`shader_core` (`rtl/raster/shader_core.sv`)**: Scalar 4-register (`r0..r3`, 8-bit) + 1-bit `mask` processor executing up to 32 instructions per pixel with inputs `shade`, `x`, `y`, `z8`, `u`, `v`, `texel`, `tri_id`, and `frame`.

## Display Scanout, Palette & SNES Gamepad

- **`scanout_dma` + `pix_out` + `palette`**: `scanout_dma` reads each 320×240 row twice (160 B/row at 256 B stride) into `async_fifo`; `pix_out` doubles each pixel horizontally (`even x` in low nibble `[3:0]`), looks up the 16×6-bit RGB222 `palette`, and drives `640×480@60` VGA (`hs_n`, `vs_n`, `rgb[5:0]`).
- **`snes_pad` (`rtl/pad/snes_pad.sv`)**: Polls serial pad every 1 ms (`50,000` cycles) at 3 us half-period (`150` cycles); checks upper 4 serial bits high to detect pad presence.

## Full Stage A + Stage B CSR Map

| Offset | Name | Access | Description |
|---|---|---|---|
| `0x000` | `ID` | RO | `0x43524143` (`"CRAC"`) |
| `0x004` | `VERSION` | RO | `0x00020000` |
| `0x008` | `CTRL` | RW | `[0] run`, `[1] scene_owner` (1=`RASTER_PUSH`), `[2] scanout_en`, `[3] test_pattern`, `[4] clear_color_en`, `[5] clear_z_en`, `[6] feed_pause`, `[7..9] W1P step/next_anim/feed_restart`, `[10] geom_en`, `[15:12] clear_color`, `[23:16] clear_z` |
| `0x00C` | `STATUS` | RO | `[0] mem_ready`, `[1] raster_busy`, `[2] front_buf`, `[3] swap_pending`, `[4] underrun_sticky`, `[5] rfifo_full`, `[6] flash_qe`, `[7] boot_done`, `[8] geom_or_walker_busy` |
| `0x010` / `0x014` | `IRQ_STATUS` / `IRQ_EN` | W1C / RW | `[0] vsync`, `[1] frame_done`, `[2] underrun` |
| `0x018`..`0x024` | `FRAME_COUNT`..`RASTER_CYCLES` | RO | `0x018 FRAME_COUNT`, `0x01C VSYNC_COUNT`, `0x020 UNDERRUN_COUNT`, `0x024 RASTER_CYCLES` |
| `0x030`..`0x038` | `ID_FLASH`..`FLASH_SR` | RO | `0x030` flash JEDEC, `0x034 {ram_b_id, ram_a_id}`, `0x038 {sr2, sr1}` |
| `0x040`..`0x050` | PHY / Arbiter cfg | RW | `0x040 SCK_DIV`, `0x044 SAMPLE_DLY`, `0x048 BURST_CAP` (`[15:8] RO cap_eff`), `0x04C SCANOUT_CFG`, `0x050 CS_GAP` |
| `0x060`..`0x070` | Memory bases | RW | `0x060 FB0_BASE`, `0x064 FB1_BASE`, `0x068 Z_BASE`, `0x06C FEED_BASE`, `0x070 FEED_CFG` |
| `0x080`..`0x08C` | Port 3 | RW | `0x080 PORT3_ADDR`, `0x084 PORT3_WDATA`, `0x088 PORT3_RDATA`, `0x08C PORT3_CTRL` (`[0] flush`, `[1] RO busy`) |
| `0x0A0` | `RASTER_PUSH` | WO | Direct 32-bit push into raster FIFO (stalls `gnt` when full) |
| `0x0C0`..`0x0FC` | `PALETTE0..15` | WO | 16 entries, RGB222 in `[5:0]` |
| `0x100`..`0x110` | `RAW_*` | RW | `0x100 RAW_CTRL` (`[0] go`, `[1] RO busy`), `0x104 RAW_OP`, `0x108 RAW_ADDR`, `0x10C RAW_TX`, `0x110 RAW_RX` |
| `0x140`..`0x160` | `SHADER_PROG0..7` / `SHADER_LEN` | RW | 32-byte shader program (LE) and length (`0..32`) |
| `0x200`..`0x224` | Geometry & Boot | RW/RO | `0x200 GEOM_CTRL`, `0x204 MODEL_BASE`, `0x208 NTRI`, `0x20C DIST`, `0x210 POSE`, `0x214 SPIN`, `0x218 PAD` (RO), `0x21C GEOM_STAT` (RO), `0x220 GEOM_CYCLES` (RO), `0x224 BOOT_STATUS` (RO) |
| `0x240`..`0x25C` | `OBJ_W0..W7` | RW | Shadow 32 B object table entry (`model_base`, `ntri/flags/pal_offset`, `pos_xy`, `scale/pos_z`, `angles/sp_ax`, `tex_base_u16/sp_yz`, `shader_sel`) |
| `0x260` | `OBJ_CTRL` | RW/RO | `[4:0] obj_count` (0..16), `[8] table_sel_next`, `[9] table_sel_cur` (RO), `[10] obj_block_en`, `[11] walker_en` |
| `0x264`..`0x26C` | Table & Texture | RW/RO | `0x264 TABLE_BASE0`, `0x268 TABLE_BASE1`, `0x26C TEX_BASE` (RO active texture PSRAM address) |
| `0x300`..`0x318` | FPGA Soak (external) | RW/RO | `0x300 SOAK_CTRL`, `0x304 SOAK_BASE`, `0x308 SOAK_SIZE`, `0x30C SOAK_BURST`, `0x310 SOAK_PASSES` (RO), `0x314 SOAK_ERRORS` (RO), `0x318 SOAK_FIRST_ERR` (RO) |

## Basys 3 FPGA Wrappers

- **`top_gpu` (`fpga/basys3/top_gpu.sv`)**: Full Stage B GPU on Basys 3 (`xc7a35tcpg236-1`) with Tiny Tapeout QSPI Pmod on `JB`, 1 Mbaud USB-UART (`uart_csr_bridge` + `id_banner`), `prbs_soak` on P4 (`0x300..0x318`), and `btn_to_snes` mapping `btnU/D/L/R` + `sw[3:1]` onto the `snes_pad` serial bus.
- **`top_raster` (`fpga/basys3/top_raster.sv`)**: Standalone rasterizer + PSRAM wrapper playing 8 built-in `scene_rom` test scenes via `sw[2:0]`.
