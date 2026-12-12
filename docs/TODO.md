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
- **Possible add-ons (to plan later):**
  - MCU driver flow: load weights once, then per layer write x, start the MAC, wait for the IRQ, read y.
  - On-chip requantize + ReLU (int32 to int8), so layer outputs stay in PSRAM and skip the MCU round trip.
  - Chain MAC jobs through the command ring, so the MCU waits for one IRQ per network instead of per pass.
  - Wider input buffer (128-256 columns instead of 64) for fewer passes on long rows.
  - Small C library (`crac_ml_load()`, `crac_matvec()`) that hides the 64-column chunking.
  - Server rack (item 4): data-parallel inference, same weights broadcast to every node, different inputs.

## 4. Multi-GPU: a mini GPU server rack

Several complete CRAC nodes, each with its own PSRAM, driven by a head node (Raspberry Pi or a fast MCU)
that hands out jobs and collects the results. This is multi-GPU, not chiplets: each chip is a whole GPU.
Real chiplets (one GPU split across dies in one package) are out of scope for 180 nm and a 2 x 2 mm die.

- **Goal:** show scale-out in real hardware: job scheduling, broadcast, gathering results, and frames per
  second for 1, 2 and 4 nodes. It will not beat a PC GPU; the demo is the scaling.
- **Jobs, easiest first:** render farm (each node renders different animation frames), tiled render of one
  image, ML batch inference (needs item 3), live split-screen video (needs shared vsync, hardest).
- **Interconnect, in phases:**
  1. *Shared bus:* host SPI/QSPI (item 1) to all nodes, one chip-select per node, all CS low to broadcast a
     scene or model. Open-drain "done" IRQ line per node. Fewest parts; about 8 nodes at 10 MHz on a short backplane.
  2. *Node controllers:* each node gets its own MCU (RP2040/RP2350) next to its CRAC, and the nodes talk to
     the head over Ethernet (W5500 or similar) through a small switch. Readback stays local to each node, it
     scales past 8 nodes, and it looks like a real server.
  3. *Chip-to-chip links* (CRAC to CRAC on spare pads): new RTL and pads; only if 1 and 2 are done.
- **Physical build:** 3D-printed shelves or frame, a backplane PCB carrying the bus, IRQ, vsync and power.
- **Open questions:**
  - How many nodes can we get? Basys 3 boards are expensive; cheaper FPGA boards, or several taped-out chips?
  - Readback: the host reads PSRAM through Port 3 one word at a time; needs item 6 (burst mode).
  - Job format: a small command protocol on the head node (job id, scene, frame range, result address).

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

## 6. Burst mode for the SPI host port

Let `rtl/csr/spi_csr.sv` take one header followed by a stream of data words, instead of a 2-byte header for
every 4-byte write.

- **Goal:** cut the 1.5x wire overhead when streaming data into PSRAM through Port 3 (`PORT3_ADDR`
  auto-increments on each `PORT3_WDATA` write, `crac_csr.sv:182`), and add burst reads for readback.
- **Why:** an MCU pushing full frames. Doom from an MCU (320x200 at 4 bpp = 32,000 B per frame) is about
  26 fps at 10 MHz SCK today and about 35 fps (Doom's cap) with burst mode. It also speeds up model uploads
  and server-rack readback (item 4).
- **Open questions:**
  - Header format: a length field, or burst until chip-select goes high?
  - Burst reads have to wait on PSRAM latency: keep the 0x00-then-0xA5 ready marker, or prefetch?
  - SCK limit: the 2-flop synchronizer on the 50 MHz core clock caps SCK at about 10-12 MHz. Raising it means
    sampling on SCK itself with a CDC FIFO.

## Other ideas (high level, not decided)

- More modern-GPU features: command ring, copy/fill engine, compute mode, small CPU, text overlay.
- ML demos: tiny LLM text generator, digit classifier, blur/convolution on the framebuffer.
- Multi-chip link: start by reusing the SPI host port, later a dedicated chip-to-chip port.
- Host tools: live framebuffer viewer, hardware test server, remote debug console.
- Questions to answer first: tapeout deadline and part count, pad budget, SRAM macros, area left on the die.

## tiny-gpu-style compute (high level, not decided)

Ideas from [tiny-gpu](https://github.com/adam-maj/tiny-gpu#architecture), for after Stage C.

- **Take:**
  - SIMT model: dispatcher, thread blocks, read-only `%blockIdx` / `%blockDim` / `%threadIdx` registers.
  - One unified ISA for the pixel shader and the compute core (pixel mode + compute mode).
  - ISA reference doc, small `.asm` kernels (matadd/matmul style) and per-cycle trace logs.
  - Simple launch interface for the MCU: thread count + start.
- **Don't take:**
  - Replacing the fixed-function geometry/raster/texture pipeline with programmable cores.
  - Lockstep threads stalling on memory; keep multithreading to hide PSRAM latency.
  - A full ALU (and DIV) per thread; use a few shared lanes with more thread contexts.
  - Folding the tensor MAC into general ALUs; keep it as a separate engine that kernels can call.
