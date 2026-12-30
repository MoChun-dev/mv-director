// Inspect the actual pixels first. Filenames, past projects and prompts
// are not evidence of the source backing. No keyed alpha is keyed twice.
'use strict'
const clamp=x=>Math.max(0,Math.min(1,x))
function inspectBacking({width:w,height:h,data:p}) {
  if(!(w>=2&&h>=2&&p?.length===w*h*4))throw Error('Expected RGBA data')
  let clear=0,solid=0,alpha=0,edge=0
  const counts={green:0,white:0,black:0}
  for(let j=0;j<w*h;j++){
    const i=4*j,r=p[i],g=p[i+1],b=p[i+2],a=p[i+3]
    if(a<255)alpha++
    if(a<16)clear++
    if(a>192)solid++
    const x=j%w
    if(x>=2&&x<w-2&&j>=w*2&&j<w*(h-2))continue
    edge++
    if(a<250)continue
    if(g>=185&&g-Math.max(r,b)>=145)counts.green++
    if(Math.min(r,g,b)>=240&&Math.max(r,g,b)-Math.min(r,g,b)<=12)counts.white++
    if(Math.max(r,g,b)<=10)counts.black++
  }
  const common=Object.keys(counts).sort((a,b)=>counts[b]-counts[a])[0]
  const type=clear>=Math.max(2,w*h*.001)&&solid?'transparent':alpha?'partial':
    counts[common]>=edge*.12?common:'other'
  return {type,clear,solid,alpha,edge,counts}
}
function expectBacking(data,kind){
  if(!['green','white','black','transparent'].includes(kind))throw Error('Unknown actor backing')
  const sample=inspectBacking(data)
  // A close crop can leave only a narrow wedge of paper at the border.
  // Explicit recovery still requires a neutral border strongly in favour
  // of the declared colour. Do not extend this exception to a green job.
  if(sample.type==='other'&&(kind==='white'||kind==='black')&&
      sample.counts[kind]>=sample.edge*.02&&sample.counts[kind]>4*sample.counts[kind==='white'?'black':'white'])
    return {...sample,type:kind,sparseBorder:true}
  if(sample.type!==kind)throw Error('人物层底色不符，指定 '+kind+'，实测 '+sample.type+'。核对原图及透明通道，勿重复抠图')
  return sample
}
function greenMatte(source,clean=null,keep=null) {
  const {width:w,height:h,data:q}=source
  expectBacking(source,'green')
  if((clean&&clean.length!==q.length)||(keep&&keep.length!==q.length))
    throw Error('Matte and clean image must be registered')
  const p=new Uint8ClampedArray(clean||q)
  if(clean) {
    const rim=new Uint8Array(w*h)
    for(let n=0;n<w*h;n++) {
      const i=4*n
      if(q[i+1]-Math.max(q[i],q[i+2])>45)rim[n]=5
    }
    for(const step of [1,-1]) {
      for(let n=step>0?0:w*h-1;n>=0&&n<w*h;n+=step) {
        const x=n%w
        const adj=step>0?x>0:x<w-1
        rim[n]=Math.max(rim[n],adj?rim[n-step]-1:0,(rim[n-step*w]||0)-1)
      }
    }
    for(let n=0;n<w*h;n++)if(rim[n])
      for(let j=0;j<4;j++)p[4*n+j]+=(q[4*n+j]-p[4*n+j])*Math.min(1,rim[n]/2)
  }
  for(let i=0;i<p.length;i+=4) {
    const excess=p[i+1]-Math.max(p[i],p[i+2])
    if(excess<25 || keep?.[i+3])continue
    const a=clamp((212-excess)/177)
    p[i+3]*=a
    if(a===0)continue
    const correction=Math.max(.57,a)
    p[i]/=correction; p[i+2]/=correction
    p[i+1]=Math.min((p[i+1]-245*(1-a))/a,Math.max(p[i],p[i+2])+16)
  }
  if(keep)for(let i=0;i<p.length;i+=4)if(keep[i+3])p.set(q.subarray(i,i+4),i)
  return p
}
module.exports={greenMatte,inspectBacking,expectBacking}
