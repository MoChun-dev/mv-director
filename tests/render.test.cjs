const test = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const os = require('node:os')
const { project, validate, effects } = require('../scripts/render.cjs')
const template = require('../assets/timeline-template.json')
const cues = require('../assets/storyboard-template.json')

test('cue table agrees with the demo', () => {
  assert.equal(validate(template), 240)
  assert.deepEqual(
    template.shots.map((s) => [s.at, s.text]),
    cues,
  )
})
test('reject typos, overlapping shots and non-encodable frames', () => {
  for (const patch of [
    { width: 721 },
    { fps: 0 },
    { start: -1 },
    { shots: [] },
    { shots: [{ at: 0, fx: ['toString'] }] },
    {
      shots: [
        { at: 0, fx: [] },
        { at: 0.001, fx: [] },
      ],
    },
    {
      shots: [
        { at: 0, fx: [] },
        { at: 8, fx: [] },
      ],
    },
  ])
    assert.throws(() => validate({ ...template, ...patch }))
})
test('seeking gives the same pixels as sequential playback', async () => {
  const p = await project('assets/timeline-template.json')
  const png = (i) => p.draw(i).toBuffer('image/png')
  const sample = [15, 59, 60, 85, 120, 132, 190]
  const expected = sample.map(png)
  for (let i = 0; i < p.frames; i++) {
    if (sample.includes(i)) assert.deepEqual(png(i), expected[sample.indexOf(i)])
    else p.draw(i)
  }
  assert.deepEqual(expected[1], expected[2]) // fully closed shutter on both cuts
  assert.throws(() => p.draw(240))
})
test('every effect renders and images resolve relative to the project', async (t) => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'mv-test-'))
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }))
  const file = path.join(dir, 'timeline.json')
  const ids = Object.keys(effects)
  fs.copyFileSync('examples/mini-demo/preview.jpg', path.join(dir, 'still.jpg'))
  const shots = ids.map((id, i) => ({ at: i, fx: [id], text: 'Test', image: 'still.jpg' }))
  fs.writeFileSync(
    file,
    JSON.stringify({ ...template, width: 320, height: 180, shots, duration: shots.length }),
  )
  const p = await project(file)
  for (const shot of shots) assert.equal(p.draw(shot.at * p.fps).data().length, 320 * 180 * 4)
})
test('all local Markdown links resolve inside the distribution', () => {
  const root = path.resolve('.')
  function check(dir) {
    for (const item of fs.readdirSync(dir, { withFileTypes: true })) {
      if (['node_modules', 'build', '.git', '.venv'].includes(item.name)) continue
      const file = path.join(dir, item.name)
      if (item.isDirectory()) check(file)
      else if (item.name.endsWith('.md')) {
        for (const [, link] of fs.readFileSync(file, 'utf8').matchAll(/\]\(([^)\s]+)\)/g)) {
          if (/^https?:|^#/.test(link)) continue
          const dest = path.resolve(dir, link.split('#')[0])
          assert.ok(dest.startsWith(root + path.sep) && fs.existsSync(dest), file + ' -> ' + link)
        }
      }
    }
  }
  check(root)
})

test('beat markers support pickup, local changes, extrapolation and validation', () => {
  const { beatAt } = require('../scripts/render.cjs')
  const beats = [0.25, 0.75, 1.75]
  assert.equal(beatAt(0, beats, 120), -0.5)
  assert.equal(beatAt(0.75, beats, 120), 1)
  assert.equal(beatAt(1.25, beats, 120), 1.5)
  assert.equal(beatAt(2, beats, 120), 2.25)
  assert.equal(beatAt(1, [0.5], 120), 1)
  assert.equal(beatAt(1, [], 120), 2)
  for (const bad of [[0.5, 0.5], [0.8, 0.6], [-0.1], [8], [null]]) {
    assert.throws(() => validate({ ...template, beats: bad }))
  }
  for (const bad of ['hit', 'push', 'enter', 'exit', 'invalid']) {
    assert.throws(() => validate({ ...template, shots: [{ at: 0, fx: [], bgFx: [bad] }] }))
  }
})
test('a transparent foreground stays visible, disabling impact preserves other motion', async (t) => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'mv-layer-'))
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }))
  const file = path.join(dir, 'plan.json')
  const actor = require('@napi-rs/canvas').createCanvas(320, 180)
  const c = actor.getContext('2d')
  c.fillStyle = '#ff00ff'
  c.fillRect(140, 70, 40, 40)
  fs.writeFileSync(path.join(dir, 'actor.png'), actor.toBuffer('image/png'))
  async function sample(fx, beats, noHit = false) {
    const shots = [{ at: 0, image: 'actor.png', bgFx: ['orbit'], fx }]
    fs.writeFileSync(file, JSON.stringify({ ...template, width: 320, height: 180, shots, beats }))
    const p = await project(file, { noHit })
    return [0, 15].map((f) => Buffer.from(p.draw(f).data()))
  }
  const a = await sample([], [0, 0.5, 1])
  const center = (320 * 90 + 160) * 4
  assert.deepEqual([...a[0].subarray(center, center + 4)], [255, 0, 255, 255])
  assert.notDeepEqual(a[1], (await sample([], [0, 0.6, 1.2]))[1])
  assert.notDeepEqual(a[0], (await sample(['hit'], [0, 0.5, 1]))[0])
  assert.deepEqual(a, await sample(['hit'], [0, 0.5, 1], true))
})

