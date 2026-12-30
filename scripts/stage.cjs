// World units are output pixels. A child is positioned at its parent's pivot.
// Cel changes are hard exposures. Interpolation belongs to articulated layers.
const { createCanvas } = require('@napi-rs/canvas')
const { createHash } = require('node:crypto')

const check = (ok, msg) => { if (!ok) throw Error(msg) }
const vector = (x, n) => Array.isArray(x) && x.length === n && x.every(Number.isFinite)
const deg = Math.PI / 180
const {cameraPath,project,recordCamera,recordMarks}=require('./camera-path.cjs')
const channels = ['x','y','scale','angle','opacity']
function keys(source, length, defaults, name) {
  const rows = source ?? []
  check(Array.isArray(rows), 'Expected keys for ' + name)
  let last = { ...defaults, frame: -1 }
  const frames = []
  for (const row of rows) {
    check(row && Number.isInteger(row.frame) && row.frame > last.frame && row.frame < length,
      'Keys outside shot or unordered: ' + name)
    check(Object.keys(row).every(k => channels.includes(k) || ['frame','ease'].includes(k)),
      'Unknown key attribute: ' + name)
    last = { ...last, ...row, ease: row.ease ?? 'smooth' }
    frames.push(last)
  }
  if (!frames.length || frames[0].frame > 0) frames.unshift({ ...defaults, frame: 0 })
  for (const k of frames) {
    check(channels.every(id => Number.isFinite(k[id])) && k.scale > 0 && k.opacity >= 0 && k.opacity <= 1 &&
      ['smooth','linear','step','in','out',undefined].includes(k.ease), 'Invalid transform at ' + name)
  }
  return f => {
    const i = frames.findLastIndex(k => k.frame <= f)
    const a = frames[i], b = frames[i+1]
    if (!b || a.frame === f || b.ease === 'step') return a
    const u = (f-a.frame)/(b.frame-a.frame)
    const t = b.ease === 'linear' ? u : b.ease === 'in' ? u*u : b.ease === 'out' ? 1-(1-u)**2 : u*u*(3-2*u)
    return Object.fromEntries(channels.map(k => [k, a[k]+(b[k]-a[k])*t]))
  }
}
function compose(parent, k) {
  const r = parent.angle*deg, c = Math.cos(r), s = Math.sin(r)
  return {
    x: parent.x+parent.scale*(k.x*c-k.y*s),
    y: parent.y+parent.scale*(k.x*s+k.y*c),
    angle: parent.angle+k.angle, scale: parent.scale*k.scale,
    opacity: parent.opacity*k.opacity,
  }
}
const identity = {x:0,y:0,angle:0,scale:1,opacity:1}
function clipMatte(c,matte,w,h,id) {
  check(Array.isArray(matte) && matte.length>=3 &&
    matte.every(p=>vector(p,2) && p[0]>=0 && p[0]<=w && p[1]>=0 && p[1]<=h),
    'Matte points must be inside the crop: '+id)
  c.beginPath()
  c.moveTo(...matte[0])
  for(const point of matte.slice(1)) c.lineTo(...point)
  c.closePath()
  c.clip()
}
function exposed(image, row, layer) {
  const crop = row.crop ?? layer.crop ?? [0,0,image.width,image.height]
  let pin = row.pin ?? layer.pin ?? [.5,.5]
  check(vector(crop,4) && crop.every(Number.isInteger) && vector(pin,2) && pin.every(t=>t>=0 && t<=1),
    'Crop is [x,y,w,h] pixels; pin is a fraction of that crop')
  const [x,y,w,h] = crop
  let width = row.width ?? layer.width ?? w, correction=0
  // Two landmarks measured inside the crop. Register with a similarity
  // transform only; eyelashes, iris and surrounding line weights stay intact.
  if (row.marks || layer.span !== undefined) {
    check(vector(row.marks,4) && layer.span>0 && Number.isFinite(layer.span),
      'Registration needs marks on every cel and a positive layer span')
    const [x0,y0,x1,y1] = row.marks
    const dx=x1-x0, dy=y1-y0
    check(Math.hypot(dx,dy)>1 && Math.min(x0,x1,y0,y1)>=0 && Math.max(x0,x1)<=w && Math.max(y0,y1)<=h,
      'Choose two distinct points inside the crop')
    pin=[x0/w,y0/h]
    width=w*layer.span/Math.hypot(dx,dy)
    correction=-Math.atan2(dy,dx)
  }
  check(x>=0 && y>=0 && w>0 && h>0 && x+w<=image.width && y+h<=image.height &&
    Number.isFinite(width) && width>0, 'Invalid crop or width: '+layer.id)
  let source = crop
  // A soft rectangular matte blends a replacement patch on a constant plate.
  // Keep all moving outlines inside the fully opaque core of the patch.
  const feather = row.feather ?? layer.feather ?? 0
  check(Number.isFinite(feather) && feather>=0 && feather<Math.min(w,h)/2, 'Invalid feather')
  // Use an artist-defined polygon to reveal only a lid, or to preserve
  // foreground hair and the original iris visible below that lid.
  const matte = row.matte ?? layer.matte
  if (feather || matte!==undefined) {
    const tile = createCanvas(w,h)
    const c = tile.getContext('2d')
    if (matte!==undefined) clipMatte(c,matte,w,h,layer.id)
    c.drawImage(image,...crop,0,0,w,h)
    c.globalCompositeOperation='destination-in'
    if (feather) for (const [dx,dy] of [[w,0],[0,h]]) {
      const g=c.createLinearGradient(0,0,dx,dy)
      const pad=feather/(dx+dy)
      g.addColorStop(0,'rgba(0,0,0,0)')
      g.addColorStop(pad,'#000')
      g.addColorStop(1-pad,'#000')
      g.addColorStop(1,'rgba(0,0,0,0)')
      c.fillStyle=g
      c.fillRect(0,0,w,h)
    }
    image=tile
    source=[0,0,w,h]
  }
  // Fingerprint the rendered crop, not the filename or pose label.
  const tiny = createCanvas(96,96)
  const ctx = tiny.getContext('2d')
  ctx.drawImage(image,...source,0,0,96,96)
  const pixels = tiny.data()
  const nonempty = pixels.some((v,i) => i%4 === 3 && v>8)
  const hash = nonempty ? createHash('sha256').update(pixels).digest('hex').slice(0,24) : null
  check(row.tipOffset===undefined || (layer.role==='part' && vector(row.tipOffset,2)),
    'Use [x,y] from the pinned origin for a baked part tip')
  let area=0, voids=0, anchored=false
  for(let i=3;i<pixels.length;i+=4){
    if(pixels[i]<16)voids++
    if(pixels[i]>64){
      area++
      // Tolerate a small amount of transparent padding at a joint.
      const j=i>>2
      if(Math.hypot(j%96+.5-pin[0]*96,Math.floor(j/96)+.5-pin[1]*96)<=6)anchored=true
    }
  }
  const free = area>4 && voids>96
  return { frame: row.frame, image, crop:source, pin, width, height:width*h/w, correction, hash, free, anchored,
    tipOffset:row.tipOffset }
}

