"""Regression fixtures use coloured calibration cards, generated in a temp directory."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import wave

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / 'scripts'
sys.path.insert(0,str(TOOLS))
from review_common import timeline
from direction import directing


class Direction(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)
        self.s = dict(at=0, action='翻面', camera='固定', motif='card', role='揭示图案', framing='特写',
                      sceneMode='2d', sceneAction='侧光移向画面外', poseId='A', fx=[],
                      performance=dict(mode='cel', lead=['panel'], anchor='中线',roi=[40,20,80,50],
                                       keys=[[0,'正'],[4,'侧'],[8,'反']]))
        self.plan = dict(width=160,height=90, fps=12, duration=1,bpm=120,hasVocals=False,
                         colors=['#000000','#ffffff','#ff8000','#0000ff'],shots=[self.s],
                         musicEvents=[dict(id='flip',at=.6,sound='snare',via='action',offsetFrames=1,event='反面')])
        self.trace = dict(fps=12,shots={'1':dict(actorScale=[1]*12,cameraScale=[1]*12,
                        parts=dict(panel=[[0,0,0]]*12),cels=dict(panel=['a']*4+['b']*4+['c']*4))})

    def put(self,name,obj):
        f=self.d/name
        f.write_text(json.dumps(obj),encoding='utf8')
        return f

    def call(self,tool,*args,status=0):
        r=subprocess.run(['node' if tool.endswith('.cjs') else sys.executable,TOOLS/tool,*args],
                         cwd=self.d,text=True,capture_output=True)
        self.assertEqual(r.returncode,status,r.stdout+r.stderr)
        if status==2 or (status and tool.endswith(".cjs")): return r.stderr
        return json.loads(r.stdout) if tool in ('storyboard-lint.py','local-proof.py') else r.stdout

    def lint(self,*args,status=0,curves=True):
        if curves:
            args=('--motion',self.put('trace.json',self.trace),*args)
        return self.call('storyboard-lint.py',self.put('t.json',self.plan),'--director','--strict',*args,status=status)

    def notes(self,*args,**kwargs):
        return {n['code'] for n in self.lint(*args,status=1,**kwargs)['notes']}

    def test_uniform_type_is_reviewable_and_block_corruption_is_rejected(self):
        cues=[dict(at=i*.25,end=(i+1)*.25,text="AB",tokens=["A","B"]) for i in range(4)]
        self.plan.update(hasVocals=True,typography=dict(enter="glide",exit="fade",cues=cues))
        self.assertIn("typeRepeat",self.notes())
        cues[2].update(blocks=[[-1,-1,1],[1,1,1.2]])
        self.lint()
        cues[2]["blocks"].pop()
        self.assertIn("blocks",self.lint(status=2))
        cues[2].pop("blocks")
        self.plan["typography"].update(consistencyReason="One steady reading band")
        self.lint()
        self.plan["shots"].append(dict(at=.75,action="next"))
        cues[2].update(end=.80,exit="shrink")
        self.assertIn("typeTail",self.notes(curves=False))

    def test_continuous_movement_is_not_a_peak(self):
        self.s["performance"].update(mode="rig")
        angle=self.trace["shots"]["1"]["parts"]
        angle["panel"]=[[f,(f-3)**2,0] for f in range(12)]
        self.plan["musicEvents"][0].update(peak=dict(part="panel",measure="minY",radius=7))
        self.assertIn("peakTiming",self.notes())
        angle["panel"]=[[f,(f-8)**2,0] for f in range(12)]
        q=self.lint()["motion"]["observedBeats"][0]
        self.assertEqual(q["observedFrame"],8)
        self.plan["musicEvents"][0]["peak"]["measure"]="speed"
        angle["panel"]=[[f+(2 if f>=8 else 0),0,0] for f in range(12)]
        self.lint()
        self.plan["musicEvents"][0]["peak"]["part"]="missing"
        self.assertIn("peak",self.lint(status=2))

    def test_measure_figures_before_binding(self):
        im=Image.new('RGBA',(160,120))
        im.paste((230,230,230,255),(50,10,80,30))
        im.save(self.d/'actor.png')
        ref=dict(image='actor.png',head=[50,10,20,20],sole=109,marks=dict(belt=50))
        candidate=dict(shot=1,image='actor.png',alphaWindow=[40,0,60,34],sole=109,marks=dict(belt=50))
        self.s['fullBody']=True
        self.assertIn("figureReference",self.notes())
        self.plan.update(figureChecks=[dict(reference=ref,poses=[candidate])])
        self.assertIn("figureRatio",self.notes())
        self.call('proportions.py','t.json','--sheet','comparison.png')
        self.assertTrue((self.d/'comparison.png').exists())
        ref["head"][2]=30
        r=self.lint()
        self.assertEqual(r["figures"][0]["poses"][0]["headWidth"],.3)
        candidate["marks"]["belt"]=65
        self.assertIn("figureRatio",self.notes())
        candidate["perspective"]="extreme low angle"
        self.assertIn("figureView",self.notes())
        candidate['alphaWindow'][0]=50
        self.assertIn("透明窗",self.lint(status=2))

    def test_cut_match_only_for_declared_subjects(self):
        from motion_review import cut_matches
        shots=[dict(frame=0,end=2),dict(frame=2,end=4)]
        p=dict(shots=shots,width=400,height=200)
        trace={"1":dict(subjects=dict(ball=[[250,10,1],[310,40,1]])),
               "2":dict(subjects=dict(ball=[[30,20,1],[60,30,1]]))}
        notes=[]
        def read():
            notes.clear()
            return cut_matches(p,trace,True,lambda *n:notes.append(n[0]))
        self.assertEqual([],read())
        shots[0]["matchOut"]="ball"
        self.assertGreater(read()[0]["diagonalFraction"],.6)
        self.assertEqual(notes,["matchGap"])
        trace["2"]["subjects"]["ball"][0]=[314,40,1]
        self.assertLess(read()[0]["diagonalFraction"],.01)
        self.assertFalse(notes)
        trace["2"]["subjects"]["ball"][0][-1]=0
        read()
        self.assertEqual(notes,["lostMatch"])

    def test_word_placement_across_a_changing_background(self):
        from type_space import SpaceCheck
        plan=dict(width=200,height=100,shots=[dict(end=20)])
        lines=[dict(cue=1,first=0,end=20)]
        mask=np.zeros((100,200),bool)
        mask[48:53,92:111]=True
        def measure(guard):
            review=SpaceCheck(plan,lines)
            for f in range(20):
                frame=np.zeros((100,200),np.int16)
                frame[30:57,:]=120
                if f==12:
                    frame[30:57,:]=245
                review.observe(f,frame,mask,guard)
            return review.result(1,1,19)
        r=measure(None)
        self.assertEqual(r["riskFrame"],12)
        self.assertEqual(r["shift"],[0,.16])
        self.assertIsNone(measure([0,55,200,45])["shift"])
        plan['colors']=['#ffffff','#000000']
        self.assertIsNone(measure(None)["shift"])
        review=SpaceCheck(plan,lines*2)
        review.observe(5,mask,mask,None)
        self.assertFalse(review.result(1,0,19))

    def test_music_events_rebind_and_explicit_offsets(self):
        r=self.lint()
        self.assertEqual(r['direction']['events'][0]['targetFrame'],7)
        self.assertEqual(r['direction']['events'][0]['frame'],8)
        self.assertFalse(r['evidence']['decoded'])
        self.assertEqual(r['direction']['pilot']['focus'],8)
        self.s.pop('performance')
        self.plan['shots'].append(dict(at=.5,action='next'))
        self.plan['musicEvents'].append(dict(id='same',at=8/12,via='type',sound='note',event='title'))
        p=timeline(self.put('p',self.plan))
        self.assertNotIn('accents',p['shots'][0])
        self.assertEqual([a['frame'] for a in p['shots'][1]['accents']],[2,2])
        self.plan['musicEvents'][1]['id']='flip'
        self.assertIn('重复',self.lint(curves=False,status=2))

    def test_no_accidental_credit_to_background_or_tiny_channel(self):
        self.s['action']='眨眼'
        self.s['performance'].update(mode='rig')
        data=self.trace['shots']['1']
        data.pop('cels')
        data['parts']['panel']=[[.01*i,0,0] for i in range(12)]
        self.assertTrue({'leadMismatch','microMotion'}<=self.notes())
        data['parts']['panel']=[[0,0,0]]*7+[[16,0,0]]*5
        self.assertIn('jointJump',self.notes())
        self.s['action']='转动机械臂'
        data['parts']['panel']=[[0,0,2*i] for i in range(12)]
        self.lint()

    def test_pose_exposure_and_intentional_snap(self):
        d=self.trace['shots']['1']
        d['cels']['panel']=['a']*8+['b']*4
        self.assertTrue({'poseTiming','poseCoverage'}<=self.notes())
        self.s['performance']['keys'].pop(1)
        self.assertIn('breakdown',self.notes())
        self.s['performance'].update(mode='snap',reason='拍下立刻切成反面')
        self.lint()
        d['cels']['panel']=['a']*12
        self.assertIn('staticPart',self.notes())

    def test_score_plan_range_and_length(self):
        report=dict(start=0,fps=12,duration=1,energy=[.1]*12)
        self.lint('--score',self.put('m',report))
        for changes in [dict(start=3),dict(duration=.5),dict(fps=24),dict(energy=[.1]*10)]:
            self.assertIn('score.',self.lint('--score',self.put('m',{**report,**changes}),status=2))

    def test_parallax_ignores_shared_pan_zoom(self):
        self.s['sceneMode']='2.5d'
        self.assertIn('missingPlanes',self.notes())
        self.trace['shots']['1']['planes']={'near':[[i,0,1+i*.1,0,1] for i in range(12)],
            'far':[[i+10*(1+i*.1),0,2*(1+i*.1),0,1] for i in range(12)]}
        self.assertIn('flatPlanes',self.notes())
        self.trace['shots']['1']['planes']['far']=[[0,0,1,0,1]]*12
        self.lint()

    def test_all_cut_beats_and_hardest_shot(self):
        self.s['at']=2
        self.plan.update(duration=6,shots=[dict(at=0,action='a'),self.s,dict(at=4,action='c')],
            musicEvents=[dict(id=str(i),at=i,via='cut',sound='click',event='switch') for i in (0,2,4)])
        r=self.lint(curves=False,status=1)
        self.assertIn('cutOnly',{n['code'] for n in r['notes']})
        self.assertEqual(r['direction']['pilot']['shot'],2)
        self.assertEqual(r['direction']['pilot']['end']-r['direction']['pilot']['first'],48)

    def test_invalid_focus_onsets_and_roi(self):
        self.plan.update(hasVocals=True,typography=dict(cues=[dict(at=0,end=.9,text='ABC',tokens=['A','BC'],
                     focus=dict(index=0,at=.12),onsets=[.1,.3])]))
        self.lint()
        cue=self.plan['typography']['cues'][0]
        cue.update(onsets=[.1])
        self.assertIn('onsets',self.lint(status=2))
        cue.update(onsets=[.1,.3],focus=dict(index=1,at=.2))
        self.assertIn('强调',self.lint(status=2))
        self.s['performance']['roi']=[157,0,4,1]
        self.assertIn('roi',self.lint(status=2))

    def cards(self):
        for i,color in enumerate(['red','white','blue']):
            Image.new('RGB',(60,40),color).save(self.d/f'{i}.png')
        self.s.update(layers=[dict(id='panel',role='actor',
                      cels=[dict(frame=i*4,image=f'{i}.png') for i in range(3)])])
        self.put('t.json',self.plan)

    def test_render_to_decoded_evidence(self):
        samples=np.random.default_rng(28).normal(0,.1,16000)
        with wave.open(str(self.d/'source.wav'),'wb') as f:
            f.setparams((1,2,16000,0,'NONE',''))
            f.writeframes((samples*32000).astype('<i2').tobytes())
        self.plan.update(audio='source.wav',hasVocals=True,typography=dict(cues=[
            dict(at=.1,end=.95,text='ABC',tokens=['A','BC'],focus=dict(index=0,at=.25,color='#00ffff'),
                 size=.18,x=.5,y=.83,enter='cut',exit='cut')]))
        self.cards()
        self.call('export.cjs','t.json','on.mp4','--trace','actual.json')
        self.call('render.cjs','t.json','off.mp4','--no-text')
        args=('--video','on.mp4','--motion','actual.json','--audio','source.wav','--clean-video','off.mp4')
        result=self.lint(*args,'--sheet','proof.png','--type-sheet','lyrics.png',curves=False)
        self.assertTrue((self.d/'lyrics.png').exists())
        self.assertGreaterEqual(result['screen']['lyricComparison'][0]['reviewFrame'],2)
        self.assertTrue((self.d/'proof.png').is_file())
        self.assertTrue(result['screen']['audio']['aligned'])
        self.assertEqual(result['screen']['regions'][0]['peaks'],[4,8])
        self.assertIsNone(result['screen']['regions'][0]['peak'])
        self.assertGreater(result['screen']['lyricComparison'][0]['visibleFrames'],6)
        self.assertIn('missingTextPixels',self.notes('--video','off.mp4','--clean-video','off.mp4',curves=False))
        def verify(video, *clean, status=0):
            return self.call('storyboard-lint.py','t.json','--video',video,'--check-lyrics',
                             *clean,status=status)
        verify('on.mp4',status=1)
        verify('off.mp4','--clean-video','off.mp4',status=1)
        self.assertEqual(verify('on.mp4','--clean-video','off.mp4')['lyrics']['trackAudit']['movingCues'],[1])
        self.call('render.cjs','t.json','frozen.mp4','--solo','--freeze','panel')
        self.assertTrue({'weakEvent','quietROI'}<=self.notes('--video','frozen.mp4',curves=False))
        self.plan['typography']['renderer']='custom'
        self.put('t.json',self.plan)
        verify('on.mp4',status=1)
        verify('off.mp4','--clean-video','off.mp4',status=1)
        custom=verify('on.mp4','--clean-video','off.mp4')
        self.assertNotIn('trackAudit',custom['lyrics'])
        self.assertEqual(custom['lyrics']['motion'],'unverified')
        self.assertGreater(custom['screen']['lyricComparison'][0]['visibleFrames'],6)

    def test_local_isolation_positive_and_negative(self):
        self.cards()
        for f,opts in [('on',[]),('off',['--freeze','panel'])]:
            self.call('render.cjs','t.json',f+'.mp4','--solo',*opts)
        cfg=dict(window=[0,12],active={'front':[55,30,40,25]},protect={'edge':[2,2,16,20]},returnFrames=[0])
        blind=self.call('local-proof.py',self.put('c',cfg),'off.mp4','on.mp4','--strict',status=1)
        self.assertEqual(blind['notes'][0]['code'],'insensitive')
        cfg['colorOnly']=['edge']
        r=self.call('local-proof.py',self.put('c',cfg),'off.mp4','on.mp4','--strict','--sheet','pair.png')
        self.assertFalse(r['notes'])
        cfg['protect']['edge']=[62,40,10,10]
        cfg['returnFrames']=[11]
        r=self.call('local-proof.py',self.put('c',cfg),'off.mp4','on.mp4','--strict',status=1)
        self.assertEqual({'return','leak'},{v['code'] for v in r['notes']})
        r=self.call('local-proof.py',self.put('c',cfg),'off.mp4','off.mp4','--strict',status=1)
        self.assertEqual(r['notes'][0]['code'],'inactive')


    def test_early_pose_cannot_pass_by_holding_until_the_beat(self):
        d=self.trace['shots']['1']
        d['cels']['panel']=['a']*3+['b']*2+['c']*7
        r=self.lint(status=1)
        self.assertTrue({'earlyExposure','beatWithoutLead'}<={v['code'] for v in r['notes']})
        self.assertEqual(r['motion']['observedBeats'][0]['nearest'],{'panel':[5]})
        self.plan['musicEvents'][0].update(via='hold')
        self.assertEqual(self.notes(),{'earlyExposure'})
        self.s['performance']['keys'][-1][0]=5
        self.lint()

    def test_cut_pairs_include_short_shots_and_missing_assets_outside_pilot(self):
        self.cards()
        self.plan.update(duration=7,shots=[self.s,
            dict(at=4,action='short',fx=[],image='1.png'),dict(at=4.09,action='last',fx=[],image='2.png')])
        self.put('t.json',self.plan)
        self.call('render.cjs','t.json','cut.mp4')
        self.call('consistency-sheet.py','t.json','cuts.png','--cuts','--video','cut.mp4')
        with Image.open(self.d/'cuts.png') as img:
            self.assertEqual(img.size,((384+12)*4+12,(216+44)*2+12))
        self.plan['shots'][-1]['image']='not-yet-created.png'
        self.put('t.json',self.plan)
        report=self.call('storyboard-lint.py','t.json','--director')
        self.put('plan-review.json',report)
        self.call('render.cjs','t.json','pilot.mp4','--pilot','plan-review.json')
        self.plan['pilotFrame']=82
        self.put('t.json',self.plan)
        self.assertIn('Pilot report',self.call('render.cjs','t.json','out.mp4','--pilot','plan-review.json',status=1))
        self.assertFalse((self.d/'out.mp4').exists())

    def test_no_text_credit_for_scene_changes_and_ink_overlaps(self):
        self.plan.update(hasVocals=True,typography=dict(cues=[
            dict(at=0,end=1,text='TEST',x=.5,y=.5,size=.34,enter='cut',exit='cut',color='#000000')]),
            lyricMode='static')
        self.plan['musicEvents'].append(dict(id='word',at=.5,via='type',event='type',sound='snare'))
        self.s['keepClear']=[36,20,88,50]
        self.cards()
        self.call('render.cjs','t.json','words.mp4','--trace','word-trace.json')
        self.call('render.cjs','t.json','clean.mp4','--no-text')
        r=self.lint('--video','words.mp4','--clean-video','clean.mp4',status=1,curves=False)
        self.assertIn('typeOverlap',[v['code'] for v in r['notes']])
        self.assertGreater(r['screen']['typeOverlaps'][0]['overlapFrames'],2)
        r=self.lint('--video','clean.mp4','--clean-video','clean.mp4',status=1,curves=False)
        self.assertIn('quietType',[v['code'] for v in r['notes']])
        self.assertIn('videoSha256',self.lint('--video','clean.mp4','--motion','word-trace.json',
                                               curves=False,status=2))
        self.s['action']='改动'
        self.assertIn('planSha256',self.lint('--motion','word-trace.json',curves=False,status=2))


    def test_local_proof_renders_matching_ranges_and_absolute_frame_numbers(self):
        self.cards()
        cfg=dict(window=[2,10],active={'front':[55,30,40,25]},protect={'edge':[2,2,16,20]},
                 colorOnly=['edge'],returnFrames=[3],reviewFrames=[6])
        report=self.call('local-proof.py',self.put('c',cfg),'--plan','t.json','--freeze','panel',
                         '--strict','--solo','--sheet','auto.png')
        self.assertEqual(report['regions']['front']['peakFrame'],4)
        self.assertEqual(report['checked'],8)
        self.assertTrue(report['solo'])
        self.assertTrue((self.d/'auto.png').exists())
        self.assertEqual(list(self.d.glob('*.mp4')),[])
        self.assertIn('freeze',self.call('local-proof.py','c','--plan','t.json','--freeze','ghost',status=2))

    def test_baked_secondary_does_not_mask_static_rig_or_get_called_static(self):
        self.s['performance']['mode']='rig'
        self.s['motionParts']=['panel','strand']
        d=self.trace['shots']['1']
        d['cels']['strand']=[str(i) for i in range(12)]
        d['parts']['strand']=[[0,0,0]]*12
        self.assertIn('staticPart',self.notes())
        d['parts']['panel']=[[i,0,0] for i in range(12)]
        self.lint()


    def test_embedded_review_is_self_contained_and_keeps_annotations_inert(self):
        import base64
        self.cards()
        self.call('render.cjs','t.json','render #1.mp4')
        title = '</script><script>alert("test")</script>'
        annotation = self.put("notes.json",[dict(at=.66,title=title,note="观察切入")])
        self.call('storyboard-lint.py','t.json','--video','render #1.mp4','--page','view.html',
                  '--embed-video','--annotations',annotation)
        html = (self.d/'view.html').read_text()
        self.assertNotIn(title,html)
        data = json.loads(html.split('const D=',1)[1].split(chr(10),1)[0])
        self.assertEqual(data['groups']['审片笔记'][0][:2],[8,title])
        self.assertEqual(base64.b64decode(data['src'].split(',')[1]),(self.d/'render #1.mp4').read_bytes())
        self.call('storyboard-lint.py','t.json','--video','render #1.mp4','--page','link.html')
        linked = (self.d/'link.html').read_text()
        self.assertIn('render%20%231.mp4',linked)
        self.call('storyboard-lint.py','t.json','--video','render #1.mp4','--page','link.html',status=2)

