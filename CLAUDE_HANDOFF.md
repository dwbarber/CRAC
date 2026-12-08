# CRAC Handoff (for the next Claude session)

**Date:** 2026-12-08 (evening) · **Repo:** `C:\Users\rmran\Documents\CRAC`, branch `dev`, HEAD `2db70f0`
**Nothing is committed.** Do not `git commit` / `git push` unless the user asks.

---

## 0. State at handoff

- The user replugged the board; **COM3 is free**, no python process holds it. The board was programmed with
  `top_gpu_stage3.bit` (the presentation build). After any power-cycle/replug the FPGA is blank: program it
  (section 2). Check COM3 with:
  `try { $p = New-Object System.IO.Ports.SerialPort COM3,1000000; $p.Open(); "free"; $p.Close() } catch { $_ }`
- The user asked to **pause the Stage C texture investigation** (section 5) because captures kept timing out.
  Ask before resuming it.

## 0.5 NEW USER REQUEST (highest priority next session): present from the Basys 3 alone, no PC/UART

**Incident (user's own presenter run, Stage 3 bitstream, after this session's fixes):** on slide 7
(`demo_shading`, "Live: flat vs Gouraud", two tori) going to slide 8, the presenter printed:
```
ERROR WriteFile failed (PermissionError(13, 'Access is denied.', None, 5)): reconnecting; press r to redo the slide
  (reconnect failed: could not open port 'COM3': FileNotFoundError(2, 'The system cannot find the file specified.'))
ERROR Attempting to use a port that is not open: reconnecting; ... (reconnect failed: could not open port 'COM3' ...)
```
COM3 **vanished from Windows** (USB device dropped/re-enumerated), and the next slide never loaded. This
is the same USB-UART drop seen before (Stage 6 earlier; now also Stage 3, so it is not only the 93 % LUT build).
Likely USB power/brownout or FTDI drop under load; it needs a replug to recover. **The UART-driven
presenter is not reliable enough to give the talk with.**

**User's question:** *"Is there a way to do this presentation with just the hardware and the Basys 3
buttons? Maybe we can forgo everything after ..."*

**Scope clarified by the user:** "everything after Stage C": no Stage D/E/F content at all. **No CPU**
(Croc is too much), and **no ray tracing on the Basys 3** (too slow: ~17 s per 320x240 frame, and it needs
the 93 %-LUT STAGE=6 build where most USB drops happened). The talk covers Stages A–C only, matching the
current deck (D/E/F slides already commented out).
- Interpretation (confirm with the user only if it matters): the *static* slides after the Stage C demo
  (memory, verification, optimizations, implementation, layout, related, summary) **stay**. They are plain
  images and the easiest part to show from flash.
- Build the standalone version on **STAGE=3** (11,095 LUT / 53 %), which leaves room for a slide sequencer.
- **Live demos, decided by the user:** "fewer live demos. I like the ones we have now, but we can add more
  later." Plan it incrementally:
  1. **v1:** every slide is a still image from flash (demo slides use their golden stills from
     `slides/out/chip/`), plus **one** live spinning model that reuses the existing boot-from-flash path
     (Flash Suzanne, ideally the 16-shade smooth Suzanne; any flash write needs approval). Get button
     next/prev rock-solid first.
  2. **Later:** turn the current live demos back on one at a time (slide 5 geometry/shaders, slide 7 flat
     vs Gouraud, slide 8 textures + objects, slide 10 Stage C). The user likes these; they are the backlog,
     not new demos.
  - **User clarified the rule:** keep live the demos that **show the chip's features**. Decorative 3D
    models on text slides (title "CRAC" text, chip, Suzanne smooth8, torus, psram, croc mascot) become
    still images. Live demos, one per feature stage:
    | Slide | Demo | Chip features shown | Stage |
    |---|---|---|---|
    | 5 | geometry + pixel shaders | geometry engine (rotate, MVP/perspective, back-face cull, N·L lighting), 32-byte programmable pixel shader | A |
    | 7 | flat vs Gouraud | rasterizer, Gouraud ramps + Bayer dither, palette | A |
    | 8 | textures + multiple objects | 4 bpp textures, object walker (multi-object table) | B |
    | 10 | Stage C scene | tiled texture cache, mipmaps, screen-door transparency, anim_ctrl | C |
    Suggested build order: 5 → 8 → 7 → 10 (fix the Stage C texture band, section 5, before slide 10
    goes live; or ship slide 10 with UV scroll off). Slides 5 and 7 could merge into one Stage A demo if
    flash or logic gets tight. Ask the user before merging.

