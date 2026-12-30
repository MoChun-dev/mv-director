// Decide which actor-local controls have usable material. Never scan lyrics,
// story prose, camera moves or the filenames for anatomical keywords.
const fs = require('node:fs')
const path = require('node:path')
const {createHash}=require('node:crypto')
const {actor,oral,reviewFaces}=require('./face-policy.cjs')
const {exposures,exposed}=require('./stage.cjs')
const {loadImage}=require('@napi-rs/canvas')
const sha=bytes=>createHash('sha256').update(bytes).digest('hex')
const read=file=>JSON.parse(fs.readFileSync(file,'utf8'))
const list=v=>Array.isArray(v)?v:typeof v==='string'?[v]:[]
const words=id=>String(id).replace(/([a-z])([A-Z])/g,'$1 $2').replace(/[0-9_\-.]+/g,' ')
const joint=id=>/(?:发夹|发饰|发带|发卡|发绳|蝴蝶结|头饰|帽子|耳饰|耳坠|耳环|饰品|配饰|挂饰|吊坠|项链|领带|围巾|丝带|飘带|丝巾|胸针|眼镜|头颈|颈|脖|脑袋|头部|转头|抬头|低头|脸|眉|鼻|肩|躯干|身体|上身|下身|胸|呼吸|腰|胯|髋|手|拳|指尖|关节|臂|肘|腕|掌|腿|膝|足|脚|踝|鞋|衣领|袖|^(?:头|身|背|指)$|\b(?:head|neck|face|brows?|eyebrows?|nose|shoulders?|collar|torso|body|breath\w*|chest|backbone|waist|hips?|arms?|elbows?|forearms?|hands?|wrists?|palms?|fists?|fingers?|thumbs?|legs?|thighs?|knees?|feet|foot|ankles?|toes?|shoes?|sleeves?|accessor(?:y|ies)|ribbons?|scar(?:f|ves)|necklace|pendant|earrings?|hairpins?|hairclips?|headbands?|tie|hat|glasses|jewelry|earphones?|headphones?|bow|paramangle\w*)\b|(?:hair|head) (?:clip|pin|band|tie)|(?:left|right|upper|lower|param)(?:hand|arm|head|body|angle|shoulder|leg|foot|neck|breath|brow))/i.test(words(id))
const distort=/warp|displac|stretch|liquify|拉伸|液化|扭曲|局部变形|整图变形/i
// Inspect only actor controls, never filenames or prose in the treatment.
const unsafe=v=>!!v && typeof v==='object' && Object.entries(v).some(([k,x])=>
  x && (distort.test(k) ||
  (/^(?:motionDriver|method|driver|deformation|effect|mode|type|op|algorithm|filters?|deformers?|post(?:FX|Process)?|transforms?|modifiers?|fx|keys|cels)$/i.test(k)
    && (Array.isArray(x)?x:[x]).some(t=>typeof t==='string'?distort.test(t):unsafe(t)))))
const expect=(ok,msg)=>{if(!ok)throw Error(msg)}
const flatWarning='禁止对整张人物原画进行局部像素拉伸。移除变形，拆出可独立合成的透明层或补画姿势。'

