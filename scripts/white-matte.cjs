'use strict'
// For user-supplied inked cels on a *flat white* page. Operate in original
// drawing coordinates, before resampling. Never re-key an existing alpha.
const clamp=v=>Math.min(1,Math.max(0,v))
function whiteMatte({width:w,height:h,data:p},keep=null,clean=null,gaps=[]) {
  const n=w*h
  if(!(w>=3&&h>=3&&p?.length===4*n)||
     [keep,clean].some(m=>m&&m.length!==p.length))throw Error('Use registered full-size RGBA buffers')
  const out=new Uint8ClampedArray(p)
  const bg=new Uint8Array(n),distance=new Uint8Array(n).fill(32),q=new Int32Array(n)
  let nearBorder=0,ink=0
  for(let j=0;j<n;j++){
    const i=4*j,lo=Math.min(p[i],p[i+1],p[i+2]),hi=Math.max(p[i],p[i+1],p[i+2])
    if(p[i+3]!==255)throw Error('Use supplied transparency. Do not key a cutout twice.')
    if(lo<168)ink++
    if(keep?.[i+3])continue
    if(lo>=244&&hi-lo<=8)bg[j]=1
  }
  // A manually inspected point can disambiguate a genuine gap e.g. a
  // narrow pocket of sky under the chin, smaller than our safe default.
  if(!Array.isArray(gaps))throw Error('Use [x,y] points in white gaps')
  const seeds=new Set(gaps.map(pt=>{
    if(!Array.isArray(pt)||pt.length!==2||!pt.every(Number.isInteger)||
       pt[0]<0||pt[0]>=w||pt[1]<0||pt[1]>=h||bg[pt[1]*w+pt[0]]!==1)
      throw Error('Gap seed is not on unprotected paper at '+String(pt))
    return pt[1]*w+pt[0]
  }))
  // Ignore isolated paper-coloured flecks and pinholes. Require genuine
  // neutral cores; connected pockets between locks can be enclosed.
  for(let j=0;j<n;j++){
    if(bg[j]!==1)continue
    let a=0,b=1,border=0,cores=0,deep=false,forced=false
    q[0]=j; bg[j]=2
    const visit=t=>{if(bg[t]===1){bg[t]=2;q[b++]=t}}
    while(a<b){
      const t=q[a++],x=t%w,y=(t/w)|0,i=4*t
      if(seeds.size&&seeds.has(t))forced=true
      if(x<3||x>=w-3||y<3||y>=h-3)border++
      if(Math.min(p[i],p[i+1],p[i+2])>=250)cores++
      if(!deep&&x>=2&&x+2<w&&y>=2&&y+2<h){
        deep=true
        for(let u=-2;u<=2&&deep;u++)for(let v=-2;v<=2;v++)if(!bg[t+w*v+u]){deep=false;break}
      }
      if(x)visit(t-1)
      if(x+1<w)visit(t+1)
      if(y)visit(t-w)
      if(y+1<h)visit(t+w)
    }
    if(!forced&&(b<(border?5:80)||cores<Math.max(2,b*.26)||(!border&&!deep)))continue
    nearBorder+=border
    for(let k=0;k<b;k++)distance[q[k]]=0
  }
  if(!ink||nearBorder<Math.max(3,Math.min(w,h)*.03))throw Error('No flat white backing with visible ink. Check the source plate and key.')
  // Chamfer distance from certain paper. Stop at strong ink, including the
  // red rim around skin. Cream hair highlights behind it remain solid.
  for(let step of [1,-1]){
    for(let j=step===1?0:n-1;j>=0&&j<n;j+=step){
      const i=j*4,x=j%w
      if(!distance[j]||keep?.[i+3])continue
      const lo=Math.min(p[i],p[i+1],p[i+2]),hi=Math.max(p[i],p[i+1],p[i+2])
      if(lo<36||(lo<92&&hi<210&&p[i]===hi&&hi-lo>52))continue
      const left=step===1?x>0:x<w-1,right=step===1?x<w-1:x>0
      const up=j-w*step
      distance[j]=Math.min(distance[j],(distance[up]??32)+3,
        left?distance[j-step]+3:32,left?(distance[up-step]??32)+4:32,
        right?(distance[up+step]??32)+4:32)
    }
  }
  for(let j=0;j<n;j++){
    const i=4*j,d=distance[j]
    if(keep?.[i+3])continue
    if(!d){out.fill(0,i,i+4);continue}
    if(d>9){
      if(clean)for(let k=0;k<3;k++)out[i+k]=.28*p[i+k]+.72*clean[i+k]
      continue
    }
    const r=p[i],g=p[i+1],b=p[i+2],lo=Math.min(r,g,b)
    const cream=r>230&&r>=g&&g-b>=6&&r-b>=12
    const pigment=254-lo
    // The white contribution makes fine red/teal ink look pink/grey.
    // Estimate its coverage and unmix once, writing *straight* RGB.
    const core=clamp((pigment-5)/202)
    const amount=cream?clamp((6-d)/3)*.36:clamp((9-d)/4)
    const a=clamp(1-(1-core)*amount)
    out[i+3]=Math.round(255*a)
    if(!out[i+3]){out.fill(0,i,i+3);continue}
    for(let k=0;k<3;k++)out[i+k]=254-(254-p[i+k])/Math.max(pigment/254,a,.001)
  }
  return out
}
module.exports={whiteMatte}
