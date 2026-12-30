// Count reusable *character plates*, not cuts, files, generator calls or beats.
// Timing suggests where to look. Only explicit structural and reuse decisions
// can suppress an image job. A later, wider shot can own an earlier close-up.
'use strict'
const fs=require('node:fs')
const text=x=>typeof x==='string' && !!x.trim()
const must=(ok,message)=>{if(!ok)throw Error(message)}
const round=x=>Math.round(x*1000)/1000
const {actor:isActor}=require('./face-policy.cjs')
// The producer and the estimate must recognize the same sources. A single
// loose part does not supply the missing actor, nor all members of a crowd.
function plateFiles(s){
  if(text(s.image))return [s.image]
  if(text(s.pngRig))return [s.pngRig]
  const layers=Array.isArray(s.layers)?s.layers.filter(l=>l?.role==='actor'):[]
  if(!layers.length || !layers.every(l=>text(l.image)))return []
  if(s.characterIds?.length>1&&!s.characterIds.every(id=>layers.some(l=>l.subject===id)))return []
  return layers.map(l=>l.image)
}
function budget(board){
  const shots=board.shots
  must(Array.isArray(shots),'Expected shots[]')
  const ids=shots.map((s,i)=>s.rowId||'shot_'+(i+1))
  const entries=[],byId=new Map(),unknown=[],review=[],breaks=[],suggestions=new Map()
  const at=s=>Number.isFinite(s.at)?s.at:s.frame/board.fps
  const starts=shots.map(at)
  const end=Number.isFinite(board.duration)?board.duration:shots.at(-1)?.end/board.fps
  for(const [i,s] of shots.entries()){
    const a=s.artUse, id=ids[i]
    if(a===undefined&&!isActor(s))continue
    const actor=Array.isArray(s.characterIds)&&s.characterIds.length&&s.characterIds.every(text)?[...s.characterIds].sort():null
    const complete=actor&&text(s.poseId)&&text(a?.view)&&text(a?.contact)
    if(a!==undefined){
      must(new Set(ids).size===ids.length,'复用时间表 rowId 不可重复')
      must(a&&typeof a==='object'&&!Array.isArray(a)&&complete,id+' 的 artUse 需 characterIds、poseId、view 和 contact。没有接触写无')
      must(text(s.rowId)&&/^[\w-]+$/.test(id)&&!byId.has(id),id+' 需唯一稳定的 rowId')
      if('costume' in a)must(text(a.costume),id+' costume 需说明服装')
      if('variants' in a)must(Array.isArray(a.variants)&&a.variants.every(text),id+' variants 按需要补画的局部稿命名')
      if('repair' in a)must(text(a.repair),id+' 缺局部修复说明')
      if('fromRow' in a){
        must(text(a.fromRow)&&['crop','performance','print','return','layers','hold'].includes(a.via)&&text(a.reveal),
          id+' 复用需 fromRow、via 和 reveal。写这次观众多看到了什么')
      }else must(!('via' in a),id+' 指定复用方式后需给出 fromRow')
    }
    if(!complete){
      unknown.push(id)
      // Plans without full structure still get a shortlist for pre-production.
      // A matching pose name by itself must not cancel an image job.
      if(actor&&text(s.poseId)){
        const hint=JSON.stringify([actor,s.poseId])
        if(suggestions.has(hint))review.push({id,with:suggestions.get(hint),reason:'同角色同姿势名，先核对机位、接触和遮挡再决定复用'})
        else suggestions.set(hint,id)
      }
    }
    const duration=(starts[i+1]??end)-starts[i]
    const key=complete?JSON.stringify([actor,s.poseId,a.view,a.contact,a.costume??'']):null
    const row={i,id,key,a,s,source:a?.fromRow||id,duration:Number.isFinite(duration)&&duration>=0?duration:null}
    entries.push(row);byId.set(id,row)
  }
  const groups=new Map(),signatures=new Map(),reuses=[]
  for(const r of entries){
    const {i,id,key,s,a,duration}=r,base=byId.get(r.source)
    if(a?.fromRow){
      must(base&&base!==r&&!base.a?.fromRow&&base.key&&base.s.rowId===r.source,
        id+' 的 fromRow 必须直指一张已登记的主原画，不能自引、套用或形成环')
      must(key===base.key,id+' 与 '+base.id+' 的人物、姿势、视角、接触或服装不同，需要独立主原画')
      must((s.expression?.mouth??'closed')===(base.s.expression?.mouth??'closed'),
        id+' 与来源口型不同，不能靠复用改变嘴型')
      if(a.via==='print'||(s.style??board.style)!==(base.s.style??board.style)){
        must(a.via==='print'&&text(s.style)&&text(s.styleReason)&&(s.style!==(base.s.style??board.style)),
          id+' 换画法复用需 print、独立 style 和 styleReason。仅调色或裁切不用 print')
      }
      reuses.push({id,fromRow:base.id,via:a.via,reveal:a.reveal})
    }else if(key){
      const match=signatures.get(key)
      if(match)review.push({id,with:match,reason:'结构相同，先试同底图。若衣褶、遮挡或清晰度必须重画，保留独立任务'})
      else signatures.set(key,id)
    }
    if(!groups.has(r.source))groups.set(r.source,{id:r.source,shots:[],seconds:0,variants:new Set(),repairs:new Set(),
      supplied:plateFiles(base.s).length>0})
    const group=groups.get(r.source)
    group.shots.push(i+1)
    if(group.seconds!==null)group.seconds=duration===null?null:group.seconds+duration
    for(const v of a?.variants||[])group.variants.add(v)
    if(a?.repair)group.repairs.add(a.repair)
    if(duration!==null){
      const prev=breaks.at(-1),start=starts[i],stop=starts[i]+duration
      const points=(Array.isArray(board.musicEvents)?board.musicEvents:[]).filter(e=>e.at>=start&&e.at<stop)
      const events=points.filter(e=>['action','space','scene','light','type'].includes(e.via)).length
      // A hold has a reason in reveal, but provides no new material. The
      // return from a different treatment or crop does change what we see.
      const continuing=a?.via==='hold'||(!a?.fromRow&&shots[i-1]?.artUse?.via==='hold')
      if(prev&&prev.id===r.source&&prev.last===i&&continuing){
        prev.seconds+=duration;prev.last=i+1;prev.events+=events;prev.cues+=points.length
      }else breaks.push({id:r.source,first:i+1,last:i+1,seconds:duration,events,cues:points.length})
    }
  }
  // Rank the actual stretches by length, relative to this cut. Holds and
  // repeated phrases trigger a viewing suggestion, never a quota.
  const spans=breaks.sort((a,b)=>b.seconds-a.seconds).map(r=>({...r,seconds:round(r.seconds)}))
  const plates=[...groups.values()].map(g=>({...g,seconds:g.seconds===null?null:round(g.seconds),
    variants:[...g.variants],repairs:[...g.repairs]}))
  const bases=plates.filter(g=>!unknown.includes(g.id))
  return {
    duration:Number.isFinite(end)?round(end):null,characterShots:entries.length,
    baseCount:bases.length,trialCount:signatures.size,needed:bases.filter(g=>!g.supplied).map(g=>g.id),
    variants:bases.reduce((n,g)=>n+g.variants.length,0),
    repairs:bases.reduce((n,g)=>n+g.repairs.length,0),
    unresolved:unknown,plates:bases,reuses,candidates:review,
    watch:spans.filter(r=>r.cues>r.events||r.last!==r.first).slice(0,3),
    longest:spans[0]||null
  }
}
module.exports={budget,plateFiles}
if(require.main===module){
  try{const plan=JSON.parse(fs.readFileSync(process.argv[2]||0,'utf8'))
    console.log(JSON.stringify(budget(plan),null,2))
  }catch(e){console.error(e.message);process.exitCode=2}
}