test('Canvas text honors text timing, shot-independent seeking, occlusion and portrait', async (t) => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'mv-type-'))
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }))
  const file = path.join(dir, 'plan.json')
  const canvas = require('@napi-rs/canvas').createCanvas(180, 320)
  const c = canvas.getContext('2d')
  c.fillStyle = 'red'
  c.fillRect(0, 0, 180, 320)
  fs.writeFileSync(path.join(dir, 'actor.png'), canvas.toBuffer('image/png'))
  const plan = {
    ...template,
    width: 180,
    height: 320,
    shots: [{ at: 0, image: 'actor.png', fx: [] }],
    typography: { cues: [{ at: 0.5, end: 2, text: 'Test', enter: 'pop', hold: 'wave', exit: 'scatter' }] },
  }
  async function frame(layer) {
    plan.typography.layer = layer
    fs.writeFileSync(file, JSON.stringify(plan))
    const p = await project(file)
    return (f) => Buffer.from(p.draw(f).data())
  }
  const front = await frame('front'),
    back = await frame('back')
  const before = front(0),
    during = front(24)
  assert.notDeepEqual(before, during)
  assert.deepEqual(back(24), before)
  assert.deepEqual(front(60), before)
  assert.deepEqual(during, front(24))
  plan.typography.cues[0].tokens = ['bad']
  await assert.rejects(frame('front'), /tokens/)
})

test('vocal lyrics render by default, move, clear and respect explicit overrides', async (t) => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'mv-lyrics-'))
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }))
  const file = path.join(dir, 'plan.json')
  const plan = {
    ...template, width: 320, height: 180, fps: 24, duration: 2,
    shots: [{ at: 0, fx: [] }], energy: Array(48).fill(0),
    hasVocals: true, lyrics: [[0.25, 'Test'], [1.5, '']],
  }
  async function pixels(patch) {
    fs.writeFileSync(file, JSON.stringify({ ...plan, ...patch }))
    const p = await project(file)
    return (frame) => Buffer.from(p.draw(frame).data())
  }
  await assert.rejects(pixels({typography:{renderer:'custom'}}),/custom/)
  await project(file,{noText:true})
  const auto = await pixels({})
  const blank = auto(0)
  assert.notDeepEqual(auto(9), auto(22))
  assert.notDeepEqual(auto(22), blank)
  assert.deepEqual(auto(36), blank)
  assert.deepEqual((await pixels({ hasVocals: undefined }))(22), auto(22))
  assert.deepEqual((await pixels({ hasVocals: false, lyrics: [] }))(22), blank)
  assert.deepEqual((await pixels({ lyricMode: 'off' }))(22), blank)
  const still = await pixels({ lyricMode: 'static' })
  assert.deepEqual(still(7), still(31))
  assert.notDeepEqual(still(7), blank)
  for (const patch of [{ lyrics: [] }, { lyrics: [[0, ' ']] }, { typography: { cues: [] } }])
    await assert.rejects(pixels(patch), /Missing lyrics/)
  await assert.rejects(pixels({ typography: { enter: 'cut', exit: 'cut' } }), /No lyric motion/)
})

