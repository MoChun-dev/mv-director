# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy>=1.26", "Pillow>=10.1", "pymunk==7.4.0", "skia-python==144.1"]
# ///
"""Bake isolated RGBA parts into registered exposures using Pymunk joints + Skia."""
import argparse
import json
import math
from pathlib import Path
import tempfile
import shutil

import numpy as np
from PIL import Image
from direction import require, finite, text, digest
from live2d import safe_control
from part_checks import border_runs, cutout
from review_common import timeline


def simulate(cfg, fps, count):
    import pymunk as pm
    n = cfg.get("links",5)
    k, d, limit = cfg.get("stiffness",8), cfg.get("damping",.32), cfg.get("limit",9)
    force = cfg.get("gust")
    require(type(n) is int and 3<=n<=12 and all(map(finite,(k,d,limit)))
            and 0<k<=100 and 0<d<=5 and 0<limit<=30, "核对关节数量、刚度、阻尼与角度上限")
    require(isinstance(force,list) and len(force)>=2, "gust 至少两个 [镜内帧,横向加速度]")
    last=-1
    for row in force:
        require(isinstance(row,list) and len(row)==2 and type(row[0]) is int and last<row[0]<count
                and finite(row[1]) and abs(row[1])<=100, "gust 需递增、在镜内且幅度不超过 100")
        last=row[0]
    keys,values=zip(*force)
    space=pm.Space()
    space.iterations=30
    space.damping=.06
    length=1/n
    # The first segment is pinned. Remaining bodies are connected *in series*.
    chain=[space.static_body]
    for i in range(1,n):
        mass=length*(1-.55*i/n)
        body=pm.Body(mass,pm.moment_for_box(mass,(length,.025)))
        body.position=((i+.5)*length,0)
        a=chain[-1]
        spring=pm.DampedRotarySpring(a,body,0,k*(1-.4*i/n),d)
        pivot=pm.PivotJoint(a,body,(i*length,0))
        bound=math.radians(limit)
        space.add(body,pivot,spring,pm.RotaryLimitJoint(a,body,-bound,bound))
        chain.append(body)
    steps=max(1,math.ceil(360/fps))
    samples=[]
    for f in range(count):
        angles=[b.angle for b in chain]
        require(all(map(finite,angles)) and max(abs(np.diff(angles))) < bound+.03,
                "约束未收敛，请调低驱动力、刚度或关节数")
        samples.append(angles)
        for j in range(steps):
            space.gravity=(0,float(np.interp(f+j/steps,keys,values)))
            space.step(1/(steps*fps))
    return np.asarray(samples)


def skin(uv,root,tip,angles):
    """Arc-length spine in texture units. Smooth adjacent tangents at pivots."""
    axis=tip-root
    scale=abs(axis)
    require(scale>5,"根梢重合")
    local=(uv-root)/axis
    n=len(angles)
    grid=np.linspace(0,1,16*n+1)
    tangent=np.interp(grid,(np.arange(n)+.5)/n,angles)
    center=np.r_[0j,np.cumsum(np.exp(.5j*(tangent[1:]+tangent[:-1])))/(16*n)]
    u=local.real
    normal=np.exp(1j*np.interp(u,grid,tangent))
    spline=np.interp(u,grid,center)+(u-np.clip(u,0,1))*normal
    return (spline+1j*local.imag*normal)*axis+root


