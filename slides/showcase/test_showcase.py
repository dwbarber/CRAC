#!/usr/bin/env python3
"""Offline checks; run from anywhere after extracting the add-on."""
import sys, unittest
from pathlib import Path
import numpy as np
from PIL import Image
import generate as g
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import crac_slides as c

class ShowcaseTests(unittest.TestCase):
    def test_geometry(self):
        for name,fn in g.MODELS.items():
            with self.subTest(name=name):
                m=fn(); v=np.array(m.vertices); t=np.array(m.faces)
                self.assertTrue(np.isfinite(v).all())
                self.assertLessEqual(len(t)+2,500) # includes backdrop
                self.assertGreaterEqual(t.min(),0); self.assertLess(t.max(),len(v))
                self.assertGreater(np.linalg.norm(np.cross(v[t[:,1]]-v[t[:,0]],v[t[:,2]]-v[t[:,0]]),axis=1).min(),1e-8)
    def test_uv_texture(self):
        uv=c.clamped_uvs(g.HERE/'crate.obj',12)
        self.assertEqual(uv.shape,(12,3,2)); self.assertEqual(uv.min(),0); self.assertEqual(uv.max(),255)
        with Image.open(g.HERE/'crate.png') as im:
            self.assertEqual(im.mode,'P'); self.assertEqual(im.size,(256,256)); self.assertLess(np.array(im).max(),16)
    def test_rays(self):
        self.assertEqual(g.cast(1.5,1.5,1,0)[0],7.5)
        self.assertEqual(g.cast(1.5,1.5,0,-1)[0],.5)
        for a in np.linspace(0,2*np.pi,72):
            view,hits=g.rayview(a); self.assertEqual(len(hits),200)
    def test_slide_bases(self):
        d=c.load_deck(g.HERE.parent/'showcase_gallery.toml'); fonts=c.find_fonts(d)
        for i,s in enumerate(d['slide']):
            if s.get('hybrid'):
                self.assertTrue(c.asset(d,s['model3d']['model']).exists())
                idx,_=c.to_index(c.draw_slide(d,fonts,i,1,False,2),2,fixed=c.slide_palette(s)); x0,y0,x1,y1=c.model_box(s)
                self.assertTrue((idx[y0:y1,x0:x1]==0).all(),s['id'])
            else: c.chip_index(d,fonts,i,2)
if __name__=='__main__': unittest.main()