test('timed blink uses registered crops, holds the pivot and returns exactly to open', async t => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(),'mv-blink-'))
  t.after(()=>fs.rmSync(dir,{recursive:true,force:true}))
  const file=path.join(dir,'plan.json')
  const card=require('@napi-rs/canvas').createCanvas(60,20)
  const c=card.getContext('2d')
  for (const [i,n] of [17,9,2].entries()) {
    c.fillStyle='#ff8000'
    c.fillRect(20*i+2,2,16,n)
    c.fillStyle='#ffffff'
    c.fillRect(20*i+2,2,3,2)
  }
  fs.writeFileSync(path.join(dir,'strip.png'),card.toBuffer('image/png'))
  const cel=i=>({crop:[20*i,0,20,20],marks:[2,2,18,2]})
  const blink={open:cel(0),half:cel(1),closed:cel(2),times:[[3,5,7,10]]}
  const shot={at:0,fx:[],motionParts:['lids'],layers:[{id:'lids',role:'actor',x:16,y:10,image:'strip.png',span:16,blink}]}
  function write(){fs.writeFileSync(file,JSON.stringify({...template,width:64,height:48,fps:12,duration:1,shots:[shot]}))}
  write()
  const trace={}
  const p=await project(file,{trace})
  const data=Array.from({length:p.frames},(_,i)=>Buffer.from(p.draw(i).data()))
  const ids=trace.shots[1].cels.lids
  assert.equal(new Set(ids).size,3)
  assert.equal(ids[3],ids[7])
  assert.deepEqual(data[0],data[11])
  assert.notDeepEqual(data[0],data[5])
  for (const frame of data) assert.equal(frame[(10*64+16)*4],255)
  const off=await project(file,{freeze:['lids']})
  assert.deepEqual(data[0],Buffer.from(off.draw(5).data()))
  blink.times=[[4,4,7,8]]
  write()
  await assert.rejects(project(file),/Blink/)
  blink.times=[[3,5,7,10]]
  blink.closed=cel(1)
  write()
  await assert.rejects(project(file),/distinct visible drawings/)
  blink.closed=cel(2)
  blink.closed.marks=[0,1,0,1]
  write()
  await assert.rejects(project(file),/distinct/)
})

test('parallax, parent joint, scene camera and solo are independently sampled', async t=>{
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'mv-planes-'))
  t.after(()=>fs.rmSync(dir,{recursive:true,force:true}))
  const file=path.join(dir,'plan.json')
  const card=require('@napi-rs/canvas').createCanvas(16,16)
  const c=card.getContext('2d')
  c.fillStyle='#22ff00'; c.fillRect(0,0,16,16)
  const image='card.png'
  fs.writeFileSync(path.join(dir,image),card.toBuffer('image/png'))
  const shot={at:0,fx:[],travel:[{frame:9,x:20,scale:1.2}],motionParts:['tip'],
    layers:[{id:'far',depth:0,image},{id:'near',depth:1,image},
      {id:'base',role:'actor',image,keys:[{frame:9,x:70}]},
      {id:'arm',role:'part',parent:'base',image,x:2,keys:[{frame:9,angle:90}]},
      {id:'tip',role:'part',parent:'arm',image,x:12}]}
  fs.writeFileSync(file,JSON.stringify({...template,width:160,height:90,fps:10,duration:1,shots:[shot]}))
  await assert.rejects(project(file),/pin/)
  // The hinge math stays the same. A rectangular copy of the actor is no longer a limb.
  for(const [i,id] of [[3,'arm'],[4,'tip']]){
    const row=shot.layers[i]
    row.pin=[.5,.5]
    c.clearRect(0,0,16,16); c.fillRect(4,4,i,7)
    row.image=id+'.png'
    fs.writeFileSync(path.join(dir,row.image),card.toBuffer('image/png'))
  }
  fs.writeFileSync(file,JSON.stringify({...template,width:160,height:90,fps:10,duration:1,shots:[shot]}))
  const trace={}
  const p=await project(file,{trace})
  for(let i=0;i<10;i++) p.draw(i)
  const r=trace.shots[1]
  assert.equal(r.cameraScale[9],1.2)
  assert.equal(r.planes.far[9][0],80)
  assert.equal(r.planes.near[9][0],60)
  assert.ok(Math.abs(r.parts.tip[9][0]-2)<1e-5)
  assert.equal(r.parts.tip[9][1],12)
  const solo=await project(file,{solo:true,freeze:['arm']})
  assert.deepEqual(Buffer.from(solo.draw(0).data()),Buffer.from(solo.draw(9).data()))
})

