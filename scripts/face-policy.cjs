// One policy for the entire art queue, the built-in stage and authored motion logs.
// "observedMouth" is written after LOOKING at each drawing. Never infer it from pixels or the prompt.
const fs = require('node:fs')
const driver = new RegExp(require('./face-terms.json').driver,'i')
const oral = name => driver.test(String(name).replace(/([a-z])([A-Z])/g,'$1 $2'))
// Read the visible brief, never an intention or a lyric.
const hint = /(?:张(?:大|开|着)?(?:了)?(?:小)?(?:嘴(?:巴)?|口(?!袋|罩))|(?:嘴(?:巴|唇)?|双唇|唇(?:瓣|缝|间)?|朱唇)(?:轻轻|微微|微|略微|稍微|略|半|大|轻|稍|缓缓)?(?:张|分开|分离|微分|分|启|开|留缝)|(?:露|透)(?:出)?(?:一线|一点|一丝|上排)?(?:牙|齿)|呐喊|嘶吼|大喊|尖叫|大叫|哭喊|喊叫|开口(?:唱|说|喊)|嚎啕|\b(?:open[- ](?:mouth(?:ed)?|lips?)|(?:mouth|lips?) (?:is |are )?(?:(?:slightly|half|wide|gently) )?(?:open\w*|parted)|parted lips|parts? (?:her |his |their )?lips|teeth (?:showing|visible)|scream\w*|shout\w*)\b)/gi
const negative = /(?:不(?:要|许|再|得|会|能|可|去|做|使用|用|允许)?|无|没(?:有)?|未|并非|避免|禁止|别|切勿|不可|no |never |without |avoid |not )\s*(?:再|出现|让|画|有|做|去|角色|人物|她|他|明显|保持|a |an |the )*$/i
const dynamic = /(?:对(?:嘴|口)(?:型|形)|口(?:型|形)(?:变化|动画|同步|驱动|动起来|在动|跟随|开合)|(?:嘴(?:巴|唇|角)?|双唇|唇线|下颌)(?:轻轻|微微|缓缓|微|轻|反复)?(?:跟随|随|起伏|开合|张合|动起来|在动|抽动|颤动|蠕动|拉伸|抖动|张开又|一张一合)|\b(?:lip[ -]?sync\w*|(?:mouth|lips?|jaw) (?:mov\w+|animation|opens and closes))\b)/gi
const positive = (s,re) => [...s.matchAll(re)].some(m=>!negative.test(s.slice(Math.max(0,m.index-16),m.index)))
const list = v=>Array.isArray(v)?v:typeof v==='string'?[v]:[]
function actor(s) {
  if(s.pngRig || s.characterIds?.length || s.subjectType==='character' || s.expression ||
    s.layers?.some?.(l=>l && ['actor','part'].includes(l.role))) return true
  if(['object','environment','graphic','text'].includes(s.subjectType))return false
  const words=[s.scene,s.artBrief,s.note,s.action].join(' ')
  return Boolean(s.poseId || /人物|人像|脸部|少女|少年|角色|嘴唇|眼神|双唇|张嘴|张口|侧脸|她|(?<!吉|其)他|\b(?:girl|boy|woman|man|portrait|lips?|mouth)\b/i.test(words)||positive(words,hint))
}
const instructions = {
  closed:'人物上下唇自然轻合，留一笔细唇线，嘴角放松，不露齿、不见口腔。用目光和手势表达力度。',
  open:'只画这一张。按指定幅度保留静态唇缝，保持克制。',
  hidden:'保持本镜原定遮挡或裁切，不补画看不见的嘴。'
}
function reviewFaces(shots, channels={}, requireDrawings=false) {
  if(!Array.isArray(shots)||!shots.length)throw Error('需要 shots 数组，每格一行')
  const issues=[], states=[], last=new Map()
  const issue=(code,shots,message)=>issues.push({code,shots,message})
  for(const [idx,s] of shots.entries()){
    const n=idx+1, e=s.expression??{}, p=s.performance??{}
    const ids=[...list(s.motionParts),...list(p.lead),...list(channels[n])]
    for(const l of list(s.layers)) if(l && (l.role==='part'||l.role==='actor') &&
        (l.keys?.length||l.cels?.length||l.blink||l.sway))ids.push(l.id)
    const keys=list(p.keys).map(k=>k?.[1]), poses=list(s.keyPoses)
    const keyed=[...keys.slice(1),...poses.slice(1)].some(v=>typeof v==='string'&&
      positive(v,/(?:开口|张嘴|张口|嘴(?:巴|唇)?(?:微|大|半)?(?:张|开|闭)|双唇(?:轻|微)?(?:启|张|分开|合拢)|闭嘴|合上嘴|嘴角(?:上扬|下垂)|张开嘴|合拢双唇|张合双唇|露齿|(?:open|close) (?:her |his )?mouth)/gi))
    const actions=[s.action,e.visible,s.artBrief,s.layerBrief,...keys,...poses]
    const forbidden=[...new Set(ids.filter(oral))]
    if(forbidden.length || keyed || s.lipSync || p.lipSync || actions.some(v=>typeof v==='string'&&positive(v,dynamic)))
      issue('mouthMotion',[n],`第 ${n} 镜固定唇形。移除嘴、下颌和对口型驱动 ${forbidden.join(', ')}，将重音交给视线、手势或剪辑。`)
    if(!actor(s)) {states.push(null);continue}
    const brief=[e.visible,s.artBrief,s.layerBrief,s.scene,(!e.visible&&!s.artBrief)&&(s.note||s.action)].filter(Boolean).join('，')
    const open=positive(brief,hint)
    const planned=e.mouth??(open?'open':'closed'), seen=e.observedMouth
    if(!Object.hasOwn(instructions,planned) || seen!==undefined&&!Object.hasOwn(instructions,seen))
      throw Error('第 '+n+' 镜 expression.mouth / observedMouth 只能为 closed、open、hidden')
    if(requireDrawings&&seen===undefined)
      issue('unseenMouth',[n],'第 '+n+' 镜缺实际画面复核。逐格看图后填 expression.observedMouth')
    if(open&&planned!=='open')
      issue('mouthConflict',[n],`第 ${n} 镜的原画描述与 ${planned} 冲突。只写本张可见状态。`)
    if(seen==='open'&&planned!=='open')
      issue('unexpectedOpenMouth',[n],`第 ${n} 镜原画意外张嘴。局部修成闭唇，保留眼神与动作，再复看。`)
    states.push({planned,observed:seen})
    // Check both the complete brief and the actual sequence, BEFORE --ids filtering.
    // Cutaways and faces with mouths outside the frame do not reset the last visible mouth.
    for(const [key,state] of [['brief',planned],['drawing',seen??planned]]){
      if(state==='hidden')continue
      const prev=last.get(key)
      if(state==='open'&&prev?.state==='open'&&!issues.some(i=>i.code==='consecutiveOpenMouth'&&i.shots[1]===n))
        issue('consecutiveOpenMouth',[prev.n,n],`第 ${prev.n}、${n} 镜连续张嘴。微张也算。留一张静态例外，另一张改为双唇轻合。`)
      last.set(key,{n,state})
    }
  }
  return {states,issues}
}
function checkFaces(shots,phase='render',replacing=()=>true) {
  // A rejected drawing must be replaceable without falsifying its review.
  const planned=phase==='render'?shots:shots.map((s,i)=>s.expression&&replacing(i)?
    {...s,expression:{...s.expression,observedMouth:undefined}}:s)
  const {states,issues}=reviewFaces(planned)
  if(phase!=='inspect'&&issues.length)throw Error(issues.map(i=>i.message).join('\n'))
  return states.map(s=>s?instructions[s.planned]:null)
}
function checkPrompt(prompt,instruction,id){
  if(!instruction)return
  if(positive(prompt,dynamic)||(instruction!==instructions.open&&positive(prompt,hint)))
    throw Error(id+' 的画师指令与固定唇形冲突。核对全局、角色与本镜原画描述。')
}
module.exports={reviewFaces,checkFaces,checkPrompt,oral,actor}
if(require.main===module){
  try {
    const [file,flag,...rest]=process.argv.slice(2)
    if(rest.length || flag&&flag!=='--drawn')throw Error('node scripts/face-policy.cjs PLAN.json [--drawn]')
    const {shots,channels}=JSON.parse(fs.readFileSync(file||0,'utf8'))
    const result=reviewFaces(shots,file?{}:channels,flag==='--drawn')
    console.log(JSON.stringify(result,null,file?2:0))
    if(file&&result.issues.length)process.exitCode=1
  } catch(e) {console.error(e.message);process.exitCode=2}
}
