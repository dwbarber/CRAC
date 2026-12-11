"""tools/slideshow.py: page -> 16-color 4 bpp framebuffer matches the display golden model, and the CSR
sequence that shows a slide (palette, FB0/FB1_BASE) against a fake UART bridge."""
import shutil, struct, sys
import numpy as np
import pytest
from PIL import Image
from common.run import REPO
sys.path.insert(0, str(REPO / "tools"))
import slideshow                                          # noqa: E402
from cracmodel import display, frame                      # noqa: E402
from cracmodel.csr import CSR                             # noqa: E402

LEVELS = [(r, g, b) for r, g, b in [(0, 0, 0), (15, 15, 15), (15, 0, 0), (0, 15, 0), (0, 0, 15), (15, 15, 0),
                                    (0, 15, 15), (15, 0, 15), (8, 8, 8), (4, 4, 4), (12, 4, 0), (0, 4, 12),
                                    (4, 12, 4), (12, 12, 4), (2, 6, 10), (10, 6, 2)]]


def stripes():
    """320x240 page with 16 vertical bands, one RGB444 color each."""
    a = np.zeros((240, 320, 3), dtype=np.uint8)
    for k, c in enumerate(LEVELS):
        a[:, k * 20:(k + 1) * 20] = [v * 17 for v in c]
    return Image.fromarray(a, "RGB")


def unpack(fb: bytes) -> np.ndarray:
    b = np.frombuffer(fb, dtype=np.uint8).reshape(240, 256)[:, :160]
    out = np.empty((240, 320), dtype=np.uint8)
    out[:, 0::2], out[:, 1::2] = b & 0xF, b >> 4
    return out


def test_sixteen_colors_exact_rgb444():
    s = slideshow.Slide(stripes(), bits=4, dither=False)
    codes = np.array(s.pal, dtype=np.uint16)[s.idx]
    for k, (r, g, b) in enumerate(LEVELS):
        assert (codes[:, k * 20:(k + 1) * 20] == (r << 8) | (g << 4) | b).all(), k
    assert (unpack(s.fb) == s.idx).all()
    assert len(s.fb) == 240 * 256


def test_rgb222_palette_has_no_low_bits_and_matches_6bit_display():
    s = slideshow.Slide(stripes(), bits=2, dither=False)
    assert all((c & 0x333) == 0 for c in s.pal)
    pal6 = [hi for hi, lo in slideshow.pal_regs(s.pal)]
    assert all(lo == 0 for _, lo in slideshow.pal_regs(s.pal))
    assert (display.pal6_to_12(pal6) == s.pal)
    want = display.vga_rgb888(s.idx, pal=pal6, rgb_bits=6)
    got = np.asarray(slideshow.vga_preview(s.idx, s.pal))
    # 6-bit DAC shows level v as 85*v; the 12-bit preview of v<<2 is 68*v. Compare the levels.
    assert ((got // 68) == (want // 85)).all()


def test_fit_keeps_aspect_and_centers():
    wide = Image.new("RGB", (1600, 900), (255, 255, 255))
    f = np.asarray(slideshow.fit(wide))
    assert f.shape == (240, 320, 3)
    rows = np.where(f[:, 160, 0] > 0)[0]
    assert rows[0] == 30 and rows[-1] == 209          # 320x180 band, centered


@pytest.mark.skipif(not shutil.which("pdftoppm"), reason="pdftoppm (poppler) not installed")
def test_pdf_pages(tmp_path):
    pages = [Image.new("RGB", (400, 300), c) for c in ((255, 0, 0), (0, 0, 255))]
    pdf = tmp_path / "deck.pdf"
    pages[0].save(pdf, save_all=True, append_images=pages[1:])
    got = slideshow.load_pages(pdf, dpi=50)
    assert len(got) == 2
    assert got[0].getpixel((got[0].width // 2, got[0].height // 2))[0] > 200
    assert got[1].getpixel((got[1].width // 2, got[1].height // 2))[2] > 200


def test_slide_plan_clamps():
    step = slideshow.slide_plan(3)
    assert step(0, "left") == 0 and step(0, "right") == 1 and step(2, " ") == 2
    assert step(1, "home") == 0 and step(0, "end") == 2 and step(1, "x") == 1


class FakeSerial:
    """Byte-level stand-in for uart_csr_bridge.sv: 'W' a0 a1 d0..d3 -> 'K', 'R' a0 a1 -> d0..d3."""
    def __init__(self):
        self.regs, self.rx, self.tx, self.writes, self.vs = {}, bytearray(), bytearray(), [], 0
    def write(self, b):
        self.rx += b
        while len(self.rx) >= 3:
            if self.rx[0] == ord("W"):
                if len(self.rx) < 7:
                    break
                a, d = struct.unpack("<HI", self.rx[1:7]); del self.rx[:7]
                self.regs[a] = d; self.writes.append((a, d)); self.tx += b"K"
            else:
                a, = struct.unpack("<H", self.rx[1:3]); del self.rx[:3]
                if a == CSR["VSYNC_COUNT"]:
                    self.vs += 1; v = self.vs
                else:
                    v = 0 if a == CSR["STATUS"] else self.regs.get(a, 0)
                self.tx += struct.pack("<I", v)
    def read(self, n):
        out = bytes(self.tx[:n]); del self.tx[:n]; return out


def board():
    import crac_uart
    c = crac_uart.Crac.__new__(crac_uart.Crac)
    c.s = FakeSerial()
    return slideshow.Board(c), c.s


def test_show_writes_palette_then_framebuffer_bases():
    b, s = board()
    slides = [slideshow.Slide(stripes(), 4, False), slideshow.Slide(Image.new("RGB", (8, 6), (0, 0, 0)), 4, False)]
    b.quiesce()
    assert s.regs[CSR["CTRL"]] == slideshow.CTRL_STOP and s.regs[CSR["OBJ_CTRL"]] == 1
    s.writes.clear()
    b.show(1, slides[1]); b.show(0, slides[0])
    w = s.writes[-34:]
    hi_lo = slideshow.pal_regs(slides[0].pal)
    assert w[:16] == [(CSR["PALETTE0"] + 4 * k, hi) for k, (hi, _) in enumerate(hi_lo)]
    assert w[16:32] == [(CSR["PALETTE_LO0"] + 4 * k, lo) for k, (_, lo) in enumerate(hi_lo)]
    assert w[32:] == [(CSR["FB0_BASE"], slideshow.SLIDE_BASE), (CSR["FB1_BASE"], slideshow.SLIDE_BASE)]
    assert s.writes[32] == (CSR["FB0_BASE"], slideshow.SLIDE_BASE + slideshow.SLIDE_STRIDE)
    b.restore()
    assert s.regs[CSR["FB0_BASE"]] == slideshow.FB0_DEFAULT and s.regs[CSR["FB1_BASE"]] == slideshow.FB1_DEFAULT


def test_preload_streams_each_slide_through_port3():
    b, s = board()
    sl = [slideshow.Slide(stripes(), 4, False)] * 2
    b.preload(sl)
    addrs = [d for a, d in s.writes if a == CSR["PORT3_ADDR"]]
    assert addrs == [slideshow.SLIDE_BASE, slideshow.SLIDE_BASE + slideshow.SLIDE_STRIDE]
    data = b"".join(struct.pack("<I", d) for a, d in s.writes if a == CSR["PORT3_WDATA"])
    assert data == sl[0].fb * 2