Notes for scoping a standalone (no-UART) presentation build. These are **unverified ideas to check
first**:
- Slides already exist as 4 bpp 320x240 index images + 16-entry palettes (`slides/out/chip/`,
  `chip_index()`/`pal_codes()` in `crac_slides.py`); ~61 KB per slide, 17 slides ≈ 1 MB, which fits easily in
  the 16 MB W25Q128 onboard/Pmod flash.
- Hardware pieces that exist: boot FSM copies a model from flash at power-up (Flash Suzanne);
  `btn_to_snes` maps btnU/D/L/R (+ sw[3:1]) to the SNES pad that drives geometry pose; FB0/FB1_BASE and
  palette CSRs pick what is scanned out. Check whether scanout can read directly from the flash address
  range (the overlay docs say the overlay may live "in RAM A or flash"). If it can, a slide is just
  FB_BASE + palette and no copy is needed.
- Likely design: a small `slide_seq` FSM in `fpga/basys3/top_gpu.sv` (or a boot-time copy of all slides
  flash→PSRAM, then button-driven FB_BASE/palette switching): btnR = next, btnL = previous, debounced with
  `btn_pulse.sv`. It must arbitrate with the UART CSR bridge on the host CSR port, or drive the CSRs when
  UART is idle. Live 3D demos could become "boot model spins" (as Flash Suzanne does) on chosen slides,
  or be dropped (user said "forgo everything after").
- **Writing the flash needs explicit user approval** (hard rule). Plan the flash layout (keep the existing
  boot image region intact or get approval to replace it) and show it to the user before writing anything.
- Keep `slides/out/CRAC_slides.pdf` as the fallback if the board fails on the day.

## 1. Rules (unchanged)
- Shell: Windows PowerShell 5.1 (`;` and `$LASTEXITCODE`, never `&&`/`||`).
- **Never** erase/write the W25Q128 onboard flash without explicit approval.
- **Never** delete `CRAC_slides_tool.zip`, `IMG_7798.mov`, `slides/` (slides/ is untracked: no git history!).
- Board: Basys 3, JP1=JTAG, one QSPI Pmod on JB (`PSRAM_BUS2_EN=0`), UART COM3 @ 1 Mbaud.
- Vivado: `C:\Xilinx\2025.1\Vivado\bin\vivado.bat`. Always pass `-tclargs top_gpu` to `scripts/build.tcl`.
- WSL has **no** Verilator/Icarus/cocotb; Windows Python has **no** pytest. Unit checks were done with Vivado xsim.

## 2. User decisions made this session
1. **No on-chip CPU.** Croc RV32I is a simulation-only reference host (README Stage D/E text updated).
2. **The talk stops at Stage C.** Stage D/E/F demo slides are commented out in `slides/deck.toml`
   (not deleted). **Present on the STAGE=3 bitstream:**
   ```powershell
   C:\Xilinx\2025.1\Vivado\bin\vivado.bat -mode batch -nojournal -nolog -source scripts/program.tcl -tclargs top_gpu_stage3
   python slides/crac_slides.py present -p COM3          # add --no-preload if restarting on the same power-up
   ```
3. **FPS counter always on** the 7-segment display (no switch), in every stage build.

## 3. Done and verified this session
- **Stage 6 QPI fix (Option A)** — `rtl/psram_ctrl/qpi_phy.sv` (`equivalent_register_removal="no"` on `sd_oe`) +
  `constraints/basys3.xdc` (DRIVE 8, IOB TRUE on `sd_oe` and `JB[1,2,4,5]`). JB[1,2,4,5] now `FDPE (IO)` at
  3.23–3.25 ns (were 6.8–7.4). On hardware at 25 MHz: `stage_c_scene` **0/76,800** diffs (all 7 variants),
  RT Mode 0 16/16, RT 320x240 exact, 2 bpp overlay 0 misses.
