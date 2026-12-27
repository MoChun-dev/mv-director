"""Optional integration checks, only in temporary CoPulse projects."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import wave

from PIL import Image

SCRIPT = Path(__file__).resolve().parents[1]/"scripts"/"copulse-review.py"


@unittest.skipUnless(shutil.which("copulse"), "needs local CoPulse CLI")
class CoPulse(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        self.manifest = self.dir/"project.copulse.json"
        Image.new("RGB", (48, 48), "orange").save(self.dir/"image.png")
        plan = {"fps": 10, "duration": 2, "shots": [
            {"at": 0, "image": "image.png", "action": "A"},
            {"at": 1, "layout": "image.png", "action": "B"}]}
        (self.dir/"plan.json").write_text(json.dumps(plan))

    def create(self, audio=False):
        cmd = ["copulse", "import", "plan.json"]
        if audio:
            with wave.open(str(self.dir/"silence.wav"), "wb") as wav:
                wav.setparams((1, 2, 16000, 0, "NONE", ""))
                wav.writeframes(bytes(64000))
            cmd.extend(["--audio", "silence.wav"])
        subprocess.run(cmd, cwd=self.dir, check=True, capture_output=True)
        self.snapshot = self.manifest.read_bytes()

    def review(self, *args, code=0):
        result = subprocess.run([sys.executable, "-B", str(SCRIPT), "--project", ".", "--out", "check.png",
                                 "--task", *args], cwd=self.dir, text=True, capture_output=True)
        self.assertEqual(result.returncode, code, result.stderr or result.stdout)
        self.assertEqual(self.manifest.read_bytes(), self.snapshot)
        return json.loads(result.stdout)

    def test_missing_audio_and_video(self):
        self.create()
        result = self.review("timing")
        self.assertEqual((result["tool"], result["status"], result["artifact"]), ("context", "partial", None))
        result = self.review("revision", "--shot", "2", "--video", "absent.mp4")
        self.assertEqual((result["tool"], result["status"]), ("mosaic", "partial"))
        self.assertTrue(any("Layout" in w for w in result["warnings"]))
        self.assertTrue(any("视频" in w for w in result["warnings"]))
        old = Path(result["artifact"]).read_bytes()
        self.assertEqual(self.review("consistency", code=2)["status"], "blocked")
        self.assertEqual(Path(result["artifact"]).read_bytes(), old)

    def test_scope_and_empty(self):
        self.create()
        self.assertEqual(self.review("revision", "--changed")["status"], "empty")
        result = self.review("consistency", "--shot", "1")
        self.assertEqual(result["shots"], [1])
        self.assertEqual(result["status"], "generated")

    @unittest.skipUnless(shutil.which("ffmpeg"), "needs FFmpeg")
    def test_waveform(self):
        self.create(audio=True)
        result = self.review("timing")
        self.assertEqual(result["tool"], "cue-map", result)
        with Image.open(result["artifact"]) as img:
            self.assertEqual(img.size, (1600, 540))

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "needs FFmpeg")
    def test_cut(self):
        self.create()
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=blue:s=64x64:r=10:d=2",
                        "-c:v", "ffv1", "clip.mkv"], check=True, cwd=self.dir)
        result = self.review("revision", "--shot", "2", "--video", "clip.mkv")
        self.assertEqual(result["tool"], "frame-strip", result)
        self.assertEqual(result["frameRange"], [7, 15])


if __name__ == "__main__":
    unittest.main()
