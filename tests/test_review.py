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

    def test_vocal_lyric_preflight(self):
        def check(status=0):
            result = self.cli("storyboard-lint", "plan.json", "--director", "--check-lyrics",
                              status=status)
            if not status:
                return json.loads(result)["lyrics"]

        self.plan["lyrics"] = []
        check(2)  # A missing classification is not an instrumental.
        self.plan["hasVocals"] = True
        check(2)
        self.plan["lyrics"] = [[.1, "  "]]
        check(2)
        self.plan["lyrics"] = [[.1, "Test"], [.9, ""]]
        self.assertEqual(check()["lines"], [dict(cue=1, first=1, end=9, shots=[1, 2])])
        proof = check()["trackAudit"]
        self.assertEqual((proof["engine"], proof["cues"], proof["movingCues"]), ("canvas", 1, [1]))
        self.plan["typography"] = {"cues": []}
        check(2)  # Empty override masks timed lyrics.
        self.plan["typography"] = {"enter": "cut", "exit": "cut"}
        check(2)
        self.plan["lyricMode"] = "static"
        self.assertEqual(check()["mode"], "static")
        self.plan.update(lyricMode="off", lyrics=[])
        self.assertFalse(check()["lines"])
        del self.plan["lyricMode"]
        self.plan["hasVocals"] = False
        self.assertEqual(check()["mode"], "off")
        self.plan.update(hasVocals=True, typography={"cues": [
            dict(at=.5, end=.9, text="Test", enter="cut", exit="cut",
                 tokens=["Te", "st"], onsets=[.5, .7])]})
        self.assertEqual(check()["lines"][0]["shots"], [2])

    def test_custom_renderer_checks_timing_without_inventing_glyph_motion(self):
        self.plan.update(hasVocals=True, typography={"renderer":"custom", "enter":"project-specific"},
                         lyrics=[[.1, "Test"], [.9, ""]])
        def check(status=0):
            return self.cli("storyboard-lint", "plan.json", "--director", "--check-lyrics", status=status)
        report = json.loads(check())["lyrics"]
        self.assertEqual(report["lines"], [dict(cue=1, first=1, end=9, shots=[1, 2])])
        self.assertEqual((report["renderer"], report["motion"]), ("custom", "unverified"))
        self.assertNotIn("trackAudit", report)
        self.plan["typography"]["renderer"]="typo"
        check(2)
        self.plan["typography"]["renderer"]="custom"
        self.plan["lyrics"]=[]
        check(2)
        self.plan["typography"]["cues"]=[dict(at=.2,end=.1,text="Test")]
        check(2)

    def test_canvas_preflight_uses_clip_time_and_actual_frames(self):
        self.plan.update(width=320, height=180, hasVocals=True, end=2,
                         shots=[[1, "start"]], lyrics=[[1.1, "Line"], [1.9, ""]])
        report = json.loads(self.cli("storyboard-lint","plan.json","--check-lyrics"))
        self.assertEqual(report["lyrics"]["trackAudit"]["width"],320)
        self.plan["typography"] = dict(cues=[dict(at=.1,end=.9,text="AB",
            tokens=["A","B"],onsets=[.1,.89])])
        self.cli("storyboard-lint","plan.json","--check-lyrics",status=2)
        self.plan["typography"] = dict(enter="not-a-recipe")
        self.cli("storyboard-lint","plan.json","--check-lyrics",status=2)
        self.plan["hasVocals"]=False
        self.cli("storyboard-lint","plan.json","--check-lyrics",status=2)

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

    def test_director_background_and_shake(self):
        self.plan["shots"][0].update(sceneMode="3d", sceneAction="推近", camera="3D",
             accents=[dict(frame=f, via="shake", event="震动") for f in range(3)])
        self.plan["shots"][1].update(sceneMode="still")
        r = json.loads(self.cli("storyboard-lint", "plan.json", "--director", "--strict", status=1))
        self.assertTrue({"sceneAction", "reveal", "still", "impactRun", "shakeOnly"}
                        <= {n["code"] for n in r["notes"]})
        self.assertEqual(r["accents"]["shakeOnly"], 3)
        self.plan["shots"][0]["accents"][2]["frame"] = 5
        self.cli("storyboard-lint", "plan.json", "--director", status=2)

    def test_spaced_impacts_with_primary_actions(self):
        self.plan["duration"] = 7
        self.plan["shots"][1]["at"] = 3
        for s in self.plan["shots"]:
            s.update(sceneMode="2d", sceneAction="线变直", impactFrames=[0, 16], fx=["hit"],
                     accents=[dict(frame=f, via="scene", event="线变直", shake=(f == 0))
                              for f in [0, 8, 16, 24]])
        def review():
            return json.loads(self.cli("storyboard-lint", "plan.json", "--director"))
        r = review()
        self.assertEqual(r["accents"], dict(marked=8, withImpact=4, shakeOnly=0, impactCount=4))
        self.assertEqual([n["code"] for n in r["notes"] if n["code"].startswith("impact")], ["impactDense"])
        self.plan["shots"][1]["impactFrames"] = [0, 30]
        self.assertNotIn("impactDense", {n["code"] for n in review()["notes"]})
        self.plan["shots"][1]["impactFrames"] = [0, 40]
        self.cli("storyboard-lint", "plan.json", "--director", status=2)

    def test_director_hold_and_physical_reveal(self):
        self.plan["shots"][0].update(sceneMode="still", stillReason="等铃响", camera="固定",
            role="等候", framing="全景", handoff="车门", poseId="seat", motif="车", animated=False,
            accents=[dict(frame=3, via="hold", event="脚步忽然停下")])
        self.plan["shots"][1].update(sceneMode="3d", sceneAction="车门滑开", camera="穿门",
            role="揭晓", framing="中景", reveal="车厢空无一人")
        r = json.loads(self.cli("storyboard-lint", "plan.json", "--director", "--strict"))
        self.assertEqual(r["notes"], [])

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

    def test_absolute_pairs_and_marks(self):
        self.plan = {"fps": 10, "start": 12.3, "end": 13.3,
                     "shots": [[12.3,"静候"], [12.81,"进门", {"role":"相遇","framing":"近景","reviewFrame":6}]],
                     "lyrics": [[12.4,"风"],[13.1,""]]}
        result = json.loads(self.cli("storyboard-lint", "plan.json", "--director"))
        self.assertEqual(result["fields"]["role"], 1)
        self.assertEqual(next(n for n in result["notes"] if n["code"] == "role")["shots"], [1])
        with wave.open(str(self.dir/"audio.wav"),"wb") as a:
            a.setparams((1,2,16000,0,"NONE",""))
            a.writeframes(bytes(32000))
        self.cli("cue-map","plan.json","audio.wav","map.png","--excerpt")
        subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=s=64x64:r=10:d=1",
                        "-c:v","ffv1","cut.mkv"], cwd=self.dir, check=True)
        self.cli("consistency-sheet","plan.json","sheet.png","--video","cut.mkv")
        self.plan["shots"][1][2]["reviewFrame"] = 5
        self.cli("consistency-sheet","plan.json","bad.png","--video","cut.mkv",status=2)

    def test_ambiguous_and_invalid_times(self):
        for extra in ({"duration": 2}, {"lyrics": [[0.1,"错位"]]}, {"lyrics":[[2,"越界"]]},
                      {"shots": [[1,"开场"], {"at":.5}]}, {"shots":[[1,"开场",{"at":0}]]},
                      {"shots":[[1,"开场"],[1.99,"无帧"]]}, {"end":False}):
            self.plan = dict({"fps": 10, "start": 1, "end": 2, "shots":[[1,"开场"]]}, **extra)
            self.cli("storyboard-lint","plan.json",status=2)

    def test_director_coverage_and_repeats(self):
        self.plan["shots"] = [
            {"at":i*.2,"action":"持伞","role":"交代天气","framing":size,"poseId":"umbrella",
             "camera":"固定","handoff":"视线","motif":"雨","animated":False}
            for i,size in enumerate(["近景","近景","近景","远景"])]
        result = json.loads(self.cli("storyboard-lint","plan.json","--director","--strict",status=1))
        warnings = {n["code"]:n["shots"] for n in result["notes"]}
        self.assertEqual(warnings["framing"],[1,2,3])
        self.assertEqual(warnings["poseId"],[1,2,3,4])
        self.assertEqual(result["fields"]["animated"],4)
        self.assertNotIn("role",warnings)

    def test_templates_and_thin_plan(self):
        result = json.loads(self.cli("storyboard-lint", ROOT/"assets/timeline-template.json",
                                     "--director", "--strict"))
        self.assertEqual(result["fields"]["handoff"], result["shots"]-1)
        self.plan = {"fps": 30, "start": 9, "end": 12, "shots": [[9, "等待"], [10, "推门"]]}
        result = json.loads(self.cli("storyboard-lint", "plan.json", "--director"))
        self.assertTrue(any(n["code"]=="coverage" for n in result["notes"]))
        self.assertEqual(result["fields"]["motif"], 0)
        self.assertFalse(any(n["code"]=="motif" for n in result["notes"]))

    def test_motion_pairs(self):
        for name, rate in (("red",10),("blue",10),("green",12)):
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i",f"color={name}:s=64x64:r={rate}:d=1",
                            "-c:v","ffv1",f"{name}.mkv"], cwd=self.dir, check=True)
        args = ["frame-strip","red.mkv","ab.png","0","8","--step","4","--compare"]
        subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=s=128x64:r=10:d=1",
                        "-c:v","ffv1","wide.mkv"], cwd=self.dir, check=True)
        self.cli(*args,"green.mkv",status=2)
        self.cli(*args,"wide.mkv",status=2)
        self.cli(*args,"blue.mkv","--cols","3",status=2)
        self.cli(*args,"blue.mkv","--step","0",status=2)
        self.cli(*args,"blue.mkv")
        with Image.open(self.dir/"ab.png") as im:
            self.assertEqual(im.size,(1596,272))
            for i in range(4):
                rgb=im.getpixel((204+i*396,120))
                self.assertGreater(rgb[2 if i%2 else 0],240)
        self.cli(*args,"blue.mkv",status=2)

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