test('semantic focus uses the selected token, preserves the other glyphs, and can be disabled',()=>{
  const {compile,paint}=require('../scripts/lyrics.cjs')
  const c=require('@napi-rs/canvas').createCanvas(400,200).getContext('2d')
  const row={text:'ABC',tokens:['A','B','C'],at:0,end:2,enter:'cut',exit:'cut',
    focus:{index:1,scale:1.5,at:.5,color:'#ff0088'}}
  const plan={...template,width:400,height:200,hasVocals:true,typography:{cues:[row]}}
  function sample(t){
    const values=[]
    paint(c,compile(plan,'.'),'front',{w:400,h:200,t},(a,i,g,v)=>values.push({ink:a.color,v,g}))
    return values
  }
  const a=sample(.2),b=sample(.8)
  assert.deepEqual(a[0],b[0])
  assert.deepEqual(a[2],b[2])
  assert.equal(b[1].ink,'#ff0088')
  assert.equal(b[1].v[3],1.5*a[1].v[3])
  row.vertical=true
  assert.equal(sample(.8)[1].v[0],sample(.8)[0].v[0])
  plan.lyricMode='static'
  assert.deepEqual(sample(.2),sample(.8))
  row.focus.index=3
  assert.throws(()=>sample(.1),/focus.index/)
})


test('per-exposure matte leaves the original iris and foreground pixels in place',async t=>{
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'mv-matte-'))
  t.after(()=>fs.rmSync(dir,{recursive:true,force:true}))
  const file=path.join(dir,'plan.json')
  const card=require('@napi-rs/canvas').createCanvas(32,24)
  const c=card.getContext('2d')
  for (const [name,color] of [['base','#0088ff'],['cover','#ff8844']]) {
    c.fillStyle=color
    c.fillRect(0,0,32,24)
    fs.writeFileSync(path.join(dir,name+'.png'),card.toBuffer('image/png'))
  }
  const cut={frame:4,image:'cover.png',matte:[[6,4],[24,4],[24,11],[6,11]]}
  const shot={at:0,fx:[],layers:[{id:'body',image:'base.png',role:'actor'},
    {id:'eye',role:'part',parent:'body',cels:[{frame:0,image:'base.png'},cut]}]}
  const write=()=>fs.writeFileSync(file,JSON.stringify({...template,width:32,height:24,fps:12,duration:1,shots:[shot]}))
  write()
  const p=await project(file)
  const before=Buffer.from(p.draw(2).data())
  const after=Buffer.from(p.draw(5).data())
  assert.equal(after[4*(6*32+16)],255)
  for (const [x,y] of [[16,17],[5,6],[26,7],[10,1]])
    assert.deepEqual(before.subarray(4*(x+32*y),4*(x+32*y+1)),after.subarray(4*(x+32*y),4*(x+32*y+1)))
  cut.matte[0][0]=-1
  write()
  await assert.rejects(project(file),/Matte points/)
})


test('layout blocks hold their marks, individual syllables arrive on time, fade keeps width',()=>{
  const {compile,paint}=require('../scripts/lyrics.cjs')
  const c=require('@napi-rs/canvas').createCanvas(400,200).getContext('2d')
  const row={text:'AB',tokens:['A','B'],at:0,end:2,x:.5,y:.5,size:.1,
    blocks:[[-2,0,1],[1,.5,2,1,0]],onsets:[0,1],enter:'glide',inDur:.4,exit:'fade',outDur:.4}
  const plan={width:400,height:200,duration:2,hasVocals:true,typography:{cues:[row]}}
  const sample=t=>{
    const a=[]
    paint(c,compile(plan,'.'),'front',{w:400,h:200,t},(r,i,g,v)=>a.push(v))
    return a
  }
  const pre=sample(.6),appearing=sample(1.08),hold=sample(1.5),fade=sample(1.8)
  assert.equal(pre.length,1)
  assert.deepEqual(hold[0],pre[0])
  assert.equal(hold[1][3],2*hold[0][3])
  assert.ok(appearing[1][0]>hold[1][0]&&appearing[1][5]<1)
  assert.deepEqual(hold[1].slice(0,5),fade[1].slice(0,5))
  assert.ok(Math.abs(fade[1][5]-.5)<1e-5)
  assert.equal(sample(2).length,0)
  row.hold='drift'
  assert.notEqual(sample(.5)[0][0],sample(1.5)[0][0])
  row.amount=0
  assert.equal(sample(.5)[0][0],sample(1.5)[0][0])
  row.blocks.pop()
  assert.throws(()=>sample(.5),/blocks/)
})

