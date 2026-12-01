#!/usr/bin/env python3
"""make golden: writes build/golden/ with the M1.1 test framebuffer and expected frames.
  testfb.mem            $readmemh image for fpga/bram/mem_rom.sv (0xF000 bytes, stride 256)
  testfb_index.png      320x240 palette indices (the bit-exact reference)
  testfb_vga.png        640x480 RGB preview as the Basys 3 DAC shows it
  bars_vga.png          640x480 preview of the hardware colour bars (sw0)
  stagea_<model>.png    Stage A: first 4 geometry-engine frames of each boot image (2x2 grid)
  image_<model>.bin     Stage A flash images (what `crac_uart.py flash-image` programs)
"""
import sys
from pathlib import Path
import numpy as np
from PIL import Image
REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "model"))
from cracmodel import display, frame

out = REPO / "build" / "golden"
out.mkdir(parents=True, exist_ok=True)
idx = display.test_fb()
display.write_memh(frame.pack_fb(idx), str(out / "testfb.mem"))
frame.save_index_png(idx, str(out / "testfb_index.png"))
lut = lambda v: np.stack([((v >> s) & 3) * 68 for s in (4, 2, 0)], axis=-1).astype(np.uint8)
Image.fromarray(lut(display.vga_from_index(idx)), "RGB").save(out / "testfb_vga.png")
Image.fromarray(lut(display.hw_test_pattern()), "RGB").save(out / "bars_vga.png")

# Stage A: boot image -> geometry model -> raster model, first 4 frames, no pad
from cracmodel import geom, image, raster, record, shader
for name, img in (("torus", image.torus_image()), ("torus_fog", image.torus_image(shader.FOG)),
                  ("cube", image.cube_image())):
    (out / f"image_{name}.bin").write_bytes(img)
    p = image.parse(img)
    r = raster.Renderer(prog=p["shader"], plen=len(p["shader"]))
    fr = [r.frame([(h, v) for h, v in record.parse(w) if h.op == record.OP_TRI])[0]
          for w in geom.run(p["payload"], p["ntri"], 4)]
    vga = [lut(display.vga_from_index(f, p["palette"])) for f in fr]
    grid = np.concatenate([np.concatenate(vga[:2], 1), np.concatenate(vga[2:], 1)], 0)
    Image.fromarray(grid, "RGB").save(out / f"stagea_{name}.png")
print(f"wrote {out}")
