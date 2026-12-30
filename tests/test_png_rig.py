"""Test actual emitted pixels, invalid inputs and decision boundaries on synthetic marks."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import wave

import numpy as np
from PIL import Image

SCRIPTS = Path(__file__).resolve().parents[1]/"scripts"
sys.path.insert(0,str(SCRIPTS))
from live2d import ASSETS, compile_clip, read
from performance_audit import audit


def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


class PNG(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        # Calibration marks on transparent film. A static textured boundary is
        # included so a zero-leak measurement actually tests registration.
        for name,exposure in (("a",24),("b",31)):
            card = Image.new("RGBA",(128,96))
            card.paste("#eeaa66",(4,9,62,75))
            card.paste("#231722",(10,55,46,60))
            card.paste("#191945",(20,51,28,75))
            if name=="a":
                card.paste("#eeeefa",(13,24,43,34))
                card.paste("#193477",(25,24,31,34))
            card.paste("#171213",(13,exposure,43,exposure+2))
            card.paste("#e48552",(84,4,93,88))
            card.save(self.dir/(name+".png"))
        cue = dict(fps=12,duration=2,events=[
            dict(name="slow_blink",at=.4,duration=.7),
            dict(name="glance",at=.3,duration=1.2),
            dict(name="hair_sway",at=0,duration=2)])
        clip = compile_clip(cue,read(ASSETS/"actions.json"))[0]
        self.save("m.json",clip)
        self.rig = dict(image="a.png",closed="b.png",motion="m.json",frames=24,mouthBox=[9,52,39,12],
            eyes=[dict(id="lid",param="ParamEyeLOpen",box=[8,18,40,22],
                edge=[[11,24,31],[44,24,31]],
                gaze=dict(x="ParamEyeBallX",travel=[6,0],aperture=[[15,27],[41,27],[41,33],[15,33]],
                          iris=[[25,27],[31,27],[31,33],[25,33]]))],
            strands=[dict(id="tip",param="ParamHairSide",root=[88,16],tip=[88,81],
                angle=17,delay=.08,matte=[[77,12],[98,12],[106,94],[70,94]])])
        self.shot=dict(at=0,fx=[],pngRig="bind.json",motionParts=["lid","tip"],
            expression=dict(visible="keep the target in sight",observedMouth="closed",roi=[8,15,43,30]),animated=True,
            keyPoses=["wait","follow"],poseId="a",camera="fixed",action="wait",role="first",framing="close")
        self.plan=dict(width=128,height=96,duration=2,fps=12,bpm=100,hasVocals=False,
            colors=["#252734","#eeeeee","#123456","#dede2e"],shots=[self.shot])

    def save(self,name,obj):
        (self.dir/name).write_text(json.dumps(obj),encoding="utf8")

    def run_cli(self,cmd,*args,code=0):
        self.save("bind.json",self.rig)
        self.save("plan.json",self.plan)
        proc=subprocess.run(["node" if cmd.endswith("cjs") else sys.executable,SCRIPTS/cmd,*args],
            cwd=self.dir,capture_output=True,text=True)
        self.assertEqual(proc.returncode,code,proc.stderr or proc.stdout[:500])
        return proc.stderr if code==2 else proc.stdout

    def render(self):
        self.run_cli("render.cjs","plan.json","film.mp4","--trace","trace.json")
        return read(self.dir/"trace.json")

    def audit_video(self,*args,code=0):
        return json.loads(self.run_cli("storyboard-lint.py","plan.json","--creative",
            "--video","film.mp4","--motion","trace.json",*args,code=code))

    def test_registered_motion_reaches_both_layers(self):
        t=self.render()
        self.assertEqual(t["videoSha256"],sha(self.dir/"film.mp4"))
        self.run_cli("render.cjs","plan.json","hold.mp4","--freeze-png")
        report=self.audit_video("--acting-sheet","display.png","--held-video","hold.mp4")
        self.assertTrue((self.dir/"display.png").exists())
        self.assertEqual(report["performance"]["blocking"],[])
        self.assertEqual(report["performance"]["png"][0]["parts"],["lid","tip"])
        shot=t["shots"]["1"]
        self.assertEqual(len(shot["pngFace"]["projection"]),24)
        self.assertEqual(len(shot["pngFace"]["mouthSha256"]),64)
        self.assertEqual(len(shot["pngGaze"]["lid"]),24)
        self.assertEqual(report["screen"]["heldComparison"][0]["face"]["leakFrames"],[])
        self.assertEqual(report["screen"]["heldComparison"][0]["face"]["mouthFrames"],24)
        self.assertEqual(shot["pngFrames"],list(range(24)))
        self.assertEqual([k for k,h in shot["pngIntegrity"] if len(h)==64],list(range(24)))
        self.assertTrue(all(shot["pngVisible"]))
        self.assertEqual(len({tuple(p) for p in shot["pins"]["tip"]}),1)
        for part in ["lid","tip"]:
            self.assertGreater(max(shot["pngActivity"][part]),20)
            self.assertEqual(shot["pngActivity"][part][0],0)
        for target,active,locked in (("tip",[65,52,45,40],[9,20,38,20]),
                                      ("lid",[9,20,38,20],[65,52,45,40])):
            self.save("proof.json",dict(window=[0,24],active=dict(mover=active),
                                         protect=dict(kept=locked,joint=[7,49,44,22])))
            result=json.loads(self.run_cli("local-proof.py","proof.json","--plan","plan.json",
                                          "--solo","--freeze",target,"--strict"))
            for label in ("kept","joint"):
                self.assertEqual(result["regions"][label]["peakFraction"],0)
                self.assertEqual(result["regions"][label]["shiftTest"]["weakFrames"],0)

    def test_frozen_composite_retains_other_layers(self):
        self.render()
        self.assertIn("missingHeld",{n["code"] for n in self.audit_video(code=1)["notes"]})
        self.run_cli("render.cjs","plan.json","held.mp4","--freeze-png")
        report=self.audit_video("--held-video","held.mp4","--compare-video","film.mp4",
                                "--page","side-by-side.html")
        page=(self.dir/"side-by-side.html").read_text(encoding="utf-8")
        data=json.loads(page.split("const D=",1)[1].split("\nif (D)",1)[0])
        self.assertEqual([row["label"] for row in data["alternatives"]],["冻结局部","上一版"])
        self.assertEqual(len(data["groups"]["局部对照"]),1)
        self.run_cli("storyboard-lint.py","plan.json","--video","film.mp4","--compare-video",
                     "held.mp4","--page","bad.html","--embed-video",code=2)
        result=report["screen"]["heldComparison"][0]
        self.assertGreater(result["peakPixels"],0)
        self.assertGreater(result["roiPeakPixels"],0)
        # A real movement log can still be paired with two identical videos.
        report=self.audit_video("--held-video","film.mp4",code=1)
        self.assertIn("noScreenMotion",{n["code"] for n in report["notes"]})
        self.assertIn("noScreenGaze",{n["code"] for n in report["notes"]})
        self.assertEqual(report["performance"]["blocking"],[1])

    def test_single_png_gaze_no_lid(self):
        self.rig.pop("closed")
        for k in ("param","edge"):
            self.rig["eyes"][0].pop(k)
        self.rig["eyes"][0]["gaze"].update(sclera=[17,29],
            iris=[[25,27],[31,27],[31,33],[25,33]])
        self.run_cli("rig-guide.cjs","bind.json","guide.png")
        self.assertTrue((self.dir/"guide.png").exists())
        result=self.render()["shots"]["1"]
        self.assertEqual(result["pngRig"]["bindings"]["lid"]["params"],["ParamEyeBallX"])
        self.assertGreater(max(result["pngActivity"]["lid"]),0)
        self.run_cli("render.cjs","plan.json","hold.mp4","--freeze-png")
        self.audit_video("--held-video","hold.mp4")
        # Pupil vacates its old location. Lashes do not follow the gaze.
        self.run_cli("png-rig.cjs","bind.json","frames")
        pos=max(range(24),key=lambda f:result["parts"]["lid"][f][0])
        with Image.open(self.dir/"frames"/f"{pos:06}.png") as im:
            self.assertEqual(im.getpixel((25,29)),(238,238,250,255))
            self.assertEqual(im.getpixel((25,24)),(23,18,19,255))
        for point in ([1,2],[128,1],[4.5,4]):
            self.rig["eyes"][0]["gaze"]["sclera"]=point
            self.run_cli("png-rig.cjs","bind.json","bad",code=1)

    def test_vertical_gaze_never_extrudes_the_lash_across_the_newly_exposed_iris(self):
        # A one-pixel dark line touches the aperture. Copying the nearest
        # vertical colour when the iris emerges would drag it down the eye.
        with Image.open(self.dir/"a.png") as card:
            card.paste("#090411",(25,27,31,28))
            card.save(self.dir/"rim.png")
        self.rig.update(image="rim.png",strands=[],eyes=[
            dict(id="pupil",box=[8,18,40,22],gaze=dict(y="ParamEyeBallY",travel=[0,3],
                aperture=[[15,27],[41,27],[41,33],[15,33]],disc=[27.5,29.5,3.5,5]))])
        clip,_=compile_clip(dict(fps=12,duration=2,parameterKeys={
            "ParamEyeBallY":[[0,0],[8,1],[18,1],[24,0]]}),read(ASSETS/"actions.json"))
        self.save("m.json",clip)
        self.run_cli("png-rig.cjs","bind.json","iris")
        def frame(f):
            with Image.open(self.dir/"iris"/f"{f:06}.png") as img:
                return np.array(img)
        rest,down=frame(0),frame(12)
        self.assertTrue(np.array_equal(rest[:27],down[:27]))
        self.assertTrue(np.array_equal(rest[33:],down[33:]))
        self.assertGreater(int(down[28:30,27:29,2].min()),80)
        self.assertTrue(np.array_equal(down,frame(16)))

    def test_two_eyes_can_track_one_target(self):
        # Conjugate eye motion has constant separation, unlike a rigid sprite.
        with Image.open(self.dir/"a.png") as im:
            im.paste(im.crop((8,18,48,40)),(68,18))
            im.save(self.dir/"pair.png")
        self.rig.update(image="pair.png",strands=[],eyes=[
            dict(id=name,box=[8+dx,18,40,22],gaze=dict(x="ParamEyeBallX",travel=[6,0],
                 aperture=[[15+dx,27],[41+dx,27],[41+dx,33],[15+dx,33]],disc=[27.5+dx,29.5,3.5,5]))
            for name,dx in (("left",0),("right",60))])
        self.shot.update(motionParts=["left","right"])
        self.run_cli("finish.py","plan.json","result")
        result=read(self.dir/"result/review.json")
        self.assertNotIn("rigidParts",{n["code"] for n in result["notes"]})
        self.assertTrue(result["evidence"]["pngScreenCompared"])
        for name in ("final.mp4","held.mp4","review.html","acting.png","faces.png","motion.json"):
            self.assertTrue((self.dir/"result"/name).exists())
        self.rig["eyes"][1]["gaze"]["travel"]=[-6,0]
        self.run_cli("png-rig.cjs","bind.json","diverged",code=1)
        self.assertFalse((self.dir/"result/clean.mp4").exists())
        before=sha(self.dir/"result/final.mp4")
        self.run_cli("finish.py","plan.json","result",code=2)
        self.assertEqual(before,sha(self.dir/"result/final.mp4"))

    def test_hold_can_move_only_one_strand_and_keep_the_eyes_and_shoulder(self):
        self.rig.update(eyes=[],protect={"focus":[10,22,36,14],"shoulder":[14,65,21,7]})
        self.shot["motionParts"]=["tip"]
        self.shot["expression"]["eyeBeats"]=[]
        trace=self.render()
        t=trace["shots"]["1"]
        self.assertNotIn("pngGaze",t)
        self.assertNotIn("pngLids",t)
        self.assertEqual(set(t["pngFace"]["protectedSha256"]),{"shoulder","focus"})
        self.run_cli("render.cjs","plan.json","hold.mp4","--freeze-png")
        report=self.audit_video("--held-video","hold.mp4")
        self.assertEqual(report["performance"]["eyeRhythm"]["shots"][0]["measured"],
                         dict(shift=[],blink=[],other=[]))
        self.assertNotIn("quietFace",{r["code"] for r in report["notes"]})
        stats=report["screen"]["heldComparison"][0]["face"]["protected"]["shoulder"]
        self.assertEqual(stats["frames"],24)
        self.assertFalse(stats["reviewFrames"])
        t["pngFace"].pop("protectedSha256")
        self.save("trace.json",trace)
        report=self.audit_video("--held-video","hold.mp4",code=1)
        self.assertIn("unverifiedProtect",{r["code"] for r in report["notes"]})

    def test_held_gaze_forbids_automatic_lid_and_gaze_bindings(self):
        self.shot["expression"]["eyeBeats"]=[]
        self.render()
        self.run_cli("render.cjs","plan.json","hold.mp4","--freeze-png")
        report=self.audit_video("--held-video","hold.mp4",code=1)
        self.assertIn("eyeHoldConflict",{r["code"] for r in report["notes"]})

    def test_guards_reject_matte_and_postpass_overlap_in_source_space(self):
        self.rig["protect"]={"shoulder":[85,74,6,4]}
        self.run_cli("png-rig.cjs","bind.json","overlap",code=1)
        self.assertFalse((self.dir/"overlap").exists())
        self.rig["protect"]={"shoulder":[14,65,21,7]}
        self.save("bind.json",self.rig)
        script="""
          const {openRig}=require(process.argv[1])
          ;(async()=>{
            const r=await openRig("bind.json"),trace={}
            r.observe(r.frame(0,{trace}),trace,[1.3,0,0,1.3,76,13])
            const a=r.frame(1,{trace})
            const ctx=a.getContext("2d")
            ctx.fillStyle="#123456";ctx.fillRect(24,68,1,1)
            r.observe(a,trace,[1.45,0,0,1.45,90,9])
          })().catch(e=>{console.error(e.message);process.exitCode=1})
        """
        proc=subprocess.run(["node","-e",script,SCRIPTS/"png-rig.cjs"],cwd=self.dir,capture_output=True,text=True)
        self.assertEqual(proc.returncode,1)
        self.assertIn("Protected region changed: shoulder",proc.stderr)

    def test_three_registered_exposures_are_independent_and_visible(self):
        eye=self.rig["eyes"][0]
        del eye["edge"],eye["gaze"]
        a=Image.open(self.dir/"a.png").convert("RGBA")
        a.paste("#eeaa66",(13,24,43,29))
        a.paste("#171213",(13,28,43,30))
        a.save(self.dir/"half.png")
        self.rig.update(half="half.png")
        keys=[[0,0],[5,0],[6,-.5],[7,-1],[8,-1],[9,-.5],[10,0],[24,0]]
        clip=compile_clip(dict(fps=12,duration=2,parameterKeys={"ParamEyeLOpen":keys},
                               events=[dict(name="hair_sway",at=0,duration=2)]),read(ASSETS/"actions.json"))[0]
        self.save("m.json",clip)
        self.shot["expression"].update(eyeBeats=[dict(kind="blink",frame=7,why="release")])
        t=self.render()["shots"]["1"]
        self.assertEqual(t["pngLids"]["lid"][5:11],[1,.5,0,0,.5,1])
        self.assertEqual(t["pngRig"]["halfSha256"],sha(self.dir/"half.png"))
        self.run_cli("render.cjs","plan.json","hold.mp4","--freeze-png")
        report=self.audit_video("--held-video","hold.mp4")
        face=report["screen"]["heldComparison"][0]["face"]
        for k,name in [("lids","lid"),("half","lid"),("strands","tip")]:
            self.assertGreater(face[k][name]["peakPixels"],0)
        self.assertFalse(face["leakFrames"])
        self.assertEqual([e["frame"] for e in face["blinkEvents"]],[7])
        coverage=report["performance"]["blinkCoverage"]["actors"][0]
        self.assertEqual(coverage["confirmed"],[7])
        # A change to only the intermediate cel must invalidate the prior trace.
        a.paste("#231722",(16,29,35,31))
        a.save(self.dir/"half.png")
        bad=self.audit_video("--held-video","hold.mp4",code=1)
        self.assertIn("unboundRig",{q["code"] for q in bad["notes"]})

    def test_blink_then_gaze_can_share_rig_but_not_same_exposure(self):
        eye=self.rig["eyes"][0]
        del eye["edge"]
        eye["gazeAfterBlink"]=True
        with Image.open(self.dir/"a.png") as pic:
            pic.paste("#eeaa66",(13,24,43,29))
            pic.paste("#171213",(13,28,43,30))
            pic.save(self.dir/"half.png")
        self.rig["half"]="half.png"
        def curves(move):
            blink=[[0,0],[5,0],[6,-.5],[7,-1],[8,-1],[9,-.5],[10,0],[24,0]]
            track=[[0,0],[move,0],[move+3,.7],[23,.7],[24,0]]
            cue=dict(fps=12,duration=2,parameterKeys={"ParamEyeLOpen":blink,"ParamEyeBallX":track},
                     events=[dict(name="hair_sway",at=0,duration=2)])
            self.save("m.json",compile_clip(cue,read(ASSETS/"actions.json"))[0])
        curves(11)
        self.shot["expression"].update(eyeBeats=[dict(kind="blink",frame=7,why="decision"),
            {"kind":"shift","frame":14,"why":"turn","from":"table","to":"door"}])
        self.render()
        self.run_cli("render.cjs","plan.json","hold.mp4","--freeze-png")
        report=self.audit_video("--held-video","hold.mp4")
        self.assertEqual(report["performance"]["blinkCoverage"]["actors"][0]["confirmed"],[7])
        self.assertEqual(report["performance"]["eyeRhythm"]["shots"][0]["measured"]["shift"],[14])
        curves(4)
        self.run_cli("png-rig.cjs","bind.json","conflict",code=1)

    def test_held_control_catches_second_missing_blink_in_same_shot(self):
        eye=self.rig["eyes"][0]
        del eye["edge"],eye["gaze"]
        blink=[[0,0],[3,0],[4,-1],[5,-1],[6,0],[15,0],[16,-1],[17,-1],[18,0],[24,0]]
        cue=dict(fps=12,duration=2,parameterKeys={"ParamEyeLOpen":blink},
                 events=[dict(name="hair_sway",at=0,duration=2)])
        self.save("m.json",compile_clip(cue,read(ASSETS/"actions.json"))[0])
        self.shot["expression"].update(eyeBeats=[dict(kind="blink",frame=f,why="decision") for f in (4,16)])
        self.render()
        self.run_cli("render.cjs","plan.json","hold.mp4","--freeze-png")
        good=self.audit_video("--held-video","hold.mp4")
        self.assertEqual(good["performance"]["blinkCoverage"]["actors"][0]["confirmed"],[4,16])
        # An incorrect reference leaves the second blink unfrozen. Its peak
        # from the first event and visible hair are not proof of the second.
        subprocess.run(["ffmpeg","-v","error","-i","hold.mp4","-i","film.mp4","-filter_complex",
            "[0:v][1:v]overlay=enable='gte(n,13)'","-crf","8","-pix_fmt","yuv420p","wrong.mp4"],
            cwd=self.dir,check=True)
        bad=self.audit_video("--held-video","wrong.mp4",code=1)
        self.assertIn("blinkUnconfirmed",{r["code"] for r in bad["notes"]})
        self.assertEqual(bad["performance"]["blinkCoverage"]["actors"][0]["confirmed"],[4])

    def test_half_cel_cannot_duplicate_an_endpoint_or_conflict_with_iris(self):
        e=self.rig["eyes"][0]
        self.rig.update(half="a.png")
        self.save("bind.json",self.rig)
        def bad():
            run=subprocess.run(["node","-e","require(process.argv[1]).openRig('bind.json')",SCRIPTS/"png-rig.cjs"],
                               cwd=self.dir,capture_output=True,text=True)
            self.assertNotEqual(run.returncode,0)
            return run.stderr
        self.assertIn("edge 或 gaze",bad())
        del e["edge"],e["gaze"]
        for endpoint in ("a","b"):
            self.rig.update(half=endpoint+".png")
            self.save("bind.json",self.rig)
            self.assertIn("Half lid needs a distinct",bad())

    def test_visible_hair_cannot_substitute_for_a_hidden_blink_or_vice_versa(self):
        from face_review import FaceReview
        from screen_review import connected_count
        self.save("bind.json",self.rig)
        r=self.render()["shots"]["1"]
        matrix=[1,0,0,1,0,0]
        r["pngFace"]["projection"]=[matrix]*24
        f=FaceReview(self.dir,self.shot,r,(128,96))
        pixels=np.asarray(Image.open(self.dir/"a.png"))[:,:,:3]
        mask=np.zeros((96,128),dtype=bool)
        mask[24:30,18:32]=True
        for i in range(24):
            f.observe(i,i,pixels,mask,connected_count)
        self.assertIn("noScreenHair",f.finish(1,lambda *a:None)["blocking"])
        mask.fill(False)
        mask[49:56,84:91]=True
        f=FaceReview(self.dir,self.shot,r,(128,96))
        for i in range(24):
            f.observe(i,i,pixels,mask,connected_count)
        self.assertIn("noScreenLid",f.finish(1,lambda *a:None)["blocking"])

    def test_blink_record_and_lid_mask(self):
        eye=self.rig["eyes"][0]
        del eye["gaze"]
        eye["lidMatte"]=[[21,19],[42,19],[42,37],[21,37]]
        self.rig["protect"]={"fringe":[13,23,7,12]}
        t=self.render()["shots"]["1"]
        self.assertNotIn("pngGaze",t)
        self.assertLess(min(t["pngLids"]["lid"]),.1)
        self.run_cli("render.cjs","plan.json","hold.mp4","--freeze-png")
        report=self.audit_video("--held-video","hold.mp4")
        k=report["performance"]["eyeRhythm"]["shots"][0]["measured"]
        self.assertEqual(len(k["blink"]),1)
        self.assertEqual(k["shift"],[])
        self.assertGreater(report["screen"]["heldComparison"][0]["face"]["lids"]["lid"]["peakPixels"],0)

    def test_custom_postpass_cannot_move_mouth_after_the_rig(self):
        self.save("bind.json",self.rig)
        # Use a differently named, one-pixel actor-local pass after frame().
        script="""
          const {openRig}=require(process.argv[1])
          ;(async()=>{
            const r=await openRig("bind.json"),trace={}
            const a=r.frame(0,{trace})
            const ctx=a.getContext("2d")
            ctx.fillStyle="#123456";ctx.fillRect(31,56,1,1)
            r.observe(a,trace,[1,0,0,1,0,0])
          })().catch(e=>{console.error(e.message);process.exitCode=1})
        """
        proc=subprocess.run(["node","-e",script,SCRIPTS/"png-rig.cjs"],cwd=self.dir,capture_output=True,text=True)
        self.assertEqual(proc.returncode,1)
        self.assertIn("Mouth pixels changed",proc.stderr)

    def test_custom_hair_without_any_guard_prompts_a_solo_test(self):
        self.rig["strands"]=[]
        self.shot["motionParts"]=["lid","hair"]
        report=json.loads(self.run_cli("storyboard-lint.py","plan.json","--creative"))
        self.assertIn("hairIsolation",{n["code"] for n in report["notes"]})
        self.assertIn("eyeUnplanned",{n["code"] for n in report["notes"]})
        self.rig["protect"]={"shoulder":[14,65,21,7]}
        report=json.loads(self.run_cli("storyboard-lint.py","plan.json","--creative"))
        self.assertNotIn("hairIsolation",{n["code"] for n in report["notes"]})

    def test_renamed_driver_missing_observation_and_blink_only_motion(self):
        trace=self.render()
        self.run_cli("render.cjs","plan.json","hold.mp4","--freeze-png")
        row=trace["shots"]["1"]
        row["parameters"]={"lip":[0]*24}
        row.pop("pngFace")
        row["pngGaze"]["lid"]=[[dx,dy,0] for dx,dy,n in row["pngGaze"]["lid"]]
        self.save("trace.json",trace)
        result=self.audit_video("--held-video","hold.mp4",code=1)
        self.assertTrue({"mouthMotion","unverifiedFace","unverifiedMouth","noIrisMotion"}
                        <={n["code"] for n in result["notes"]})

    def test_screen_blocks_misplaced_eye_and_lip_projection(self):
        trace=self.render()
        self.run_cli("render.cjs","plan.json","hold.mp4","--freeze-png")
        row=trace["shots"]["1"]
        # The reported eye now points into a blank area. Hair still moves.
        row["pngFace"]["projection"]=[[1,0,0,1,0,-28] for _ in range(24)]
        self.save("trace.json",trace)
        result=self.audit_video("--held-video","hold.mp4",code=1)
        codes={n["code"] for n in result["notes"]}
        self.assertIn("noScreenGaze",codes)
        self.assertIn("mouthLeak",codes)
        self.assertNotIn("noScreenMotion",codes)

    def test_aperture_only_mouth_overlap_and_aliased_curves(self):
        self.rig["eyes"][0]["gaze"].pop("iris")
        self.run_cli("png-rig.cjs","bind.json","noIris",code=1)
        gaze=self.rig["eyes"][0]["gaze"]
        gaze.update(iris=gaze["aperture"],sclera=[17,26])
        self.run_cli("png-rig.cjs","bind.json","wholeEye",code=1)
        gaze.pop("iris")
        self.rig["eyes"][0]["gaze"]["disc"]=[28,30,3,5]
        self.rig["mouthBox"]=[15,24,29,7]
        self.run_cli("png-rig.cjs","bind.json","overlap",code=1)
        self.rig["mouthBox"]=[9,52,39,12]
        motion=read(self.dir/"m.json")
        motion["Curves"][0]["Id"]="ParamMouthOpenY"
        self.save("m.json",motion)
        self.run_cli("png-rig.cjs","bind.json","oral",code=1)

    def test_eyelid_stays_fixed_while_the_disc_turns(self):
        self.rig.pop("closed")
        eye=self.rig["eyes"][0]
        for k in ("param","edge"):
            eye.pop(k)
        eye["gaze"].pop("iris")
        eye["gaze"].update(disc=[27.5,29.5,3.5,5,0],sclera=[18,29])
        images=json.loads(self.run_cli("face-proof.cjs","plan.json","zoom.png"))
        self.assertEqual(images,["zoom.png"])
        self.run_cli("face-proof.cjs","plan.json","zoom.png",code=1)
        self.run_cli("png-rig.cjs","bind.json","frames")
        def mark(f):
            with Image.open(self.dir/"frames"/f"{f:06}.png") as im:
                return np.asarray(im.convert("RGB"),dtype=int)
        neutral=mark(0)
        changes=[]
        for f in range(24):
            pixels=mark(f)
            np.testing.assert_array_equal(pixels[18:27,8:48],neutral[18:27,8:48])
            np.testing.assert_array_equal(pixels[33:70,8:48],neutral[33:70,8:48])
            changes.append(abs(pixels[29,25,0]-neutral[29,25,0]))
        self.assertGreater(max(changes),180)

    def test_only_decoded_pixels_inside_eye_count(self):
        from face_review import _changes
        from screen_review import connected_count
        points=np.array([[0,0],[40,0],[0,40]])
        # Single codec speck projected onto many source samples, plus
        # a cluster inside the rectangular box but outside the aperture.
        mask=np.zeros((32,32),dtype=bool)
        mask[14,14]=True
        mask[17:20,17:20]=True
        m=[.25,0,0,.25,10,10]
        self.assertEqual(_changes(points,m,mask,connected_count),0)
        mask.fill(False)
        mask[14:16,11:13]=True
        self.assertEqual(_changes(points,m,mask,connected_count),4)
        self.assertEqual(_changes(points,[0,.25,-.25,0,20,10],mask,connected_count),0)

    def test_reusing_the_same_gaze_on_three_shots_is_advisory(self):
        data=self.render()["shots"]["1"]
        shots=[dict(self.shot,frame=i*24,end=(i+1)*24) for i in range(3)]
        log=[]
        result=audit(dict(shots=shots),self.dir,dict(shots={str(i):data for i in (1,2,3)}),
                     True,True,lambda code,n,msg:log.append((code,n)),set())
        self.assertIn(("repeatedGaze",[1,2,3]),log)
        self.assertFalse(result["blocking"])

    def test_detached_hem_and_waist_are_checked_on_render_and_screen(self):
        self.rig.update(eyes=[],hems=[dict(self.rig.pop('strands')[0],id="hem",param="ParamHem",angle=9)],
                        protect=dict(waist=[12,52,35,16]))
        self.shot["motionParts"]=["hem"]
        self.shot["expression"]["eyeBeats"]=[]
        clip=compile_clip(dict(fps=12,duration=2,wind=dict(keys=[[0,0],[7,.95],[15,0]],
                     tracks=["ParamHem"])),read(ASSETS/"actions.json"))[0]
        self.save("m.json",clip)
        row=self.render()["shots"]["1"]
        self.assertEqual(row["pngRig"]["bindings"]["hem"],dict(kind="hem",params=["ParamHem"]))
        self.assertGreater(max(row["pngActivity"]["hem"]),12)
        self.assertEqual(len(set(map(tuple,row["pins"]["hem"]))),1)
        self.run_cli("render.cjs","plan.json","hold.mp4","--freeze-png")
        r=self.audit_video("--held-video","hold.mp4")
        self.assertEqual(r["performance"]["permissions"][0]["local"],["hem"])
        self.assertEqual(r["screen"]["heldComparison"][0]["face"]["outsideFrames"],[])
        self.save("test.json",dict(window=[0,24],active={"tip":[70,50,40,40]},protect=self.rig["protect"]))
        r=json.loads(self.run_cli("local-proof.py","test.json","--plan","plan.json","--solo","--freeze","hem","--strict"))
        self.assertEqual(r["regions"]["waist"]["peakFraction"],0)
        self.rig.pop("protect")
        self.run_cli("png-rig.cjs","bind.json","bad",code=1)

    def test_body_controls_and_whole_plate_warps_are_denied_before_render(self):
        for name in ["head","neck","shoulderL","body","leftArm","hand","foot","knee","ribbon",
                     "耳环","发饰","飘带","头颈","手指","肩膀","手脚","躯干","脚踝","腰"]:
            self.shot["motionParts"]=["tip","lid",name]
            with self.subTest(part=name):
                r=json.loads(self.run_cli("motion-policy.cjs","plan.json",code=1))
                self.assertIn("unreliableLayer",{v["code"] for v in r["issues"]})
        self.shot["motionParts"]=["tip","lid"]
        self.shot["localWarp"]=dict(part="eye")
        self.run_cli("render.cjs","plan.json","bad.mp4",code=1)
        self.assertFalse((self.dir/"bad.mp4").exists())
        self.shot.pop('localWarp')
        for label,param in [('shoulder','ParamHairSide'),('clip','ParamBodyAngleX'),('chin','ParamHairFront')]:
            self.rig['strands'][0].update(id=label,param=param)
            self.run_cli("png-rig.cjs","bind.json","bad",code=1)

    def test_no_filled_background_or_whole_actor_masquerading_as_hair(self):
        with Image.open(self.dir/"a.png") as a:
            a.convert("RGB").save(self.dir/"flat.png")
        self.rig["image"]="flat.png"
        self.run_cli("png-rig.cjs","bind.json","bad",code=1)
        self.rig.update(image="a.png",eyes=[])
        self.rig.pop('mouthBox')
        self.rig["strands"][0]["matte"]=[[0,0],[128,0],[128,96],[0,96]]
        self.run_cli("png-rig.cjs","bind.json","bad",code=1)

    def test_preflight_checks_only_actor_controls_including_nested_fields(self):
        for key,entry in [('motionParts',['hand']),('motionParts',['untagged']),
                ('postWarp',True),('filters',[{'method':'displacement'}]),
                ('fx',['pixelStretch']),('performance',{'lead':'飘带'})]:
            with self.subTest(key=key):
                self.plan['shots']=[{'at':0,key:entry}]
                self.run_cli("motion-policy.cjs","plan.json",code=1)
        self.plan['shots']=[dict(at=0,subjectType='object',image='hand-painted.png',
                                 note="liquify",motionParts=["clockHand"])]
        self.run_cli("motion-policy.cjs","plan.json")

    def test_model_requires_mapped_non_oral_parameter_and_sampled_evidence(self):
        # This stub exercises the manifest contract only, never a real Cubism runtime.
        (self.dir/'m.moc3').write_bytes(b'MOC3'+bytes(64))
        self.save("info.json",dict(Parameters=[dict(Id=k,Name=k) for k in
                  ("ParamAngleX","Mimic","ParamEyeBallX")]))
        self.save("m.model3.json",dict(FileReferences=dict(Moc='m.moc3',Textures=['a.png'],
            DisplayInfo='info.json'),Groups=[dict(Name="LipSync",Ids=['Mimic'])]))
        shot=dict(at=0,frame=0,end=3,motionDriver='model',modelFile='m.model3.json',
                  motionParts=["neck"],modelParts={"neck":"ParamAngleX"})
        self.plan['shots']=[shot]
        self.run_cli("motion-policy.cjs","plan.json")
        for invalid in ["Mimic","ParamMouthOpenY","ParamEyeBallX","notListed"]:
            shot["modelParts"]["neck"]=invalid
            self.run_cli("motion-policy.cjs","plan.json",code=1)
        shot["modelParts"]["neck"]="ParamAngleX"
        data=dict(parameters=dict(ParamAngleX=[0,2,1]),mocSha256=sha(self.dir/'m.moc3'))
        def issues():
            raw=json.dumps(dict(base=str(self.dir),shots=[shot],rows={"1":data},strict=True))
            result=subprocess.run(["node",SCRIPTS/"motion-policy.cjs"],input=raw,text=True,
                              capture_output=True,check=True)
            return json.loads(result.stdout)['issues']
        self.assertFalse(issues())
        data["parameters"]["Mimic"]=[0,1,0]
        self.assertTrue(issues())
        data["parameters"].pop("Mimic")
        data["mocSha256"]="0"*64
        self.assertTrue(issues())

    def test_visual_contrast_counts_adjacent_frames_and_rejects_missing_intervals(self):
        self.render()
        data=json.loads(self.run_cli('motion-contrast.py','film.mp4','--range','first','0','1',
                                   '--range','rest','1','2'))
        self.assertEqual(data['graySize'],[128,96])
        self.assertEqual([row['samples'] for row in data['ranges']],[11,12])
        self.assertGreater(data['ranges'][0]['p90Delta'],0)
        self.run_cli('motion-contrast.py','film.mp4','--range','empty','1','3',code=2)

    def test_non_native_rate_replays_at_render_fps_and_held_hash_is_verified(self):
        self.plan.update(fps=24)
        self.rig.update(frames=48)
        trace=self.render()
        self.run_cli("render.cjs","plan.json","hold.mp4","--freeze-png")
        trace["heldVideoSha256"]=sha(self.dir/'hold.mp4')
        self.save("trace.json",trace)
        report=self.audit_video("--held-video","hold.mp4")
        self.assertTrue(report["evidence"]["pngScreenCompared"])
        self.assertIn("heldVideoSha256",self.run_cli("storyboard-lint.py","plan.json","--creative",
            "--video","film.mp4","--held-video","film.mp4","--motion","trace.json",code=2))

    def test_observation_detects_a_single_pixel_outside_all_named_guards(self):
        self.rig.pop("mouthBox")
        self.rig['eyes']=[]
        self.save('bind.json',self.rig)
        run=subprocess.run(['node','-e',"""
          const {openRig}=require(process.argv[1])
          ;(async()=>{
            const rig=await openRig('bind.json'), trace={}
            const c=rig.frame(0,{trace})
            c.getContext("2d").clearRect(26,39,1,1)
            rig.observe(c,trace,[1,0,0,1,0,0])
          })().catch(e=>{console.error(e.message);process.exitCode=1})
        """,SCRIPTS/'png-rig.cjs'],cwd=self.dir,capture_output=True,text=True)
        self.assertEqual(run.returncode,1)
        self.assertIn('Actor pixels changed',run.stderr)

    def test_creative_review_checks_undeclared_parts_and_replays_between_keys(self):
        trace=self.render()
        self.run_cli("render.cjs","plan.json","hold.mp4","--freeze-png")
        row=trace["shots"]["1"]
        row["parts"]["customTouch"]=[[f,1,0] for f in range(24)]
        row["pngIntegrity"][7][1]='a'*64
        self.save("trace.json",trace)
        report=self.audit_video("--held-video","hold.mp4",code=1)
        self.assertTrue({"unregisteredMotion","invalidBinding"}<={n['code'] for n in report['notes']})
        self.assertTrue(any('F7' in n['message'] for n in report['notes']))
        row.pop("pngIntegrity")
        row["parts"].pop("customTouch")
        self.save("trace.json",trace)
        report=self.audit_video("--held-video","hold.mp4",code=1)
        self.assertIn("unsealedActor",{n['code'] for n in report['notes']})

    def test_real_joint_requires_separate_visible_registered_art_and_matching_exposures(self):
        plate=Image.new("RGBA",(24,24))
        plate.paste("#4981b4",(6,2,15,22))
        plate.save(self.dir/"new.png")
        layer=dict(id="hand",role="part",parent="pngActor",image="new.png",x=-6,y=9,
                   pin=[.42,.15],keys=[dict(frame=18,angle=9)])
        self.shot.update(layers=[layer],motionParts=["lid","tip","hand"])
        t=self.render()
        self.run_cli("render.cjs","plan.json","hold.mp4","--freeze-png")
        report=self.audit_video("--held-video","hold.mp4")
        self.assertEqual(report['performance']['permissions'][0]['layered'],['hand'])
        t["shots"]["1"]["cels"]["hand"][11]="obsolete"
        self.save("trace.json",t)
        report=self.audit_video("--held-video","hold.mp4",code=1)
        self.assertIn("unreliableLayer",{n["code"] for n in report["notes"]})
        (self.dir/"copy.png").write_bytes((self.dir/"a.png").read_bytes())
        Image.new("RGBA",(16,16)).save(self.dir/"empty.png")
        Image.new("RGB",(16,16),"red").save(self.dir/"square.png")
        for name in ("empty.png","square.png","a.png","copy.png"):
            layer["image"]=name
            self.run_cli("motion-policy.cjs","plan.json",code=1)
        layer.update(image="new.png",parent="missing")
        self.run_cli("motion-policy.cjs","plan.json",code=1)
        layer.update(parent="pngActor")
        layer["pin"]=[1,1]
        self.assertIn("支点",self.run_cli("motion-policy.cjs","plan.json",code=1))
        layer.pop('pin')
        self.run_cli("motion-policy.cjs","plan.json",code=1)

    def test_decoded_differences_are_local_in_camera_coordinates(self):
        from face_review import _outside
        from screen_review import connected_count
        mark=np.zeros((110,150),bool)
        mark[34:40,93:101]=True
        matrix=[0,2,-2,0,136,10]
        self.assertEqual(_outside(mark,matrix,[(10,16,15,22)],connected_count),0)
        mark[58:61,29:49]=True
        self.assertEqual(_outside(mark,matrix,[(10,16,15,22)],connected_count),60)

    def test_a_hair_binding_does_not_establish_gaze(self):
        self.rig["eyes"]=[]
        self.shot["motionParts"]=["iris","tip"]
        draft=json.loads(self.run_cli("storyboard-lint.py","plan.json","--creative"))
        self.assertIn("noIrisMotion",{n["code"] for n in draft["notes"]})
        self.assertEqual(draft["performance"]["unresolved"],[1])

    def test_declaring_an_animated_flat_png_does_not_create_a_rig(self):
        self.shot.pop("pngRig")
        self.shot.update(image="a.png")
        self.run_cli("finish.py","plan.json","out",code=1)
        draft=read(self.dir/"out/plan-review.json")
        self.assertIn("unboundRig",{n["code"] for n in draft["notes"]})
        self.assertFalse((self.dir/"out/final.mp4").exists())
        self.shot.update(motionDriver="model")
        draft=json.loads(self.run_cli("storyboard-lint.py","plan.json","--creative"))
        self.assertEqual(draft["watchFirst"]["unresolved"],[1])
        self.assertIn("unreliableLayer",{n["code"] for n in draft["notes"]})
        self.shot["expression"]["roi"]=[0,0,800,800]
        self.run_cli("storyboard-lint.py","plan.json","--creative",code=2)

    def test_sound_typography_and_frozen_control_share_one_timeline(self):
        # Unpitched noise exercises audio alignment without using a song.
        with wave.open(str(self.dir/"take.wav"),"wb") as sound:
            sound.setparams((1,2,16000,0,"NONE",""))
            sound.writeframes(np.random.default_rng(15).normal(0,1700,32000).astype("<i2").tobytes())
        self.plan.update(audio="take.wav",hasVocals=True,lyricMode="dynamic",
            typography=dict(cues=[dict(at=.25,end=1.8,text="ABC",tokens=["A","BC"],
                                      focus=dict(index=0,at=.8,color="#00eeee"),size=.19,y=.8)]))
        self.run_cli("finish.py","plan.json","mix")
        report=read(self.dir/"mix/review.json")
        self.assertTrue(report["screen"]["audio"]["aligned"])
        self.assertTrue(report["screen"]["heldComparison"][0]["roiPeakPixels"])
        self.assertEqual(len(report["screen"]["lyricComparison"]),1)
        self.assertTrue((self.dir/"mix/lyrics.png").exists())
        self.assertTrue((self.dir/"mix/clean.mp4").exists())
        self.assertTrue((self.dir/"mix/held.mp4").exists())
        self.assertFalse(report["performance"]["blocking"])

    def test_bad_geometry_and_aliases_stop_before_export(self):
        eye=self.rig["eyes"][0]
        lock=self.rig["strands"][0]
        for update in [dict(strands=[lock,dict(lock,id="second")]),
                       dict(eyes=[eye,dict(eye,id="other")]),
                       dict(strands=[dict(lock,id="lid")]),
                       dict(strands=[dict(lock,id="__proto__")]),
                       dict(strands=[dict(lock,freeEdge=[2,0,300,40])]),
                       dict(eyes=[dict(eye,gaze=dict(eye["gaze"],iris=[[6,68],[12,68],[8,73]]))])]:
            original=self.rig
            self.rig={**original,**update}
            self.run_cli("render.cjs","plan.json","bad.mp4",code=1)
            self.assertFalse((self.dir/"bad.mp4").exists())
            self.rig=original

    def test_single_specks_do_not_count_as_movement(self):
        from screen_review import connected_count
        marks=np.zeros((10,13),dtype=bool)
        marks[0,12]=marks[1,0]=marks[6,4]=True
        self.assertEqual(connected_count(marks),0)  # no row wrap
        marks[7,5]=True
        self.assertEqual(connected_count(marks),2)  # fine diagonal lash
        marks[7,4]=True
        self.assertEqual(connected_count(marks),3)  # count each pixel only once
        self.assertEqual(connected_count(marks[6:7,4:5]),0)

    def test_unanchored_tip_gets_a_local_suggestion_without_mutation(self):
        lock=self.rig["strands"][0]
        lock["tip"]=[96,81]
        self.save("bind.json",self.rig)
        result=subprocess.run(["node",SCRIPTS/"png-rig.cjs","bind.json","new"],
            cwd=self.dir,capture_output=True,text=True)
        self.assertNotEqual(result.returncode,0)
        self.assertIn("tip:[92,81]",result.stderr)
        self.assertEqual(read(self.dir/"bind.json"),self.rig)
        self.assertFalse((self.dir/"new").exists())
        lock["tip"]=[92,81]
        self.render()

    def test_rejects_stale_inputs_and_zero_pixels(self):
        t=self.render()
        data=t["shots"]["1"]
        data["pngActivity"]["lid"]=[0]*24
        self.save("trace.json",t)
        result=self.audit_video(code=1)
        self.assertIn("noLayerPixels",{n["code"] for n in result["notes"]})
        clip=read(self.dir/"m.json")
        clip["Curves"][0]["Segments"][1]=.55
        self.save("m.json",clip)
        result=self.audit_video(code=1)
        self.assertIn("unboundRig",{n["code"] for n in result["notes"]})

    def test_does_not_count_motion_when_invisible(self):
        self.shot["rigPlacement"]=dict(x=700)
        t=self.render()
        self.assertFalse(any(t["shots"]["1"]["pngVisible"]))
        self.assertEqual(self.audit_video(code=1)["performance"]["blocking"],[1])

    def test_rejects_same_lid_art_bad_binding_and_wrong_length(self):
        for update in [dict(closed="a.png"),dict(frames=12),dict(startFrame=12),
                       dict(closed=None),dict(strands=[],eyes=[])]:
            original=self.rig
            self.rig={**original,**update}
            self.run_cli("render.cjs","plan.json","bad.mp4",code=1)
            self.assertFalse((self.dir/"bad.mp4").exists())
            self.rig=original
        self.rig["strands"][0]["tip"]=[103,75]
        self.run_cli("png-rig.cjs","bind.json","badcels",code=1)
        self.rig["strands"][0]["tip"]=[88,81]
        self.rig["eyes"][0]["param"]="Missing"
        self.run_cli("png-rig.cjs","bind.json","badcels",code=1)

    def test_non_linear_motion_not_silently_misread(self):
        clip=read(self.dir/"m.json")
        clip["Curves"][0]["Segments"][2]=1
        self.save("m.json",clip)
        self.run_cli("png-rig.cjs","bind.json","badcels",code=1)

    def test_legacy_omission_is_diagnostic_until_creative_delivery(self):
        self.render()
        self.plan["shots"]=[dict(at=0,poseId="0",action="抱肩"),dict(at=.5,characterIds=["user"]),
            dict(at=1,layers=[dict(id="body",role="actor")]),dict(at=1.5,framing="侧脸",action="回望")]
        draft=json.loads(self.run_cli("storyboard-lint.py","plan.json","--creative"))
        self.assertEqual(draft["performance"]["missing"],[1,2,3])
        self.assertEqual(draft["performance"]["blocking"],[])
        self.run_cli("storyboard-lint.py","plan.json","--video","film.mp4")
        final=json.loads(self.run_cli("storyboard-lint.py","plan.json","--creative","--video","film.mp4",code=1))
        self.assertEqual(final["performance"]["blocking"],[1,2,3])

    def test_intentional_hold_object_and_deliberate_peak(self):
        props=dict(subjectType="object",poseId="wheel",action="rotate")
        actor=dict(poseId="one",animated=False,stillReason="stop for the breath",
                   expression=dict(visible="scream",reason="a singer on the final note"))
        report=[]
        result=audit(dict(shots=[props,actor]),self.dir,{},False,True,
                     lambda key,*args:report.append(key),set())
        self.assertEqual(result["held"],[2])
        self.assertFalse(result["blocking"])
        self.assertNotIn("actingAlternative",report)
        actor["expression"].pop("reason")
        audit(dict(shots=[actor]),self.dir,{},False,True,lambda key,*args:report.append(key),set())
        self.assertIn("actingAlternative",report)
