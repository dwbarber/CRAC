# CRAC Slide Studio

A local browser editor for the existing CRAC `deck.toml`. It uses the original
`crac_slides.py` layout, palette conversion and golden-model functions. Nothing
about the RTL, UART protocol, framebuffer allocation or presentation tool is changed.

## Install and run

1. Extract the original `CRAC_slides_tool.zip` into the CRAC repo root if you
   haven't already. Extract `CRAC_slide_editor.zip` into the same root. It adds
   files under `slides/` only, without replacing your deck or original scripts.
2. From the repo root, use your normal CRAC Python environment (Python 3.11+):

   ```sh
   python3 -m pip install tomlkit pillow numpy
   python3 slides/crac_editor.py
   ```

   On Windows, use `py -3` in place of `python3` if necessary. The full existing
   CRAC environment (including `pyserial` for presenting) and repo's `model/` and
   `tools/` directories are still required for golden rendering and hardware use.
3. The browser opens at <http://127.0.0.1:8765/>. If it doesn't, open that URL.
   Use `--port 8766` if the default is busy, or `--no-browser` to avoid automatic
   opening. An alternate deck can be passed as a positional path. Stop with Ctrl+C.

## Editing

- Left sidebar: slide list, total/per-presenter time, next TODO/missing file,
  add, copy, delete and reorder. Select a slide to edit its fields.
- Center: the **Chip** view previews the actual static or hybrid *background*
  in 320×240 with the hardware palette. **PDF** shows the hi-res layout.
  **Render 3D** asks the repo golden model to render a still. This is explicit
  rather than automatic to keep editing responsive. The displayed still is not
  a physical FPGA capture or an animation. Subsequent edits return to base preview.
- Right: title, section, presenter, bullets (one per line, `- ` for sub-bullets),
  notes, seconds, slide type, split/stack layout, table cells, images, models,
  textures and demo controls. Fields not exposed directly are editable via the
  advanced full-slide JSON panel. Apply JSON explicitly before saving.
- For a hybrid, drag the cyan rectangle or its bottom-right resize handle, or
  edit X/Y/W/H. The original renderer anchors bullets to the left of the box;
  changing the box can change text wrapping. Title slide text stays anchored
  below its default live area. Keep all static content clear of the rectangle.
  Use **Render 3D** to catch the existing renderer's outside-box warning. A
  single golden frame is not proof that every angle fits.
- Browse to import local images, OBJ files and 4bpp textures. They are copied
  into `slides/assets/incoming/` with a noncolliding filename, which the original
  `.gitignore` excludes. Asset imports are immediate even before deck save.
  Do not show or commit NDA-controlled screenshots without permission.
- **Find / replace** handles common TODOs across human-readable text (not asset
  paths or IDs). **Save deck** (Ctrl/Cmd+S) saves TOML; changes are not autosaved.
  A previous copy is stored under `slides/out/editor-backups/`. If another editor
  changed the deck on disk, save is refused instead of clobbering their work.
  Undo works on unsaved editing sessions; after saving, use a backup or Git.
  Comments on untouched fields are retained; changing/reordering slides can
  reformat edited TOML and move numbered separator comments.
- **Check** runs the original CLI check; **Build PDF + frames** runs the original
  CLI build. Save first. The log shows errors and warnings. The generated files
  remain in `slides/out/`. RGB444 only affects the existing static slide path;
  hybrids remain RGB222. The editor never connects to a serial port.

## Three distinct display modes

| Mode | Board | Editor / PDF |
|---|---|---|
| Static | Preloaded indexed framebuffer | Pixel-exact base; hi-res PDF option |
| Hybrid (`model3d`) | Text + live model, two framebuffer copies, backdrop clears model box | Quantized base + optional golden-model still |
| Demo (`demo`) | Full-screen live scene, no slide text | Chip view can show a golden still; PDF has title/bullets and a still |

`chip_image` overrides generated pixels, so changing text fields alone won't
change the override. Remove it to return to generated slides. The original
renderer supports one standard visual per static slide; hybrids use the live
model region instead. This editor intentionally doesn't implement arbitrary
PowerPoint text boxes or new RTL functionality. Title slides support an image
rather than tables/bars. Image placement can overlap text if manually positioned.

## Models and textures

```sh
python3 slides/crac_models.py list
python3 slides/crac_models.py export chip -o chip.obj
python3 slides/crac_tex.py --help
```

Use an OBJ path, model name or `text:WORD` in the model field. `size` is a
nominal radius in pixels; `rot` and `spin` use the renderer's 8-bit angle units
(256 steps per revolution). `palette6` is a list of 16 RGB222 codes (0–63);
otherwise use four named ramps. Keep the first entry black for hybrid slides.
Existing `demo` scene IDs and key maps are preserved. Edit advanced JSON for
other supported options. For textured OBJ files use the original loader and
256×256 PNG or 32 KiB BIN. The editor does not replace Blender or the texture tool.

## Presentation design notes

The supplied previous project presentation used a high-level data-flow diagram
(page 4), module diagrams/testbench block diagrams (pages 6–12) and an area/cost
table (page 16). For CRAC, the same approach can reduce text density: upload
high-contrast simplified architecture diagrams, use short captions and tables,
and reserve full-screen demos for the hardware behavior being discussed. Avoid
small labels or detailed screenshots that can't be read at 320×240. The editor
keeps all 15 slides and their existing claims/TODOs unchanged; fill metrics from
actual reports, not estimates from the example deck.

## Rehearsal and presentation

The original commands still work:

```sh
python3 slides/crac_slides.py check
python3 slides/crac_slides.py build
python3 slides/crac_slides.py present --dry-run
python3 slides/crac_slides.py present -p /dev/ttyUSB1
```

Use your actual port (e.g. COM3 on Windows). Test every transition twice on the
current bitstream, verify no trails/text corruption, and check fps with `f` on
all live slides. Keep the PDF fallback and a full-run video. A golden preview
or dry run does not validate the FPGA. Don't run the live presenter while
editing/building the same deck. The planned time is 13:55 of 15:00 with 65 s spare
before changes, separate from the 3-minute Q&A.

## Regression checks

```sh
python3 slides/test_crac_editor.py
```

These tests run without repo hardware modules. Golden rendering and full build
must be tested from the complete repo. The editor has been exercised with all
15 base previews and browser UI interactions against a disposable deck copy.
