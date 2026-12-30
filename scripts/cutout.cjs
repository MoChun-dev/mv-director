// Read actual plates or audit the exact registered actor crops. White and
// black are opt-in rescue modes for existing art, never automatic luma keys.
'use strict'
const fs=require('node:fs'), path=require('node:path')
const {createHash}=require('node:crypto')
const {createCanvas,loadImage}=require('@napi-rs/canvas')
const {expectBacking,inspectBacking,greenMatte}=require('./backing.cjs')
const {whiteMatte}=require('./white-matte.cjs')
const {rimMatte}=require('./rim-matte.cjs')
const check=(ok,msg)=>{if(!ok)throw Error(msg)}
const context=(w,h)=>createCanvas(w,h).getContext('2d')

function inspectAlpha({width:w,height:h,data:p}) {
  let holes=0,spots=0,white=0,green=0,edge=0,solid=0
  const offsets=[-1,1,-w-1,-w,-w+1,w-1,w,w+1]
  for(let y=1;y<h-1;y++)for(let x=1;x<w-1;x++){
    const i=4*(y*w+x),a=p[i+3]
    let dense=0,clear=0,ink=false
    if(a>=220)solid++
    for(const d of offsets){
      const j=i+4*d
      dense+=p[j+3]>=220
      clear+=p[j+3]<=16
      if(p[j+3]>=100&&Math.min(p[j],p[j+1],p[j+2])<154)ink=true
    }
    // A single clear hole surrounded on 7/8 sides, or the reverse. Don't
    // count normal antialiasing on a continuous curve as missing pixels.
    if(a<128&&dense>=7)holes++
    if(a>=192&&clear>=7)spots++
    if(a>210&&clear){
      edge++
      const r=p[i],g=p[i+1],b=p[i+2]
      const lo=Math.min(r,g,b)
      if(ink&&lo>216&&Math.max(r,g,b)-lo<=20)white++
      if(g>166&&g-Math.max(r,b)>78)green++
    }
  }
  // Isolated pixels can be deliberate dust. Block a dense cluster of damage
  // on a character plate, flag coloured/white rims for visual review only.
  const damaged=holes>=Math.max(32,.0006*solid)||spots>=Math.max(48,.001*solid)
  const checkRim=white>=Math.max(24,.07*edge)||green>=Math.max(12,.04*edge)
  return {holes,spots,edge,white,green,solid,damaged,checkRim}
}
function checkOutput(data){
  expectBacking(data,'transparent')
  const report=inspectAlpha(data)
  check(!report.damaged,'人物层出现密集针孔或孤立像素。检查发束、高光与手指，回未锐化原图重做遮罩')
  return report
}
function slice(image,crop=[0,0,image.width,image.height]){
  check(Array.isArray(crop)&&crop.length===4&&crop.every(Number.isInteger),'Use integer [x,y,w,h] crop')
  const [x,y,w,h]=crop
  check(x>=0&&y>=0&&w>=2&&h>=2&&x+w<=image.width&&y+h<=image.height,'Invalid cutout crop')
  const c=context(w,h)
  c.drawImage(image,x,y,w,h,0,0,w,h)
  return c.getImageData(0,0,w,h)
}
function holdout(w,h,polys){
  if(!polys)return null
  check(Array.isArray(polys),'keep must be a list of polygons')
  const c=context(w,h)
  for(const poly of polys){
    check(Array.isArray(poly)&&poly.length>=3&&poly.every(p=>Array.isArray(p)&&p.length===2&&
          p.every(Number.isFinite)&&p[0]>=0&&p[0]<=w&&p[1]>=0&&p[1]<=h),'Invalid holdout polygon')
    c.beginPath()
    for(const [u,v] of poly)c.lineTo(u,v)
    c.closePath();c.fill()
  }
  return c.getImageData(0,0,w,h).data
}
function prepare(source,{mode,keep,gaps}={},clean=null){
  const kind=mode??inspectBacking(source).type
  check(mode||['transparent','green'].includes(kind),
        '只自动接受真透明和纯绿。已有白纸或黑底轮廓光素材需明确 mode、检查保护区，或另补透明层')
  const input=expectBacking(source,kind)
  if(gaps)check(kind==='white','Gap seeds apply only to existing white paper')
  if(keep)check(kind!=='transparent','Never key an alpha layer twice')
  if(clean)check((kind==='white'||kind==='green')&&clean.width===source.width&&clean.height===source.height,
                 'Use a same-size cleaned interior only for white or green')
  const mask=holdout(source.width,source.height,keep)
  const output=kind==='transparent'?source.data:kind==='green'?greenMatte(source,clean?.data,mask):
       kind==='white'?whiteMatte(source,mask,clean?.data,gaps):rimMatte(source,mask)
  const pixels={width:source.width,height:source.height,data:output}
  return {input,output,review:checkOutput(pixels)}
}

