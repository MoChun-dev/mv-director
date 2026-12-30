import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from live2d import ASSETS, build, compile_clip, read, wind_samples


class TestLive2D(unittest.TestCase):
    def test_same_impulse_moves_heavier_cloth_later_without_a_loop(self):
        spec=dict(keys=[[0,0],[5,0],[10,.8],[17,0],[89,0]],
                  tracks=['ParamHairFront','ParamHairBack','ParamHem'])
        values=wind_samples(spec,30,[i/30 for i in range(91)])
        peaks=[row.index(max(row)) for row in values.values()]
        self.assertTrue(peaks[0]<peaks[1]<peaks[2],peaks)
        for row in values.values():
            self.assertEqual(row[:6],[0]*6)
            self.assertAlmostEqual(row[-1],0,places=4)
        plan=dict(duration=3,fps=30,wind=spec)
        clip,info=compile_clip(plan,self.lib)
        self.assertEqual(info['clipped'],[])
        self.assertEqual(set(spec['tracks']),{r['Id'] for r in clip['Curves']})
        self.assertEqual(clip,compile_clip(plan,self.lib)[0])
        # Same physical time at a higher frame rate.
        hi=wind_samples(dict(spec,keys=[[i*2,v] for i,v in spec['keys']]),60,[i/60 for i in range(181)])
        for k,data in values.items():
            self.assertLess(max(abs(a-b) for a,b in zip(data,hi[k][::2])),1e-6)

    def test_wind_rejects_unbound_body_alias_duplicate_and_second_driver(self):
        spec=dict(keys=[[0,0],[12,.8]],tracks=['ParamHem'])
        for bad in [dict(tracks=['ParamBodyAngleY']),dict(tracks=['ParamMouthOpenY']),
                    dict(tracks=['ParamHem']*2),dict(keys=[[1,0],[3,.2]]),
                    dict(keys=[[0,0],[3,1.1]]),dict(keys=[[0,.4],[0,0]])]:
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                compile_clip(dict(fps=24,duration=1,wind={**spec,**bad}),self.lib)
        with self.assertRaisesRegex(ValueError,"叠加"):
            compile_clip(dict(fps=24,duration=1,wind=spec,parameterKeys={
                'ParamHem':[[0,0],[3,.4],[24,0]]}),self.lib)
        clip,_=compile_clip(dict(fps=24,duration=1,wind=spec),self.lib)
        self.assertGreater(clip['Curves'][0]['Segments'][-1],.3) # no forced reset at the cut

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root/'out'
        self.lib = read(ASSETS/'actions.json')

    def test_metadata_and_samples(self):
        result = build(self.out)
        self.assertEqual(len(result),18)  # 17 actions plus quiet
        self.assertNotIn("soft_smile",result)
        self.assertFalse(any("Mouth" in control for r in result.values() for control in r["ids"]))
        for name in result:
            clip = read(self.out/(name+'.motion3.json'))
            m = clip['Meta']
            self.assertEqual(len(clip['Curves']), m['CurveCount'])
            count=0
            for curve in clip['Curves']:
                data=curve['Segments']
                self.assertEqual(len(data)%3,2)
                self.assertTrue(all(tag==0 for tag in data[2::3]))
                times=data[::3]
                self.assertEqual(times[0],0)
                self.assertEqual(times[-1],m['Duration'])
                self.assertEqual(times,sorted(set(times)))
                self.assertEqual(data[1],data[-1])
                count+=len(times)
            self.assertEqual(count,m['TotalPointCount'])
            self.assertEqual(count-len(clip['Curves']),m['TotalSegmentCount'])

    def test_overlap_and_hold(self):
        clip, info = compile_clip(dict(duration=2,events=[dict(at=0,name='lower_lids'),
                dict(at=.5,name='blink')]),self.lib)
        for c in clip['Curves']:
            values=c['Segments'][1::3]
            self.assertEqual(min(values),0)
            self.assertEqual(max(values),1)
        self.assertFalse(info['clipped'])

    def test_gaze_arrives_then_holds_until_the_last_exposed_frame(self):
        cues=[dict(frame=5,x=.65,y=-.2,target="thread",travelFrames=3),
              dict(frame=14,x=-.3,y=.12,target="listener",travelFrames=2)]
        plan=dict(duration=1,fps=24,gazeTargets=cues,events=[dict(name="blink",at=.1)])
        clip,info=compile_clip(plan,self.lib)
        self.assertFalse(info["clipped"])
        for field,key in (("x","ParamEyeBallX"),("y","ParamEyeBallY")):
            v=next(row['Segments'] for row in clip["Curves"] if row["Id"]==key)
            track=dict(zip([round(t*24) for t in v[::3]],v[1::3]))
            self.assertEqual(track[2],0)
            self.assertEqual(track[5],cues[0][field])
            self.assertEqual(track[12],cues[0][field])
            self.assertEqual(track[14],cues[1][field])
            self.assertEqual(track[23],cues[1][field])
            self.assertEqual(track[24],0)
        self.assertEqual(len(plan["events"]),1)
        self.assertNotIn("_gaze",self.lib)

    def test_conflicting_or_unreachable_gaze(self):
        target=dict(frame=5,x=.6,y=.1,target="door")
        for bad in [dict(target=""),dict(frame=1),dict(frame=24),dict(travelFrames=1),
                    dict(frame=4.5),dict(x=1.1),dict(y=True),dict(x=0,y=0)]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                compile_clip(dict(fps=24,duration=1,gazeTargets=[{**target,**bad}]),self.lib)
        for extra in [dict(events=[dict(name="glance",at=0)]),
                      dict(parameterKeys=dict(ParamEyeBallX=[[0,0],[5,.6],[12,0]])),
                      dict(gazeTargets=[target,dict(target,frame=7,x=.3)]),
                      dict(gazeTargets=[target,dict(target,frame=20)])]:
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                compile_clip({**dict(fps=24,duration=1,gazeTargets=[target]),**extra},self.lib)

    def test_reject_mouth_curves_including_aliases(self):
        plan=dict(duration=2,events=[dict(at=.1,name="blink")])
        for control in ["ParamMouthOpenY","jawOpen","lips","ParamMouthForm","viseme_aa","嘴角","下颌"]:
            with self.subTest(control=control), self.assertRaisesRegex(ValueError,"口部"):
                compile_clip(plan,self.lib,{"ParamEyeLOpen":dict(id=control)})
        for other in [dict(lipSync=True),dict(events=[dict(name="soft_smile",at=0)]),
                      dict(parameterKeys=dict(ParamMouthOpenY=[[0,0],[1,1],[2,0]]))]:
            with self.subTest(other=other),self.assertRaises(ValueError):
                compile_clip({**plan,**other},self.lib)

    def test_direction_and_range(self):
        plan=dict(duration=2,events=[dict(name='glance',direction=-1,at=.5)])
        clip,_=compile_clip(plan,self.lib,{'ParamEyeBallX':dict(id='MyX',range=[-5,1,2])})
        c=clip['Curves'][0]
        self.assertEqual(c['Id'],'MyX')
        self.assertLess(min(c['Segments'][1::3]),-2)
        self.assertEqual(c['Segments'][1],1)

    def test_reject_malformed_cues(self):
        for event in [dict(name='bad'),dict(name='nod',strength=-1),dict(name='blink',at=1.99),
                      dict(name='blink',duration=-1),dict(name='nod',angle=3)]:
            with self.assertRaises(ValueError):
                compile_clip(dict(duration=2,events=[{'at':0,**event}]),self.lib)

    def test_model_wrapper_and_physics(self):
        # File-reference fixture only. No compiled model or SDK execution.
        model=self.root/'m.model3.json'
        for name in ['m.moc3','tex.png']:
            (self.root/name).touch()
        physics=dict(PhysicsSettings=[dict(Output=[dict(Destination=dict(Id='ParamHairFront'))])])
        (self.root/'physics.json').write_text(json.dumps(physics))
        body=json.dumps(dict(Groups=[dict(Name="LipSync",Ids=["SpeechA"]),dict(Name="EyeBlink",Ids=["Lid"])],
                         FileReferences=dict(Moc='m.moc3',Textures=['tex.png'],
                         Motions=dict(Idle=[]),Physics='physics.json')))
        model.write_text(body)
        report=build(self.out,model_path=model)
        refs=read(self.root/'m.mv.model3.json')['FileReferences']
        self.assertEqual(read(self.root/'m.mv.model3.json')["Groups"],[dict(Name="EyeBlink",Ids=["Lid"])])
        self.assertEqual(model.read_text(),body)
        self.assertIn('Idle',refs['Motions'])
        data=report['hair_sway']
        self.assertNotIn('ParamHairFront',data['ids'])
        self.assertIn('ParamHairFront',data['skipped'])
        self.assertEqual(refs['Motions']['MVDirector'][data['index']]['File'],'out/hair_sway.motion3.json')
        with self.assertRaises(ValueError):
            build(self.root/'out2',model_path=model)

    def test_held_gaze_stays_across_the_cut_then_recovers(self):
        keys = [[0,0],[6,0],[10,.85],[12,.8],[24,.8],[27,0]]
        p = dict(duration=27/24, fps=24, parameterKeys=dict(ParamEyeBallX=keys),
                 events=[dict(name='blink',at=.5)])
        clip,_ = compile_clip(p,self.lib)
        self.assertNotIn('_authored',self.lib)
        self.assertEqual(len(p["events"]),1)
        self.assertEqual(len(clip["Curves"]),3)
        val = next(c['Segments'] for c in clip['Curves'] if c['Id']=='ParamEyeBallX')
        track = dict(zip(val[::3],val[1::3]))
        self.assertEqual(track[1],.8)
        self.assertEqual(track[27/24],0)
        self.assertAlmostEqual(max(track.values()),.85)
        for rows in (keys[:-1],[[0,0],[2,3],[5,0]],[[0,0],[4,.1],[4,0]],[[1,0],[3,0]]):
            p["parameterKeys"]["ParamEyeBallX"]=rows
            with self.assertRaises(ValueError):
                compile_clip(p,self.lib)

    def test_alias_to_a_custom_lipsync_parameter_fails_before_write(self):
        model=self.root/"front.model3.json"
        for name in ("actor.moc3","tex.png"):
            (self.root/name).touch()
        body=json.dumps(dict(Groups=[dict(Name="LipSync",Ids=["SpeechChannel"])],
                             FileReferences=dict(Moc="actor.moc3",Textures=["tex.png"])))
        model.write_text(body)
        with self.assertRaisesRegex(ValueError,"LipSync"):
            build(self.out,model_path=model,profile={"ParamEyeLOpen":dict(id="SpeechChannel")})
        self.assertEqual(model.read_text(),body)
        self.assertFalse((self.root/"front.mv.model3.json").exists())

    def test_standalone_never_overwrites(self):
        build(self.out,read(ASSETS/'quiet.json'))
        self.assertTrue((self.out/'performance.motion3.json').is_file())
        with self.assertRaises(FileExistsError):
            build(self.out)

    def test_filter_and_clamp(self):
        clip,info=compile_clip(dict(duration=1,events=[dict(name='blink',at=0,strength=2)]),
                               self.lib,{'ParamEyeLOpen':None})
        self.assertEqual(len(clip['Curves']),1)
        self.assertEqual(info['clipped'],['ParamEyeROpen'])
        self.assertEqual(min(clip['Curves'][0]['Segments'][1::3]),0)
