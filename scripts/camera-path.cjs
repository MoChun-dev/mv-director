// Normalized reference plane, depth=1. A target may be framed off-centre.
// Projection is for parallel painted planes, never a rotation of a flat actor.
const assert = (ok, message) => { if (!ok) throw Error('cameraMove: ' + message) }
const pair = a => Array.isArray(a) && a.length===2 && a.every(Number.isFinite)
const mix = (a,b,u) => a+(b-a)*u
function cameraPath(move, length, width, height) {
  const {from,to,bow=[0,0],span=[0,length-1],bias=1}=move
  assert([from,to].every(k=>Array.isArray(k) && [3,5].includes(k.length) &&
    k.every(Number.isFinite) && k[2]>0), 'from/to = [worldX, worldY, zoom, optional screenX, screenY]')
  assert(pair(bow) && pair(span) && span.every(Number.isInteger) && span[0]<span[1] &&
    span[1]>=0 && span[0]<length && Number.isFinite(bias) && bias>=.25 && bias<=4,
    'check bow, bias or span in shot frames')
  assert(typeof move.reveal==='string' && move.reveal.trim(), 'name what the move reveals')
  const centre = k=>[k[0]-.5-((k[3]??.5)-.5)/k[2],k[1]-.5-((k[4]??.5)-.5)/k[2]]
  const a=centre(from), b=centre(to)
  return f=>{
    const p=Math.min(1,Math.max(0,(f-span[0])/(span[1]-span[0])))
    // One velocity envelope across the whole arc. No pause at the control point.
    const t=p/(p+(1-p)*bias), u=t*t*t*(10+t*(6*t-15))
    const z=Math.exp(mix(Math.log(from[2]),Math.log(to[2]),u))
    const at=i=>mix(a[i],b[i],u)+4*u*(1-u)*bow[i]
    return {x:at(0)*width*z,y:at(1)*height*z,scale:z,angle:0,opacity:1}
  }
}
function project(cam,d=1) {
  const distance=1-(1-1/cam.scale)*d
  assert(Number.isFinite(d) && d>=0 && distance>.05,'plane intersects lens, reduce depth or move')
  const scale=1/distance, k=d*scale/cam.scale
  return {x:cam.x*k,y:cam.y*k,scale}
}
function matrix(cam,w,h,d=1){
  const lens=project(cam,d)
  return [lens.scale,0,0,lens.scale,w*(1-lens.scale)/2-lens.x,h*(1-lens.scale)/2-lens.y]
}
function recordCamera(trace,cam){
  if(trace)(trace.cameraPath??=[]).push([cam.x,cam.y,cam.scale])
}
// Marks measured inside the artwork crop. m includes parent and camera.
function recordMarks(trace,actor,marks,m,f,length){
  if(!trace || (f!==0 && f!==length-1))return
  const [a,b,c,d,e,g]=m
  const xy=([x,y])=>[a*x+c*y+e,b*x+d*y+g]
  const {head,foot,support}=marks
  assert(typeof actor==='string' && actor.length && Array.isArray(head) && head.length===3 &&
    head.every(Number.isFinite) && head[2]>0 && pair(foot) && typeof support==='string' && support.trim(),
    'landmarks need actor, head, foot and support')
  const bucket=trace.stageMarks??=Object.create(null)
  const target=bucket[actor]??={}
  const row={head:[...xy(head),head[2]*Math.hypot(a,b)],foot:xy(foot),support}
  if(f===0)target.in=row
  if(f===length-1)target.out=row
}
module.exports={cameraPath,project,matrix,recordCamera,recordMarks}
if(require.main===module){
  const p=JSON.parse(require('fs').readFileSync(0,'utf8'))
  console.log(JSON.stringify(p.shots.map(s=>{
    if(!s.cameraMove)return null
    const n=s.end-s.frame, travel=cameraPath(s.cameraMove,n,p.width,p.height)
    return Array.from({length:n},(_,f)=>{
      const {x,y,scale}=travel(f)
      return [x,y,scale]
    })
  })))
}
