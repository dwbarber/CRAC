#!/usr/bin/env python3
"""Comprehensive automated regression suite for CRAC presentation tools (Phases 1-8)."""
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import crac_editor as ed
import crac_models
import crac_slides as cs
import crac_tex


class PresentationRegressionTests(unittest.TestCase):
    def test_main_deck_check_and_timing(self):
        deck = cs.load_deck(HERE / "deck.toml")
        self.assertEqual(len(deck["slide"]), 15)
        total = sum(s["secs"] for s in deck["slide"])
        self.assertLessEqual(total, deck["deck"]["limit_secs"])
        self.assertGreaterEqual(total, 780)  # >= 13:00
        self.assertLessEqual(total, 840)     # <= 14:00
        self.assertEqual(cs.cmd_check(HERE / "deck.toml", check_bounds=True), 0)

    def test_gallery_check_and_isolated_output_dirs(self):
        d_main = cs.load_deck(HERE / "deck.toml")
        d_gal = cs.load_deck(HERE / "showcase_gallery.toml")
        self.assertNotEqual(cs.deck_out_dir(d_main), cs.deck_out_dir(d_gal))
        self.assertEqual(cs.cmd_check(HERE / "showcase_gallery.toml", check_bounds=True), 0)

    def test_build_isolated_pdf_and_indexed_pngs(self):
        with tempfile.TemporaryDirectory() as td:
            out_a = Path(td) / "deck"
            out_b = Path(td) / "gallery"
            self.assertEqual(cs.cmd_build(HERE / "deck.toml", out_dir=out_a), 0)
            self.assertEqual(cs.cmd_build(HERE / "showcase_gallery.toml", out_dir=out_b), 0)
            self.assertTrue((out_a / "CRAC_slides.pdf").is_file())
            self.assertTrue((out_b / "CRAC_showcase_gallery.pdf").is_file())
            self.assertEqual(len(list((out_a / "pdf_pages").glob("*.png"))), 15)
            self.assertEqual(len(list((out_b / "pdf_pages").glob("*.png"))), 12)
            # Verify 4bpp FB files are exact CRAC stride size (240 * 256 = 61,440 B)
            for fb in (out_a / "fb").glob("*.fb"):
                self.assertEqual(fb.stat().st_size, cs.FB_BYTES)

    def test_all_transition_pairs_and_register_ordering(self):
        """Test every static/hybrid/demo transition pair, forward/backward, and repeated loops."""
        deck = cs.load_deck(HERE / "deck.toml")
        dev = cs.DryRunCrac()
        pres = cs.Presenter(deck, dev)
        pres.preload()

        # Verify PSRAM slots are non-overlapping, 64 KiB aligned, and inside pool
        used_bases = set()
        for sl in pres.slots:
            if sl["mode"] == "demo":
                self.assertEqual((sl["fb0"], sl["fb1"]), (cs.FB0_DEFAULT, cs.FB1_DEFAULT))
            else:
                self.assertEqual(sl["fb0"] % cs.SLIDE_FB_STRIDE, 0)
                self.assertGreaterEqual(sl["fb0"], cs.SLIDE_FB_POOL_BASE)
                self.assertNotIn(sl["fb0"], used_bases)
                used_bases.add(sl["fb0"])
                if sl["mode"] == "hybrid":
                    self.assertEqual(sl["fb1"], sl["fb0"] + cs.SLIDE_FB_STRIDE)
                    self.assertNotIn(sl["fb1"], used_bases)
                    used_bases.add(sl["fb1"])

        # Find representative indices of each mode: static, hybrid, demo
        idx_static = next(sl["index"] for sl in pres.slots if sl["mode"] == "static")
        idx_hybrid = next(sl["index"] for sl in pres.slots if sl["mode"] == "hybrid")
        idx_demo = next(sl["index"] for sl in pres.slots if sl["mode"] == "demo")

        # Exercise all 9 transition pairs + repeated transitions
        seq = [
            idx_static, idx_static,
            idx_hybrid, idx_hybrid,
            idx_static, idx_demo,
            idx_hybrid, idx_demo,
            idx_demo, idx_static,
            idx_hybrid, idx_static,
        ]
        for target in seq:
            op_start = len(dev.ops)
            sl = pres.show(target)
            ops = dev.ops[op_start:]
            wrs = [(a, v) for op in ops if op[0] == "wr" for a, v in [(op[1], op[2])]]
            reg_map = dict(wrs)
            if sl["mode"] == "static":
                self.assertEqual(reg_map["FB0_BASE"], sl["fb0"])
                self.assertEqual(reg_map["FB1_BASE"], sl["fb0"])
                self.assertEqual(wrs[-1], ("CTRL", cs.CTRL_STATIC))
            elif sl["mode"] == "hybrid":
                self.assertEqual(reg_map["FB0_BASE"], sl["fb0"])
                self.assertEqual(reg_map["FB1_BASE"], sl["fb1"])
                self.assertEqual(wrs[-1], ("CTRL", cs.CTRL_HYBRID))  # 0x00FF0425 preserved!
            else:
                self.assertEqual(reg_map["FB0_BASE"], cs.FB0_DEFAULT)
                self.assertEqual(reg_map["FB1_BASE"], cs.FB1_DEFAULT)
                self.assertEqual(wrs[-1], ("CTRL", cs.CTRL_DEMO))

    def test_hybrid_bounding_boxes_multi_frame(self):
        """Every hybrid slide in deck.toml stays strictly inside model_box across full rotation."""
        deck = cs.load_deck(HERE / "deck.toml")
        fonts = cs.find_fonts(deck)
        for i, s in enumerate(deck["slide"]):
            if s["hybrid"]:
                with self.subTest(slide=s["id"]):
                    res = cs.check_hybrid_bounds(deck, fonts, i)
                    self.assertEqual(res["outside_pixels"], 0, f"{s['id']} spilled at frame {res['worst_frame']}")

    def test_uv_clamp_exact_one(self):
        uv = cs.clamped_uvs(HERE / "showcase" / "crate.obj", 12)
        self.assertEqual(uv.shape, (12, 3, 2))
        self.assertEqual(float(uv.min()), 0.0)
        self.assertEqual(float(uv.max()), 255.0)

    def test_model_catalog_and_procedural_exports(self):
        cat = ed.model_catalog(HERE / "deck.toml")
        models = cat["models"]
        names = {m["id"] for m in models}
        for req in ("starfighter", "teapot", "torus_knot", "robot", "crate", "dungeon", "chip", "croc", "text_crac"):
            self.assertIn(req, names)
        for m in models:
            self.assertGreater(m["tris"], 0)
            self.assertTrue(m["thumb"].startswith("data:image/png;base64,"), m["id"])

        with tempfile.TemporaryDirectory() as td:
            out_obj = Path(td) / "chip.obj"
            self.assertEqual(crac_models.main(["export", "chip", "-o", str(out_obj)]), 0)
            self.assertTrue(out_obj.is_file())
            out_png = Path(td) / "crate_q.png"
            out_bin = Path(td) / "crate_q.bin"
            self.assertEqual(
                crac_tex.main([str(HERE / "showcase" / "crate.png"), "-o", str(out_png), "--bin", str(out_bin)]), 0
            )
            self.assertEqual(out_bin.stat().st_size, 32768)
            with Image.open(out_png) as im:
                self.assertEqual(im.mode, "P")
                self.assertEqual(im.size, (256, 256))
                self.assertLess(int(np.asarray(im).max()), 16)


if __name__ == "__main__":
    unittest.main()
