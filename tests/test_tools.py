"""End-to-end probes. All media are generated offline in temporary directories."""
import json
from pathlib import Path
import shutil
import socket
import os
import subprocess
import sys
import tempfile
import unittest
import wave
import numpy as np
from PIL import Image

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import score
from diagnose import diagnose,changes


class TestTools(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir=Path(temp.name)
        self.plan=dict(fps=24,duration=6,start=0,width=320,height=180,bpm=108,
            colors=["#000000","#ffffff","#880000","#448899"],shots=[dict(at=0,fx=[],bgFx=['orbit'])])

    def test_score(self):
        x=np.zeros(6*16000)
        for i in range(1600,len(x),8000): x[i:i+80]=np.hanning(80)
        with wave.open(str(self.dir/'click.wav'),'wb') as f:
            f.setparams((1,2,16000,0,'NONE',''))
            f.writeframes((x*20000).astype('<i2').tobytes())
        (self.dir/'plan.json').write_text(json.dumps(self.plan))
        subprocess.run([sys.executable,ROOT/'scripts/score.py','plan.json','click.wav','--out','map.json',
                        '--merge','new.json'],cwd=self.dir,check=True,capture_output=True)
        merged=json.loads((self.dir/'new.json').read_text())
        self.assertEqual(len(merged['energy']),144)
        self.assertTrue(np.allclose(merged['beats'],np.arange(.1,6,.5),atol=.02))
        self.assertEqual(score.analyse(x,merged)['beatSource'],'provided')
        self.assertEqual(score.analyse(x*0,self.plan)['beats'],[])
        self.assertEqual(score.analyse(x*0,self.plan)['rests'],[[0,6]])
        self.assertNotIn('beats',json.loads((self.dir/'plan.json').read_text()))

    def test_score_before_storyboarding(self):
        # A clip range alone should give the same analysis as a storyboard.
        with wave.open(str(self.dir/'silent.wav'),'wb') as f:
            f.setparams((1,2,16000,0,'NONE',''))
            f.writeframes(bytes(16000 * 3 * 2))
        segment = dict(fps=24, start=1, duration=2, beats=[0.2, 0.7, 1.2])
        def run(plan, *extra, valid=True):
            (self.dir/'range.json').write_text(json.dumps(plan))
            output = self.dir/'report.json'
            proc = subprocess.run([sys.executable, ROOT/'scripts/score.py', 'range.json',
                                   'silent.wav', '--out', output, *extra], cwd=self.dir, capture_output=True)
            if not valid:
                self.assertNotEqual(proc.returncode, 0)
                self.assertFalse(output.exists())
                return
            self.assertEqual(proc.returncode, 0, proc.stderr)
            data = json.loads(output.read_text())
            output.unlink()
            return data
        baseline = run(dict(segment, shots=[dict(at=0)]))
        self.assertEqual(run(segment), baseline)
        self.assertEqual(run(dict(segment, shots=[])), baseline)
        self.assertEqual(run(dict(segment, start=1, end=3, beats=[1.2,1.7,2.2],
                                  shots=[[1, 'start']]))['energy'], baseline['energy'])
        for change in (dict(fps=0), dict(start=-1), dict(duration=0), dict(shots=None),
                       dict(shots=[dict(at=1)]), dict(beats=[2.1]), dict(end=4)):
            run(dict(segment, **change), valid=False)
        for plan in (segment, dict(segment, shots=[])):
            run(plan, '--merge', 'merged.json', valid=False)
            self.assertFalse((self.dir/'merged.json').exists())

    def test_actual_motion_peak(self):
        src=self.dir/'move.mp4'
        frames=np.zeros((48,90,160),np.uint8)
        frames[15:,:,20:80]=255
        frames[10:,:,80:]=255
        subprocess.run(['ffmpeg','-v','error','-f','rawvideo','-s','160x90','-pix_fmt','gray','-r','24',
            '-i','-','-c:v','libx264','-pix_fmt','yuv420p',src],input=frames.tobytes(),check=True)
        plan={'fps':24,'beats':[.5],'shots':[dict(frame=0,end=48,accents=[dict(frame=12,via='action')])]}
        data=changes(src,24,[0,0,80,90])
        report=diagnose(plan,data,5)['events'][0]
        self.assertEqual(report['deltaFrames'],3)
        self.assertEqual(report['next'],'inspect-motion-peak')
        self.assertEqual(diagnose(plan,changes(src,24,None),5)['events'][0]['peak'],10)
        with self.assertRaises(ValueError): diagnose(plan,data[:-1],5)

    def queue(self,*args,ok=0,project=False):
        opt=['--project','project'] if project else ['--timeline','plan.json']
        p=subprocess.run(['node',ROOT/'scripts/production.mjs',*args,*opt,'--dir','jobs'],
                         cwd=self.dir,text=True,capture_output=True)
        self.assertEqual(p.returncode,ok,p.stderr+p.stdout)
        return json.loads(p.stdout) if p.stdout else p.stderr

    def test_forward_reuse_never_queues_a_duplicate(self):
        from art_evidence import verify_plates
        Image.new('RGB',(20,16),'red').save(self.dir/'ref.png')
        main=dict(at=2,rowId='wide',characterIds=['a'],poseId="sit",artUse=dict(view="profile",contact="seat"))
        inset=dict(at=0,rowId='detail',characterIds=['a'],poseId="sit",
                   artUse=dict(view="profile",contact="seat",fromRow="wide",via="crop",reveal="eyes"))
        self.plan.update(characters=[dict(id='a',name='solo',refs=['ref.png'])],shots=[inset,main])
        def save():
            (self.dir/'plan.json').write_text(json.dumps(self.plan))
        save()
        table=self.queue('plan')
        self.assertEqual(table[0]['status'],'reuse')
        self.assertNotIn("prompt",json.loads(Path(table[0]['job']).read_text()))
        self.assertIn('wide',self.queue('request','--ids','detail',ok=2))
        self.assertIn('wide',self.queue('attach','--ids','detail','--image','ref.png',ok=2))
        worker=self.dir/'worker'
        worker.write_text('#!/bin/sh\necho 1 >> calls\ncp ref.png "$2"\n')
        worker.chmod(0o700)
        result=self.queue('run','--worker',worker,'--jobs','2')
        self.assertEqual([row['id'] for row in result],['wide'])
        self.assertEqual((self.dir/'calls').read_text().strip(),'1')
        self.assertTrue(Path(self.queue("status")[0]["source"]).is_file())
        main.update(scene="new")
        save()
        self.assertTrue(all(r["changed"] for r in self.queue("plan")))
        # The identical file may be a multi-pose sheet. Verify the tile too.
        main.update(image="ref.png",crop=[0,0,10,16])
        inset.update(image="ref.png",crop=[10,0,10,16])
        perf=dict(blocking=[],unresolved=[])
        result=verify_plates(self.plan,self.dir,True,perf,lambda *a:None)
        self.assertEqual(result["reuses"][0]["sourceCheck"],"mismatch")
        self.assertEqual(perf["blocking"],[1,2])
        inset["crop"]=main["crop"]
        result=verify_plates(self.plan,self.dir,True,dict(blocking=[],unresolved=[]),lambda *a:None)
        self.assertEqual(result["reuses"][0]["sourceCheck"],"sameInput")

    def test_registered_actor_layer_is_not_a_new_job(self):
        Image.new('RGB',(20,16),'red').save(self.dir/'source.png')
        s=dict(at=0,rowId='wait',characterIds=['a'],poseId='wait',
               artUse=dict(view='front',contact='seat'),layers=[dict(role='actor',image='source.png')])
        self.plan.update(characters=[dict(id='a',name='solo')],shots=[s])
        def save():
            (self.dir/'plan.json').write_text(json.dumps(self.plan))
        save()
        self.assertTrue(self.queue('plan')[0]['existing'])
        b=json.loads((self.dir/'jobs/art-budget.json').read_text())
        self.assertEqual(b['needed'],[])
        self.assertEqual(self.queue('run','--worker',sys.executable),[])
        s['layers'][0]['image']='missing.png'
        save()
        self.assertIn('missing.png',self.queue('plan',ok=2))
        s['layers'][0].update(role='part',image='source.png')
        save()
        self.assertFalse(self.queue('plan')[0]['existing'])

    def test_plate_key_tracks_drawing_not_local_variants(self):
        # The same framing with a changed contact needs a fresh source. The
        # same source with an extra eyelid does not need a second drawing.
        shot=dict(at=0,rowId='seat',characterIds=['a'],poseId='端坐',
                  artUse=dict(view='侧面',contact='手搭膝上',costume='格子外套'))
        self.plan.update(characters=[dict(id='a',name='solo')],shots=[shot],style='平涂')
        def plan():
            (self.dir/'plan.json').write_text(json.dumps(self.plan))
            return self.queue('plan')[0]
        original=plan()
        shot['artUse'].update(variants=['半闭','闭合'],repair='缝线补色')
        self.assertEqual(plan()['job'],original['job'])
        shot['artUse']['contact']='双手扶膝'
        self.assertNotEqual(plan()['job'],original['job'])
        shot.update(style='重绘为白描',styleReason='私有调度说明')
        version=plan()['job']
        prompt=self.queue('request','--ids','seat')['prompt']
        for mark in ['双手扶膝','格子外套','侧面','端坐','重绘为白描']:
            self.assertIn(mark,prompt)
        for mark in ['半闭','缝线补色','私有调度说明','平涂']:
            self.assertNotIn(mark,prompt)
        shot['style']='平涂'
        self.assertNotEqual(plan()['job'],version)

    def test_alias_reports_a_supplied_plate_separately_from_pending(self):
        main=dict(at=0,rowId='wide',characterIds=['a'],poseId='sit',artUse=dict(view='front',contact='seat'),
                  layers=[dict(role='actor',image='plate.png')])
        close=dict(at=3,rowId='close',characterIds=['a'],poseId='sit',
                   artUse=dict(view='front',contact='seat',fromRow='wide',via='crop',reveal='eyes'))
        Image.new('RGB',(12,12),'red').save(self.dir/'plate.png')
        self.plan.update(characters=[dict(id='a',name='solo')],shots=[main,close])
        (self.dir/'plan.json').write_text(json.dumps(self.plan))
        self.assertEqual(self.queue('plan')[0]['status'],'supplied')
        self.assertEqual(self.queue('status')[1]['sourceStatus'],'supplied')
        self.assertEqual(self.queue('run','--worker',sys.executable),[])

    def test_local_queue(self):
        Image.new('RGB',(16,16),'red').save(self.dir/'ref.png')
        self.plan.update(characters=[dict(id='c',name='hero',refs=['ref.png'])],
             shots=[dict(at=0,rowId='actor',characterIds=['c']),dict(at=3,rowId='bg')])
        (self.dir/'plan.json').write_text(json.dumps(self.plan))
        before=self.queue('plan','--intent',ROOT/'assets/director-template.json')
        folder=Path(before[0]['job']).parent
        self.assertEqual(len(list((folder/'work').glob('*/*/context.json'))),4)
        worker=self.dir/'worker'
        worker.write_text('#!/bin/sh\nif [ ! -f tried ]; then touch tried; exit 1; fi\ncp ref.png "$2"\n')
        worker.chmod(0o700)
        r=self.queue('run','--ids','actor','--worker',worker,'--retries','1')
        self.assertEqual(r[0]['attempts'],2)
        self.assertEqual(self.queue('run','--ids','actor','--worker',worker),[])
        lock=folder/'busy'
        lock.write_text(json.dumps(dict(host=socket.gethostname(),pid=os.getpid())))
        self.queue('unlock','--ids','actor',ok=2)
        dead=subprocess.Popen([sys.executable,'-c','pass'])
        dead.wait()
        lock.write_text(json.dumps(dict(host=socket.gethostname(),pid=dead.pid)))
        self.queue('unlock','--ids','actor')
        self.assertFalse(lock.exists())
        (folder/'art.png').unlink()
        self.assertEqual(self.queue('status')[0]['status'],'missing-or-modified')
        self.assertEqual(self.queue('run','--worker',worker,'--jobs','2')[0]['status'],'ready')
        Image.new('RGB',(16,16),'blue').save(self.dir/'ref.png')
        self.queue('status',ok=2)
        after=self.queue('plan')
        self.assertEqual([j['changed'] for j in after],[True,False])
        self.assertEqual([j['status'] for j in after],['pending','ready'])

    @unittest.skipUnless(shutil.which('copulse'),'optional CoPulse installation')
    def test_copulse_atomic(self):
        (self.dir/'plan.json').write_text(json.dumps(self.plan))
        def cp(*args):
            return json.loads(subprocess.check_output(['copulse',*args,'--project','project'],cwd=self.dir))
        cp('import','plan.json')
        rid=self.queue('plan',project=True)[0]['id']
        Image.new('RGB',(16,16),'blue').save(self.dir/'ref.png')
        self.queue('attach','--image','ref.png','--ids',rid,project=True)
        self.queue('diff','--ids',rid,project=True)
        self.assertFalse(cp('shots','list')['rows'][0]['image'])
        r=self.queue('apply','--ids',rid,project=True)
        self.assertEqual(r['revision'],2)
        self.assertTrue(cp('shots','list')['rows'][0]['image'])
        self.queue('apply','--ids',rid,'--replace',project=True,ok=2)
        self.queue('plan',project=True)
        self.queue('apply','--ids',rid,project=True,ok=2)
