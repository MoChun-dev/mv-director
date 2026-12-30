// Bind motion3 parameters to registered PNG layers. Paths are relative to the rig.
// No image search, procedural face drawing, global deformation or time-based fallback.
const fs = require('node:fs')
const {greenMatte} = require('./backing.cjs')
const {bindGaze} = require('./iris.cjs')
const {oral} = require('./face-policy.cjs')
const {checkBindings} = require('./motion-policy.cjs')
const path = require('node:path')
const { createHash } = require('node:crypto')
const { createCanvas, loadImage } = require('@napi-rs/canvas')

function check(ok, message) { if (!ok) throw Error(message) }
const sha = data => createHash('sha256').update(data).digest('hex')
const point = (p,n=2) => Array.isArray(p) && p.length===n && p.every(Number.isFinite)
const inside = (p,w,h) => point(p) && p[0]>=0 && p[0]<=w && p[1]>=0 && p[1]<=h
const clamp = x => Math.max(0,Math.min(1,x))
const str = s => typeof s==='string' && s.trim().length>0
const pixels = (w,h) => createCanvas(w,h).getContext('2d')

// live2d.py exports sampled linear motion3 curves. Reject other segment types
// rather than silently interpreting Cubism Béziers as linear keys.
function motion3(clip) {
  const m=clip?.Meta
  check(clip?.Version===3 && Number.isFinite(m?.Duration) && m.Duration>0 &&
    Number.isFinite(m.Fps) && m.Fps>0 && !m.Loop && Array.isArray(clip.Curves) &&
    m.CurveCount===clip.Curves.length && m.CurveCount>0,'Expected non-looping motion3 from live2d.py')
  const tracks=new Map()
  for(const {Target,Id,Segments:v} of clip.Curves) {
    check(!oral(Id),'Remove the mouth / lip-sync curve: '+Id)
    check(Target==='Parameter' && str(Id) && !tracks.has(Id) &&
      Array.isArray(v) && v.length>=5 && v.length%3===2 && v.every(Number.isFinite) &&
      v[0]===0 && Math.abs(v.at(-2)-m.Duration)<1e-6, 'Invalid parameter curve: '+Id)
    for(let i=3;i<v.length;i+=3)
      check(v[i-1]===0 && v[i]>v[i-3], 'Expected ordered linear motion3 segments: '+Id)
    tracks.set(Id,t=>{
      if(t<=0)return v[1]
      if(t>=v.at(-2))return v.at(-1)
      let lo=0,hi=(v.length-2)/3
      while(hi-lo>1){
        const mid=(lo+hi)>>1
        if(v[mid*3]<=t)lo=mid
        else hi=mid
      }
      const j=3*lo
      return v[j+1]+(v[j+4]-v[j+1])*(t-v[j])/(v[j+3]-v[j])
    })
  }
  return {tracks,fps:m.Fps,duration:m.Duration}
}

function region(rect,w,h) {
  check(point(rect,4) && rect.every(Number.isInteger) && Math.min(...rect)>=0 &&
    rect[2]>0 && rect[3]>0 && rect[0]+rect[2]<=w && rect[1]+rect[3]<=h, 'Invalid PNG crop')
  return rect
}
function mask(poly,w,h) {
  check(Array.isArray(poly) && poly.length>=3 && poly.every(p=>inside(p,w,h)), 'Invalid layer matte')
  const c=pixels(w,h)
  c.beginPath()
  for(const [x,y] of poly)c.lineTo(x,y)
  c.closePath();c.fill()
  return c.getImageData(0,0,w,h).data
}
function sheet(img,box,key,matteSource=null) {
  const [x,y,w,h]=region(box,img.width,img.height)
  const c=pixels(w,h)
  c.drawImage(img,x,y,w,h,0,0,w,h)
  const data=c.getImageData(0,0,w,h)
  if (key==='green') {
    let source=data
    if(matteSource) {
      check(matteSource.width===img.width&&matteSource.height===img.height,'Matte source size must match image')
      c.clearRect(0,0,w,h)
      c.drawImage(matteSource,x,y,w,h,0,0,w,h)
      source=c.getImageData(0,0,w,h)
    }
    data.data.set(greenMatte(source,matteSource?data.data:null))
  }
  return data
}

