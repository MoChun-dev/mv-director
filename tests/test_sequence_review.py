"""Synthetic, non-musical regression cases. No private or evaluation materials."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image

TOOLS=Path(__file__).resolve().parents[1]/"scripts"
sys.path.insert(0,str(TOOLS))
from sequence_review import compare, sequences, choose_pilot
from direction import digest


class Sequence(unittest.TestCase):
    def setUp(self):
        root=tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.base=Path(root.name)
        self.actor=dict(characterIds=["lead"],animated=False,framing="全景",stillReason="listen")
        self.plan=dict(width=160,height=90,fps=12,bpm=90,duration=6,hasVocals=False,
                       colors=["#000000","#ffffff","#ffeabb","#86cdab"],shots=[
                       dict(self.actor,at=i,frame=i*12,end=(i+1)*12,poseId=str(i),action="wait",fx=[])
                       for i in range(6)])
        self.shots=self.plan["shots"]

    def write(self,name,value):
        (self.base/name).write_text(json.dumps(value))

    def run_tool(self,script,*args,status=0):
        proc=subprocess.run([sys.executable,TOOLS/script,*args],cwd=self.base,capture_output=True,text=True)
        self.assertEqual(proc.returncode,status,proc.stderr+proc.stdout[-600:])
        return proc

    def test_plan_cannot_clear_whole_actor_by_changing_reasons(self):
        for i,s in enumerate(self.shots):
            s["stillReason"]=str(i)
        self.write("p.json",self.plan)
        r=json.loads(self.run_tool("storyboard-lint.py","p.json","--creative",status=1).stdout)
        self.assertEqual(r["performance"]["blocking"],[1,2,3,4,5,6])
        self.assertEqual(r["sequence"]["holds"][0]["frames"],72)
        self.assertTrue(r["watchFirst"]["pilotRequired"])

    def test_reaction_still_and_cutaway_are_not_acting_quotas(self):
        self.shots[3]={"subjectType":"object","poseId":"prop"}
        self.shots[4]["characterIds"]=["second"]
        self.shots[5]["characterIds"]=["second"]
        groups,holds,_=sequences(self.plan,{1,2,5,6})
        self.assertEqual(holds,[])
        self.assertEqual([g["shots"] for g in groups],[[1,2,3],[5,6]])
        self.assertEqual(sequences(self.plan,{1,2,3,5,6})[1][0]["shots"],[1,2,3])

    def test_cannot_redirect_hard_cut_to_object(self):
        self.shots[0]={"subjectType":"object","frame":0,"end":12}
        self.shots[-1]={"subjectType":"object","frame":60,"end":72}
        self.plan["pilotFrame"]=68
        direction={}
        choose_pilot(self.plan,direction,*sequences(self.plan,{2,3,4,5}))
        self.assertEqual([direction["pilot"][k] for k in ("first","end")],[12,60])

    def test_normalized_head_scale_and_same_support(self):
        for k in (1,3):
            a=dict(head=[25*k,10*k,10*k],foot=[25*k,89*k],support="left")
            b=dict(head=[60*k,10*k,15*k],foot=[45*k,89*k],support="left")
            self.assertEqual(compare(a,b,(160*k,90*k))["flags"],["headJump","scaleJump","footSlip"])
            b["support"]="air"
            self.assertNotIn("footSlip",compare(a,b,(160*k,90*k))["flags"])
            b["head"][2]=0
            with self.assertRaises(ValueError):
                compare(a,b,(160*k,90*k))

    def test_render_and_check_real_pilot_then_fail_stale_and_absent(self):
        Image.new("RGB",(200,126),"#234872").save(self.base/"plate.png")
        Image.new("RGB",(22,62),"#f8daaf").save(self.base/"figure.png")
        self.plan.update(duration=2,shots=self.shots[:2])
        for i,s in enumerate(self.plan["shots"]):
            s.update(camera="固定",layers=[dict(id="bg",role="plane",image="plate.png",cover=True),
               dict(id="lead",role="actor",x=78+2*i,y=45,image="figure.png",
                    landmarks=dict(head=[11,8,11],foot=[10,60],support="toe"))])
        self.write("p.json",self.plan)
        self.run_tool("finish.py","p.json","out")
        report=json.loads((self.base/"out/review.json").read_text())
        self.assertTrue(report["sequence"]["pilot"]["pictureMatched"])
        self.assertEqual(report["sequence"]["cuts"][0]["headDelta"],[2,0])
        args=["p.json","--creative","--video","out/final.mp4","--motion","out/motion.json"]
        missing=json.loads(self.run_tool("storyboard-lint.py",*args,status=1).stdout)
        self.assertEqual(missing["sequence"]["issues"][0]["code"],"pilotMismatch")
        self.run_tool("storyboard-lint.py",*args,"--pilot-video","out/final.mp4",status=1)

    def test_blanket_design_does_not_excuse_zero_actor_work(self):
        self.plan.update(holdDesigns=[dict(actor="lead",shots=[1,2,3],intent="pause",alternative="move")],
                         shots=self.shots[:3],duration=3)
        self.write("p.json",self.plan)
        r=json.loads(self.run_tool("storyboard-lint.py","p.json","--creative",status=1).stdout)
        self.assertIn("noActorPerformance",[i["code"] for i in r["sequence"]["issues"]])
        self.assertEqual(r["performance"]["blocking"],[1,2,3])

    def test_intentional_still_requires_separate_bound_decision(self):
        self.plan.update(holdDesigns=[dict(actor="lead",shots=[1,2,3],intent="pause",alternative="move",
                         userStillBrief="Use still portraits throughout the film")],
                         shots=self.shots[:3],duration=3)
        for s in self.plan["shots"]:
            s["framing"]="特写"
        self.write("p.json",self.plan)
        self.run_tool("finish.py","p.json","out",status=1)
        self.assertFalse((self.base/"out/final.mp4").exists())
        review={k+"Sha256":digest(self.base/v) for k,v in [
            ("plan","p.json"),("video","out/candidate.mp4"),("pilot","out/pilot.mp4"),("motion","out/motion.json")]}
        review.update(decisions=[dict(actor="lead",shots=[1,2,3],code="allHeld",reason="deliberate",
                                      observed="everything stops in the waiting room")])
        self.write("review.json",review)
        args=["p.json","--creative","--video","out/candidate.mp4","--motion","out/motion.json",
              "--pilot-video","out/pilot.mp4","--acting-review","review.json"]
        self.run_tool("storyboard-lint.py",*args)
        review["decisions"][0]["shots"]=[1,2]
        self.write("review.json",review)
        self.run_tool("storyboard-lint.py",*args,status=1)
        review["videoSha256"]="wrong"
        self.write("review.json",review)
        self.run_tool("storyboard-lint.py",*args,status=2)

    def test_only_camera_cannot_substitute_for_an_actor_and_trace_must_match(self):
        self.plan.update(duration=1,shots=self.shots[:1])
        Image.new("RGB",(210,126),"#ffbb00").save(self.base/"plate.png")
        self.shots[0].update(layers=[dict(id="plate",role="plane",image="plate.png",cover=True)],
          cameraMove={"from":[.5,.5,1],"to":[.52,.46,1.11],"bow":[-.02,0],
                      "span":[0,8],"reveal":"the window"})
        self.write("p.json",self.plan)
        self.run_tool("finish.py","p.json","out")
        r=json.loads((self.base/"out/review.json").read_text())
        self.assertTrue(r["sequence"]["camera"][0]["verified"])
        self.assertEqual(r["performance"]["animated"],[])
        t=json.loads((self.base/"out/motion.json").read_text())
        t["shots"]["1"]["cameraPath"][5][0]+=8
        self.write("modified.json",t)
        r=json.loads(self.run_tool("storyboard-lint.py","p.json","--creative","--video","out/final.mp4",
                    "--motion","modified.json",status=1).stdout)
        self.assertEqual(r["sequence"]["issues"][0]["code"],"cameraMismatch")

    def test_audio_and_pictures_are_independent_evidence(self):
        import wave
        import numpy as np
        from pilot_review import verify
        self.plan.update(duration=2,shots=self.shots[:2],audio='tone.wav')
        for s in self.shots:
            s["framing"]="特写"
        self.write("p.json",self.plan)
        for name,seed in [("tone.wav",5),("other.wav",9)]:
            with wave.open(str(self.base/name),"wb") as f:
                f.setparams((1,2,16000,0,"NONE",""))
                f.writeframes(np.random.default_rng(seed).normal(0,1800,32000).astype("<i2").tobytes())
        self.run_tool("finish.py","p.json","out")
        pilot={"first":0,"end":24,"startSeconds":0,"endSeconds":2}
        video=self.base/"out/final.mp4"
        self.assertTrue(verify(self.plan,pilot,video,source=self.base/'tone.wav')["ok"])
        self.assertFalse(verify(self.plan,pilot,video,source=self.base/'other.wav')["ok"])
