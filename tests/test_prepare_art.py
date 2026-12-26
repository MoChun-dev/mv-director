"""Offline adapter tests. The real model and downloads are not needed."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image

SCRIPT = Path(__file__).resolve().parents[1]/"scripts"/"prepare-art.py"
STUB = """
from pathlib import Path
from PIL import Image
import sys
args = sys.argv[1:]
out = Path(args[args.index('--out')+1])
with Path('calls').open('a') as log:
    log.write(str(args.index('--out')) + ':' + args[args.index('--l0')+1] + '\\n')
for p in map(Path,args[:args.index('--out')]):
    im = Image.open(p)
    if Path('opaque').exists():
        im = im.convert('RGB')
    im.save(out / (p.stem + '_esrgan60_l0.png'))
"""


class PrepareArt(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)
        (self.d/"denoise.py").write_text(STUB)
        for folder, color in (("a","red"), ("b","blue")):
            (self.d/folder).mkdir()
            im = Image.new("RGBA", (30,20), color)
            im.putalpha(123)
            im.save(self.d/folder/"still.png")
        self.files = ["a/still.png","b/still.png"]

    def run_cli(self, *args, status=0):
        r = subprocess.run([sys.executable, str(SCRIPT), "--out", "art", *args],
                           env=dict(os.environ, GPT_ANIME_DENOISE_DIR=str(self.d)),
                           cwd=self.d, capture_output=True, text=True)
        self.assertEqual(r.returncode, status, r.stdout+r.stderr)
        if status == 0:
            return json.loads(r.stdout)
        self.assertNotIn("Traceback", r.stderr)

    def test_review_once_cache_and_changed_art(self):
        raw = (self.d/self.files[0]).read_bytes()
        first = self.run_cli(*self.files, "--l0", ".0005")
        self.assertEqual(first["status"], "review_sample")
        self.assertEqual(len(first["images"]), 1)
        self.run_cli(*reversed(self.files), "--accept", status=2)
        ready = self.run_cli(*self.files, "--accept")
        self.assertEqual(ready["status"], "ready")
        self.assertEqual(len(set(ready["images"].values())), 2)
        self.assertEqual(self.run_cli(*self.files), ready)
        self.assertEqual((self.d/"calls").read_text().splitlines(), ["1:0.0005"]*2)
        self.assertEqual(raw, (self.d/self.files[0]).read_bytes())
        Image.new("RGBA", (40,20), "green").save(self.d/self.files[1])
        changed = self.run_cli(*self.files)
        self.assertEqual(changed["status"], "ready")
        self.assertNotEqual(changed["images"], ready["images"])
        self.assertEqual(self.run_cli(*self.files, "--l0", ".001")["status"], "review_sample")

    def test_refuse_bad_alpha_and_second_pass(self):
        (self.d/"opaque").touch()
        self.run_cli(*self.files, status=2)
        self.assertFalse((self.d/"art"/"profile.json").exists())
        (self.d/"opaque").unlink()
        result = self.run_cli(*self.files)
        out = Path(next(iter(result["images"].values())))
        self.run_cli(str(out),status=2)
        Image.new("RGBA",(30,20),"black").save(out)
        self.run_cli(*self.files,"--accept", status=2)

    def test_missing_dependency(self):
        (self.d/"denoise.py").unlink()
        self.run_cli(*self.files, status=2)
        self.assertFalse((self.d/"art").exists())