- **FPS counter:** new `fpga/basys3/seg7_fps.sv` (frames per 1 s window, BCD, 0..999, leading-zero blank,
  common-anode active-low), wired in `fpga/basys3/top_gpu.sv` (new ports `seg[6:0]`, `dp`, `an[3:0]`), pins in
  `constraints/basys3.xdc`, added to `scripts/build.tcl`, `scripts/create_project.tcl`,
  `tb/top_gpu/test_top_gpu.py`, `tb/top_gpu/tb_top_gpu.sv`. xsim unit test PASS
  (`%TEMP%\crac_dbg\xsim_fps\tb_seg7_fps.sv`); XDC port check PASS for all 4 tops.
  **User has not yet confirmed the digits on the physical display** (UART measured 14.98 fps on slide 4).
- **All stages rebuilt with FPS + QPI fix** (archived `build/vivado/top_gpu_stage{0,3,4,5,6}.bit`,
  `build/reports/top_gpu_stage*/`; previous bits in `build/vivado/archive_preFPS/`, pre-Option-A Stage 6 in
  `top_gpu_stage6_preOptA.bit`):

  | Stage | LUT | WNS | WHS | DRC err | HW tested |
  |---|---:|---:|---:|---:|---|
  | 0 | 9,388 | +1.186 | +0.052 | 0 | no |
  | 3 | 11,095 | +1.755 | +0.043 | 0 | slides 1–17 pass, 0 underruns |
  | 4 | 12,162 | +1.311 | +0.032 | 0 | no |
  | 5 | 15,480 | +1.230 | +0.044 | 0 | no |
  | 6 | 19,391 | +0.546 | +0.023 | 0 | diag + slides pass |

- **Deck** (`slides/deck.toml`, 17 slides, 15:05 of 18:00): new slide 9 "Chip iterations: Stages A-C"
  (table), summary says "Stages A-C verified live on Basys 3, no on-chip CPU", `[deck] ovl_bpp = 2` added.
  PDF rebuilt: `slides/out/CRAC_slides.pdf`. Backup of the deck before commenting D-F:
  `%TEMP%\crac_dbg\deck.toml.bak`.
- `verify_all_slides.py` (scratch dir from the old handoff) now uses slide **ids**, sequence covers A–C only.
  Last run on Stage 3: **ALL SLIDE TRANSITIONS PASSED**, 0 underruns.

