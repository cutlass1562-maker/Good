import json, unittest
from pathlib import Path
import render
class CanonicalTests(unittest.TestCase):
    def test_caption_identity(self):
        data=json.loads(Path(render.__file__).with_name('moon_pilot.json').read_text(encoding='utf-8'))
        self.assertEqual([s[3] for s in render.S],[s['text'] for s in data['scenes']])
        self.assertEqual(sum(s[0] for s in render.S),42)
    def test_scene_layout(self):
        for i in range(len(render.S)):
            self.assertEqual(render.bg(i).size,(540,960))
if __name__=='__main__':
    unittest.main()
