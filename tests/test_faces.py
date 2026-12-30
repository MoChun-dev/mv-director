"""Order, prompt negation and custom-render tests with no image service."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

POLICY = Path(__file__).resolve().parents[1]/"scripts/face-policy.cjs"


def review(shots,channels=None):
    run=subprocess.run(["node",POLICY],input=json.dumps(dict(shots=shots,channels=channels or {})),
                       check=True,capture_output=True,text=True)
    return json.loads(run.stdout)


def face(visible,**extra):
    return dict(expression=dict(visible=visible,**extra))


class Faces(unittest.TestCase):
    def test_closed_default_and_negations(self):
        briefs=["不露齿，不见口腔","别张嘴","不要让人物张口","嘴唇没有张开",
                "不做口型动画","避免大叫","no lip sync","avoid an open mouth",
                "the eyes are open","the mouth is not open"]
        result=review([face(b) for b in briefs]+[dict(action="吉他弦与其他乐器")])
        self.assertFalse(result["issues"])
        self.assertEqual(result["states"][:-1],[dict(planned="closed")]*len(briefs))
        self.assertIsNone(result["states"][-1])

    def test_respect_cutaways_masks_and_mild_openings(self):
        items=[face("张着嘴"),dict(subjectType="object",action="water"),
               face("画外",mouth="hidden"),face("薄唇微张"),face("合唇"),face("parted lips")]
        result=review(items)
        self.assertEqual([(i["code"],i["shots"]) for i in result["issues"]],
                         [("consecutiveOpenMouth",[1,4])])
        for hint in ("双唇轻启","露出一线牙齿","嘴巴半开","嘴张大","mouth slightly open","she parts her lips"):
            with self.subTest(hint=hint):
                self.assertEqual(review([face(hint)])["states"][0]["planned"],"open")

    def test_drawing_review_is_distinct_from_prompt(self):
        board=[face("侧目",mouth="closed",observedMouth="open"),
               face("平静",mouth="closed",observedMouth="open")]
        self.assertEqual({i["code"] for i in review(board)["issues"]},
                         {"consecutiveOpenMouth","unexpectedOpenMouth"})
        with tempfile.TemporaryDirectory() as d:
            file=Path(d)/"sheet.json"
            file.write_text(json.dumps(dict(shots=[face("侧目")])))
            r=subprocess.run(["node",POLICY,file,"--drawn"],capture_output=True,text=True)
            self.assertEqual(r.returncode,1)
            self.assertEqual(json.loads(r.stdout)["issues"][0]["code"],"unseenMouth")

    def test_controls_rejected_at_planning_and_after_custom_export(self):
        shots=[dict(motionParts=["lowerLip"]),dict(performance=dict(lead=["viseme_aa"])),
               dict(layers=[dict(role="part",id="jaw",keys=[[0,0]])]),
               dict(performance=dict(keys=[[0,"平静"],[4,"嘴巴张开"]])),
               dict(keyPoses=["不动","合拢双唇"]),dict(lipSync=True),
               face("嘴角跟随歌声"),face("口型动起来"),face("目光下垂")]
        bad=review(shots,{"9":["ParamMouthOpenY"]})
        self.assertEqual([i["shots"][0] for i in bad["issues"] if i["code"]=="mouthMotion"],
                         list(range(1,10)))
        self.assertFalse(review([dict(motionParts=["clip","flip","tip","iris","blink","tulip"])])["issues"])
