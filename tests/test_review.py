"""Isolated checks with temporary, original images, sound and video."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import wave

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]


class Review(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        self.plan = {"fps": 10, "start": 1, "duration": 1, "style": "ink",
                     "shots": [{"at": 0, "action": "慢慢抬头"}, {"at": .5, "action": "停住看人"}]}

    def cli(self, name, *args, status=0):
        (self.dir/"plan.json").write_text(json.dumps(self.plan), encoding="utf-8")
        cmd = [sys.executable, str(ROOT/"scripts"/(name+".py")), *args]
        r = subprocess.run(cmd, cwd=self.dir, capture_output=True, text=True)
        self.assertEqual(r.returncode, status, r.stderr or r.stdout)
        return r.stdout

    def test_warnings_and_explicit_changes(self):
        self.plan["shots"] = [
            {"at": i*.3, "image": "frame.png", "camera": cam, "motif": "cloud",
             "section": "主歌" if i == 0 else "副歌", "intensity": .6}
            for i, cam in enumerate(["缓推", "zoom in", "push"])]
        self.plan["shots"][1].update(style="sticker", animated=True)
        r = json.loads(self.cli("storyboard-lint", "plan.json", "--strict", status=1))
        self.assertEqual({n["code"] for n in r["notes"]},
                         {"image", "motif", "camera", "poses", "action", "style", "contrast"})
        self.plan["shots"][1].update(styleReason="指定回忆段", keyPoses=["回头", "停住"])
        r = json.loads(self.cli("storyboard-lint", "plan.json", "--repeat", "4"))
        self.assertEqual({n["code"] for n in r["notes"]}, {"action", "contrast"})

    def test_palette_is_independent(self):
        self.plan["shots"][1]["palette"] = "pink"
        r = json.loads(self.cli("storyboard-lint", "plan.json", "--strict"))
        self.assertEqual(r["notes"], [])

    def test_rounded_overlap(self):
        self.plan["shots"][1]["at"] = .04
        self.cli("storyboard-lint", "plan.json", status=2)

    def test_stills_and_non_destructive_output(self):
        for i, color in enumerate(("red", "blue")):
            name = f"still{i}.png"
            Image.new("RGB", (80,60), color).save(self.dir/name)
            self.plan["shots"][i].update(proof=name, reviewCrop=[1,1,40,40])
        args = ["consistency-sheet", "plan.json", "sheet.png", "--crops"]
        self.cli(*args)
        with Image.open(self.dir/"sheet.png") as im:
            self.assertEqual(im.getpixel((180,110)), (255,0,0))
            self.assertEqual(im.getpixel((576,110)), (0,0,255))
        original = (self.dir/"sheet.png").read_bytes()
        self.cli(*args, status=2)
        self.assertEqual((self.dir/"sheet.png").read_bytes(), original)
        self.plan["shots"][0]["reviewCrop"] = [1,1,80,60]
        self.cli("consistency-sheet", "plan.json", "bad.png", "--crops", status=2)

    def test_ordinal_frames_and_crop(self):
        for n in range(10):
            image = Image.new("RGB", (120,80), "black")
            image.paste((n*20,0,0), (40,40,80,80))
            image.save(self.dir/f"{n}.png")
        subprocess.run(["ffmpeg","-v","error","-framerate","10","-i","%d.png",
                        "-c:v","ffv1","cut.mkv"], cwd=self.dir, check=True)
        self.cli("frame-strip","cut.mkv","strip.png","4","7","--crop","40","40","40","40","--native")
        with Image.open(self.dir/"strip.png") as im:
            self.assertEqual([im.getpixel((30+i*52,30))[0] for i in range(3)], [80,100,120])
        self.cli("frame-strip","cut.mkv","bad.png","8","11",status=2)
        self.plan["shots"][1]["reviewFrame"] = 8
        self.cli("consistency-sheet","plan.json","video.png","--video","cut.mkv")
        with Image.open(self.dir/"video.png") as im:
            self.assertEqual([im.getpixel((200+i*396,175))[0] for i in range(2)], [40,160])

    def test_rate_mismatch(self):
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=64x64:r=24:d=1",
                        "-c:v", "ffv1", "cut.mkv"], cwd=self.dir, check=True)
        self.cli("consistency-sheet", "plan.json", "bad.png", "--video", "cut.mkv", status=2)
        self.assertFalse((self.dir/"bad.png").exists())

    def test_song_offset(self):
        with wave.open(str(self.dir/"song.wav"),"wb") as track:
            track.setparams((1,2,16000,0,"NONE",""))
            track.writeframes(bytes(32000) + bytes([0,20,0,236])*8000)
        self.plan["lyrics"] = [[.2,"唱"],[.65,"停"]]
        self.cli("cue-map","plan.json","song.wav","song.png")
        self.cli("cue-map","plan.json","song.wav","excerpt.png","--excerpt")
        with Image.open(self.dir/"song.png") as a, Image.open(self.dir/"excerpt.png") as b:
            self.assertNotEqual(a.getpixel((410,122)), b.getpixel((410,122)))
        self.plan["lyrics"][1][0] = 1
        self.cli("cue-map","plan.json","song.wav","bad.png",status=2)


if __name__ == "__main__":
    unittest.main()