test('Canvas supports saved cue options, steady holds and subframe checks', () => {
  const {compile, audit} = require('../scripts/lyrics.cjs')
  const plan = {width:320,height:180,fps:10,duration:1,typography:{cues:[{at:0,end:1,text:'AB'}]}}
  const cues = compile(plan,'.')
  assert.equal(cues[0].hold,'still')
  assert.deepEqual(audit(plan,cues).movingCues,[1])
  assert.throws(()=>compile({...plan,typography:{...plan.typography,renderer:'custom'}},'.'),/custom/)
  for (const [phase, values] of Object.entries(require('../scripts/lyrics.cjs').modes)) {
    for (const value of values) {
      if (['cut','still'].includes(value)) continue
      const typography = {...plan.typography,enter:'cut',hold:'still',exit:'cut',[phase]:value}
      assert.deepEqual(audit(plan,compile({...plan,typography},'.')).movingCues,[1],value)
    }
  }
  assert.throws(()=>compile({...plan,hasVocals:false},'.'),/conflict/)
  plan.typography.cues[0].onsets = [0,.95]
  assert.throws(()=>audit(plan,compile(plan,'.')),/invisible token/)
  plan.typography.cues[0] = {text:'A',at:0,end:1,enter:'cut',exit:'fade',outDur:.01}
  assert.throws(()=>audit(plan,compile(plan,'.')),/no sampled motion/)
})

test('sound export preflight distinguishes unknown audio and clean comparison', async t => {
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'mv-vocals-'))
  t.after(()=>fs.rmSync(dir,{recursive:true,force:true}))
  const file=path.join(dir,'test.json')
  fs.writeFileSync(file, JSON.stringify({...template,width:320,height:180,shots:[{at:0,fx:[]}]}))
  await assert.rejects(project(file,{auditLyrics:true}),/hasVocals/)
  await project(file,{auditLyrics:true,noText:true})
})

test('editable lyric curves need only the text canvas and clock, no renderer scene or BPM',t=>{
  const cp=require('node:child_process')
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'mv-track-'))
  t.after(()=>fs.rmSync(dir,{recursive:true,force:true}))
  const file=path.join(dir,'edit.json'),out=path.join(dir,'track.json')
  const a={width:320,height:180,fps:24,duration:1.1,hasVocals:true,typography:{
    cues:[{text:'AB',tokens:['A','B'],at:0,end:1,enter:'blur',hold:'drift',exit:'fade'}]}}
  fs.writeFileSync(file,JSON.stringify(a))
  cp.execFileSync(process.execPath,[require.resolve('../scripts/lyrics.cjs'),file,out])
  const track=JSON.parse(fs.readFileSync(out))
  assert.equal(track.frames,27)
  assert.equal(track.trackAudit.engine,'canvas')
  assert.deepEqual(track.trackAudit.movingCues,[1])
  assert.equal(track.tracks[0].color,'#ffffff')
  assert.equal(track.tracks[1].cue,1)
  assert.equal(track.tracks[1].keys.length,24)
  assert.equal(track.tracks[1].keys[0][6],0)
})

test('subject is an evaluated screen pin, not an extra acting track',async()=>{
  const {stage}=require('../scripts/stage.cjs')
  const img=require('@napi-rs/canvas').createCanvas(16,16)
  img.getContext('2d').fillRect(0,0,16,16)
  const ctx=require('@napi-rs/canvas').createCanvas(200,120).getContext('2d')
  ctx.translate(100,60)
  const layers=[{id:'object',role:'actor',image:'a',x:80,y:32,scale:2},
    {id:'tip',role:'part',parent:'object',image:'b',x:5,y:2,subject:'mark'}]
  const draw=await stage({layers},4,200,120,async()=>img)
  const trace={}
  draw(ctx,0,{trace})
  assert.deepEqual(trace.subjects.mark,[[90,36,1]])
  assert.ok(!trace.parts)
  layers[0].subject='mark'
  await assert.rejects(stage({layers},4,200,120,async()=>img),/unique subject/)
})