function checkBindings(cfg){
  expect(cfg && typeof cfg==='object' && !unsafe(cfg),flatWarning)
  for(const key of ['eyes','strands','hems']){
    const rows=cfg[key]??[]
    expect(Array.isArray(rows),'Expected an array for '+key)
    for(const row of rows){
      expect(row && !unsafe(row) && !unsafe(row.gaze),flatWarning)
      const id=row.id
      expect(!oral(id),'Do not bind a mouth / lip-sync controller: '+id)
      expect(!joint(id),id+' 需要可靠分层，不能作为眼、发束或衣摆驱动')
      // A label cannot turn a neck or hand track into a strand.
      if(key==='eyes'){
        expect((row.param==null || /^ParamEye[LR]Open$/.test(row.param)) &&
          (!row.gaze?.x || row.gaze.x==='ParamEyeBallX') && (!row.gaze?.y || row.gaze.y==='ParamEyeBallY'),
          '眼睑和虹膜只能绑定对应的开合、视线参数 '+id)
      } else if(key==='hems'){
        expect(row.param==='ParamHem' && !row.freeEdge && Object.keys(cfg.protect??{}).some(k=>/waist|seam|belt|hip|torso|腰|缝|裤|躯干/i.test(k)),
          '衣摆边缘用 ParamHem，保留真实接缝并圈定 protect.waist 或 protect.seam')
      } else expect(/^ParamHair(?:Side|Front|Back)$/.test(row.param),'独立发束只接 ParamHairSide / Front / Back '+id)
    }
  }
  const allowed=new Set(['image','motion','crop','closed','closedCrop','half','halfCrop','startFrame','frames','key','matteSource',
    'eyes','strands','hems','mouthBox','protect','note','notes','description','name','version'])
  for(const key of Object.keys(cfg))expect(allowed.has(key),'未知 PNG 绑定 '+key+'。身体和饰品须另拆独立层')
}

// Compare the real exposure, including crop and matte, with its parent plate.
// Merely setting an "isolated" flag or renaming a copy is insufficient.
async function partEvidence(l,parents,base,cache,data,length) {
  const parent=parents.get(l.parent)
  expect(parent && ['actor','part'].includes(parent.role),'缺少在前的 actor / part 父层')
  const art=async (layer,cel)=>{
    const src=cel.image??layer.image
    expect(typeof src==='string' && src,'缺少分层图像')
    const name=path.resolve(base,src)
    if(!cache.has(name)){
      const bytes=fs.readFileSync(name)
      cache.set(name,{digest:sha(bytes),image:loadImage(bytes)})
    }
    const {digest,image}=cache.get(name)
    const img=await image
    return {...exposed(img,cel,layer),digest,rect:cel.crop??layer.crop??[0,0,img.width,img.height]}
  }
  const ancestors=[],seenParents=new Set()
  for(let owner=parent;owner;owner=parents.get(owner.parent)){
    expect(!seenParents.has(owner.id),'父层不能循环引用')
    seenParents.add(owner.id)
    for(const c of exposures(owner,length))ancestors.push(await art(owner,c))
  }
  const frames=exposures(l,length), marks=[]
  expect(frames.length && frames[0].frame===0,'首张独立层需在第 0 帧')
  for(const cel of frames){
    expect(cel.pin || l.pin || (cel.marks && l.span),'需在附着点显式设 pin，或按 marks 对位')
    const plate=await art(l,cel)
    const [x,y,w,h]=plate.rect
    const reused=ancestors.some(a=>{
      const [u,v,b,d]=a.rect
      return plate.hash===a.hash || (plate.digest===a.digest && x<u+b && u<x+w && y<v+d && v<y+h)
    })
    expect(plate.hash && plate.free && !reused,'需要带真实透明轮廓的独立部位，不能复制原画、使用空层或不透明方块')
    expect(plate.anchored,'支点落在远离部件的透明区。把 pin 对准连接处')
    marks.push([cel.frame,plate.hash])
  }
  if(data){
    const registered=data.cels?.[l.id]
    expect(Array.isArray(registered)&&registered.length===length,'缺逐帧分层曝光记录')
    let k=0, seen=false
    for(let i=0;i<length;i++){
      if(k+1<marks.length && i>=marks[k+1][0])k++
      if(registered[i]===null)continue
      expect(registered[i]===marks[k][1],'成片曝光与当前分层原画不匹配')
      seen=true
    }
    expect(seen,'独立部位没有可见曝光')
  }
}

