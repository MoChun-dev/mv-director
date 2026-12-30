"""Counterexamples for the advisory wide-pose and art-direction comparisons."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from pose_exposure import exposures, style_spans, enclosed
from sequence_review import wide


class Exposure(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base=Path(temp.name)
        self.plan=dict(fps=20,width=80,height=60,shots=[])
        self.perf=dict(held=[],png=[],unresolved=[])
        self.trace={"shots":{}}

    def add(self,frames,pose,**extra):
        shots=self.plan["shots"]
        f=shots[-1]["end"] if shots else 0
        s=dict(frame=f,end=f+frames,poseId=pose,framing="全景",characterIds=["a"])
        s.update(extra)
        shots.append(s)
        if s.get("pngRig"):
            self.perf["png"].append(dict(shot=len(shots)))
            data=dict(pngRig=dict(imageSha256="same",bindings={"cloth":dict(kind="hem")}),
                      pngVisible=[True]*frames,pngFace=dict(projection=[[1,0,0,1,0,0]]*frames))
            self.trace["shots"][str(len(shots))]=data
            return data
        self.perf["held"].append(len(shots))

    def run_review(self,bound=False):
        return exposures(self.plan,self.base,self.trace if bound else None,self.perf,wide)

    def test_reframe_does_not_reset_same_held_body(self):
        self.add(12,"one")
        self.add(8,"two")
        self.add(10,"three")
        self.add(10,"three",camera="pan")
        spans=self.run_review()
        self.assertEqual([r["frames"] for r in spans],[12,8,20])
        self.assertEqual(spans[-1]["peerMedianFrames"],10)
        self.assertEqual(spans[-1]["shots"],[3,4])

    def test_equal_holds_and_different_actors_have_no_comparison(self):
        for i in range(3):
            self.add(15,str(i))
        self.add(90,"other",characterIds=["b"])
        self.add(105,"prop",subjectType="object")
        self.add(130,"duet",characterIds=["a","b"])
        self.add(60,"closer",framing="肩部")
        self.add(100,"dance",motionDriver="model")
        spans=self.run_review()
        self.assertEqual(len(spans),4)
        self.assertFalse(any(r.get("compare") for r in spans))

    def test_very_brief_flashes_do_not_prompt_an_early_cut(self):
        for i,n in enumerate([1,2,6]):
            self.add(n,str(i))
        self.assertFalse(any(x.get("compare") for x in self.run_review()))

    def rig(self,opaque=False):
        im=Image.new("RGBA",(40,60),"white" if opaque else (0,0,0,0))
        im.paste("white",(11,2,19,58))
        im.save(self.base/"draw.png")
        (self.base/"rig.json").write_text(json.dumps(dict(image="draw.png",crop=[10,0,10,60])))

    def test_crop_and_visible_projection_override_label_and_relabel(self):
        self.rig()
        one=self.add(6,"nameA",pngRig="rig.json")
        one["pngFace"]["projection"][0]=[1,0,0,1,0,-5]
        two=self.add(6,"nameB",pngRig="rig.json")
        two["pngVisible"][3]=False
        two["pngFace"]["projection"][5]=None
        rows=self.run_review(True)
        self.assertEqual([(r["first"],r["end"]) for r in rows],[(1,9),(10,11)])
        self.assertEqual(rows[0]["basis"],"projectedBase")
        self.assertEqual(rows[0]["bindings"],["hem"])
        self.assertEqual(self.run_review()[0]["basis"],"plan")

    def test_opaque_or_unverified_never_report_measured_duration(self):
        self.rig(True)
        self.add(10,"lead",pngRig="rig.json")
        self.assertEqual(self.run_review(True)[0]["basis"],"plan")
        self.perf["unresolved"].append(1)
        self.assertEqual(self.run_review(True),[])

    def test_rotated_bounds_and_zero_area(self):
        box=[0,0,12,7]
        self.assertTrue(enclosed(box,[0,1,-1,0,7,0],7,12))
        self.assertFalse(enclosed(box,[0,1,-1,0,6,0],7,12))
        self.assertFalse(enclosed(box,[0,0,0,0,0,0],7,12))

    def test_explicit_style_return_and_open_ending(self):
        self.add(20,"one")
        self.add(10,"two",style="line")
        self.add(11,"three",style="ink")
        self.add(5,"four")
        self.add(8,"five",style="line")
        self.assertEqual(style_spans(self.plan),[])
        self.plan["style"]="paint"
        self.assertEqual(style_spans(self.plan),[
            dict(first=20,end=41,shots=[2,3],returnShot=4),
            dict(first=46,end=54,shots=[5],returnShot=None)])