async function reviewShots({base,shots}){
  const plates=[],cache=new Map()
  for(const [idx,s] of shots.entries()){
    if(!s.pngRig&&!s.actorBacking&&!s.characterIds?.length&&!s.expression&&!s.layers?.some(l=>l.role==='actor'))continue
    const subject=s.actorBacking
    if(subject!==undefined)check(['scene','green','transparent'].includes(subject),'Unknown actorBacking')
    const list=[]
    if(s.pngRig){
      const rig=path.resolve(base,s.pngRig)
      if(fs.existsSync(rig))list.push([path.dirname(rig),JSON.parse(fs.readFileSync(rig,'utf8'))])
    }else{
      for(const layer of s.layers??[])if(layer.role==='actor'&&layer.image)list.push([base,layer])
      if(!list.length&&(s.image||typeof s.source==='string'))list.push([base,{image:s.image||s.source,crop:s.crop}])
    }
    for(const [root,cfg] of list){
      if(typeof cfg.image!=='string'||!cfg.image.toLowerCase().endsWith('.png'))continue
      const file=path.resolve(root,cfg.image),raw=cfg.matteSource&&path.resolve(root,cfg.matteSource)
      if(!fs.existsSync(file)){
        if(subject==='transparent'||subject==='green')plates.push({shot:idx+1,type:'missing',mismatch:true})
        continue
      }
      const key=JSON.stringify([file,raw,cfg.crop,cfg.key,subject,Boolean(s.pngRig)])
      if(!cache.has(key)){
        const clean=slice(await loadImage(file),cfg.crop)
        const source=raw?slice(await loadImage(raw),cfg.crop):clean
        const input=inspectBacking(source)
        const result={type:input.type}
        if(cfg.key==='green'){
          if(input.type!=='green')result.mismatch=true
          else result.review=inspectAlpha({width:source.width,height:source.height,
            data:greenMatte(source,raw?clean.data:null)})
        }else if(input.type==='transparent')result.review=inspectAlpha(source)
        else if(subject==='transparent'||subject==='green'||(s.pngRig&&input.type==='green'))
          result.mismatch=true
        cache.set(key,result)
      }
      plates.push({shot:idx+1,...cache.get(key)})
    }
  }
  return plates
}

async function cli(){
  const [file,out,options]=process.argv.slice(2)
  if(file==='--audit')return reviewShots(JSON.parse(fs.readFileSync(0,'utf8')))
  check(file&&out&&!fs.existsSync(out),'Use cutout.cjs SOURCE.png NEW_FOLDER [settings.json]')
  const opts=options?JSON.parse(fs.readFileSync(options,'utf8')):{}
  const bytes=fs.readFileSync(file)
  const source=slice(await loadImage(bytes),opts.crop)
  const clean=opts.clean?slice(await loadImage(fs.readFileSync(path.resolve(path.dirname(options),opts.clean))),opts.crop):null
  const {input,output,review}=prepare(source,opts,clean)
  const {width:w,height:h}=source
  const c=context(w,h)
  source.data.set(output);c.putImageData(source,0,0)
  const bg=['#101b2b','#fffaf1','#db183e']
  const comparison=context(w*3,h)
  for(const [i,color] of bg.entries()){
    comparison.fillStyle=color;comparison.fillRect(i*w,0,w,h)
    comparison.drawImage(c.canvas,i*w,0)
  }
  const report={sourceSha256:createHash('sha256').update(bytes).digest('hex'),width:w,height:h,input,
                review,backgrounds:bg,settings:opts}
  fs.mkdirSync(out)
  fs.writeFileSync(path.join(out,'actor.png'),input.type==='transparent'&&!opts.crop&&bytes.subarray(0,8)
    .toString('hex')==='89504e470d0a1a0a'?bytes:c.canvas.toBuffer('image/png'))
  fs.writeFileSync(path.join(out,'contrast.png'),comparison.canvas.toBuffer('image/png'))
  fs.writeFileSync(path.join(out,'report.json'),JSON.stringify(report,null,2))
  return report
}
if(require.main===module)cli().then(x=>console.log(JSON.stringify(x))).catch(e=>{
  console.error(e.message);process.exitCode=1
})
module.exports={prepare,inspectAlpha,checkOutput,reviewShots}