// Reuse artist-supplied exposures and baked RGBA passes; never squash an eye
// or simulate a strand by warping a flattened body/face.
function exposures(layer,length) {
  if (!layer.blink) return layer.cels ?? [{frame:0}]
  const {open,half,closed,times} = layer.blink
  check(!layer.cels && [open,half,closed].every(k=>k && typeof k==='object' && !Array.isArray(k)) &&
        Array.isArray(times) && times.length, 'Blink requires open/half/closed cel objects and times')
  const rows = [{...open,frame:0}]
  for (const timeset of times) {
    check(vector(timeset,4), 'Blink needs four exposure frames')
    for (const [i,cel] of [half,closed,half,open].entries()) {
      const frame = timeset[i]
      check(Number.isInteger(frame) && frame>rows.at(-1).frame && frame<length,
        'Blink frames must increase within the shot')
      rows.push({...cel,frame})
    }
  }
  return rows
}
async function stage(shot, length, w, h, load, rig=null) {
  // Insert one live canvas into normal stage order. Planes, camera, overlays
  // and --solo follow the same path as other layers. No baked copy on top.
  let actor
  if (rig) {
    const placement=shot.rigPlacement??{}
    const allowed=['width','x','y','angle','opacity','scale','pin','subject','order','depth','keys','landmarks']
    check(typeof placement==='object' && !Array.isArray(placement) && Object.keys(placement).every(k=>allowed.includes(k)),
      'Use placement keys only in rigPlacement')
    actor={...placement,id:'pngActor',role:'actor'}
    const layers=[...(shot.layers??[])]
    const child=layers.findIndex(l=>l.parent==='pngActor')
    layers.splice(child<0?layers.length:child,0,actor)
    check(!layers.some(l=>rig.parts.includes(l.id)),'PNG part ids must differ from layer ids')
    shot={...shot,layers}
  }
  check(!(shot.cameraMove && shot.fx?.some(k=>k==='push'||k==='hit')), 'Do not stack push/hit with cameraMove')
  if (!shot.layers && !shot.travel && !shot.cameraMove) return null
  check(Array.isArray(shot.layers) && shot.layers.length && !shot.image,
    'Use layers instead of a baked shot.image when staging')
  const map = new Map(), items = []
  check(!(shot.cameraMove && shot.travel),'Choose cameraMove or travel, not both')
  const travel = shot.cameraMove ? cameraPath(shot.cameraMove,length,w,h) : keys(shot.travel,length,identity,'travel')
  for (const layer of shot.layers) {
    check(layer && typeof layer.id==='string' && layer.id.trim() && !map.has(layer.id),
      'Layer ids must be unique')
    if (layer.subject !== undefined)
      check(typeof layer.subject === 'string' && layer.subject.trim() && !items.some(l=>l.subject===layer.subject),
        'Use a unique subject name for each tracked screen pivot')
    check(layer.sway === undefined, 'Use bake-sway.py before rendering: '+layer.id)
    const role = layer.role ?? 'plane'
    check(['actor','plane','part','overlay'].includes(role), 'Invalid layer role')
    const d = layer.depth ?? 1
    check(Number.isFinite(d) && d>=0, 'Depth must be nonnegative')
    const parent = map.get(layer.parent)
    check(layer.parent===undefined || (parent && role==='part' && ['actor','part'].includes(parent.role)),
      'Parent must precede its child and be an actor or part')
    check(role!=='part' || parent, 'A part needs an actor or part parent')
    const sample = keys(layer.keys, length, {
      x:layer.x??(parent ? 0 : w/2), y:layer.y??(parent ? 0 : h/2),
      angle:layer.angle??0, scale:layer.scale??1, opacity:layer.opacity??1,
    },layer.id)
    const cels = exposures(layer,length)
    check(Array.isArray(cels) && cels[0]?.frame===0, 'First cel must be at frame 0: '+layer.id)
    const art = []
    for (const cel of cels) {
      check(Number.isInteger(cel.frame) && cel.frame>(art.at(-1)?.frame??-1) && cel.frame<length,
        'Invalid exposure frame: '+layer.id)
      if(layer===actor){
        art.push(exposed(rig.frame(0),cel,layer))
        continue
      }
      const source = cel.image ?? layer.image
      check(typeof source==='string' && source, 'Missing layer image: '+layer.id)
      art.push(exposed(await load(source),cel,layer))
    }
    check(art.every(cel=>!!cel.tipOffset===!!art[0].tipOffset),'Report the same marker on every exposure')
    if (layer.blink) {
      const phases = art.slice(0,3).map(l=>l.hash)
      check(!phases.includes(null) && new Set(phases).size===3,
        'Blink needs three distinct visible drawings: '+layer.id)
    }
    const moves=Boolean(layer.keys?.length||layer.cels?.length>1||layer.blink)
    art.forEach((cel,i)=>{cel.landmarks=cels[i].landmarks??layer.landmarks})
    const item = {cover:layer.cover===true,rig:layer===actor?rig:null, id:layer.id, subject:layer.subject, role, d, parent, sample, art, moves, order:layer.order??items.length}
    check(Number.isFinite(item.order),'Invalid draw order')
    items.push(item)
    map.set(item.id,item)
  }
  const paint = [...items].sort((a,b)=>a.order-b.order)
  const actors = items.filter(l=>l.role==='actor')
  const tracked = shot.motionParts ?? shot.performance?.lead ?? []
  return function draw(c,f,{solo=false,trace=null,freeze=[],freezePNG=false}={}) {
    const cam = solo ? identity : travel(f)
    if (shot.cameraMove && !solo) recordCamera(trace,cam)
    if (rig) rig.frame(f,{freeze:freezePNG?rig.parts:freeze,trace})
    const samples = new Map()
    for (const layer of items) {
      const {role,d,parent,sample,art} = layer
      const exposure = freeze.includes(layer.id) ? 0 : f
      const k = sample(solo && role==='actor' ? 0 : exposure)
      const root = samples.get(parent)
      const view=shot.cameraMove ? project(cam,d) : {scale:cam.scale**d,x:cam.x*d,y:cam.y*d}
      const scale = view.scale
      const lens = {x:w/2-view.x, y:h/2-view.y, angle:cam.angle*d, scale, opacity:cam.opacity}
      const screen = root ? compose(root.screen,k) : compose(lens,{...k,x:k.x-w/2,y:k.y-h/2})
      const local = root ? compose(root.local,k) : identity
      const cel = art.findLast(k=>k.frame<=exposure)
      const {width,height,pin} = cel
      const theta = screen.angle*deg+cel.correction
      const cs=Math.cos(theta)*screen.scale, sn=Math.sin(theta)*screen.scale
      const corners = [[0,0],[1,0],[0,1],[1,1]].map(([u,v])=>{
        const x=width*(u-pin[0]), y=height*(v-pin[1])
        return [screen.x+x*cs-y*sn,screen.y+x*sn+y*cs]
      })
      if (layer.cover && !solo) {
        for (const [x,y] of [[0,0],[w,0],[0,h],[w,h]]) {
          const dx=x-screen.x,dy=y-screen.y, q=screen.scale**2
          const u=(dx*cs+dy*sn)/q+pin[0]*width, v=(dy*cs-dx*sn)/q+pin[1]*height
          check(u>=-1e-4 && u<=width+1e-4 && v>=-1e-4 && v<=height+1e-4,
            'Camera exposes edge of '+layer.id+' at frame '+f)
        }
      }
      const visible = screen.opacity>.01 && cel.hash &&
        corners.some(([x])=>x>=0) && corners.some(([x])=>x<w) &&
        corners.some(([,y])=>y>=0) && corners.some(([,y])=>y<h)
      samples.set(layer,{screen,local,cel,visible,scale: root?.scale??scale})
    }
    let placement=null
    for (const layer of paint) {
      if (solo && !['actor','part'].includes(layer.role)) continue
      const {screen:k,cel,visible} = samples.get(layer)
      if (!visible) continue
      c.save()
      c.translate(k.x-w/2,k.y-h/2)
      c.rotate(k.angle*deg+cel.correction)
      c.scale(k.scale,k.scale)
      c.globalAlpha *= k.opacity
      if(layer.role==='actor' && cel.landmarks && trace){
        const m=c.getTransform(), sx=cel.width/cel.crop[2], sy=cel.height/cel.crop[3]
        const x=cel.pin[0]*cel.width,y=cel.pin[1]*cel.height
        recordMarks(trace,layer.subject??shot.characterIds?.[0]??'?',cel.landmarks,
          [m.a*sx,m.b*sx,m.c*sy,m.d*sy,m.e-m.a*x-m.c*y,m.f-m.b*x-m.d*y],f,length)
      }
      if(layer.rig && trace){
        const m=c.getTransform(), s=cel.width/rig.width
        const x=cel.pin[0]*cel.width, y=cel.pin[1]*cel.height
        placement=[m.a*s,m.b*s,m.c*s,m.d*s,m.e-m.a*x-m.c*y,m.f-m.b*x-m.d*y]
      }
      c.drawImage(cel.image,...cel.crop,-cel.pin[0]*cel.width,-cel.pin[1]*cel.height,cel.width,cel.height)
      c.restore()
    }
    if (!trace) return
    const m = c.getTransform()
    const globalScale = Math.hypot(m.a,m.b)
    const record = (bucket,id,v) => {
      if (!Object.hasOwn(bucket,id)) Object.defineProperty(bucket,id,{value:[],enumerable:true})
      bucket[id].push(v)
    }
    trace.planes ??= Object.create(null)
    const primary = actors.find(l=>l.rig) ?? actors.find(l=>tracked.includes(l.id)) ?? actors[0]
    if (rig) (trace.pngVisible??=[]).push(Boolean(samples.get(primary).visible))
    if (rig) rig.observe(samples.get(primary).cel.image,trace,placement)
    if (primary) {
      const {screen,scale} = samples.get(primary)
      ;(trace.actorScale??=[]).push(screen.scale*globalScale)
      ;(trace.cameraScale??=[]).push(scale*globalScale)
    }
    for (const layer of items) {
      const {screen:k,local,cel,visible} = samples.get(layer)
      if (layer.subject !== undefined)
        record(trace.subjects??=Object.create(null),layer.subject,[m.e+m.a*(k.x-w/2)+m.c*(k.y-h/2),
          m.f+m.b*(k.x-w/2)+m.d*(k.y-h/2),visible?k.opacity:0])
      if (layer.role==='plane')
        record(trace.planes,layer.id,[m.e+m.a*(k.x-w/2)+m.c*(k.y-h/2),
          m.f+m.b*(k.x-w/2)+m.d*(k.y-h/2),k.scale*globalScale,k.angle+Math.atan2(m.b,m.a)/deg,
          visible?k.opacity:0])
      if (!(layer.role==='part' && layer.moves) &&
        (!tracked.includes(layer.id) || !['actor','part'].includes(layer.role))) continue
      // Baked chains rotate around a fixed origin. Measure the rendered tip,
      // expressed in actor space, while retaining the pin for attachment checks.
      let landmark=local
      if (cel.tipOffset) {
        record(trace.pins??=Object.create(null),layer.id,[local.x,local.y,local.angle])
        landmark=compose({...local,angle:local.angle+cel.correction/deg},
          {...identity,x:cel.tipOffset[0],y:cel.tipOffset[1]})
      }
      record(trace.parts??=Object.create(null),layer.id,[landmark.x,landmark.y,landmark.angle])
      record(trace.cels??=Object.create(null),layer.id,visible?cel.hash:null)
    }
  }
}
module.exports = {stage,keys,compose,exposures,exposed,clipMatte}
