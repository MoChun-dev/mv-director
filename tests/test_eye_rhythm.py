"""No real project, camera, network, or audio needed."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from eye_rhythm import cues, observed, review


def shot(start,person="A",beats=None):
    return dict(frame=start,end=start+24,characterIds=[person],
                expression={} if beats is None else dict(eyeBeats=beats))


def move(f=10):
    return {"kind":"shift","frame":f,"from":"table","to":"door","why":"a knock"}


def blink(f):
    return {"kind":"blink","frame":f,"why":"recognition"}


def pair(lid=False):
    return {"eyes":[dict(id=k,**({"param":k} if lid else {"gaze":{"x":"x"}})) for k in ("l","r")]}


def turns():
    def track(scale):
        return [[v*scale,0,8 if v else 0] for v in [0]*8+[1,2]+[3]*14]
    return {"pngGaze":{"l":track(1),"r":track(.7)}}


def lids(left,right=None):
    return dict(pngLids=dict(l=left,r=left if right is None else right))


class Rhythm(unittest.TestCase):
    def check(self,shots,cfg=None,observations=None):
        self.notes=[]
        report=review({"shots":shots,"fps":24},cfg or {},observations or {},
                      lambda code,ids,why:self.notes.append((code,ids)))
        return report["shots"]

    def test_local_hold_measurement_is_independent_of_cross_cut_policy(self):
        shots=[shot(24*i,beats=[]) for i in range(80)]
        rows=self.check(shots)
        self.assertEqual(len(rows),80)
        self.assertIsNone(rows[0]["measured"])
        self.assertEqual(self.notes,[])

    def test_paired_eyes_and_held_position_are_one_action(self):
        d=observed(pair(),turns(),24,24,24)
        self.assertEqual(d,dict(shift=[34],blink=[],other=[]))

    def test_preflight_spots_blink_only_plan_with_gaze_and_ambiguous_cast(self):
        s=shot(0,beats=[blink(10)])
        s["characterIds"]=["A","B"]
        self.check([s],{1:pair()})
        self.assertIn(("eyeBinding",[1]),self.notes)
        self.assertIn(("eyeIdentity",[1]),self.notes)

    def test_no_shift_from_camera_visibility_gap_or_unseen_travel(self):
        for mask in ([True]*7+[False]*6+[True]*11,[False]*24):
            r=observed(pair(),dict(**turns(),pngVisible=mask),24,0,24)
            self.assertEqual(r["shift"],[])
        invisible=turns()
        for track in invisible["pngGaze"].values():
            for v in track:
                v[2]=0
        self.assertEqual(observed(pair(),invisible,24,0,24)["shift"],[])

    def test_unplanned_movement_in_old_export_still_triggers_review(self):
        shots=[shot(24*i) for i in range(5)]
        ids=[1,2,3,4,5]
        rows=self.check(shots,{i:pair() for i in ids},{i:turns() for i in ids})
        self.assertIn(("eyesEveryShot",ids),self.notes)
        self.assertEqual(rows[-1]["measured"]["shift"],[106])
        self.assertIsNone(rows[-1]["plan"])

    def test_shared_focus_or_other_character_does_not_trigger_a_quota(self):
        self.check([shot(i*24,beats=x) for i,x in enumerate([[move()],[],[move()],[move()]])])
        self.assertEqual(self.notes,[])
        self.check([shot(i*24,person=person,beats=[move()]) for i,person in enumerate("ABAB")])
        self.assertEqual(self.notes,[])

    def test_blink_pair_requires_close_and_reopen(self):
        a=[1,.5,0,0,.4,1]
        self.assertEqual(observed(pair(True),lids(a),len(a),24,24)["blink"],[26])
        for x,kind in [([1,.35,1],"partial"),([1,0],"cut"),([0,1],"cut"),([1]+[0]*20+[1],"closed")]:
            d=observed(pair(True),lids(x),len(x),0,24)
            self.assertEqual(d["blink"],[])
            self.assertEqual(d["other"][0]["kind"],kind)
        self.assertEqual(observed(pair(True),lids(a,[1]*len(a)),len(a),0,24)["blink"],[])
        self.assertIsNone(observed(pair(True),{},len(a),0,24))

    def test_cut_restarts_merge_neither_characters_nor_evidence(self):
        self.check([shot(0,beats=[blink(20)]),shot(24,beats=[blink(4)])])
        self.assertIn(("eyeRestart",[1,2]),self.notes)
        self.check([shot(0,beats=[blink(20)]),shot(24,"B",[blink(4)])])
        self.assertEqual(self.notes,[])

    def test_observation_wins_and_incomplete_lid_does_not_count(self):
        a=[1]*21+[.5,0,0]
        rows=self.check([shot(0,beats=[blink(22)])],{1:pair(True)},{1:lids(a)})
        self.assertEqual(rows[0]["measured"]["blink"],[])
        self.assertIn(("blinkAtCut",[1]),self.notes)
        self.assertIn(("eyeTiming",[1]),self.notes)

    def test_overlap_is_review_only_and_reasons_are_authored(self):
        self.check([shot(0,beats=[blink(8),move()])])
        self.assertEqual(self.notes,[("eyeOverlap",[1])])
        for bad in [[move(24)],[move(),move()],[dict(move(),why="")],
                    [dict(move(),to="table")],[{"kind":"blink"}]]:
            with self.assertRaises(ValueError):
                cues(shot(0,beats=bad),1)