test('a bowed camera path lands on a chosen composition and does not reset on a cel cut', () => {
  const {cameraPath,project,matrix}=require('../scripts/camera-path.cjs')
  const move={from:[.5,.5,1],to:[.75,.25,1.25,.65,.32],bow:[.04,-.08],span:[0,24],reveal:'listener'}
  const a=cameraPath(move,36,800,600)
  const b=cameraPath({...move,span:[-12,12]},24,800,600)
  for(let i=0;i<24;i++)assert.deepEqual(b(i),a(i+12))
  assert.deepEqual(a(24),a(35))
  const [s,,, ,x,y]=matrix(a(24),800,600)
  assert.ok(Math.abs(.75*800*s+x-.65*800)<1e-5)
  assert.ok(Math.abs(.25*600*s+y-.32*600)<1e-5)
  assert.ok(project(a(15),.4).scale<project(a(15),1).scale)
  assert.equal(project(a(15),0).scale,1)
  assert.throws(()=>project(a(24),6),/intersects/)
  assert.throws(()=>cameraPath({...move,span:[3,3]},10,12,10),/span/)
})

test('camera stage records the lens, honors solo and rejects a revealed edge', async()=>{
  const {stage}=require('../scripts/stage.cjs')
  const {createCanvas}=require('@napi-rs/canvas')
  const load=async()=>createCanvas(300,200)
  const move={from:[.5,.5,1],to:[.61,.50,1.05],span:[0,6],reveal:'shore'}
  const bg={id:'shore',image:'bg.png',cover:true,width:260,depth:.5}
  const cfg={layers:[bg],cameraMove:move}
  const c=createCanvas(200,120).getContext('2d')
  c.translate(100,60)
  const draw=await stage(cfg,7,200,120,load)
  const trace={}
  for(let n=0;n<7;n++)draw(c,n,{trace})
  assert.equal(trace.cameraPath.length,7)
  assert.equal(trace.cameraPath[6][2],1.05)
  const small=await stage({...cfg,layers:[{...bg,width:200}]},7,200,120,load)
  assert.throws(()=>small(c,6),/exposes edge/)
  small(c,6,{solo:true})
  await assert.rejects(stage({...cfg,travel:[]},7,200,120,load),/Choose/)
})