// The open drawing remains under the lid. Move only the lash and adjacent
// eyelid skin across the stationary iris. Never scale the face or the eye.
function colorChange(a,b,i) {
  return Math.abs(a[i]-b[i])>18 || Math.abs(a[i+1]-b[i+1])>18 || Math.abs(a[i+2]-b[i+2])>18
}
function bindEye(e,base,shut,get,half) {
  const {width:w,height:h,data:p}=base
  const [x,y,b,d]=region(e.box,w,h), edge=e.edge
  const lid=e.param!=null
  const open=lid?get(e.param):()=>1
  const gaze=e.gaze
  const coords=[]
  const closed=shut?.data, middle=lid&&half?.data
  check(!middle||(!edge&&(!gaze||e.gazeAfterBlink===true)),
    '半闭稿已含虹膜和睫毛，避免叠加 edge 或 gaze。只在完全睁开后才移眸可选 gazeAfterBlink')
  check(e.gazeAfterBlink===undefined||(e.gazeAfterBlink===true&&middle&&gaze&&!edge),
    'gazeAfterBlink 仅用于三稿眼睑与独立虹膜')
  check(!lid||closed,'Lid motion needs a registered closed PNG. For gaze only omit param and supply gaze.')
  check(e.lidMatte===undefined||lid,'lidMatte needs a lid parameter')
  const lidMask=e.lidMatte?mask(e.lidMatte,w,h):null
  check(lid || (gaze&&!edge),'Bind a lid parameter or a gaze aperture')
  check(edge===undefined || (Array.isArray(edge) && edge.length>=2 && edge.every((r,i)=>
    point(r,3) && r[0]>=x && r[0]<=x+b && (!i || r[0]>edge[i-1][0]) &&
    r[1]>=y && r[1]<=r[2] && r[2]<y+d)),'Edge needs ordered [x, open lash y, closed lash y] inside box')
  const project=gaze?bindGaze(e,base,get,mask):null
  let different=0, fromOpen=0, fromShut=0
  if(lid)for(let u=x;u<x+b;u++) {
    const j=edge?.findIndex(row=>row[0]>=u)
    const k=edge?(j<0?edge.length-1:Math.max(1,j)):0
    const a=edge?.[k-1], z=edge?.[k]
    const pos=a&&clamp((u-a[0])/(z[0]-a[0]))
    const top=edge?a[1]+(z[1]-a[1])*pos:0
    const bottom=edge?a[2]+(z[2]-a[2])*pos:0
    // A hand-drawn guide is approximate. Include the lower rim of the
    // registered lash, even where its ink is several pixels thick.
    let rim=null
    if(edge)for(let v=Math.max(y,Math.round(bottom)-3);v<=Math.min(y+d-1,bottom+7);v++){
      const j=(v*w+u)*4
      if(Math.max(closed[j],closed[j+1],closed[j+2])<123)rim=v-.25
    }
    for(let v=y;v<y+d;v++) {
      const i=(v*w+u)*4
      const alpha=lidMask?lidMask[i+3]/255:1
      if(!alpha)continue
      if(p[i+3]>180 && closed[i+3]>180 && colorChange(p,closed,i))different++
      if(middle && alpha>.5 && u>x && u<x+b-1 && v>y && v<y+d-1 &&
        p[i+3]>180 && closed[i+3]>180 && middle[i+3]>180){
        if(colorChange(p,middle,i))fromOpen++
        if(colorChange(closed,middle,i))fromShut++
      }
      coords.push([i,v,top,bottom,rim??bottom,alpha*clamp(Math.min(u-x,x+b-1-u,v-y,y+d-1-v)/2)])
    }
  }
  check(!lid||different>=Math.max(1,b*d*.002),'No distinct lid exposure: '+e.id)
  check(!middle||Math.min(fromOpen,fromShut)>=Math.max(1,b*d*.002),
    'Half lid needs a distinct registered exposure inside the eye: '+e.id)
  // Match the cel's flat fill using stable pixels, never the old eye at
  // the very pixel being replaced. Keeping a close colour per pixel can
  // leave the old sclera or the silhouette of its crease on the closed lid.
  function exposureTone(ink){
    const delta=[[],[],[]]
    for(const [i,,,,,alpha] of coords){
      if(alpha<.92||ink[i+3]<245||p[i+3]<245)continue
      let lo=255,hi=0
      for(let c=0;c<3;c++){
        lo=Math.min(lo,p[i+c],ink[i+c])
        hi=Math.max(hi,Math.abs(p[i+c]-ink[i+c]))
      }
      if(lo<92||hi>19)continue
      for(let c=0;c<3;c++)delta[c].push(p[i+c]-ink[i+c])
    }
    return delta.map(v=>v.length<24?0:Math.min(12,Math.max(-12,v.sort((a,b)=>a-b)[v.length>>1])))
  }
  const tones=middle?[exposureTone(closed),exposureTone(middle)]:null
  const mid=edge?.[Math.floor(edge.length/2)]
  return (t,out,freeze,report)=>{
    const amount=freeze?1:clamp(open(t))
    const turned=project?.(t,out,freeze,Boolean(report))
    // A half cel already has a painted iris. At exposure time the separate
    // iris must be neutral so the two drawings cannot impart double motion.
    if(turned&&middle&&amount<.75)check(Math.hypot(turned.dx,turned.dy)<1e-5,
      '半闭、闭眼期间禁止叠加眼球位移。先回正或在重新睁眼后再移眸')
    const occluded=turned&&report?new Map():null
    // Step through the artist's registered exposures. Never cross-fade two
    // different lash lines or shift a complete eye to simulate closure.
    const state=middle ? (amount>=.75?1:amount<=.25?0:.5) : edge ? (amount>.94?1:amount<.08?0:amount) : (amount>=.5?1:0)
    const ink=middle&&state===.5?middle:closed
    if(state<1)for(const [i,v,top,bottom,rim,feather] of coords) {
      const lift=state*(bottom-top)
      const cover=state&&!middle?clamp(rim-lift+1-v):1
      if(!cover)continue
      const shift=Math.min(y+d-1-v,lift*clamp((v-y)/Math.max(1,top-y-3)))
      const j=i+Math.floor(shift)*w*4, k=j+(v+shift<y+d-1?w*4:0), rem=shift%1
      const blend=cover*feather*ink[j+3]/255
      if(occluded)occluded.set(i,blend)
      const tint=middle?clamp((Math.min(ink[i],ink[i+1],ink[i+2])-56)/64):0
      for(let c=0;c<3;c++){
        const value=ink[j+c]*(1-rem)+ink[k+c]*rem+(tint?tones[ink===middle?1:0][c]*tint:0)
        out[i+c]+=blend*(value-out[i+c])
      }
    }
    if(report) {
      let changed=0
      for(let v=y;v<y+d;v++)for(let u=x;u<x+b;u++) {
        const i=4*(v*w+u)
        if(p[i+3]>32&&colorChange(out,p,i))changed++
      }
      // A blink cannot pass as a gaze shift. Count only the iris differences
      // that survive the overlaid lid, relative to that same lid held still.
      const count=turned&&state>0?turned.changed.filter(([i,diff])=>diff*(1-(occluded.get(i)??0))>18).length:0
      report(changed,turned?[+turned.dx.toFixed(5),+turned.dy.toFixed(5),count]:null,
        lid?+state.toFixed(5):null)
    }
    if(turned&&!lid)return [...turned.center,0]
    return [x+b/2+(turned?.dx??0), (mid?mid[1]+(1-state)*(mid[2]-mid[1]):y+d*(1-state))+(turned?.dy??0),0]
  }
}

