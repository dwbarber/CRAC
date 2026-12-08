"""Offline editor regression checks. No board, UART or cracmodel required."""
import copy
import tempfile
import unittest
from pathlib import Path
import tomlkit
from crac_editor import Editor, HERE, preview, serialize, validate

class EditorTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'deck.toml'
        self.raw=(HERE/'deck.toml').read_bytes(); self.path.write_bytes(self.raw)
        self.editor=Editor(self.path); self.state=self.editor.load()
    def test_noop(self):
        self.assertEqual(serialize(self.raw,self.state['data'],self.state['source_ids']),self.raw)
    def test_edit_and_reorder(self):
        self.state['data']['slide'][0]['title']='Revised title'
        self.state['data']['slide'].reverse(); self.state['source_ids'].reverse()
        self.editor.save(self.state)
        self.assertEqual(tomlkit.parse(self.path.read_text()).unwrap(), self.state['data'])
        self.assertEqual(next((self.path.parent/'out/editor-backups').glob('*.toml')).read_bytes(), self.raw)
    def test_concurrent_save(self):
        self.path.write_bytes(self.raw+b'\n# external edit\n')
        with self.assertRaisesRegex(ValueError,'changed on disk'): self.editor.save(self.state)
    def test_preview(self):
        for i in range(len(self.state['data']['slide'])):
            with self.subTest(i=i):
                r=preview(self.state['data'],self.path,i)
                self.assertTrue(r['png'].startswith('data:image/png;base64,'))
    def test_bad_box(self):
        d=copy.deepcopy(self.state['data']); s=next(s for s in d['slide'] if s.get('model3d'))
        s['model3d']['box']=[319,0,3,20]
        with self.assertRaisesRegex(ValueError,'model box'): validate(d)

if __name__=='__main__': unittest.main()
