"""Synthetic tests. Neither fixtures nor scores decide if the art is good."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest

from PIL import Image

TOOLS = Path(__file__).resolve().parents[1] / 'scripts'


class Creative(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.write = lambda name, data: (self.base/name).write_text(
            json.dumps(data, ensure_ascii=False), encoding='utf8')
        for name, color in [('actor','blue'),('look','orange'),('other','red'),('layout','white')]:
            Image.new('RGB', (80,64), color).save(self.base / (name+'.png'))
        self.shot = dict(rowId='one', at=0, characterIds=['a'], framing='half',
                         scene='room', action='first thing', layout='layout.png',
                         artBrief='shown now', reviewCrop=[0,0,40,40], image='actor.png')
        self.plan = dict(fps=12,width=80,height=64,duration=2,hasVocals=False,
            characters=[dict(name='Actor',id='a',refs=['actor.png'])],
            artBible=dict(styleMaster='look.png',line='ink',reviewCrop=[4,4,40,40],
                          paletteBySection={'default':'cold','old':'warm'}),
            concept='never paint the secret',
            shots=[self.shot,dict(at=1,rowId='two',artBrief='the secret',section='old',image='other.png')],
            musicEvents=[dict(at=0,id='call',via='hold',sound='note',event='door'),
                         dict(at=1,id='reply',via='cut',sound='stop',event='two shadows')],
            treatment=dict(mode='story',risk='too dim',steps=[
              dict(cue='call',read='one guest',rowId='one'),
              dict(cue='reply',read='two guests',rowId='two',recalls='call')]))

    def run_tool(self, script, *args, code=0):
        self.write('plan.json',self.plan)
        exe = 'node' if script.endswith('mjs') else sys.executable
        proc = subprocess.run([exe,TOOLS/script,*args],cwd=self.base,capture_output=True,text=True)
        self.assertEqual(proc.returncode,code,proc.stderr+proc.stdout)
        return proc.stderr if code==2 else proc.stdout

    def queue(self,op,*args,code=0):
        result=self.run_tool('production.mjs',op,'--timeline','plan.json','--dir','jobs',*args,code=code)
        return result if code else json.loads(result)

    def lint(self,*args,code=0):
        r=self.run_tool('storyboard-lint.py','plan.json','--director',*args,code=code)
        return r if code else json.loads(r)

    def test_typography_runs_are_local_and_keep_intent(self):
        rows = [dict(at=i/5,end=(i+1)/5,text="AB") for i in range(9)]
        rows[-2].update(tracking=.32)  # different spacing alone does not change the staging
        rows[-1].update(vertical=True)
        self.plan.update(hasVocals=True,typography=dict(cues=rows))
        report=self.lint("--creative")
        self.assertEqual([(r["cues"],r["shots"]) for r in report["lyrics"]["repeatedRuns"]],
                         [(list(range(1,9)),[1,2])])
        self.assertIn("typeRepeat",{n["code"] for n in report["notes"]})
        self.plan["typography"]["consistencyReason"]="uniform reading band"
        r=self.lint("--creative")
        self.assertNotIn("typeRepeat",{n["code"] for n in r["notes"]})
        self.assertEqual(r["lyrics"]["repeatedRuns"][0]["reason"],"uniform reading band")
        rows[4].update(x=.25)
        r=self.lint()
        self.assertEqual([run["cues"] for run in r["lyrics"]["repeatedRuns"]],[[1,2,3,4]])
        self.plan["lyricMode"]="static"
        self.assertFalse(self.lint()["lyrics"].get("repeatedRuns"))

    def test_secondary_motion_is_a_decision_not_a_quota(self):
        self.shot.update(sceneAction="风吹起窗帘",action="抬眼追随飞鸟",animated=True,
                         performance=dict(mode="cel",lead=["eyelid"],anchor="eye",
                                          keys=[[0,"睁眼"],[3,"闭眼"],[8,"重开"]]))
        def codes():
            return {n["code"] for n in self.lint("--creative")["notes"]}
        self.assertTrue({"gazePlan","windResponse"} <= codes())
        self.shot.update(motionParts=["eyelid","iris","scarf"])
        self.assertNotIn("windResponse",codes())
        self.assertNotIn("gazePlan",codes())
        self.assertIn("layerPlan",codes())
        self.shot["layers"]=[dict(id="wall")]
        self.assertIn("layerPlan",codes())
        self.shot["layers"].append(dict(id="scarf"))
        self.assertNotIn("layerPlan",codes())
        self.shot.pop("layers")
        self.shot["layerBrief"]="衣领上方围巾轮廓清楚，身后留空"
        self.assertNotIn("layerPlan",codes())
        self.shot.pop("performance")
        self.shot.update(animated=False,action="面朝窗外",motionParts=[],stillReason="窗在人物身后")
        self.shot["responseReason"]="隔着玻璃，风只在窗外"
        self.assertTrue({"gazePlan","windResponse","layerPlan"}.isdisjoint(codes()))
        self.shot.pop("responseReason")
        self.shot["sceneAction"]="无风，远方灯光变化"
        self.assertNotIn("windResponse",codes())
        self.shot.update(sceneAction="风吹过叶片",characterIds=[],action="树影")
        self.assertNotIn("windResponse",codes())

    def test_director_questions_follow_edit_problems_and_stay_out_of_art(self):
        self.plan.update(hasVocals=True,lyricMode="dynamic",typography={
            "renderer":"custom","cues":[dict(text="Try again!",at=.1,end=.7),
                                           dict(text="TRY  AGAIN",at=1,end=1.8)]})
        self.shot.update(poseId="one",matchOut="hand")
        self.plan["shots"][1]["poseId"]="one"
        rows=self.lint("--creative")["watchFirst"]["tryEdits"]
        self.assertEqual([r["section"] for r in rows],["03","02"])
        self.assertEqual(rows[0]["shots"],[1,2])
        self.assertTrue((TOOLS.parent/rows[0]["source"]).is_file())
        self.queue("plan")
        request=self.queue("request","--ids","one")
        for r in rows:
            self.assertNotIn(r["experiment"],json.dumps(request,ensure_ascii=False))
        self.plan.pop("typography")
        self.plan["lyrics"]=[[0,"A"],[1,"B"]]
        self.shot.pop("matchOut")
        self.assertEqual([r["section"] for r in self.lint("--creative")["watchFirst"]["tryEdits"]],["04"])
        for s in self.plan["shots"]:
            s.pop("poseId")
        self.assertFalse(self.lint("--creative")["watchFirst"]["tryEdits"])

    def test_real_tracks_must_back_up_secondary_motion(self):
        self.shot.update(action="抬眼",sceneAction="窗帘飘动",motionParts=["iris","hairTip"],
                         layerBrief="发尾与耳朵之间留空",
                         performance=dict(mode="rig",lead=["iris"],keys=[[0,"低"],[5,"高"]]))
        tracks={"iris":[[0,i,0] for i in range(12)]}
        def missing():
            self.write("trace",dict(fps=12,shots={"1":dict(parts=tracks)}))
            notes=self.lint("--creative","--motion","trace")["notes"]
            return {item["code"] for item in notes if item["shots"]==[1]}
        self.assertIn("missingPart",missing())
        tracks["hairTip"]=[[0,0,0]]*12
        self.assertIn("staticPart",missing())
        tracks["hairTip"]=[[0,max(0,i-3),0] for i in range(12)]
        self.assertTrue({"missingPart","staticPart","windResponse","layerPlan","gazePlan"}.isdisjoint(missing()))

    def test_layer_brief_reaches_only_its_own_drawing(self):
        self.queue("plan")
        self.shot["layerBrief"]="Keep the trailing fabric clear of the wrist"
        self.shot["responseReason"]="private staging notes"
        self.assertEqual([j["changed"] for j in self.queue("plan")],[True,False])
        prompt=self.queue("request","--ids","one")["prompt"]
        self.assertIn(self.shot["layerBrief"],prompt)
        self.assertNotIn("private staging notes",prompt)
        self.assertNotIn("secret",prompt)
        self.assertNotIn(self.shot["layerBrief"],self.queue("request","--ids","two")["prompt"])
        self.shot["layerBrief"]=[]
        self.queue("plan",code=2)

    def test_default_styles_are_local_and_yield_to_project_art(self):
        self.shot['defaultStyleRefs']=['daylight','neutral']
        def inputs(row='one'):
            req=self.queue('request','--ids',row)
            return [Path(p).name for p in req.get('referenced_image_paths',[])]
        self.queue('plan')
        self.assertEqual(inputs(),['actor.png','look.png','layout.png'])
        self.plan['artBible']=dict(line='ink',textOnlyReason='custom look')
        self.queue('plan')
        self.assertEqual(inputs(),['actor.png','layout.png'])
        self.plan['artBible']=dict(line='ink')
        self.queue('plan')
        self.assertEqual(inputs(),['actor.png','daylight.png','neutral.png','layout.png'])
        self.assertEqual(inputs('two'),[])
        self.assertIn('图2 仅取线条',self.queue('request','--ids','one')['prompt'])
        self.shot['defaultStyleRefs']=['night']
        self.queue('plan')
        self.assertEqual(inputs(),['actor.png','night.png','layout.png'])
        self.plan['characters'][0]['refs']=[]
        self.assertIn('Night style requires',self.queue('plan',code=2))
        self.shot['defaultStyleRefs']=['neutral']
        self.queue('plan')
        self.assertEqual(inputs(),['neutral.png','layout.png'])
        self.shot['characterIds']=[]
        self.assertIn('character shot',self.queue('plan',code=2))

    def test_only_named_style_choices(self):
        del self.plan['artBible']
        for keys in [['turnaround'],['../character-examples/turnaround'],['daylight','daylight'],
                     ['daylight','neutral','night'],'night']:
            self.shot['defaultStyleRefs']=keys
            self.assertIn('Invalid defaultStyleRefs',self.queue('plan',code=2))

    def test_design_example_never_enters_shots(self):
        sheet=TOOLS.parent/'assets/character-examples/turnaround.png'
        with Image.open(sheet) as img:
            img.verify()
        copy=self.base/'renamed.png'
        copy.write_bytes(sheet.read_bytes())
        (self.base/'link.png').symlink_to(sheet)
        self.plan['artBible']['styleMaster']=str(sheet)
        self.assertIn('design-only',self.queue('plan',code=2))
        del self.plan['artBible']
        for shot in self.plan['shots']:
            del shot['artBrief']
        actor=self.plan['characters'][0]
        actor['refs']=['renamed.png']
        self.assertIn('design-only',self.queue('plan',code=2))
        actor.update(refs=[],identityMaster='link.png')
        self.assertIn('design-only',self.queue('plan',code=2))
        actor['identityMaster']='actor.png'
        self.shot['layout']='renamed.png'
        self.assertIn('design-only',self.queue('plan',code=2))
        self.shot['layout']='layout.png'
        self.queue('plan')
        (self.base/'actor.png').write_bytes(sheet.read_bytes())
        self.assertIn('design-only',self.queue('request','--ids','one',code=2))

    def test_builtin_art_cannot_define_identity_or_layout(self):
        night=TOOLS.parent/'assets/style-references/night.png'
        (self.base/'actor.png').write_bytes(night.read_bytes())
        self.assertIn('defaultStyleRefs',self.queue('plan',code=2))
        self.plan['characters'][0]['refs']=[]
        self.shot['layout']=str(night)
        self.assertIn('defaultStyleRefs',self.queue('plan',code=2))

    def test_flat_style_master_is_a_real_input(self):
        self.plan['styleMaster']=self.plan.pop('artBible')['styleMaster']
        for row in self.plan['shots']:
            del row['artBrief']
        made=self.queue('plan')
        self.assertEqual([Path(r['file']).name for r in json.loads(Path(made[1]['job']).read_text())['refs']],['look.png'])
        out=self.queue('request','--ids','one')
        self.assertEqual([Path(p).name for p in out['referenced_image_paths']],['actor.png','look.png','layout.png'])
        self.assertIn('图2 仅取画法',out['prompt'])
        self.assertNotIn('secret',out['prompt'])
        self.plan['styleMaster']='absent.png'
        self.queue('plan',code=2)

    def test_flat_look_is_shared_by_review_and_queue(self):
        self.plan['styleMaster']=self.plan.pop('artBible')['styleMaster']
        self.run_tool('consistency-sheet.py','plan.json','flat.png','--look')
        notes={n['code'] for n in self.lint('--creative')['notes']}
        self.assertIn('lookRules',notes)
        self.assertNotIn('lookPlan',notes)
        self.assertNotIn('lookAnchor',notes)
        self.shot['styleMaster']='other.png'
        self.run_tool('consistency-sheet.py','plan.json','mismatch.png','--look',code=2)
        self.assertIn('lookSwitch',[n['code'] for n in self.lint('--creative')['notes']])
        self.queue('plan')
        item=self.queue('request','--ids','one')
        self.assertEqual(Path(item['referenced_image_paths'][1]).name,'other.png')

    def test_flat_intent_is_relative_to_its_document(self):
        self.plan.pop('artBible')
        context=self.base/'elsewhere'
        context.mkdir()
        (context/'palette.png').write_bytes((self.base/'look.png').read_bytes())
        self.write('elsewhere/brief.json',dict(theme='hidden',emotionalArc=[],motifs=[],
            visualRules=dict(fixed=[],variable=[]),styleMaster='palette.png'))
        self.queue('plan','--intent','elsewhere/brief.json')
        out=self.queue('request','--ids','two')
        self.assertEqual([Path(p).resolve() for p in out['referenced_image_paths']],[(context/'palette.png').resolve()])
        self.plan['artBible']=dict(line='ink',styleMaster=None,textOnlyReason='typography only')
        self.queue('plan')
        self.assertNotIn('referenced_image_paths',self.queue('request','--ids','two'))

    def test_explicit_art_wins_over_same_scope_flat_input(self):
        self.plan['styleMaster']='missing.png'
        self.shot['styleMaster']='other.png'
        self.shot['artBible']=dict(self.plan['artBible'])
        self.queue('plan')
        self.assertNotIn('lookSwitch',[n['code'] for n in self.lint('--creative')['notes']])
        self.run_tool('consistency-sheet.py','plan.json','both.png','--look')
        self.assertEqual(Path(self.queue('request','--ids','one')['referenced_image_paths'][1]).name,'look.png')

    def test_character_master_only_if_no_refs_and_only_on_the_right_shot(self):
        actor=self.plan['characters'][0]
        actor['identityMaster']='other.png'
        self.queue('plan')
        self.assertEqual(Path(self.queue('request','--ids','one')['referenced_image_paths'][0]).name,'actor.png')
        del actor['refs']
        plan=self.queue('plan')
        self.assertEqual([e['changed'] for e in plan],[True,False])
        self.assertEqual(Path(self.queue('request','--ids','one')['referenced_image_paths'][0]).name,'other.png')
        self.assertEqual([Path(p).name for p in self.queue('request','--ids','two')['referenced_image_paths']],['look.png'])
        self.shot['characterImageSelections']={'a':1}
        self.queue('plan',code=2)

    def test_flat_references_do_not_bypass_image_guards(self):
        del self.plan['artBible']
        for s in self.plan['shots']:
            s.pop('artBrief',None)
        bad=self.base/'assets'/'previews'
        bad.mkdir(parents=True)
        (bad/'bad.png').write_bytes((self.base/'look.png').read_bytes())
        self.plan['styleMaster']='assets/previews/bad.png'
        self.queue('plan',code=2)
        self.plan['styleMaster']=None
        actor=self.plan['characters'][0]
        actor['refs']=[]
        actor['identityMaster']='assets/previews/bad.png'
        self.queue('plan',code=2)
        (self.base/'fake.png').write_text('broken')
        actor['identityMaster']='fake.png'
        self.queue('plan',code=2)
        actor['identityMaster']='actor.png'
        self.queue('plan')
        self.assertIn('图1 Actor',self.queue('request','--ids','one')['prompt'])

    def test_reading_follows_actual_visual_frame(self):
        self.plan['musicEvents'][1]['offsetFrames']=-1
        r=self.lint('--creative')
        self.assertIn('readingMoved',[n['code'] for n in r['notes']])
        step=r['direction']['audience']['steps'][1]
        self.assertEqual((step['frame'],step['shot'],step['visible']),(11,1,'two shadows'))
        self.assertNotEqual(step['read'],step['visible'])

    def test_absence_is_advisory_and_backwards_compatible(self):
        del self.plan['treatment']
        self.assertNotIn('audience',self.lint()['direction'])
        self.assertIn('treatment',[n['code'] for n in self.lint('--creative')['notes']])
        self.plan['artBible'].pop('styleMaster')
        self.assertIn('lookAnchor',[n['code'] for n in self.lint('--creative')['notes']])
        self.plan['artBible']['textOnlyReason']='design stage'
        self.assertNotIn('lookAnchor',[n['code'] for n in self.lint('--creative')['notes']])

    def test_standalone_drawings_without_cast_still_need_look_review(self):
        del self.plan['characters'], self.plan['artBible'], self.shot['characterIds']
        for i,s in enumerate(self.plan['shots']):
            del s['artBrief'],s['image']
            s['poseId']=str(i)
        gaps=[n for n in self.lint('--creative')['notes'] if n['code']=='lookPlan']
        self.assertEqual([n['shots'] for n in gaps],[[1,2]])
        for s in self.plan['shots']:
            del s['poseId']
        self.assertNotIn('lookPlan',[n['code'] for n in self.lint('--creative')['notes']])

    def test_recall_cannot_reference_a_future_or_erased_cue(self):
        self.plan['treatment']['steps'][0]['recalls']='reply'
        self.assertIn('recalls',self.lint('--creative',code=2))
        self.plan['treatment']['steps'].reverse()
        self.plan['treatment']['steps'][0].pop('recalls')
        self.lint('--creative',code=2)
        self.plan['treatment']['steps'][0]['cue']='missing'
        self.lint('--creative',code=2)

    def test_one_place_can_change_without_a_cut(self):
        self.plan['shots']=[self.shot]
        self.plan['musicEvents'][1]['via']='light'
        self.plan['treatment']['steps'][1]['rowId']='one'
        for mode in ('visual','performance'):
            self.plan['treatment']['mode']=mode
            out=self.lint('--creative')
            self.assertEqual([x['shot'] for x in out['direction']['audience']['steps']],[1,1])
            self.assertFalse(any(n['code'].startswith('reading') for n in out['notes']))

    def test_layer_requests_and_attached_pixels_must_agree(self):
        self.shot.pop('image')
        self.shot.update(motionDriver="pngRig",expression=dict(visible="eyes down",mouth="closed"))
        self.queue("plan")
        req=self.queue("request","--ids","one")
        self.assertIs(req["transparent_background"],True)
        self.assertIn("透明通道",req["prompt"])
        self.assertIn("底色",self.queue("attach","--ids","one","--image","actor.png",code=2))
        alpha=Image.new("RGBA",(100,80))
        alpha.paste("#315364",(14,14,86,73))
        alpha.save(self.base/"cutout.png")
        self.queue("attach","--ids","one","--image","cutout.png")
        self.shot["actorBacking"]="green"
        self.assertTrue(self.queue("plan")[0]["changed"])
        req=self.queue("request","--ids","one")
        self.assertIs(req["transparent_background"],False)
        self.assertIn("#00ff00",req["prompt"])
        self.assertIn("底色",self.queue("attach","--ids","one","--image","cutout.png",code=2))
        green=Image.new("RGB",(100,80),"#00ff00")
        green.paste("#315364",(14,14,86,73))
        green.save(self.base/"green.png")
        self.queue("attach","--ids","one","--image","green.png")
        self.shot["actorBacking"]="scene"
        self.queue("plan")
        self.assertNotIn("transparent_background",self.queue("request","--ids","one"))
        self.shot["actorBacking"]="white"
        self.queue("plan",code=2)

    def test_registered_actor_crop_blocks_only_damaged_plate(self):
        image=Image.new("RGBA",(200,82))
        for left in [12,112]:
            image.paste("#315364",(left,10,left+70,70))
        for x in range(20,65,4):
            for y in range(20,65,4):
                image.putpixel((x,y),(0,0,0,0))
        image.save(self.base/'pair.png')
        self.shot.update(image="pair.png",crop=[0,0,100,82],actorBacking="transparent")
        self.plan['shots'][1].update(image="pair.png",crop=[100,0,100,82],actorBacking="transparent",
                                    characterIds=["a"])
        out=json.loads(self.lint("--creative",code=1))
        self.assertEqual(out["cutouts"]["blocking"],[1])
        self.assertEqual(out["cutouts"]["plates"][1]["review"]["holes"],0)
        self.assertIn("cutoutDamage",{r["code"] for r in out["notes"]})
        self.shot["crop"]=[100,0,100,82]
        self.assertEqual(self.lint("--creative")["cutouts"]["blocking"],[])

    def test_visible_acting_reaches_image_request_without_later_outburst(self):
        self.plan.pop("artBible")
        self.shot.pop("artBrief")
        self.shot.update(action="later she screams",expression=dict(
            intent="about to say something",visible="eyes on the exit, fingers lift",reason="after the next cut"))
        self.queue("plan")
        prompt=self.queue("request","--ids","one")["prompt"]
        for item in ("eyes on the exit, fingers lift","room","Actor"):
            self.assertIn(item,prompt)
        for item in ("later she screams","about to say","after the next cut","two shadows","door"):
            self.assertNotIn(item,prompt)
        self.shot["expression"]["visible"]="sing openly"
        self.assertEqual([r["changed"] for r in self.queue("plan")],[True,False])
        self.assertIn("sing openly",self.queue("request","--ids","one")["prompt"])
        self.shot["expression"]["visible"]=" "
        self.queue("plan",code=2)

    def test_mouth_order_is_checked_before_selecting_one_drawing(self):
        first,second=self.plan["shots"]
        first.update(expression=dict(visible="嘴唇微张",mouth="open"))
        second.update(expression=dict(visible="parted lips"))
        self.assertIn("连续张嘴",self.queue("request","--ids","two",code=2))
        self.assertIn("连续张嘴",self.queue("plan",code=2))
        second.update(expression=dict(visible="侧目",mouth="closed",observedMouth="open"))
        # The queue must still be able to repair a rejected exposure.
        self.queue("plan")
        prompt=self.queue("request","--ids","two")["prompt"]
        self.assertIn("上下唇自然轻合",prompt)
        self.assertNotIn("observedMouth",prompt)
        self.assertIn("unexpectedOpenMouth",{n["code"] for n in self.lint("--creative")["notes"]})
        first["expression"]["mouth"]="closed"
        self.assertIn("冲突",self.queue("request","--ids","one",code=2))

    def test_global_character_prose_cannot_overrule_closed_lips(self):
        self.plan["characters"][0]["description"]="少女，露出牙齿"
        self.assertIn("固定唇形",self.queue("plan",code=2))
        self.plan["characters"][0]["description"]="少女，不要露出牙齿"
        self.queue("plan")
        self.assertIn("上下唇自然轻合",self.queue("request","--ids","one")["prompt"])
        self.assertNotIn("上下唇",self.queue("request","--ids","two")["prompt"])

    def test_a_rejected_previous_exposure_cannot_be_skipped_by_ids(self):
        first,second=self.plan["shots"]
        first["expression"]=dict(visible="远望",mouth="closed",observedMouth="open")
        second["expression"]=dict(visible="唇缝微张",mouth="open")
        self.queue("plan")
        self.assertIn("连续张嘴",self.queue("request","--ids","two",code=2))
        self.assertIn("上下唇自然轻合",self.queue("request","--ids","one")["prompt"])
        first["expression"]["observedMouth"]="closed"
        self.queue("plan")
        self.assertIn("静态唇缝",self.queue("request","--ids","two")["prompt"])

    def test_request_keeps_reference_roles_and_avoids_spoilers(self):
        before=self.queue('plan')
        job=json.loads(Path(before[0]['job']).read_text())
        self.assertEqual([r['roles'] for r in job['refs']],[['identity:a'],['style'],['layout']])
        shot=self.queue('request','--ids','one')
        self.assertEqual([Path(f).name for f in shot['referenced_image_paths']],['actor.png','look.png','layout.png'])
        for phrase in ('cold','ink','shown now','half'):
            self.assertIn(phrase,shot['prompt'])
        for avoid in ('warm','secret','first thing',str(self.base)):
            self.assertNotIn(avoid,shot['prompt'])
        self.assertIn('warm',self.queue('request','--ids','two')['prompt'])
        self.queue('request',code=2)

    def test_style_swap_and_layout_affect_expected_jobs(self):
        self.plan['shots'][1]['artBible']=dict(styleMaster='other.png',line='charcoal')
        self.plan['shots'][1]['styleReason']='dream'
        self.queue('plan')
        Image.new('RGB',(80,64),'blue').save(self.base/'look.png')
        self.queue('request','--ids','one',code=2)
        self.assertEqual([j['changed'] for j in self.queue('plan')],[True,False])
        self.shot['framing']='wide'
        self.assertEqual([j['changed'] for j in self.queue('plan')],[True,False])
        self.plan['artBible']['styleMaster']='missing.png'
        self.queue('plan',code=2)

    def test_aliases_share_roles_and_previews_are_not_art(self):
        self.plan['artBible']['styleMaster']='actor.png'
        result=self.queue('plan')
        job=json.loads(Path(result[0]['job']).read_text())
        self.assertEqual(len(job['refs']),2)
        self.assertEqual(job['refs'][0]['roles'],['identity:a','style'])
        bad=self.base/'assets'/'previews'
        bad.mkdir(parents=True)
        (bad/'style.png').write_bytes((self.base/'look.png').read_bytes())
        self.plan['artBible']['styleMaster']='assets/previews/style.png'
        self.queue('plan',code=2)

    def test_local_switch_does_not_let_one_master_judge_both(self):
        self.plan['shots'][1]['artBible']=dict(styleMaster='other.png',line='graphite')
        self.assertIn('lookSwitch',[n['code'] for n in self.lint('--creative')['notes']])
        self.run_tool('consistency-sheet.py','plan.json','both.png','--look',code=2)
        self.assertFalse((self.base/'both.png').exists())
        self.plan['shots'][1]['styleReason']='deliberate'
        self.assertNotIn('lookSwitch',[n['code'] for n in self.lint('--creative')['notes']])
        self.run_tool('consistency-sheet.py','plan.json','other-look.png','--look','--first','2')
        with Image.open(self.base/'other-look.png') as im:
            self.assertEqual(im.getpixel((250,145)),(255,0,0))

    def test_external_intent_resolves_relative_to_its_own_folder(self):
        home=self.base/'direction'
        home.mkdir()
        Image.new('RGB',(80,64),'purple').save(home/'look.png')
        self.write('direction/brief.json',dict(theme='secret',emotionalArc=[],motifs=[],
            visualRules=dict(fixed=['blue pencil'],variable=[]), artBible=self.plan.pop('artBible'),
            shotNotes={'one':'future plot'}))
        self.plan['globalPrompt']='use opaque paint'
        self.shot['focus']={'x':.2,'y':.3}
        self.queue('plan','--intent','direction/brief.json')
        req=self.queue('request','--ids','one')
        self.assertEqual(Path(req['referenced_image_paths'][1]).resolve(),(home/'look.png').resolve())
        for key in ['blue pencil','opaque paint','shown now']:
            self.assertIn(key,req['prompt'])
        for key in ['secret','future plot','[object Object]']:
            self.assertNotIn(key,req['prompt'])
        self.shot['artBible']=dict(styleMaster='other.png',line='graphite')
        self.assertEqual([j['changed'] for j in self.queue('plan')],[True,False])
        self.assertIn('graphite',self.queue('request','--ids','one')['prompt'])

    def test_no_fake_master_and_no_writes_on_unplanned_request(self):
        self.queue('request','--ids','one',code=2)
        self.assertFalse((self.base/'jobs').exists())
        (self.base/'look.png').write_bytes(b'not an image')
        self.queue('plan',code=2)
        self.assertFalse((self.base/'jobs/queue.json').exists())
        for kind in ['jpg','webp']:
            Image.new('RGB',(15,15),'white').save(self.base/('master.'+kind))
            self.plan['artBible']['styleMaster']='master.'+kind
            self.queue('plan')
            self.assertTrue(self.queue('request','--ids','one')['referenced_image_paths'][1].endswith(kind))

    def test_explicit_mode_keeps_legacy_prose_and_key(self):
        self.plan['treatment']='free-form legacy note'
        self.assertNotIn('audience',self.lint()['direction'])
        self.lint('--creative',code=2)
        del self.plan['artBible']
        for s in self.plan['shots']:
            del s['artBrief']
        before=self.queue('plan')
        old=json.loads(Path(before[0]['job']).read_text())
        self.assertNotIn('roles',old['refs'][0])
        self.assertNotIn('look',old['spec'])
        self.assertIn('never paint the secret',old['prompt'])
        self.assertTrue(all(not row['changed'] for row in self.queue('plan')))

    def test_look_sheet_handles_crop_and_missing_detail(self):
        self.run_tool('consistency-sheet.py','plan.json','check.png','--look')
        with Image.open(self.base/'check.png') as im:
            self.assertEqual(im.getpixel((250,145)),(255,165,0))
            self.assertEqual(len(set(im.getpixel((750,145)))),1)
            self.assertEqual(im.getpixel((1280,480)),(0,0,255))
            self.assertNotEqual(im.getpixel((1280,830)),(255,0,0))
        self.run_tool('consistency-sheet.py','plan.json','check.png','--look',code=2)
        self.shot['reviewCrop']=[0,0,200,200]
        self.run_tool('consistency-sheet.py','plan.json','bad.png','--look',code=2)
        self.assertFalse((self.base/'bad.png').exists())

    def test_blind_strips_premise_and_shot_labels(self):
        self.run_tool('consistency-sheet.py','plan.json','one.png','--blind')
        self.shot.update(role='secret',action='revised',rowId='C')
        self.plan['shots'][1]['at']=1.3
        self.run_tool('consistency-sheet.py','plan.json','two.png','--blind')
        self.assertEqual((self.base/'one.png').read_bytes(),(self.base/'two.png').read_bytes())


if __name__ == '__main__':
    unittest.main()