## 4. Slideshow fixes in `slides/crac_slides.py` (code done; visual check by user still pending)
1. **"Weird image between transitions" (Suzanne / donut flashes) — root cause found + fixed:**
   `Show.quiesce()` wrote `OBJ_CTRL=1` (walker off) *before* draining `geom_en`, so the geometry engine fell
   back to the legacy single-model path and rendered the last `MODEL_BASE` mesh (Suzanne/torus) into the
   displayed buffers (even into hybrid slides' own text buffers). Fix: drop `geom_en`, wait `STATUS[8]` idle,
   **then** `OBJ_CTRL=1`. Hardware capture after the fix shows a clean Stage C frame (before: garbage).
2. **Blank-until-ready for demo slides:** `SlideCrac.blank()/reveal()` black the palette while a demo slide
   uploads; `Show._reveal_when_ready()` reveals after 1 new frame + 2 vsyncs. Palette CSRs are **write-only**
   (read 0), so `SlideCrac` keeps a software mirror `self.pal` of every palette write; `palette_hi()` exposes it.
   Stage E/F handlers call `reveal()` early (code kept even though D-F are commented out).
3. **Stage D/E HUD text garbled:** `OVL_BPP` is a build parameter (`crac_top.sv:133`: STAGE 6 → 2 bpp,
   STAGE 4/5 → 1 bpp), not readable. `_set_overlay_hud()` now draws at `[deck] ovl_bpp`. Only matters if D-F
   slides come back (then present on the matching bitstream and set `ovl_bpp`).
- Dry-run of every slide: `python %TEMP%\crac_dbg\dry_all.py` → `DRY RUN OK`.

**Ask the user to run the presenter on Stage 3 and confirm: no flashes between slides, FPS digits look right.**
The quiesce-order fix and the palette-mirror change were made *after* the last full `verify_all_slides.py` run
on Stage 3. Only the dry run and the Stage C captures have exercised them since. Re-run
`verify_all_slides.py` on Stage 3 once COM3 is stable.

## 5. Open issue being worked: Stage C textures "not wrapping correctly" (user photo)
- Golden model (`image.render_v2_frames`, spin on, 64 frames, `%TEMP%\crac_dbg\golden_stage_c_spin.py`)
  never shows it. Board captures at some spin poses show a **large orange/white ring-textured band** behind
  the glass, under/left of the cube (matches the user's photo). Earlier exactness checks only covered
  `spin=False`, frame 0.
- Leading hypothesis: the slide enables **`anim_ctrl` UV scroll** (`ANIM_CTRL 0x08`, `ANIM_TEX_SCROLL 1`),
  which the golden render does not model; scrolling UVs past the 128-texel atlas tile edge samples the
  neighbouring tile (target rings) → "textures not wrapping". Second suspect: a large/near triangle (glass
  slab spins toward the camera) with affine UVs.
- **Next step (paused by the user):** the scroll on/off A/B capture
  `python %TEMP%\crac_dbg\capture_stage_c_ab.py %TEMP%\crac_dbg\cap` **timed out twice at the same spot**:
  `grab()` writes `CTRL = ctrl & ~(geom_en | run)` (ctrl = 0x00FF0435 on Stage C), then the very next
  `rd("STATUS")` gets no reply (1 s pyserial timeout). The first time it also wedged COM3 (`Write timeout`,
  needed a USB replug); the second time COM3 stayed usable. Because it is repeatable at that line, suspect the
  script/CSR interaction rather than random USB: compare with `Show.quiesce()` (which drains with run=1, then
  writes `0x00FF_0034` and polls STATUS successfully), e.g. write `0x00FF_0034` instead, add a short sleep
  and `reset_input_buffer()` before polling, or reuse `show.quiesce()` + read the non-front buffer
  (`capture_stage_c.py` does this and worked). Also check `fpga/uart/uart_csr_bridge.sv` for a stall while
  the raster stops. Once captures work: if scroll-off is clean, default the slide to `scroll=False` (deck
  `demo_stage_c` + `_run_stage_c` opts) or make the scroll wrap inside the 128-texel tile; otherwise render
  golden at the exact frame count and diff to localize the RTL/model mismatch.
- Quick presentation-safe workaround if the user wants it before the root cause: press `5` on the Stage C
  slide (toggles UV scroll off), or set scroll off by default in `_run_stage_c`.
- Note `quiesce()` / any `run=1` drain with geometry off renders one empty (cleared) frame that becomes the
  front buffer; captures must read the *other* buffer (`capture_stage_c*.py` do).

## 6. Other findings
- Occasional single UART `read timeout` / `Write timeout` under heavy render load (seen on Stage 6 slide 11
  and twice on Stage 3 during captures; the last one wedged COM3). Earlier pattern: USB-UART drops after
  ~45–60 s of heavy rendering. Watch for it during the talk; presenter has `r` to redo after reconnect.
- `stage6_diag.py` case `c_scanout0_div2` saturates `UNDERRUN_COUNT` at 65535 (only clears on reset):
  reprogram before anything that asserts on the absolute counter.
- Deck TODOs remain (partner name, slides 3/15–19 content, block diagram and layout images).

## 7. Still pending from before (on hold until the user says go)
- P1: `tools/crac_game.py` `CTRL_DIRECT_CLEAR` missing `scanout_en` (bit 2) → `0x00FF_0017`.
- P1: Mario decal Z-fighting (`tools/load_model.py`), playable 3D game showcase.
- P2: interactive progressive ray-tracer camera; Flash Suzanne flicker visual check after power-cycle.
- P3: `mem_init.sv` QPI exit before RDID; `prbs_soak.sv` counter clear.

## 8. Scratch locations
- This session: `%TEMP%\crac_dbg\` (`stage_e_repro.py`, `dry_all.py`, `capture_stage_c.py`,
  `capture_stage_c_ab.py`, `golden_stage_c_spin.py`, `build_all_stages.ps1`, `xsim_fps\`, `cap\` PNGs).
- Older: `C:\Users\rmran\.gemini\antigravity-cli\brain\8b9e16ae-f6c7-431e-bceb-0ccc94160578\scratch\`
  (`stage6_diag.py`, `verify_all_slides.py`, `fpga_verify.py`).
