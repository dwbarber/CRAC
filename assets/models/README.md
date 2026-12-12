# Models

Meshes for `tools/load_model.py` and `tools/render_model.py`.

- **Flat files** (`suzanne.obj`, `cube.obj`, `donut.obj`, ...): the Stage A meshes. `suzanne` is a named target;
  pass any of the others by path (`python3 tools/load_model.py assets/models/donut.obj ...`).
- **One folder per model**: the model library used in the slides, listed in [`models.toml`](models.toml) with the
  palette, texture and pose each one needs. Each is a named target:

```bash
python3 tools/load_model.py gompei --preview gompei.png --no-upload   # PNG preview, no board
python3 tools/load_model.py gompei -p COM3                            # live on the Basys 3
python3 tools/load_model.py --models                                  # every target
```

Textures are 256x256, 4 bits per texel. A `.bin` is the packed image as it sits in PSRAM (32768 B, uploaded as
is); a `.png` next to it is the same texture for viewing and editing. A model's 16 colors come from its `ramps`
(four 4-shade RGB222 ramps) or `palette6` entry.

| Name | Mesh | Texture | Source | License |
|---|---|---|---|---|
| `aether` | `aether/aether_lowpoly.obj` | `aether/aether_tex.bin` | Original: Inter ExtraBold lettering with a custom AE ligature | Inter: SIL OFL 1.1; model and texture: ours |
| `croc` | `croc/croc_lowpoly.obj` | `croc/croc_tex.bin` | Low-poly crocodile for the slides; mesh origin not recorded | unknown |
| `croc_source` | `croc/croc_source.obj` | flat (`green` ramp) | Not recorded (downloaded STL) | unknown |
| `gpu` | `gpu/gpu_lowpoly.obj` | `gpu/gpu_tex.bin` | Original low-poly graphics card (220 triangles) | ours |
| `goat` | `goat/goat_tex.obj` | `goat/goat_tex.bin` | goat.obj with a texture from a side-view drawing | same as goat_plain |
| `goat_plain` | `goat/goat.obj` | flat (`gold` ramp) | Not recorded (downloaded STL, goat.stl) | unknown |
| `gompei` | `gompei/gompei.obj` | `gompei/gompei_tex.bin` | Low-poly WPI Gompei logo, from Thingiverse thing:1611943 by kylecorry31 | CC BY (credit kylecorry31) |
| `hoodie` | `hoodie/hoodie.obj` | `hoodie/hoodie_tex.bin` | Slide gallery model (people_models.zip) | not recorded |
| `quarterzip` | `quarterzip/quarterzip.obj` | `quarterzip/quarterzip_tex.bin` | Slide gallery model (people_models.zip) | not recorded |
| `crate` | `crate/crate.obj` | `crate/crate.png` | Original CRAC showcase geometry and texture | ours |
| `a320neo` | `a320neo/a320neo.obj` | flat (`grey` ramp) | Not recorded (downloaded STL, A320NeoV2-reduced.stl) | unknown |
| `wpi_campus` | `wpi_campus/wpi_campus.obj` | flat (`grey` ramp) | Not recorded (downloaded STL, WPI_Campus.stl) | unknown |
| `teapot` | `teapot/teapot.obj` | flat (`gold` ramp) | Original CRAC showcase geometry | ours |
| `torus_knot` | `torus_knot/torus_knot.obj` | flat (`red` ramp) | Original CRAC showcase geometry | ours |
| `dungeon` | `dungeon/dungeon.obj` | flat (`gold` ramp) | Original CRAC showcase geometry | ours |
| `robot` | `robot/robot.obj` | flat (`blue` ramp) | Original CRAC showcase geometry | ours |
| `starfighter` | `starfighter/starfighter.obj` | flat (`blue` ramp) | Original CRAC showcase geometry | ours |

Models whose source is "not recorded" were downloaded or made for the slides without keeping the origin. Find
the source and license before sharing them outside the course.
