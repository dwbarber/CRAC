# CRAC ideas / TODO

Features we would like to have after Stage C. Nothing here is scheduled yet. Each item lists the goal and
the open questions to answer before any work starts.

## 1. Software interaction through an MCU

Drive CRAC from a host microcontroller instead of the UART bridge.

- **Goal:** fast enough for interactive frame rates, and portable across MCUs (STM32, RP2040, ESP32,
  AVR, ...) with no board-specific glue in the RTL.
- **Open questions:**
  - Which interface? SPI or QSPI (every MCU has it) versus an 8/16-bit parallel bus (faster, more pins).
  - How much bandwidth do we need for vertex and command uploads per frame at 60 Hz?
  - Should there be a small host library (C, no dependencies) with a per-MCU port layer of only a few functions?
  - How are interrupts and status handled: a vsync/IRQ pin, or polling?

## 2. Parallel cores (geometry and raster)

Run more than one geometry engine and raster engine at the same time.

- **Goal:** higher triangle and fill throughput without a faster clock.
- **Open questions:**
  - How should work be split: by screen tiles, by alternating triangles, or as a geometry → raster pipeline with FIFOs?
  - How do the cores share PSRAM and the framebuffer and Z-buffer? What happens to bus arbitration?
  - What do two of each cost in area (Stage C core is ~108 kGE)?

## 3. ML add-ons

Neural-network acceleration next to the graphics pipeline.

- **Goal:** small inference workloads (int8) on the chip, for example upscaling, filtering or classifying.
- **Open questions:**
  - Should this be a dedicated MAC array or a reuse of the shader/raster datapath?
  - How do weights and activations move to and from PSRAM?
  - What is the area budget relative to the graphics core?
  - The `experimental` branch has an int8 tensor MAC and a compute core. Should we start from those?

## 4. Chiplet approach: several GPU chips together

Combine several CRAC dies or packages into one larger GPU.

- **Goal:** scale performance by adding chips instead of growing one die.
- **Open questions:**
  - What is the die-to-die link (pins, width, clocking) and how much bandwidth does it need?
  - How is the work split across chips: screen regions (split-frame), alternate frames, or geometry on one chip and raster on another?
  - Is there one shared framebuffer or one per chip with a compositor?
  - How are the chips synchronized (shared vsync, frame barriers)?

## 5. A second QSPI memory for two buses

Add another QSPI chip on its own bus, so the chip has two independent memory buses.

- **Goal:** about double the memory bandwidth. Today one QSPI bus carries scanout, Z, framebuffer, textures and
  host uploads. A second bus would also make the parallel cores (item 2) and ML add-ons (item 3) worth it.
- **Starting point:** the `experimental` branch has a second PSRAM bus (`PSRAM_BUS2_EN`, `*_bus2` tops):
  +2.5 kGE and +6 pads, 1.99x concurrent bandwidth [sim].
- **Open questions:**
  - Should the second chip be PSRAM (read/write: framebuffer, Z) or flash (read-only: textures, models, weights)?
  - What goes on which bus? For example, framebuffer and Z on bus A, textures and models on bus B.
  - Can the 2 x 2 mm pad ring spare 6 more pads next to RGB444?
  - On the Basys 3, does the second chip need another Pmod or a custom board?
