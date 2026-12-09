# CRAC live slides

The class presentation runs on CRAC: static slides are preloaded into PSRAM and shown by pointing
`FB0_BASE`/`FB1_BASE` at them (raster stopped); demo slides run live scenes through the existing
`crac_uart.py` upload paths. No RTL change. The same deck also builds the PDF the course wants in the repo.

```
python3 slides/crac_slides.py check                      # timing per presenter (15:00 hard stop), TODOs, missing files
python3 slides/crac_slides.py build                      # slides/out/chip/*.png = exactly what CRAC shows
                                                         # slides/out/CRAC_slides.pdf = slides PDF for the repo
python3 slides/crac_slides.py present -p /dev/ttyUSB1    # the talk (Windows: -p COM3)
python3 slides/crac_slides.py present --dry-run          # rehearse keys + timer without a board
```
Needs Python 3.11+, Pillow, numpy, pyserial (same as `crac_uart.py`). Copy this folder to `slides/` in the repo
(the scripts import `tools/crac_uart.py` and `model/cracmodel`). Add `slides/out/` and `slides/assets/incoming/`
to `.gitignore` (the incoming files are third-party or NDA).

## Edit loop
Edit `deck.toml` -> `check` -> `build` -> look at `out/chip/`. Every `TODO` must become a real number from your
reports or be deleted. Drop the block diagram and layout screenshot into `assets/incoming/` (ask the instructor
before showing the layout: TSMC NDA).

## Test on the board tonight (the tool was written against the `visual-quality` snapshot)
1. `present --no-clear` on the current bitstream. On slide 1 check: the slide appears, colors are right, no tearing.
2. Step through all slides twice. Demo slides must start (<1 s) and going back to a static slide must not corrupt it.
   If a static slide shows garbage after a demo, the raster wrote into it: tell me, the fix is in `quiesce()`.
3. Every demo key once; `f` on each demo slide (fps + underruns).
4. Time a full run with the timer; target <= 14:00 so Q&A starts on time.
5. If the 12-bit bitstream is loaded, try `--rgb444` for nicer images (text is identical either way).
6. Record a phone video of the full run as the fallback.

Preload is about 1 s per static slide at 1 Mbaud (61 KB each). Use `--no-preload` to restart the presenter without
re-uploading, as long as the board wasn't power-cycled.

## Day of
- Bring: Basys 3 + Pmods, USB cable (+ spare), active VGA->HDMI adapter, laptop with the PDF, PDF on a USB stick.
- Before your slot: program the bitstream, run `present`, let preload finish, sit on slide 1.
- Clicker: wireless clickers send PgDn/PgUp; keep the presenter terminal focused.
- If the board dies mid-talk: switch the projector to the laptop PDF and keep talking. Don't debug on stage.
- `b` blanks the screen, `g` jumps to a slide (useful in Q&A), `r` redoes the current slide.

Don't show `assets/models/mario_*` anywhere in the talk or the PDF (ripped game asset).

## Standalone (Basys 3 buttons, no PC)

Slides with a 3D model (`model3d`) or a `demo` run live on the board: the slide text and the scene come from
the Pmod flash, and the model spins exactly as with the UART presenter. Everything else is a still picture.
Mark a model slide `board = "still"` to show it as a picture instead (or use the editor's
"On the board" setting). Stage C UV scroll is off by default on the board (`[standalone] stage_c_scroll = true`).

```
python slides/crac_editor.py                       # edit; "Build for board", then "Write to board"
python slides/standalone.py build                  # same as "Build for board"
python slides/standalone.py flash -p PORT          # same as "Write to board" (boot image untouched)
```
After writing, press btnC: the board reloads the slide scripts from flash, so editing slides never needs a new
bitstream. The bitstream itself (only when the RTL changes): `SLIDES=1 make bit TOP=top_gpu STAGE=3`.

btnR = next, btnL = previous, btnC = back to slide 1.