function modelEvidence(shot,id,base,data,length){
  const binding=shot.modelParts?.[id]
  expect(typeof shot.modelFile==='string' && typeof binding==='string' && binding && !oral(binding),
    '需要 modelFile 和 modelParts 中的实际模型参数')
  const file=path.resolve(base,shot.modelFile)
  const model=read(file),ref=model.FileReferences
  expect(ref?.Moc && ref.Textures?.length,'模型缺 Moc 或纹理')
  expect(!model.Groups?.some(g=>/lip[ -]?sync/i.test(g.Name) && g.Ids?.includes(binding)),
    '禁止驱动模型的口型组参数 '+binding)
  for(const param of Object.keys(data?.parameters??{})){
    if(model.Groups?.some(g=>/lip[ -]?sync/i.test(g.Name) && g.Ids?.includes(param))){
      const samples=data.parameters[param]
      expect(Array.isArray(samples) && samples.length===length && new Set(samples).size===1,
        '模型口型组必须静止 '+param)
    }
  }
  expect(!joint(id) || !/^Param(?:Eye|Hair|Hem)/i.test(binding),'身体或饰品不能用眼、头发和衣摆通道充当分层证据')
  if(ref.DisplayInfo){
    const rows=read(path.resolve(path.dirname(file),ref.DisplayInfo)).Parameters
    expect(Array.isArray(rows) && rows.some(p=>p.Id===binding && !oral(p.Name)),
      '显示信息中缺少相应的非口型参数 '+binding)
  }
  const moc=fs.readFileSync(path.resolve(path.dirname(file),ref.Moc))
  expect(moc.length>4 && moc.subarray(0,4).toString()==='MOC3' &&
    ref.Textures.every(s=>fs.statSync(path.resolve(path.dirname(file),s)).size>0),'核对模型和纹理文件')
  if(data){
    const values=data.parameters?.[binding]
    expect(data.mocSha256===sha(moc) && Array.isArray(values) && values.length===length &&
      values.every(Number.isFinite) && new Set(values).size>1,'需匹配的 mocSha256 与逐帧模型参数实测')
  }
}

