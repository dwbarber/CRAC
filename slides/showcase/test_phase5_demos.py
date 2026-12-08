#!/usr/bin/env python3
"""Automated verification suite for Phase 5 dungeon & ray-tracing demonstrations."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
SLIDES_DIR = HERE.parent
REPO = SLIDES_DIR.parent
for _p in (str(HERE), str(SLIDES_DIR), str(REPO / "model"), str(REPO / "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import crac_slides  # noqa: E402
import dungeon_walk  # noqa: E402
import raycast_cpu  # noqa: E402
import rt_dungeon  # noqa: E402
import rt_render  # noqa: E402
from cracmodel import rt_frame as rf  # noqa: E402


class TestDungeonWalk(unittest.TestCase):
    def test_collision_detection(self):
        # Corridor centers are navigable
        self.assertTrue(dungeon_walk.can_move(1.5, 1.5))
        self.assertTrue(dungeon_walk.can_move(5.5, 2.9))
        # Solid wall cells and perimeter are blocked
        self.assertFalse(dungeon_walk.can_move(0.5, 0.5))
        self.assertFalse(dungeon_walk.can_move(2.5, 2.5))
        # Closer than radius=0.22 to a wall face is blocked
        self.assertFalse(dungeon_walk.can_move(1.10, 1.5, radius=0.22))
        self.assertTrue(dungeon_walk.can_move(1.30, 1.5, radius=0.22))
        # Out of bounds
        self.assertFalse(dungeon_walk.can_move(-0.5, 1.5))
        self.assertFalse(dungeon_walk.can_move(10.5, 1.5))

    def test_walkthrough_golden_stage_ab_and_near_clip(self):
        with tempfile.TemporaryDirectory() as td:
            res_ab = dungeon_walk.run_walkthrough(
                Path(td) / "ab", near_clip=False, poses=dungeon_walk.WALKTHROUGH_POSES[:2], save_gif=False
            )
            res_nc = dungeon_walk.run_walkthrough(
                Path(td) / "nc", near_clip=True, poses=dungeon_walk.WALKTHROUGH_POSES[:2], save_gif=False
            )
            for group in (res_ab, res_nc):
                self.assertEqual(len(group), 2)
                for r in group:
                    self.assertEqual(r["idx"].shape, (240, 320))
                    self.assertLessEqual(int(r["idx"].max()), 15)
                    self.assertGreater(r["non_bg_pixels"], 30000)
                    self.assertEqual(r["ntri_rejected"], 0)
                    self.assertGreater(r["ntri_emitted"], 20)
                    with Image.open(r["path"]) as im:
                        self.assertEqual(im.size, (320, 240))
            # Hardware near-clip mode should split straddling triangles
            self.assertGreater(res_nc[0]["ntri_emitted"], res_nc[0]["ntri_in"])

    def test_uart_dry_run(self):
        ab = dungeon_walk.run_dry_run(near_clip=False)
        self.assertEqual(ab["steps"], 3)
        self.assertGreater(ab["total_bytes"], 3000)
        self.assertEqual(ab["regs"]["DIST"], 0)
        self.assertEqual(ab["regs"]["GEOM_CTRL"], 0)

        nc = dungeon_walk.run_dry_run(near_clip=True)
        self.assertEqual(nc["steps"], 3)
        self.assertGreater(nc["total_bytes"], 3000)
        self.assertEqual(nc["regs"]["GEOM_CTRL"], 1 << 2)
        self.assertEqual(nc["regs"]["GEOM_ZNEAR"], 0x0080)


class TestRtDungeon(unittest.TestCase):
    def test_json_scene_and_bvh(self):
        self.assertTrue(rt_dungeon.DEFAULT_JSON.is_file())
        spec = json.loads(rt_dungeon.DEFAULT_JSON.read_text())
        self.assertIn("objects", spec)
        self.assertGreaterEqual(len(spec["objects"]), 5)
        self.assertTrue(all(o["type"] == "box" for o in spec["objects"]))
        scene = rt_render.build_scene(str(rt_dungeon.DEFAULT_JSON))
        self.assertGreater(len(scene.tris), 60)
        self.assertGreater(len(scene.bvh), 0)
        self.assertLessEqual(scene.tri_base + len(scene.tri_bytes), rf.RT_SCENE_OFF + rf.RT_SCENE_BYTES)

    def test_rt_render_dry_run_and_sim(self):
        rc_dry = rt_render.main([
            "--dry-run",
            "--scene", str(rt_dungeon.DEFAULT_JSON),
            "--region", "0,0,80,60",
        ])
        self.assertEqual(rc_dry, 0)

        with tempfile.TemporaryDirectory() as td:
            out_png = Path(td) / "sim_32x24.png"
            diff_png = Path(td) / "diff_32x24.png"
            rc_sim = rt_render.main([
                "--sim",
                "--scene", str(rt_dungeon.DEFAULT_JSON),
                "--region", "0,0,32,24",
                "--out", str(out_png),
                "--diff", str(diff_png),
            ])
            self.assertEqual(rc_sim, 0)
            self.assertTrue(out_png.is_file())
            self.assertTrue(diff_png.is_file())

    def test_corridor_render_non_blank_with_walls_floor_shadows(self):
        scene = rt_render.build_scene(str(rt_dungeon.DEFAULT_JSON))
        # Fast center corridor crop (48x48 = 2304 px) spanning sky, walls, floor, and shadows
        res = rf.render_rt_frame(scene, x0=136, y0=96, w=48, h=48)
        self.assertEqual(res["ovf"], 0)
        crop = res["idx"][96:144, 136:184]
        uniq = set(np.unique(crop).tolist())
        # Must show multiple distinct surfaces/shades (walls + floor/shadow + sky)
        self.assertGreaterEqual(len(uniq), 4, f"expected rich corridor detail, got indices {uniq}")


class TestRaycastCpu(unittest.TestCase):
    def test_4bpp_output_and_fov(self):
        im1, idx1 = raycast_cpu.render_frame(px=1.5, pz=1.5, angle=0.31, fov_deg=50.0)
        im2, idx2 = raycast_cpu.render_frame(px=1.5, pz=1.5, angle=0.31, fov_deg=90.0)
        self.assertEqual(im1.mode, "P")
        self.assertEqual(im1.size, (320, 240))
        self.assertEqual(idx1.shape, (240, 320))
        self.assertLessEqual(int(idx1.max()), 15)
        self.assertGreater(int(np.count_nonzero(idx1 != 0)), 30000)
        # Changing FOV must visibly alter the rendered DDA view
        self.assertGreater(int(np.count_nonzero(idx1 != idx2)), 500)

    def test_collision_detection(self):
        self.assertTrue(raycast_cpu.can_move(1.5, 1.5))
        self.assertFalse(raycast_cpu.can_move(0.5, 0.5))
        self.assertFalse(raycast_cpu.can_move(1.10, 1.5, radius=0.22))

    def test_port3_dry_run(self):
        res = raycast_cpu.run_dry_run()
        self.assertEqual(res["bytes"], crac_slides.FB_BYTES)
        self.assertLessEqual(res["max_idx"], 15)
        self.assertEqual(res["regs"]["CTRL"], crac_slides.CTRL_STATIC)
        self.assertEqual(res["regs"]["FB0_BASE"], crac_slides.FB0_DEFAULT)


if __name__ == "__main__":
    unittest.main()
