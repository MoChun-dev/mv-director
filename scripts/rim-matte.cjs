// Opt-in compositor for opaque black plates with cyan or coral rim light.
// Never key dark costumes by brightness alone. Use real alpha when available.
'use strict'
const clamp=x=>Math.max(0,Math.min(1,x))
function rimMatte({width:w,height:h,data:src},keep=null){
  const n=w*h
  if(!(w>1&&h>1&&src?.length===4*n))throw Error('Expected RGBA ImageData')
  if(keep&&keep.length!==n*4)throw Error('Holdout matte must match the plate.')
  const out=new Uint8ClampedArray(src), dist=new Uint8Array(n).fill(255), queue=new Int32Array(n)
  let head=0,tail=0,edge=0
  for(let j=0;j<n;j++){
    const i=j*4,m=Math.max(src[i],src[i+1],src[i+2])
    if(src[i+3]!==255)throw Error('Use the supplied alpha instead of keying an RGBA plate.')
    if(keep?.[i+3]){dist[j]=254;continue}
    if(m<=6&&src[i]<=3&&src[i+1]<=4){
      let samples=0
      if(m>1){
        const X=j%w,Y=Math.floor(j/w)
        for(let y=Math.max(0,Y-2);y<=Math.min(h-1,Y+2);y++)
          for(let x=Math.max(0,X-2);x<=Math.min(w-1,X+2);x++){
            const u=(y*w+x)*4
            if(src[u]<=3&&src[u+1]<=4&&src[u+2]<=5)samples++
          }
        if(samples<8)continue
      }
      dist[j]=0
      queue[tail++]=j
      if(j<w||j>=n-w||j%w===0||j%w===w-1)edge++
    }
  }
  if(!edge)throw Error('No black air at the border. Use a different matte or supply RGBA.')
  function visit(j,d){if(dist[j]===255){dist[j]=d;queue[tail++]=j}}
  while(head<tail){
    const j=queue[head++],i=4*j,r=src[i],g=src[i+1],b=src[i+2],m=Math.max(r,g,b)
    const cyan=g>=.63*b && b>.54*g && r<.64*Math.max(g,b)
    const warm=r>1.82*Math.max(g,b)
    const d=dist[j], glow=cyan||warm
    const air=glow?clamp((m-10)/205)*clamp((m-6)/48):clamp((m-8)/(r>g&&r>b?63:42))
    const weight=clamp((14-d)/3)*(glow?1:clamp((7-d)/3))
    const a=1-(1-air)*weight
    out[i+3]=Math.round(255*a)
    for(let k=0;k<3;k++)out[i+k]=a?Math.round(src[i+k]/Math.max(a,m/255)):0
    // The first lit contour is a barrier. A shadow on its far side stays solid.
    if(m>=(glow?134:31)||d>=14)continue
    if(j%w)visit(j-1,d+1)
    if(j%w<w-1)visit(j+1,d+1)
    if(j>=w)visit(j-w,d+1)
    if(j<n-w)visit(j+w,d+1)
  }
  // Suppress isolated soot at colour boundaries while retaining continuous strands.
  const alpha=new Uint8Array(n)
  for(let j=0;j<n;j++)alpha[j]=out[4*j+3]
  for(let y=1;y<h-1;y++)for(let x=1;x<w-1;x++){
    const j=y*w+x,i=4*j
    if(keep?.[i+3])continue
    let near=0
    for(let k=-w;k<=w;k+=w)near+=alpha[j+k-1]+alpha[j+k]+alpha[j+k+1]
    near-=alpha[j]
    if(near>7.4*255&&alpha[j]<170){for(let c=0;c<4;c++)out[i+c]=src[i+c]}
    if(near<1.45*255&&alpha[j]>10&&Math.max(src[i],src[i+1],src[i+2])<75)
      out[i+3]=Math.min(out[i+3],Math.floor(near/18))
  }
  return out
}
module.exports={rimMatte}