const {budget}=require('../scripts/art-budget.cjs')
const {rimMatte}=require('../scripts/rim-matte.cjs')
const plate=(id,at=0)=>({at,characterIds:['a'],rowId:id,poseId:'watch',artUse:{view:'front',contact:'table'}})
test('plate count follows changes of state, never elapsed time, camera or number of beats',()=>{
  const main=plate('root',1),detail=plate('detail'),reach=plate('reach',5)
  Object.assign(detail.artUse,{fromRow:'root',via:'performance',reveal:'hesitation',variants:['half','shut']})
  main.artUse.variants=['half']
  reach.artUse.contact='glass'
  const p={duration:7,shots:[detail,main,reach]}
  const a=budget(p)
  assert.equal(a.baseCount,2)
  assert.equal(a.variants,2)
  assert.deepEqual(a.needed,['root','reach'])
  p.duration=57
  p.shots[1].camera='pan'
  p.musicEvents=Array.from({length:50},(_,i)=>({at:i,via:'hold'}))
  const b=budget(p)
  assert.equal(b.baseCount,2)
  assert.equal(b.longest.seconds,52)
  assert.equal(b.watch[0].id,'reach')
  delete main.artUse
  assert.throws(()=>budget(p),/主原画/)
})
test('one continuous hold cannot be hidden by cutting the same shot into named rows',()=>{
  const pose=plate('pose'),pause=plate('pause',2),pause2=plate('wait',4)
  for (const p of [pause,pause2])Object.assign(p.artUse,{fromRow:'pose',via:'hold',reveal:'wait for the answer'})
  const plan={duration:9,shots:[pose,pause,pause2]}
  assert.equal(budget(plan).longest.seconds,9)
  assert.equal(budget(plan).watch[0].last,3)
  Object.assign(pause2.artUse,{via:'crop',reveal:'the letter'})
  assert.equal(budget(plan).longest.seconds,5)
  // A graphic insert before the master returns to colour is visibly different.
  pose.at=2;pause.at=0;pause.artUse.via='print'
  Object.assign(pause,{style:'ink',styleReason:'isolate a glance'})
  assert.equal(budget({duration:4,style:'colour',shots:[pause,pose]}).longest.seconds,2)
})
test('a reuse must share subject, view, pose, outfit, contact and mouth with a real root',()=>{
  const root=plate('root'),detail=plate('new',1)
  Object.assign(detail.artUse,{fromRow:'root',via:'return',reveal:'different context'})
  const p={duration:2,shots:[root,detail]}
  assert.equal(budget(p).baseCount,1)
  for(const patch of [{poseId:'reply'},{characterIds:['other']},{expression:{mouth:'open'}}])
    assert.throws(()=>budget({...p,shots:[root,{...detail,...patch}]}))
  for(const patch of [{view:'back'},{costume:'coat'},{contact:'window'},{fromRow:'new'},{reveal:''},{via:'print'}])
    assert.throws(()=>budget({...p,shots:[root,{...detail,artUse:{...detail.artUse,...patch}}]}))
  root.artUse={...root.artUse,...detail.artUse,fromRow:'new'}
  assert.throws(()=>budget(p),/主原画/)
})
test('a print shares its input, a repaint stays separate and legacy cuts are not auto-merged',()=>{
  const a=plate('front'),b=plate('echo',2)
  const plan={duration:4,style:'flat',shots:[a,b]}
  assert.equal(budget(plan).trialCount,1)
  assert.equal(budget(plan).baseCount,2)
  assert.equal(budget(plan).candidates.length,1)
  Object.assign(b,{style:'ink',styleReason:'isolate eyes'})
  Object.assign(b.artUse,{fromRow:'front',via:'print',reveal:'resolve'})
  assert.equal(budget(plan).baseCount,1)
  delete a.artUse;delete b.artUse
  assert.equal(budget(plan).unresolved.length,2)
  assert.deepEqual(budget({duration:2,shots:[{rowId:'legacy',poseId:'wait',at:0}]}).unresolved,['legacy'])
  assert.equal(budget(plan).reuses.length,0)
  assert.equal(budget(plan).candidates.length,1)
  assert.equal(budget({duration:5,shots:[{at:0,subjectType:'object'}]}).characterShots,0)
})
test('black rim recovery preserves held interior ink and untouched original data',()=>{
  const w=18,h=12,data=new Uint8ClampedArray(w*h*4)
  const keep=new Uint8ClampedArray(data.length)
  for(let y=0;y<h;y++)for(let x=0;x<w;x++){
    const i=4*(x+y*w)
    data.set([0,0,0,255],i)
    if(x===6)data.set([1,20,31,255],i)
    if(x===7)data.set([23,78,87,255],i)
    if(x===8)data.set([112,247,255,255],i)
    if(x>8)keep[i+3]=255
  }
  const raw=data.slice(),frame={width:w,height:h,data}
  const pixels=rimMatte(frame,keep)
  assert.deepEqual(data,raw)
  assert.equal(pixels[3],0)
  assert.ok(pixels[27]<24)
  assert.ok(pixels[31]<130&&pixels[30]>195)
  assert.deepEqual(pixels.slice(4*8,4*10),data.slice(4*8,4*10))
  assert.throws(()=>rimMatte(frame,new Uint8Array(3)),/match/)
  data[3]=0
  assert.throws(()=>rimMatte(frame),/alpha/)
  data.fill(255)
  assert.throws(()=>rimMatte(frame),/black air/)
})

const {inspectBacking,greenMatte}=require('../scripts/backing.cjs')
const {whiteMatte}=require('../scripts/white-matte.cjs')
const {prepare,inspectAlpha,checkOutput}=require('../scripts/cutout.cjs')

