// Registration overlay for the operator. The rig never reads this guide as art.
const fs=require('node:fs')
const path=require('node:path')
const {createCanvas,loadImage}=require('@napi-rs/canvas')

async function guide(file,out){
  const cfg=JSON.parse(fs.readFileSync(file))
  const img=await loadImage(fs.readFileSync(path.resolve(path.dirname(file),cfg.image)))
  const [ox,oy,w,h]=cfg.crop??[0,0,img.width,img.height]
  if(![ox,oy,w,h].every(Number.isInteger)||ox<0||oy<0||w<1||h<1||ox+w>img.width||oy+h>img.height)
    throw Error('Invalid crop')
  const border=30, scale=Math.min(3,Math.max(1,Math.round(1080/Math.max(w,h))))
  const canvas=createCanvas(w*scale+border,h*scale+border),c=canvas.getContext('2d')
  c.fillStyle='#151c2b';c.fillRect(0,0,canvas.width,canvas.height)
  c.translate(border,border)
  c.scale(scale,scale);c.drawImage(img,ox,oy,w,h,0,0,w,h)
  const step=Math.max(10,Math.round(Math.max(w,h)/110)*10)
  c.font=(12/scale)+'px sans-serif'
  c.fillStyle='#d4eaff';c.lineWidth=1/scale;c.strokeStyle='#e0efff66'
  for(let x=0;x<w;x+=step){
    c.fillText(String(x),x,-8/scale);c.beginPath();c.moveTo(x,0);c.lineTo(x,h);c.stroke()
  }
  for(let y=0;y<h;y+=step){
    c.fillText(String(y),-29/scale,y+6/scale);c.beginPath();c.moveTo(0,y);c.lineTo(w,y);c.stroke()
  }
  const line=pts=>{c.beginPath();for(const [x,y] of pts)c.lineTo(x,y);c.closePath();c.stroke()}
  const mark=([x,y],color)=>{c.fillStyle=color;c.beginPath();c.arc(x,y,4/scale,0,Math.PI*2);c.fill()}
  c.lineWidth=2/scale
  if(cfg.mouthBox){c.strokeStyle='#ff546d';c.strokeRect(...cfg.mouthBox)}
  for(const [name,box] of Object.entries(cfg.protect??{})){
    c.strokeStyle='#9c5cff';c.strokeRect(...box)
    c.fillStyle='#5626a0';c.fillText(name,box[0]+2/scale,box[1]+13/scale)
  }
  for(const e of cfg.eyes??[]){
    c.strokeStyle='#fdc934';c.strokeRect(...e.box)
    if(e.lidMatte){c.strokeStyle='#f57bdd';line(e.lidMatte)}
    if(e.gaze){c.strokeStyle='#65eeff';line(e.gaze.aperture)}
    if(e.gaze?.iris){c.strokeStyle='#f79aff';line(e.gaze.iris)}
    if(e.gaze?.disc){
      const [x,y,rx,ry,tilt=0]=e.gaze.disc
      c.strokeStyle='#f79aff';c.beginPath();c.ellipse(x,y,rx,ry,tilt*Math.PI/180,0,2*Math.PI);c.stroke()
    }
    if(e.gaze?.sclera)mark(e.gaze.sclera,'#ffffff')
    for(const [x,y,z] of e.edge??[]){mark([x,y],'#29ccff');mark([x,z],'#ff5e81')}
  }
  for(const s of [...(cfg.strands??[]),...(cfg.hems??[])]){
    c.strokeStyle=cfg.hems?.includes(s)?'#70ee92':'#ffce48';line(s.matte)
    if(s.freeEdge){c.strokeStyle='#9de8a8';c.strokeRect(...s.freeEdge)}
    mark(s.root,'#30d8ff');mark(s.tip,'#ff5277')
  }
  fs.writeFileSync(out,canvas.toBuffer('image/png'),{flag:'wx'})
  console.log('Crop',w,h,'Coordinates in crop pixels, zero based')
}
const [file,out]=process.argv.slice(2)
if(!file||!out)throw Error('node scripts/rig-guide.cjs rig.json GUIDE.png')
guide(file,out).catch(e=>{console.error(e.message);process.exitCode=1})
