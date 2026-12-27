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