async function reviewMotion(shots,base,rows={},strict=false,replay=true,fps,duration) {
  const issues=[], permissions=[]
  for(const [i,s] of shots.entries()){
    const n=i+1, row=rows[n], layers=list(s.layers), p=s.performance??{}
    const add=(code,msg)=>issues.push({code,shots:[n],message:'第 '+n+' 镜 '+msg})
    const declared=list(s.motionParts).length || list(p.lead).length || Object.keys(row?.parts??{}).length ||
      Object.keys(row?.parameters??{}).length || Object.keys(row?.cels??{}).length || unsafe(s) || unsafe(p)
    if(!actor(s)&&!s.motionDriver&&(!declared||['graphic','object','environment','text'].includes(s.subjectType)))continue
    if([s,p,s.rigPlacement,row,...layers.filter(l=>['actor','part'].includes(l?.role))].some(unsafe))
      add('flatWarp',flatWarning)
    const info={shot:n,local:[],layered:[],poses:[]}
    permissions.push(info)
    const cache=new Map(),parents=new Map(), ids=new Set([...list(s.motionParts),...list(p.lead),
      ...Object.keys(row?.parts??{}),...Object.keys(row?.cels??{})])
    for(const id of Object.keys(row?.parameters??{})){
      const binding=Object.entries(s.modelParts??{}).find(([,param])=>param===id)
      if(binding && !s.pngRig && s.motionDriver==='model')ids.add(binding[0])
      else if(joint(id)||/^Param(?:Angle|Body|Breath|Brow)/i.test(id))ids.add(id)
    }
    // Raw plans usually use seconds. The director passes normalized frame bounds.
    const begin=Number.isFinite(s.at)&&fps?Math.round(s.at*fps):s.frame
    const stop=shots[i+1]?.at!=null&&fps?Math.round(shots[i+1].at*fps):
      (i===shots.length-1 && duration && fps?Math.ceil(duration*fps-1e-9):s.end)
    const length=duration==null && Number.isInteger(s.frame) && Number.isInteger(s.end)
      ? s.end-s.frame : stop-begin
    if(s.pngRig){
      try{
        const file=path.resolve(base,s.pngRig), cfg=read(file)
        checkBindings(cfg)
        for(const entry of [...(cfg.eyes??[]),...(cfg.strands??[]),...(cfg.hems??[])]){
          info.local.push(entry.id)
          if(!ids.has(entry.id))add('unlistedBinding',entry.id+' 有绑定但未列入 motionParts。删除闲置驱动或记录实际部位')
        }
        parents.set('pngActor',{id:'pngActor',role:'actor',image:path.resolve(path.dirname(file),cfg.image),crop:cfg.crop})
        // Re-open actual art in the independent audit, including for custom
        // renderers. The built-in stage already binds it immediately after preflight.
        if(replay){
          const {openRig}=require('./png-rig.cjs')
          const rig=await openRig(file,fps??undefined,Number.isInteger(length)?length:undefined)
          const seals=row?.pngIntegrity
          if(strict && seals?.length===length){
            // An accidental one-frame shoulder jerk can fall between the planned
            // keys. Replay every exposure before accepting a custom render.
            for(let f=0;f<length;f++)expect(seals[f]?.[0]===f && seals[f]?.[1]===sha(rig.frame(f).data()),
              '人物帧与绑定重放不符 F'+f+'。检查变形、原画及动作文件')
          }
        }
      }catch(e){add('invalidBinding',e.message)}
    }
    for(const layer of layers){
      if(!layer?.id)continue
      if(layer.role==='part'){
        if(oral(layer.id)){add('mouthMotion','禁止用独立层改变口型 '+layer.id);continue}
        const moves=layer.keys?.length||layer.sway||layer.cels?.length>1||layer.blink||ids.has(layer.id)
        // Registered eyelid replacement cels may start with the underlying eye patch.
        const eye=/眼|瞳|\b(?:eye|eyelids?|iris|lids?|blink)\b/i.test(words(layer.id))
        if(moves && !(eye && !joint(layer.id) && !layer.keys?.length && (layer.blink||layer.cels?.length>1))){
          try{
            await partEvidence(layer,parents,base,cache,row,length)
            info.layered.push(layer.id)
          }catch(e){add('unreliableLayer',layer.id+' '+e.message)}
        }else if(moves)info.local.push(layer.id)
      } else if(layer.role==='actor' && !joint(layer.id) && (layer.blink||layer.cels?.length>1)){
        info.poses.push(layer.id)
      } else if(joint(layer.id) && (layer.keys?.length||layer.cels?.length>1) &&
          !(layer.role==='actor' && /^(?:body|actor|root|全身|角色|人物)$/i.test(layer.id))){
        add('unreliableLayer',layer.id+' 身体与饰品需作为 part 绑定父层')
      }
      if(['actor','part'].includes(layer.role))parents.set(layer.id,layer)
    }
    for(const id of ids){
      if(oral(id) || info.local.includes(id)||info.layered.includes(id)||info.poses.includes(id))continue
      if(!s.image && !s.pngRig && !parents.size && list(s.fx).includes('blink') &&
          /^(?:[上下]眼睑|(?:upper|lower)?lid)$/i.test(id)){info.local.push(id); continue}
      if(layers.some(l=>l.id===id && l.role==='part'))continue
      if(s.motionDriver==='model'&&!s.pngRig){
        if(joint(id)||strict||row||s.image||s.modelFile){
          try{modelEvidence(s,id,base,row,length); info.layered.push(id)}
          catch(e){add('unreliableLayer',id+' '+e.message)}
        }
        continue
      }
      if(s.pngRig||joint(id)||s.motionDriver==='layers'||strict)
        add(joint(id)?'unreliableLayer':'unregisteredMotion',id+' 未绑定。身体和饰品需独立图层、父级和支点。缺素材时保持、另画姿势或改用镜头承接')
    }
  }
  return {issues,permissions}
}

module.exports={reviewMotion,checkBindings}
if(require.main===module){
  void (async()=>{
    const file=process.argv[2]
    const {shots,base,rows,strict,fps,duration}=file?read(file):read(0)
    const report=await reviewMotion(shots,file?path.dirname(file):base,rows,file?true:strict,true,fps,duration)
    if(file)report.issues.unshift(...reviewFaces(shots).issues)
    console.log(JSON.stringify(report,null,file?2:0))
    if(file&&report.issues.length)process.exitCode=1
  })().catch(e=>{console.error(e.message);process.exitCode=2})
}