// Detach only the free silhouette. Hold every attachment edge, even
// where a long strand curves back across a shoulder or a neighbouring lock.
function bindStrand(lock,base,fixed,owner,get,kind) {
  const {width:w,height:h,data:src}=base
  const {id,root,tip,angle,delay=0}=lock
  const drive=get(lock.param)
  check(inside(root,w,h) && inside(tip,w,h) && Number.isFinite(angle) && Math.abs(angle)>0 &&
    Math.abs(angle)<=60 && Number.isFinite(delay) && delay>=0 && delay<=1,'Invalid root, tip, angle or delay: '+id)
  const [cx,cy]=root, r=Math.hypot(tip[0]-cx,tip[1]-cy)
  const matte=mask(lock.matte,w,h)
  let pin=lock.pinRadius??0,count=0,left=w,right=0,top=h,bottom=0
  let solid=0, selected=0, free=0
  check(Number.isFinite(pin)&&pin>=0,'Invalid pinRadius')
  const seam=new Float32Array(w*h).fill(w+h)
  // Small chroma remnants can bridge the air gap between a flyaway and a
  // sleeve. Mark the false contact explicitly instead of deleting source pixels.
  const release=lock.freeEdge?region(lock.freeEdge,w,h):null
  const released=(x,y)=>release && x>=release[0]&&x<release[0]+release[2]&&y>=release[1]&&y<release[1]+release[3]
  const layer=new Uint8ClampedArray(src.length)
  for(let y=0;y<h;y++)for(let x=0;x<w;x++) {
    const n=y*w+x, i=4*n
    if(src[i+3]>32)solid++
    if(matte[i+3]<128||!src[i+3])continue
    check(!owner[n],'Strand layers overlap at '+[x,y])
    owner[n]=1
    // An internal atlas seam must stay still. Transparent boundaries may swing freely.
    if(src[i+3]>32)selected++
    if(src[i+3]>32)for(const off of [-w,w,-1,1]){
      const a=(n+off)*4+3
      if(off===-1&&x===0||off===1&&x===w-1||a<0||a>=src.length)continue
      if(src[a]<=32 && Math.hypot(x-cx,y-cy)>pin+4)free++
      if(matte[a]<128 && src[a]>32 && !released(x,y))
        seam[n]=0
    }
    left=Math.min(left,x);right=Math.max(right,x);top=Math.min(top,y);bottom=Math.max(bottom,y)
    for(let j=0;j<4;j++){layer[i+j]=src[i+j];fixed[i+j]=0}
    count++
  }
  const aTip=Math.floor(tip[1])*w+Math.floor(tip[0])
  check(count>2 && r>pin+4,'Check strand matte, pin radius and tip distance: '+id)
  check(selected>2 && selected<solid && free>=3,
    'Isolate a real free '+kind+' silhouette on transparent film. Do not warp a full drawing: '+id)
  // A single matte may not take the body with it, even under an innocuous name.
  check(selected<=solid*(kind==='hem' ? .25 : .55),'Matte covers the actor. Narrow the free '+kind+' or use a separate RGBA part: '+id)
  // Two-pass chamfer distance to the actual cut. The ramp dampens motion
  // only near joins, rather than locking every strand at the outermost join.
  for(const step of [1,-1]) {
    for(let y=step>0?0:h-1;y>=0&&y<h;y+=step)for(let x=step>0?0:w-1;x>=0&&x<w;x+=step) {
      const n=y*w+x,j=n-step*w
      if(x!==0&&x!==w-1)seam[n]=Math.min(seam[n],seam[n-step]+1)
      if(j<0||j>=w*h)continue
      seam[n]=Math.min(seam[n],seam[j]+1,x>0?seam[j-1]+1.414:Infinity,x+1<w?seam[j+1]+1.414:Infinity)
    }
  }
  const rad=angle*Math.PI/180
  const band=Math.max(16,r*.28,Math.abs(rad)*r*2.6)
  const onStrand=tip[0]<w && tip[1]<h && layer[4*aTip+3]>32
  if(!onStrand || seam[aTip]<=band*.45+2) {
    // Help place an estimate made on a reduced guide. Never move the
    // artist's target or enlarge its matte behind their back.
    const limit=Math.min(64,Math.max(15,r*.33))
    let nearest=null
    for(let y=Math.max(top,Math.ceil(tip[1]-limit));y<=Math.min(bottom,tip[1]+limit);y++)
      for(let x=Math.max(left,Math.ceil(tip[0]-limit));x<=Math.min(right,tip[0]+limit);x++) {
        const offset=Math.hypot(x-tip[0],y-tip[1]),radius=Math.hypot(x-cx,y-cy),n=y*w+x
        if(offset>limit||radius<=pin+4||layer[n*4+3]<180)continue
        const gap=seam[n]-2
        if(gap<=Math.max(16,radius*.28)*.45)continue
        const degrees=Math.min(Math.abs(angle),Math.floor(.95*gap/(.45*2.6*radius)*180/Math.PI))
        if(!degrees)continue
        const score=offset+limit*(1-degrees/Math.abs(angle))
        if(!nearest||score<nearest.score)nearest={score,x,y,degrees}
      }
    const advice=nearest?'复看邻近点 tip:['+nearest.x+','+nearest.y+']'+
      (nearest.degrees<Math.abs(angle)?'，并减小到 angle:'+(Math.sign(angle)*nearest.degrees):''):
      '先复查遮罩及自由端，保留真实连接边'
    throw Error((onStrand?'Tip too close to attachment: ':'Pin the tip on an opaque pixel: ')+id+'。'+advice)
  }
  const outer=Math.max(...[left,right].flatMap(x=>[top,bottom].map(y=>Math.hypot(x-cx,y-cy))))
  const pad=Math.ceil(Math.min(1,Math.abs(rad))*outer)+3
  const x0=Math.max(left-pad,0), x1=Math.min(w-1,right+pad)
  const y0=Math.max(top-pad,0), y1=Math.min(h-1,bottom+pad)
  const stride=x1-x0+1, weights=new Uint16Array(stride*(y1-y0+1))
  const max=1024,lut=new Float64Array((max+1)*2)
  for(let y=y0;y<=y1;y++)for(let x=x0;x<=x1;x++) {
    const u=clamp((Math.hypot(x-cx,y-cy)-pin)/(r-pin))
    const edge=clamp((seam[y*w+x]-2)/band)
    weights[(y-y0)*stride+x-x0]=Math.round(max*u*Math.sqrt(edge*edge*edge*(10+edge*(-15+6*edge))))
  }
  const tipWeight=weights[(Math.floor(tip[1])-y0)*stride+Math.floor(tip[0])-x0]/max
  check(lock.order===undefined||['front','back'].includes(lock.order),'order must be front or back')
  const raw=lock.order==='front'
  return (t,out,freeze,report)=>{
    let changed=0
    // Sample the same curve later toward the tip. Backward sampling
    // avoids gaps between strips. Bilinear filtering uses premultiplied alpha.
    const delta=u=>freeze?0:clamp((drive(Math.max(0,t-delay*u))+1)*.5)*2-1
    for(let k=0;k<=max;k++) {
      const u=k/max
      const a=-rad*u*u*delta(u)
      lut[k*2]=Math.cos(a);lut[k*2+1]=Math.sin(a)
    }
    for(let y=y0;y<=y1;y++)for(let x=x0;x<=x1;x++) {
      const z=weights[(y-y0)*stride+x-x0]*2
      const ax=cx+(x-cx)*lut[z]-(y-cy)*lut[z+1], ay=cy+(x-cx)*lut[z+1]+(y-cy)*lut[z]
      if(ax<left-1||ax>right+1||ay<top-1||ay>bottom+1||ax<0||ay<0||ax>=w||ay>=h)continue
      const u=ax|0,v=ay|0,dx=ax-u,dy=ay-v
      const i=(v*w+u)*4,j=u<w-1?i+4:i,k=v<h-1?i+w*4:i,l=k+(j-i)
      const aa=(1-dx)*(1-dy)*layer[i+3],ab=dx*(1-dy)*layer[j+3]
      const ac=(1-dx)*dy*layer[k+3],ad=dx*dy*layer[l+3],sum=aa+ab+ac+ad
      const n=(y*w+x)*4, bg=out[n+3]
      if(sum<.5){
        if(report && layer[n+3]>18 && (raw||bg<240))changed++
        continue
      }
      if(!raw&&bg===255)continue
      const fgWeight=raw?1:1-bg/255,bgWeight=raw?bg*(1-sum/255):bg
      const total=fgWeight*sum+bgWeight
      for(let b=0;b<3;b++)out[n+b]=(fgWeight*(aa*layer[i+b]+ab*layer[j+b]+ac*layer[k+b]+ad*layer[l+b])+bgWeight*out[n+b])/total
      out[n+3]=total
      if(report && (layer[n+3]>18||sum>18) && (raw||bg<240) &&
         (Math.abs(layer[n+3]-sum)>18 || (layer[n+3]>18 && sum>18 && colorChange(layer,out,n))))changed++
    }
    if(report)report(changed)
    const a=rad*tipWeight*tipWeight*delta(tipWeight),c=Math.cos(a),s=Math.sin(a)
    return [cx+(tip[0]-cx)*c-(tip[1]-cy)*s,cy+(tip[0]-cx)*s+(tip[1]-cy)*c,a*180/Math.PI]
  }
}

