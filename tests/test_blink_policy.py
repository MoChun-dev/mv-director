"""Cadence and individual screen proof. No project assets or generators needed."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest

import numpy as np

SCRIPTS=Path(__file__).resolve().parents[1]/"scripts"
sys.path.insert(0,str(SCRIPTS))
from blink_policy import check, windows
from blink_proof import BlinkProof, ScreenLids, perceptible
from eye_rhythm import review
from screen_review import connected_count


def shot(start,length,blinks=(),actor="a",**view):
    beats=[dict(frame=t,kind="blink",why="decision") for t in blinks]
    return dict(frame=start,end=start+length,characterIds=[actor],expression=dict(eyeBeats=beats,**view))


def event(t):
    return dict(before=t-2,after=t+3,closed=[t,t+1],frame=t,eyes=["left","right"],half=True)


class BlinkPolicy(unittest.TestCase):
    def run_gate(self,shots,screen=None,measured=None,fps=24,**options):
        self.codes=[]
        def note(code,ids,msg):
            self.codes.append(code)
        plan=dict(shots=shots,fps=fps,**options)
        rhythm=review(plan,{}, {},note)
        for row in rhythm["shots"]:
            if measured is not None:
                row["measured"]=dict(shift=[],blink=measured.get(row["shot"],[]))
        perf=dict(eyeRhythm=rhythm,unresolved=[],blocking=[])
        comparisons=[dict(shot=k,face=dict(blinkEvents=v)) for k,v in (screen or {}).items()]
        check(plan,dict(performance=perf,screen=dict(heldComparison=comparisons)),screen is not None,note)
        self.assertEqual(perf["blocking"],perf["unresolved"])
        return perf["blinkCoverage"]

    def test_no_demand_below_five_visible_seconds(self):
        self.assertFalse(self.run_gate([shot(0,119)])["blocking"])
        self.assertFalse(self.run_gate([shot(0,75),shot(75,75,actor="b")])["blocking"])
        self.assertFalse(self.run_gate([dict(frame=0,end=900,subjectType="object")])["actors"])

    def test_absent_plan_hold_or_only_shifts_cannot_pass(self):
        for beats in (None,[],[dict(frame=15,kind="shift",why="cue",**{"from":"a","to":"b"})]):
            s=shot(0,120)
            if beats is None:
                s.pop("expression")
            else:
                s["expression"]["eyeBeats"]=beats
            row=self.run_gate([s])["actors"][0]
            self.assertEqual(row["minimum"],1)
            self.assertIsNone(row["confirmed"])
            self.assertIn("blinkMinimum",self.codes)
            self.assertTrue(row["candidateWindows"])

    def test_no_reset_at_a_cut_and_no_double_credit(self):
        result=self.run_gate([shot(0,120,[115]),shot(120,120,[5])])
        self.assertEqual(result["blocking"],[1,2])
        self.assertEqual(result["actors"][0]["credited"],1)
        self.assertFalse(self.run_gate([shot(0,120,[55]),shot(120,120,[60])])["blocking"])

    def test_too_long_head_tail_or_middle_even_when_count_met(self):
        for positions in [[20,46],[185,211],[10,220]]:
            self.run_gate([shot(0,240,positions)])
            self.assertIn("blinkGap",self.codes)
            self.assertNotIn("blinkMinimum",self.codes)
        self.assertFalse(self.run_gate([shot(0,240,[25,193])])["blocking"])

    def test_back_closed_and_detail_time_do_not_run_the_clock(self):
        shots=[shot(0,60),shot(60,220,eyeVisibility="back",eyeReason="back of head"),
               shot(280,129,eyeVisibility="closed",eyeReason="sleep"),
               shot(409,120,[85],eyeWindows=[[0,10],[70,120]],eyeReason="hands only")]
        check=self.run_gate(shots,{4:[event(494)]},{4:[494]})
        row=check["actors"][0]
        self.assertEqual((row["visibleFrames"],row["minimum"],row["confirmed"]),(120,1,[494]))
        self.assertEqual(len(row["excluded"]),2)
        self.assertFalse(check["blocking"])
        shots[-1]["expression"]["eyeBeats"][0]["frame"]=14
        self.run_gate(shots)
        self.assertIn("eyeOutside",self.codes)

    def test_no_silent_visibility_escape(self):
        for data in [dict(eyeVisibility="hidden"),dict(eyeVisibility="back"),
           dict(eyeVisibility="closed",eyeReason="hold",eyeWindows=[[0,1]]),
           dict(visibleEyes=True),dict(eyeWindows=[]),dict(eyeWindows=[[1,4],[3,8]]),
           dict(eyeWindows=[[-1,2]]),dict(eyeWindows=[[5,5]]),dict(eyeWindows=[[0,10.1]]),
           dict(eyeWindows=[[0,11]]),dict(eyeWindows=[[3,8]])]:
            with self.assertRaises(ValueError):
                windows(data,10,1)
        self.assertEqual(windows(dict(eyeWindows=[[0,5],[5,10]]),10,1),[[0,10]])

    def test_complete_approved_still_is_respected(self):
        s=shot(0,720)
        s["animated"]=False
        design=dict(actor="a",shots=[1],intent="hold",alternative="move")
        self.assertTrue(self.run_gate([s],holdDesigns=[design])["blocking"])
        design["userStillBrief"]="Keep all portraits frozen."
        self.assertFalse(self.run_gate([s],holdDesigns=[design])["blocking"])
        s["animated"]=True
        self.assertTrue(self.run_gate([s],holdDesigns=[design])["blocking"])

    def test_adjustments_are_explicit_and_weaker_limits_need_user_direction(self):
        s=shot(0,108)
        self.assertFalse(self.run_gate([s])["blocking"])
        self.assertTrue(self.run_gate([s],blinkPolicy=dict(secondsPerBlink=4))["blocking"])
        for bad in [False,dict(secondsPerBlink=True),dict(maxGapSeconds=-1),
                    dict(secondsPerBlink=6),dict(secondsPerBlink=1e20),dict(interval=99)]:
            with self.assertRaises(ValueError):
                self.run_gate([s],blinkPolicy=bad)
        r=self.run_gate([shot(0,125)],blinkPolicy=dict(secondsPerBlink=6,userBrief="one per six seconds"))
        self.assertFalse(r["blocking"])

    def test_multi_actor_blink_never_counts_for_two(self):
        s=shot(0,120,[60])
        s["characterIds"].append("b")
        self.run_gate([s])
        self.assertIn("blinkIdentity",self.codes)
        s["expression"]["eyeActor"]="a"
        rows=self.run_gate([s])["actors"]
        self.assertEqual([r["credited"] for r in rows],[1,0])
        s["eyeViews"]=dict(b=dict(eyeVisibility="distant",eyeReason="in background"))
        self.assertFalse(self.run_gate([s])["blocking"])

    def test_each_exposure_needs_screen_evidence_and_matching_timing(self):
        shots=[shot(0,240,[48,168],visibleEyes=2)]
        trace={1:[48,168]}
        for screen in ({},{1:[event(48)]},{1:[event(48),dict(event(168),eyes=["left"])]},
                {1:[event(48),dict(event(168),closed=[168])]}):
            self.run_gate(shots,screen,trace)
            self.assertIn("blinkUnconfirmed",self.codes)
        full={1:[event(48),event(168)]}
        self.assertFalse(self.run_gate(shots,full,trace)["blocking"])
        self.assertTrue(self.run_gate(shots,full,{1:[42,170]})["blocking"])
        self.assertTrue(self.run_gate(shots,full,None)["blocking"])

    def test_cut_or_occlusion_before_reopening_fails(self):
        shots=[shot(0,160,[64],eyeWindows=[[0,66],[72,160]],eyeReason="foreground wipe")]
        self.assertTrue(self.run_gate(shots,{1:[event(64)]},{1:[64]})["blocking"])
        self.run_gate([shot(0,40,[0])])
        self.assertIn("blinkAtBoundary",self.codes)

    def test_command_does_not_need_finished_art(self):
        with tempfile.TemporaryDirectory() as d:
            plan=Path(d)/"plan.json"
            fixture=dict(fps=24,duration=6,shots=[dict(at=0,characterIds=["a"],pngRig="future.json")])
            plan.write_text(json.dumps(fixture))
            run=subprocess.run([sys.executable,SCRIPTS/"blink_policy.py",plan],capture_output=True,text=True)
            self.assertEqual(run.returncode,1,run.stderr)
            self.assertEqual(json.loads(run.stdout)["actors"][0]["minimum"],1)


class Proof(unittest.TestCase):
    def test_full_sequence_required_in_both_eyes_individually(self):
        for fault in ("none","open","half","closed","hidden","other","late"):
            proof=BlinkProof(["a","b"],half=True)
            for i,v in enumerate([1,.5,0,0,.5,1]):
                for k in ("a","b"):
                    if k=="b" and i==3 and fault=="hidden":
                        continue
                    bad=(fault=="half" and i==1) or (fault=="closed" and i==2)
                    count=0 if v==1 or bad or fault=="other" else 26
                    if (fault=="open" and i==0) or (fault=="late" and i==5):
                        count=26
                    proof.observe(k,31+i,v,count,100)
            self.assertEqual(len(proof.events()),int(fault=="none"),fault)

    def test_second_event_cannot_borrow_first_peak(self):
        proof=BlinkProof(["x"],half=True)
        for f,v in enumerate([1,.5,0,0,.5,1]*2):
            proof.observe("x",f,v,30 if v!=1 and f<6 else 0,100)
        self.assertEqual([e["frame"] for e in proof.events()],[2])

    def test_frame_rate_and_bilateral_duration(self):
        self.assertTrue(perceptible(event(8),30))
        self.assertFalse(perceptible(event(8),60))
        self.assertTrue(perceptible(dict(closed=[7]),12))
        self.assertFalse(perceptible(dict(closed=list(range(17))),24))

    def test_non_png_eye_boxes_still_need_decoded_changes(self):
        levels=[1,.5,0,0,.5,1]
        data=dict(eyeLids={"l":[[v,1,1,6,6] for v in levels]})
        s=dict(frame=20,end=26,motionParts=["l"])
        plan=dict(fps=24,width=24,height=16)
        for visible in (True,False):
            proof=ScreenLids(data,s,plan)
            for t,v in enumerate(levels):
                mask=np.zeros((16,24),dtype=bool)
                if v<1:
                    mask[1:4,1 if visible else 12:5 if visible else 16]=True
                proof.observe(t,20+t,None,mask,connected_count)
            result=proof.finish(1,None)
            self.assertEqual(result["lidTrack"]["blink"],[22])
            self.assertEqual(len(result["blinkEvents"]),int(visible))
        with self.assertRaises(ValueError):
            ScreenLids(data,dict(s,pngRig="use recorded PNG"),plan)
