// Inspect the rig at source resolution before committing to a full composite.
// Show the unmodified lip line without revealing the planned mouth label.
const fs=require('node:fs'), path=require('node:path')
const {createCanvas}=require('@napi-rs/canvas')
const {motion3,openRig}=require('./png-rig.cjs')
const read=p=>JSON.parse(fs.readFileSync(p,'utf8'))
const check=(ok,msg)=>{if(!ok)throw Error(msg)}
const rows=16, W=1472,H=162,top=65

function strongest(actor,cfg,file) {
  const {tracks}=motion3(read(path.resolve(path.dirname(file),cfg.motion)))
  let peak=-1, frame=0
  for(let i=0;i<actor.length;i++){
    const t=(i+(cfg.startFrame??0))/actor.fps
    let amount=0
    for(const e of cfg.eyes||[]){
      const lid=e.param?tracks.get(e.param)(t):1
      const g=e.gaze
      const x=g?.x?tracks.get(g.x)(t)*g.travel[0]:0
      const y=g?.y?tracks.get(g.y)(t)*g.travel[1]:0
      amount+=g?Math.hypot(x,y)*Math.max(0,lid):1-lid
    }
    if(amount>peak+1e-4){peak=amount;frame=i}
  }
  return frame
}
function crop(ctx,source,boxes,x,y,width) {
  if(!boxes.length)return
  const spans=[0,1].map(k=>{
    const start=Math.min(...boxes.map(r=>r[k]))
    const length=Math.max(...boxes.map(r=>r[k]+r[k+2]))-start
    return [start+length/2,length]
  })
  const [[cx,b],[cy,h]]=spans
  const zoom=Math.min(width/(b*1.12+8),115/(h*1.13+6))
  ctx.save()
  ctx.beginPath();ctx.rect(x,y,width,115);ctx.clip()
  ctx.fillStyle='#1e2c39';ctx.fillRect(x,y,width,115)
  ctx.drawImage(source,x+width/2-cx*zoom,y+57.5-cy*zoom,source.width*zoom,source.height*zoom)
  ctx.restore()
}
async function proof(planFile,out) {
  check(planFile&&out&&/\.png$/i.test(out),'node scripts/face-proof.cjs PLAN.json NEW.png')
  const plan=read(planFile),entries=[]
  for(const [i,s] of plan.shots.entries()){
    if(!s.pngRig)continue
    const file=path.resolve(path.dirname(planFile),s.pngRig),cfg=read(file)
    const next=plan.shots[i+1]
    const end=next?Math.round(next.at*plan.fps):Math.ceil(plan.duration*plan.fps-1e-9)
    const length=end-Math.round(s.at*plan.fps)
    if(cfg.eyes?.length||cfg.mouthBox)entries.push({n:i+1,file,cfg,
      length:Number.isFinite(length)?length:cfg.frames})
  }
  const pages=Array.from({length:Math.ceil(entries.length/rows)},(_,i)=>
    i?out.slice(0,-4)+'-'+(i+1)+'.png':out)
  for(const page of pages)check(!fs.existsSync(page),'Choose a new proof file: '+page)
  for(const [i,page] of pages.entries()){
    const batch=entries.slice(i*rows,(i+1)*rows)
    const cv=createCanvas(W,top+batch.length*H+15),c=cv.getContext('2d')
    const label=(txt,x,y,size,col='#dfe9f1')=>{
      c.font=size+'px "Hiragino Sans GB", sans-serif';c.fillStyle=col;c.fillText(txt,x,y)
    }
    c.fillStyle='#101a26';c.fillRect(0,0,W,cv.height)
    const cols=[86,460,834,1208]
    label('镜',24,40,17)
    ;['原画','眼部动作','切出前','原画唇形'].forEach((s,j)=>label(s,cols[j],40,21,'#8ce1d2'))
    for(const [r,{n,file,cfg,length}] of batch.entries()){
      const rig=await openRig(file,plan.fps,length)
      const boxes=(cfg.eyes??[]).map(e=>e.box)
      const fixed=cfg.protect?.focus
      if(!boxes.length&&fixed)boxes.push(fixed)
      const y=top+r*H
      c.fillStyle='#30404f';c.fillRect(20,y-6,W-40,1)
      label(String(n).padStart(2,'0'),24,y+76,22)
      const still=rig.frame(0,{freeze:rig.parts})
      if(cfg.mouthBox)crop(c,still,[cfg.mouthBox],cols[3],y+24,240)
      else label('—',cols[3]+100,y+82,24)
      if(!cfg.eyes?.length){
        if(fixed)crop(c,still,boxes,cols[0],y+24,359)
        label(fixed?'保持原画眼神':'未绑定眼部',cols[1],y+83,20,'#8ce1d2')
        if(fixed)crop(c,rig.frame(rig.length-1),boxes,cols[2],y+24,359)
        continue
      }
      crop(c,still,boxes,cols[0],y+24,359)
      for(const [j,f] of [[1,strongest(rig,cfg,file)],[2,rig.length-1]]){
        label('F'+f,cols[j],y+17,14,'#98b4ca')
        crop(c,rig.frame(f),boxes,cols[j],y+24,359)
      }
    }
    fs.writeFileSync(page,cv.toBuffer('image/png'),{flag:'wx'})
  }
  return pages
}
if(require.main===module)proof(...process.argv.slice(2)).then(pages=>console.log(JSON.stringify(pages)))
  .catch(e=>{console.error(e.message);process.exitCode=1})