def bake(layer,plan_dir,folder,index,count,fps):
    import skia
    cfg=layer["sway"]
    require(isinstance(cfg,dict) and layer.get("role")=="part" and layer.get("parent")
            and not any(k in layer for k in ("cels","blink","span","feather","matte")) and
            isinstance(layer.get("image"),str) and cfg.get("isolated") is True,
            "只接受确认独立的透明 part。请先拆层，禁止对整张人物图应用")
    tile=cutout(layer,plan_dir)
    w,h=tile.size
    alpha=np.asarray(tile)[:,:,3]
    require(np.mean(alpha<16)>.05 and np.mean(alpha>64)>.005, "素材需可见且有透明留白")
    pin,tip=layer.get("pin"),cfg.get("tip")
    require(all(isinstance(r,list) and len(r)==2 and all(finite(v) and 0<=v<=1 for v in r)
                for r in (pin,tip)), "pin 和 tip 用裁片内比例")
    edge=border_runs(alpha,pin)
    require(not edge or text(layer.get("edgeReason")), f'{layer["id"]} 裁片可能被截断 {edge}。请修复边界或说明 edgeReason')
    width=layer.get("width",w)
    require(finite(width) and width>0, "width 需正数")
    pixel=min(1,width/w)
    size=(max(1,round(w*pixel)),max(1,round(h*pixel)))
    tile=tile.resize(size,Image.Resampling.LANCZOS)
    w,h=size
    point=lambda v:complex(v[0]*w,v[1]*h)
    root=point(pin)
    require(count<=1800 and w*h*count<=180_000_000 and 0<fps<=240,
            "单次最多 1800 帧、1.8 亿纹理像素，帧率不超过 240，请按镜拆分")
    angles=simulate(cfg,fps,count)
    # Uniform UV grid. Skia rasterizes shared indexed triangle edges.
    cols,rows=round(48*w/max(w,h))+2,round(48*h/max(w,h))+2
    uv=(np.linspace(0,w,cols)+1j*np.linspace(0,h,rows)[:,None]).ravel()
    faces=[]
    for row in range(rows-1):
        for col in range(cols-1):
            i=row*cols+col
            faces.extend([[i,i+1,i+cols],[i+1,i+1+cols,i+cols]])
    a,b,c=np.array(faces).T
    mesh=np.asarray([skin(uv,root,point(tip),k) for k in angles])
    det=np.imag((mesh[:,b]-mesh[:,a]).conj()*(mesh[:,c]-mesh[:,a]))/((w/(cols-1))*(h/(rows-1)))
    require(np.min(det)>.3 and np.max(det)<1.7, "皮肤网格折叠或拉伸过大，请减小 gust、收窄裁片或提高刚度")
    origin=complex(math.floor(mesh.real.min())-2,math.floor(mesh.imag.min())-2)
    # Tip coordinates in the local actor plane, relative to the actual attachment pixel.
    offsets=(np.array([skin(np.array([point(tip)]),root,point(tip),k)[0] for k in angles])-root)*width/w
    mesh-=origin
    W,H=math.ceil(mesh.real.max())+2,math.ceil(mesh.imag.max())+2
    require(W*H*count <= 180_000_000,"单层序列过大，请裁紧透明留白、按镜头拆分或降低素材宽度")
    p=root-origin
    texture=skia.Image.fromarray(np.array(tile),colorType=skia.ColorType.kRGBA_8888_ColorType)
    shader=texture.makeShader(skia.TileMode.kDecal,skia.TileMode.kDecal,skia.SamplingOptions(skia.FilterMode.kLinear))
    paint=skia.Paint(Shader=shader)
    points=lambda seq:[skia.Point(z.real,z.imag) for z in seq]
    tex=points(uv)
    indices=np.array(faces).ravel().tolist()
    surface=skia.Surface(W,H)
    cvs=surface.getCanvas()
    cels=[]
    for f,vertices in enumerate(mesh):
        cvs.clear(skia.ColorTRANSPARENT)
        geometry=skia.Vertices.MakeCopy(skia.Vertices.kTriangles_VertexMode,points(vertices),tex,None,indices)
        cvs.drawVertices(geometry,paint,skia.BlendMode.kModulate)
        dest=folder/f"part{index:03d}-{f:05d}.png"
        surface.makeImageSnapshot().save(str(dest),skia.kPNG)
        cels.append(dict(frame=f,image=str(dest.relative_to(plan_dir)),
                         tipOffset=[round(float(v),4) for v in (offsets[f].real,offsets[f].imag)]))
    for k in ("sway","image","crop"):
        layer.pop(k,None)
    layer.update(width=W*width/w,pin=[p.real/W,p.imag/H],cels=cels)
    return dict(layer=layer["id"],frames=count,border=edge,peakDegrees=round(float(np.degrees(abs(angles).max())),3),
                areaRange=[round(float(det.min()),3),round(float(det.max()),3)])


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan",type=Path)
    parser.add_argument("out",type=Path,help="New sibling JSON with project-relative PNG sequence")
    a=parser.parse_args()
    try:
        raw=json.loads(a.plan.read_text(encoding="utf8"))
        p=timeline(a.plan)
        root=a.plan.resolve().parent
        require(a.out.parent.resolve()==root and not a.out.exists() and a.out.suffix==".json",
                "输出需同目录未占用的 .json 文件")
        tasks=[]
        for s,r in zip(p["shots"],raw["shots"]):
            require(isinstance(r,dict),"使用片内秒对象时间表")
            layers=r.get("layers",[])
            require(isinstance(layers,list),"layers 需为数组")
            parents={}
            if text(r.get("pngRig")):
                binding=root/r["pngRig"]
                cfg=json.loads(binding.read_text(encoding="utf8"))
                parents["pngActor"]=dict(role="actor",image=str(binding.parent/cfg["image"]),crop=cfg.get("crop"))
            for layer in layers:
                require(isinstance(layer,dict) and text(layer.get("id")) and layer["id"] not in parents,
                        "图层需唯一 id")
                if "sway" in layer:
                    safe_control(layer["id"])
                    parent=parents.get(layer.get("parent"))
                    require(parent and parent.get("role") in ("actor","part"), "柔性部件应附在已声明的人物或部件上")
                    if parent.get("image") and layer.get("image") and digest(root/layer["image"])==digest(root/parent["image"]):
                        require(layer.get("crop") and parent.get("crop"),"部件与父层为同一张未拆分原画，请提供独立透明层")
                        x,y,w,h=layer["crop"]
                        u,v,b,d=parent["crop"]
                        require(x+w<=u or y+h<=v or u+b<=x or v+d<=y,"同一图集的部件和父层需使用互不相叠的独立裁片")
                    tasks.append((layer,s["end"]-s["frame"]))
                parents[layer["id"]]=layer
        require(tasks,"未指定 sway 部件")
        folder=Path(tempfile.mkdtemp(dir=root,prefix=a.out.stem+"-frames-"))
        try:
            results=[bake(l,root,folder,i,n,p["fps"]) for i,(l,n) in enumerate(tasks)]
            with a.out.open("x",encoding="utf8") as f:
                json.dump(raw,f,ensure_ascii=False,indent=2)
        except BaseException:
            shutil.rmtree(folder,ignore_errors=True)
            raise
        print(json.dumps(results,ensure_ascii=False,indent=2))
    except (ValueError,TypeError,OSError,ImportError,RuntimeError) as error:
        parser.error(str(error))


if __name__=="__main__":
    main()