async function openRig(file, fps, length) {
  const input=fs.readFileSync(file)
  const cfg=JSON.parse(input), dir=path.dirname(file)
  checkBindings(cfg)
  function read(name) {
    check(str(name),'Missing rig input')
    return fs.readFileSync(path.resolve(dir,name))
  }
  const bytes=read(cfg.motion), clip=motion3(JSON.parse(bytes))
  const start=cfg.startFrame??0
  fps=fps??clip.fps
  length=length??cfg.frames??(Math.ceil(clip.duration*fps-1e-7)-start)
  check(Number.isInteger(fps) && fps>0 && fps<=240 && Number.isInteger(start) && start>=0 &&
    (cfg.frames===undefined||cfg.frames===length) && Number.isInteger(length) && length>0 && (start+length-1)/fps<clip.duration,
    'Verify rig startFrame, duration and FPS')
  check(cfg.key===undefined||cfg.key==='green','Only key:"green" or a transparent PNG is supported')
  const openBytes=read(cfg.image), closedBytes=cfg.closed?read(cfg.closed):null
  const img=await loadImage(openBytes), crop=cfg.crop??[0,0,img.width,img.height]
  check(!cfg.matteSource||cfg.key==='green','Use matteSource with key:"green"')
  const matteBytes=cfg.matteSource?read(cfg.matteSource):null
  const base=sheet(img,crop,cfg.key,matteBytes?await loadImage(matteBytes):null)
  check(base.data.some((v,i)=>i%4===3&&v>32),'Base crop is empty')
  const {width:w,height:h}=base
  const closed=closedBytes?sheet(await loadImage(closedBytes),cfg.closedCrop??crop,cfg.key):null
  check(!closed || closed.width===w&&closed.height===h,'Register the closed cel to the base size')
  check(cfg.halfCrop===undefined||cfg.half,'halfCrop needs half')
  const halfBytes=cfg.half===undefined?null:read(cfg.half)
  const half=halfBytes?sheet(await loadImage(halfBytes),cfg.halfCrop??crop,cfg.key):null
  check(!half || (closed && half.width===w && half.height===h && Array.isArray(cfg.eyes) &&
    cfg.eyes.some(e=>e?.param)), 'Register a half lid with a closed cel and a lid parameter at base size')
  const fixed=new Uint8ClampedArray(base.data)
  const owned=new Uint8Array(w*h)
  const layers=[], seen=new Set(), boxes=[]
  const meta={motionSha256:sha(bytes),rigSha256:sha(input),imageSha256:sha(openBytes),
    matteSha256:matteBytes?sha(matteBytes):null,closedSha256:closedBytes?sha(closedBytes):null, startFrame:start,bindings:Object.create(null)}
  if(halfBytes)meta.halfSha256=sha(halfBytes)
  for(const [kind,items] of [['eye',cfg.eyes??[]],['strand',cfg.strands??[]],['hem',cfg.hems??[]]]) {
    check(Array.isArray(items),'Expected an array for '+kind)
    for(const item of items) {
      const id=item.id
      check(str(id) && !seen.has(id) && !Object.hasOwn(Object.prototype,id),'Bad or duplicate part id: '+id)
      check(!oral(id),'Do not bind a mouth / lip-sync controller: '+id)
      seen.add(id)
      const channels=new Set()
      const get=name=>{
        check(clip.tracks.has(name),'No motion3 parameter '+name+' for '+id)
        channels.add(name)
        return clip.tracks.get(name)
      }
      const draw=kind==='eye'?bindEye(item,base,closed,get,half):bindStrand(item,base,fixed,owned,get,kind)
      if(kind==='eye'){
        const [x,y,b,d]=item.box
        check(!boxes.some(([u,v,g,h])=>x<u+g&&u<x+b&&y<v+h&&v<y+d),'Eye boxes overlap')
        boxes.push(item.box)
      }
      layers.push({draw,id,pin:kind==='eye'?null:item.root})
      meta.bindings[id]={kind,params:[...channels]}
    }
  }
  check(layers.length,'Bind at least one PNG part')
  for(const {box:[x,y,b,d]} of cfg.eyes??[])
    for(let j=y;j<y+d;j++)for(let i=x;i<x+b;i++)
      check(!owned[j*w+i],'Hair or hem overlaps the eye box. Isolate a free tip.')
  const ctx=pixels(w,h)
  const row=ctx.createImageData(w,h)
  const add=(object,key,val)=>{(object[key]??=[]).push(val)}
  const eyes=(cfg.eyes??[]).filter(e=>e.gaze)
  for(const {gaze:b} of eyes.slice(1)){
    const a=eyes[0].gaze
    check(a.x===b.x && a.y===b.y && a.travel.every((v,k)=>Math.sign(v)===Math.sign(b.travel[k]))
      && Math.cos(((a.roll??0)-(b.roll??0))*Math.PI/180)>0,
      'Pair both eyes to the same target and travel direction. Shorten the far eye, never mirror it.')
  }
  // Compare the actor before staging. It may move with the camera. Its lip
  // line may not change even if a custom local effect ran AFTER rig.frame().
  const mouth=cfg.mouthBox===undefined?null:region(cfg.mouthBox,w,h)
  let expected
  if(mouth){
    const [x,y,b,d]=mouth
    check(b>=3&&d>=2&&!boxes.some(([u,v,g,l])=>x<u+g&&u<x+b&&y<v+l&&v<y+d),
      'Mark the whole mouth separately from the eyes with mouthBox')
    for(let j=y;j<y+d;j++)for(let i=x;i<x+b;i++)
      check(!owned[j*w+i],'Strand or hem matte covers the mouth. Separate the layer.')
    ctx.putImageData(base,0,0)
    const raw=ctx.getImageData(...mouth).data
    let lo=255,hi=0
    for(let i=0;i<raw.length;i+=4)if(raw[i+3]>180){
      const luma=.3*raw[i]+.6*raw[i+1]+.1*raw[i+2]
      lo=Math.min(lo,luma);hi=Math.max(hi,luma)
    }
    check(hi-lo>=8,'Empty mouthBox. Include the lip line and its corners.')
    expected=sha(raw)
  }
  // A shoulder or hair root can move with the actor, but it must not be
  // deformed by a neighbouring local pass. Rectangles are actor-local.
  const guards=[]
  if(cfg.protect!==undefined){
    check(cfg.protect&&typeof cfg.protect==='object'&&!Array.isArray(cfg.protect)&&Object.keys(cfg.protect).length,
      'protect needs named stationary rectangles in crop coordinates')
    ctx.putImageData(base,0,0)
    for(const [name,rect] of Object.entries(cfg.protect)){
      check(str(name)&&!Object.hasOwn(Object.prototype,name),'Invalid protected region name')
      const [x,y,b,d]=region(rect,w,h)
      for(let j=y;j<y+d;j++)for(let i=x;i<x+b;i++)
        check(!owned[j*w+i],'Moving matte overlaps protected region '+name+'. Trace the free silhouette separately.')
      const raw=ctx.getImageData(...rect).data
      check(raw.some((v,i)=>i%4===3&&v>32),'Empty protected region '+name)
      guards.push({name,rect,digest:sha(raw)})
    }
  }
  const verifyLocks=canvas=>{
    if(mouth)check(canvas.width===w&&canvas.height===h&&
      sha(canvas.getContext('2d').getImageData(...mouth).data)===expected,
      'Mouth pixels changed. Remove lip, jaw or overlapping deformation before staging.')
    for(const guard of guards)check(canvas.width===w&&canvas.height===h&&
      sha(canvas.getContext('2d').getImageData(...guard.rect).data)===guard.digest,
      'Protected region changed: '+guard.name+'. Isolate hair or remove the overlapping actor-local pass.')
  }
  // Seal the ENTIRE local output, including unmarked regions and alpha. Draw
  // independent parts on the stage, never onto the actor returned by frame().
  let seal
  const pixelsHash=canvas=>sha(canvas.data())
  // Call once just before staging. Matrix maps crop pixels to
  // output pixels, in Canvas 2D order. Null is reserved for invisible frames.
  function observe(canvas,trace,matrix){
    verifyLocks(canvas)
    check(seal && canvas.width===w && canvas.height===h && pixelsHash(canvas)===seal.digest,
      'Actor pixels changed outside registered bindings. 禁止在整张人物原画上做局部拉伸。独立部位请作为 part 分层合成。')
    if(!trace)return
    check(seal.trace===trace && seal.frame===trace.pngFrames?.at(-1) &&
      (trace.pngIntegrity?.length??0)+1===trace.pngFrames.length,'Observe exactly once after each rig.frame')
    check(matrix===null || point(matrix,6)&&Math.abs(matrix[0]*matrix[3]-matrix[1]*matrix[2])>1e-9,
      'Provide the actor-to-screen matrix [a,b,c,d,e,f]')
    ;(trace.pngIntegrity??=[]).push([seal.frame,seal.digest])
    const face=trace.pngFace??={mouthSha256:expected??null,projection:[]}
    if(guards.length&&!face.protectedSha256)
      face.protectedSha256=Object.fromEntries(guards.map(g=>[g.name,g.digest]))
    check(face.projection.length+1===trace.pngFrames?.length,'Observe exactly once after each rig.frame')
    face.projection.push(matrix?.slice()??null)
  }
  function frame(f,{freeze=[],trace=null}={}) {
    check(Number.isInteger(f)&&f>=0&&f<length,'Frame outside PNG rig')
    row.data.set(fixed)
    if(trace){
      check(freeze.length===0,'Collect motion only on the normal render')
      check(!trace.pngRig || trace.pngRig.rigSha256===meta.rigSha256,'Use one rig per actor trace')
      trace.pngRig=meta
      ;(trace.pngFrames??=[]).push(f)
    }
    for(const item of layers) {
      const value=item.draw((start+f)/fps,row.data,freeze.includes(item.id),trace?
        (n,gaze,openness)=>{
          add(trace.pngActivity??=Object.create(null),item.id,n)
          if(gaze)add(trace.pngGaze??=Object.create(null),item.id,gaze)
          if(openness!=null)add(trace.pngLids??=Object.create(null),item.id,openness)
        }:null)
      if(trace) {
        add(trace.parts??=Object.create(null),item.id,value.map(x=>+x.toFixed(5)))
        if(item.pin)add(trace.pins??=Object.create(null),item.id,[...item.pin,0])
      }
    }
    ctx.putImageData(row,0,0)
    verifyLocks(ctx.canvas)
    seal={frame:f,trace,digest:pixelsHash(ctx.canvas)}
    return ctx.canvas
  }
  return {frame,observe,parts:[...seen],width:w,height:h,fps,length,meta}
}

module.exports={motion3,openRig}
if(require.main===module) {
  const [file,out,...more]=process.argv.slice(2)
  void (async()=>{
    check(file&&out&&!more.length,'node scripts/png-rig.cjs actor.json NEW_DIRECTORY')
    const rig=await openRig(file)
    fs.mkdirSync(out)
    const trace={}
    for(let f=0;f<rig.length;f++){
      const frame=rig.frame(f,{trace})
      rig.observe(frame,trace,[1,0,0,1,0,0])
      fs.writeFileSync(path.join(out,String(f).padStart(6,'0')+'.png'),frame.toBuffer('image/png'),{flag:'wx'})
    }
    fs.writeFileSync(path.join(out,'layers.json'),JSON.stringify({fps:rig.fps,length:rig.length,...trace}),{flag:'wx'})
    console.log('PNG frames:',rig.length,'Parts:',rig.parts.join(', '))
  })().catch(e=>{console.error(e.message);process.exitCode=1})
}
