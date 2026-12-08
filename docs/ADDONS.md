# CRAC Add-on Branches & Feature Breakdown

Summary of the `addon/*` branches, grouped by whether they are **purely graphical**, **supporting hardware**, or **CPU/compute** (which add significant area and on-chip SRAM).

Since `crac_top` gates every feature with individual `*_EN` parameters, any combination of graphical and supporting addons can be enabled without including `crac_croc_top` (the CPU).

## 1. Purely Graphical & Display Addons (No CPU Needed)
- **`addon/01-screendoor` (`SCREENDOOR_EN`)**: Screen-door alpha/transparency pattern in the rasterizer (`SCREENDOOR` CSR `0x16C`).
- **`addon/02-rgb444-asic` (`chip_rgb444`)**: 12-bit RGB444 ASIC output (+6 output pads vs. RGB222).
- **`addon/04-tex-cache` (`TEX_CACHE_EN`)**: 4x4 tiled texture block cache (`RASTER_OPT[2]`), cutting texel stall significantly.
- **`addon/05-psram-bus2` (`PSRAM_BUS2_EN`)**: Second independent QSPI PSRAM bus (`crac_chip_core_bus2` / `chip_rgb444_bus2`) for extra memory bandwidth.
- **`addon/06-animation` (`ANIM_EN`)**: Hardware animation controller (`anim_ctrl`) for autonomous frame-to-frame motion without a CPU.
- **`addon/07-near-clip`**: Fixed-point near-plane clipping.
- **`addon/16-mipmaps` (`MIPMAP_EN`)**: Per-triangle mipmap LOD selection (`MIP_CTRL` CSR `0x3A0`).
- **`addon/17-overlay` (`OVERLAY_EN`, `OVL_BPP=1/2`)**: 1 bpp or 2 bpp hardware overlay plane.
- **`addon/14-rt-unit` (`RT_EN`) + `addon/16b-rt-frame` (`RT_FRAME_EN`)**: Hardware ray-tracing unit with BVH2 traversal and RT framebuffer output (graphical, though larger than the rasterizer addons).

## 2. Supporting Hardware (Work With or Without a CPU)
- **`addon/03-perf-counters` (`PERF_EN`)**: Hardware performance counters (`0x1C0..0x1E4`).
- **`addon/08-cmdproc` (`CMDPROC_EN`)**: Ring-buffer command processor (can be fed from PSRAM/host without an on-chip CPU).
- **`addon/11-copy-engine` (`COPY_EN`)**: DMA / flash copy engine.

## 3. CPU & Compute Addons (High Area / On-Chip SRAM)
- **`addon/10-croc` (`crac_croc_top`)**: Croc RISC-V MCU + on-chip SRAM (the main area/SRAM consumer).
- **`addon/09-host-game`**: Host game & command stream.
- **`addon/12-compute` (`COMPUTE_EN`)**, **`addon/15-shader-mt` (`SHADER_MT_EN`)**, **`addon/13-tensor` (`TENSOR_EN`)**: Programmable shader compute mode, multi-threaded shader execution, and streaming int8 tensor MAC.
