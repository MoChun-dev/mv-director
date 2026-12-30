// Turn the iris under a fixed eyelid. The source is a cropped drawing, not a free-floating eye tile.
const check = (ok,msg)=>{if(!ok) throw Error(msg)}
const unit = x=>Math.max(-1,Math.min(1,x))
const radians = a=>a*Math.PI/180

function bindGaze(eye,base,get,mask){
  const {gaze:g,box:[x,y,b,d]} = eye
  const {width:w,height:h,data:p}=base
  const pair = pts=>Array.isArray(pts)&&pts.length===2&&pts.every(Number.isFinite)
  const inside = ([u,v])=>u>=x&&v>=y&&u<x+b&&v<y+d
  const a = mask(g.aperture,w,h)
  check(g.aperture.every(([u,v])=>u>=x&&v>=y&&u<=x+b&&v<=y+d),
    'Keep the aperture inside the eye box: '+eye.id)
  check(pair(g.travel) && Math.abs(g.travel[0])<b/2 && Math.abs(g.travel[1])<d/2 &&
    ((g.x&&g.travel[0])||(g.y&&g.travel[1])), 'Invalid gaze travel')
  const X=g.x?get(g.x):()=>0,Y=g.y?get(g.y):()=>0
  const roll=g.roll??0
  check(Number.isFinite(roll)&&Math.abs(roll)<=180,'Gaze roll is in degrees')
  const cr=Math.cos(radians(roll)),sr=Math.sin(radians(roll))
  const disc=g.disc
  check(Boolean(disc)!==Boolean(g.iris),'Mark the iris separately with gaze.disc or gaze.iris. Do not slide the whites: '+eye.id)
  const polygon=g.iris?mask(g.iris,w,h):null
  if(disc)check(Array.isArray(disc)&&[4,5].includes(disc.length)&&disc.every(Number.isFinite)&&
    inside(disc)&&disc[2]>=1&&disc[3]>=1&&disc[2]<=b&&disc[3]<=Math.max(b,d),'Invalid iris disc [cx,cy,rx,ry,tiltDegrees?]')
  const [cx,cy,rx,ry,tilt=0]=disc??[0,0,1,1]
  const cs=Math.cos(radians(tilt)),sn=Math.sin(radians(tilt))
  const radius=(i,j)=>Math.hypot(((i-cx)*cs+(j-cy)*sn)/rx, ((j-cy)*cs-(i-cx)*sn)/ry)
  const offset=(i,j)=>4*(j*w+i)
  const cells=[],pigment=[],white=[]
  const ink=new Map(), opening=new Set()
  const ceil=new Map(),floor=new Map()
  const pale=n=>Math.min(p[n],p[n+1],p[n+2])>104 &&
    Math.max(p[n],p[n+1],p[n+2])-Math.min(p[n],p[n+1],p[n+2])<47
  for(let j=y;j<y+d;j++)for(let i=x;i<x+b;i++){
    const n=offset(i,j)
    if(a[n+3]<100||p[n+3]<128)continue
    opening.add(n)
    ceil.set(i,Math.min(ceil.get(i)??j,j));floor.set(i,j)
    // Include the dark antialiased rim just beyond an approximate ellipse.
    // The aperture is a hard boundary even where lashes touch the drawing.
    const r=disc?radius(i,j):0
    const iris=disc?r<=1.14:polygon[n+3]>127
    const cell={i,j,n,iris,alpha:a[n+3]/255,r}
    cells.push(cell)
    if(iris){ink.set(n,cell);pigment.push(cell)}
    else white.push(cell)
  }
  check(pigment.length>=3,'Iris must be inside aperture: '+eye.id)
  check(!polygon||white.length,'The iris polygon cannot be the entire aperture. Mark the iris rim: '+eye.id)
  let sclera
  if(g.sclera!==undefined){
    check(pair(g.sclera)&&g.sclera.every(Number.isInteger)&&g.sclera[0]>=0&&g.sclera[1]>=0&&
      g.sclera[0]<w&&g.sclera[1]<h,'sclera needs an integer pixel pair in this crop')
    sclera=offset(...g.sclera)
    check(p[sclera+3]>180&&!ink.has(sclera),'Sample opaque eye white, not the iris: '+eye.id)
  } else {
    // Ignore bright catchlights by sampling only connected eye white outside the iris.
    const candidates = new Set(white.map(t=>t.n))
    let best=95
    for(const {n} of white){
      if(![n-4,n+4,n-w*4,n+w*4].every(k=>candidates.has(k)))continue
      const low=Math.min(p[n],p[n+1],p[n+2]),high=Math.max(p[n],p[n+1],p[n+2])
      const value=low-(high-low)*.65
      if(value>best){sclera=n;best=value}
    }
    check(sclera!==undefined,'Select a visible gaze.sclera point in this crop: '+eye.id)
  }
  // Fit the fill to the white on this side of the eye. Smooth neighbouring
  // samples along height: a nearest colour per row produces horizontal bands.
  const shades=[[],[]]
  for(const cell of white){
    // A sunset or coloured key can tint both whites. Use the registered
    // colour inside the aperture instead of assuming neutral grey.
    if(!pale(cell.n)&&(!disc || Math.min(p[cell.n],p[cell.n+1],p[cell.n+2])<65 ||
         Math.abs(p[cell.n]-p[sclera])>98 || cell.j<=ceil.get(cell.i)))continue
    const list=shades[Number(cell.i>cx)]
    const u=(cell.j-ceil.get(cell.i))/Math.max(1,floor.get(cell.i)-ceil.get(cell.i))
    list.push([u,cell.n])
  }
  const lut=shades.map(list=>Array.from({length:33},(_,i)=>{
    const sum=[0,1,2].map(k=>p[sclera+k]*2)
    let weights=2
    for(const [u,n] of list){
      const a=1/(1+((u-i/32)*9)**2)**2
      for(let k=0;k<3;k++)sum[k]+=a*p[n+k]
      weights+=a
    }
    return sum.map(v=>v/weights)
  }))
  // Close to the rim, continue the actual colour of the neighbouring
  // white. A single row-average leaves a ring in oblique or warm light.
  const rimSamples=new Map()
  if(disc)for(const q of white){
    if(q.r>1.5 || Math.min(p[q.n],p[q.n+1],p[q.n+2])<65 ||
       q.j<=ceil.get(q.i)||q.j>=floor.get(q.i))continue
    const key=2*q.j+Number(q.i>cx)
    if(!rimSamples.has(key))rimSamples.set(key,[])
    rimSamples.get(key).push(q)
  }
  for(const c of pigment){
    const u=(c.j-ceil.get(c.i))/Math.max(1,floor.get(c.i)-ceil.get(c.i))
    c.shade=disc?lut[Number(c.i>cx)][Math.round(u*32)]:[p[sclera],p[sclera+1],p[sclera+2]]
    if(disc && c.r>.42){
      const rgb=[0,0,0]
      let total=0
      for(let dy=-2;dy<=2;dy++)for(const q of rimSamples.get(2*(c.j+dy)+Number(c.i>cx))??[]){
        const w=1/(1+dy*dy+(q.r-1.14)*9+Math.abs(c.i-q.i)/10)**2
        for(let k=0;k<3;k++)rgb[k]+=p[q.n+k]*w
        total+=w
      }
      const gain=Math.min(1,(c.r-.42)*1.8)*total/(total+.14)
      if(total)c.shade=c.shade.map((v,k)=>v+gain*(rgb[k]/total-v))
    }
    // Feather the outer iris margin where the contour meets eye white.
    // Preserve opaque ink right through a dark rim and keep glints intact.
    const edge=Math.min(1,Math.max(0,.5+(1-c.r)*Math.min(rx,ry)))
    const fringe=Math.min(1,Math.max(0,(c.shade[0]-p[c.n]-8)/18))
    const alpha=disc?Math.max(edge,fringe):1
    // Restore tiny glints belonging to the OLD iris to sclera too. The
    // moved glint remains part of the texture. Never leave a white ring.
    const glint=disc && (p[c.n+1]>c.shade[1]+22 || p[c.n]>c.shade[0]+18) && c.r<1.10
    const cover=glint?1:alpha
    c.back=c.shade.map((v,k)=>cover*v+(1-cover)*p[c.n+k])
    c.cover=cover
  }
  // Extrapolate only along occluded edges. A projected point above a lash
  // sees the last visible iris colour, not a white stripe or an eyelash.
  const cache=new Map()
  function sample(i,j){
    const n=offset(i,j)
    if(i>=x&&i<x+b&&j>=y&&j<y+d&&opening.has(n))return ink.get(n)
    if(!disc)return undefined
    // Never copy a column of dark outline along the lower lid. Extend
    // occluded colour radially, with a one-pixel feather at the actual disc.
    const edge=.5+(1-radius(i,j))*Math.min(rx,ry)
    if(edge<=0)return undefined
    const key=(j-y+d)*3*b+i-x+b
    if(!cache.has(key)){
      // Extend along a radius of the iris. Sampling the nearest point on
      // the lash instead would smear the upper lid into an exposed corner.
      const steps=Math.max(1,Math.ceil(Math.max(Math.abs(cx-i),Math.abs(cy-j))))
      let nearest
      for(let t=1;t<=steps;t++){
        const k=offset(Math.round(i+(cx-i)*t/steps),Math.round(j+(cy-j)*t/steps))
        if(!opening.has(k))continue
        nearest=ink.get(k)
        if(nearest && nearest.j>ceil.get(nearest.i) && nearest.j<floor.get(nearest.i))break
      }
      if(nearest){
        const weight=Math.min(1,edge)
        nearest={...nearest,weight}
      }
      cache.set(key,nearest)
    }
    return cache.get(key)
  }
  const center=disc?[cx,cy]:[0,1].map(k=>pigment.reduce((s,c)=>s+(k?c.j:c.i),0)/pigment.length)
  const changed=[]
  return (time,out,freeze,measure)=>{
    const horizontal=freeze?0:unit(X(time))*g.travel[0]
    const vertical=freeze?0:unit(Y(time))*g.travel[1]
    const dx=horizontal*cr-vertical*sr,dy=horizontal*sr+vertical*cr
    const dist=Math.hypot(dx,dy)
    changed.length=0
    if(!dist)return {center,dx,dy,changed}
    const ex=dx/dist,ey=dy/dist
    // Weak perspective approximation of the iris plane on a sphere. Compress
    // along the turn only. No in-plane spinning, no scaling of the eye socket.
    const projection=disc?Math.sqrt(1-Math.min(.23,(dist/(2*Math.max(rx,ry)))**2)):1
    for(const {i,j,n,iris,alpha,back} of cells){
      const depth=((i-dx-center[0])*ex+(j-dy-center[1])*ey)*(1/projection-1)
      const u=i-dx+depth*ex,v=j-dy+depth*ey
      const ix=Math.floor(u),iy=Math.floor(v),a=u-ix,b=v-iy
      const tl=sample(ix,iy),tr=sample(ix+1,iy),bl=sample(ix,iy+1),br=sample(ix+1,iy+1)
      if(!iris&&!tl&&!tr&&!bl&&!br)continue
      let diff=0
      for(let k=0;k<3;k++){
        const under=iris?back[k]:p[n+k]
        // Restore the original colour exactly at zero travel. The white
        // outside the iris should never carry a residual ring into its new location.
        const read=q=>q?under+(q.weight??1)*(p[q.n+k]-under+(1-q.cover)*(under-q.back[k])):under
        const value=(1-b)*((1-a)*read(tl)+a*read(tr))+b*((1-a)*read(bl)+a*read(br))
        out[n+k]=p[n+k]+alpha*(value-p[n+k])
        diff=Math.max(diff,Math.abs(out[n+k]-p[n+k]))
      }
      if(measure&&diff>18)changed.push([n,diff])
    }
    return {center:[center[0]+dx,center[1]+dy],dx,dy,changed}
  }
}
module.exports={bindGaze}