function backingTile(rgb,size=48){
  const data=new Uint8ClampedArray(4*size*size)
  const set=(x,y,v)=>data.set(v,(size*y+x)*4)
  const pixel=(x,y,buffer=data)=>Array.from(buffer.slice((size*y+x)*4,(size*y+x+1)*4))
  for(let y=0;y<size;y++)for(let x=0;x<size;x++){
    const inside=x>=7&&x<size-7&&y>=6&&y<size-6
    set(x,y,inside?[22,91,128,255]:rgb)
  }
  return {width:size,height:size,data,set,pixel}
}
test('real alpha is preserved and cannot be keyed again',()=>{
  const t=backingTile([0,0,0,0])
  assert.equal(inspectBacking(t).type,'transparent')
  assert.deepEqual(prepare(t).output,t.data)
  assert.throws(()=>whiteMatte(t),/transparency/)
  assert.throws(()=>greenMatte(t),/底色/)
  assert.throws(()=>prepare(t,{mode:'black'}),/底色/)
  assert.throws(()=>prepare(t,{keep:[]}),/twice/)
})
test('green backing uses the untouched matte and protects green pigment',()=>{
  const t=backingTile([4,249,1,255])
  const clean=backingTile([40,210,45,255])
  clean.set(25,25,[11,35,83,255])
  t.set(20,20,[7,245,0,255])
  clean.set(20,20,[8,230,4,255])
  const job=prepare(t,{mode:'green',keep:[[[17,17],[22,17],[22,22],[17,22]]]},clean)
  assert.equal(job.input.type,'green')
  assert.equal(t.pixel(0,0,job.output)[3],0)
  assert.deepEqual(t.pixel(20,20,job.output),[7,245,0,255])
  assert.deepEqual(t.pixel(25,25,job.output),[11,35,83,255])
  assert.equal(t.pixel(0,0)[3],255)
  assert.throws(()=>prepare(t,{mode:'white'}),/底色/)
  assert.throws(()=>greenMatte(t,new Uint8Array(3)),/registered/)
})
test('white paper is opt-in, with edge unmixing, holdouts and small gap seeds',()=>{
  const t=backingTile([254,254,254,255])
  t.set(6,18,[176,206,220,255])
  const white=[255,255,255,255]
  for(let i=14;i<=26;i++)for(let j=14;j<=26;j++)t.set(i,j,white)
  t.set(28,28,white);t.set(31,31,white)
  assert.throws(()=>prepare(t),/mode/)
  const job=prepare(t,{mode:'white',keep:[[[12,12],[28,12],[28,28],[12,28]]],gaps:[[31,31]]})
  assert.equal(t.pixel(0,0,job.output)[3],0)
  const rgba=t.pixel(6,18,job.output)
  assert.ok(rgba[3]>0&&rgba[3]<230&&rgba[0]<98)
  assert.deepEqual(t.pixel(19,19,job.output),white)
  assert.deepEqual(t.pixel(28,28,job.output),white)
  assert.equal(t.pixel(31,31,job.output)[3],0)
  assert.throws(()=>prepare(t,{mode:'white',gaps:[[18,-1]]}),/seed/)
  assert.throws(()=>prepare(t,{mode:'white',gaps:[[8,9]]}),/seed/)
  assert.throws(()=>prepare(t,{mode:'white',keep:[[[1,2]]]}),/polygon/)
  assert.throws(()=>prepare(t,{mode:'green'}),/底色/)
  assert.throws(()=>whiteMatte(t,new Uint8Array(3)),/registered/)
})
test('a thin red contour shields a warm highlight from white removal',()=>{
  const t=backingTile([254,254,254,255])
  for(let y=7;y<39;y++){
    t.set(7,y,[161,62,68,255])
    t.set(8,y,[242,211,209,255])
  }
  const out=whiteMatte(t)
  assert.deepEqual(t.pixel(8,16,out),[242,211,209,255])
  assert.equal(t.pixel(6,16,out)[3],0)
})
test('reject dense pinholes without erasing small openings or drawn white rims',()=>{
  const t=backingTile([0,0,0,0],64)
  for(let i=6;i<58;i++)t.set(7,i,[253,253,253,255])
  assert.equal(checkOutput(t).checkRim,true)
  t.set(32,32,[0,0,0,0])
  assert.equal(checkOutput(t).holes,1)
  for(let i=12;i<51;i+=3)for(let j=12;j<51;j+=4)t.set(i,j,[0,0,0,0])
  assert.equal(inspectAlpha(t).damaged,true)
  assert.throws(()=>checkOutput(t),/针孔/)
})
test('an empty or unsuitable backing does not become a valid foreground',()=>{
  const t=backingTile([255,255,255,255])
  t.data.fill(255)
  assert.throws(()=>whiteMatte(t),/ink/)
  assert.throws(()=>prepare(backingTile([55,66,72,255])),/mode/)
  assert.throws(()=>prepare(backingTile([0,0,0,255])),/mode/)
  assert.throws(()=>checkOutput(backingTile([0,255,0,255])),/底色/)
})
