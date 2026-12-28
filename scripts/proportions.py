"""Compare full-length figures to a project reference at equal projected height."""
import argparse
import json
from pathlib import Path
from direction import digest, finite, require, text


def measure(row, base):
    """Head envelope, ground contact and optional longitudinal landmarks in source pixels."""
    require(isinstance(row,dict), "人物比例条目应为对象")
    img = None
    evidence = {}
    if "image" in row:
        from PIL import Image
        require(text(row["image"]), "image 需为素材路径")
        file = base / row["image"]
        with Image.open(file) as src:
            img = src.convert("RGBA")
        evidence = dict(imageSha256=digest(file), size=list(img.size))
    use_alpha = "alphaWindow" in row
    require(use_alpha != ("head" in row), "用 head 或 alphaWindow 标一个头部外框")
    rect = row["alphaWindow" if use_alpha else "head"]
    require(isinstance(rect,list) and len(rect)==4 and all(type(v) is int for v in rect)
            and min(rect[:2])>=0 and min(rect[2:])>0, "头部用原图 [x,y,w,h]")
    x,y,w,h = rect
    sole = row.get("sole")
    require(finite(sole) and y+h-1 < sole and
            (img is None or (x+w<=img.width and sole<img.height)), "鞋底或头框越界")
    if use_alpha:
        require(img is not None, "alphaWindow 需原始透明图")
        mask = img.getchannel("A").crop((x,y,x+w,y+h)).point(lambda v: 255 if v>=128 else 0)
        bbox = mask.getbbox()
        require(bbox is not None and bbox[0]>0 and bbox[1]>0 and bbox[2]<w,
                "透明窗为空、顶边或左右被切，请留余量或手标 head")
        l,t,r,b = bbox
        x,y,w,h = x+l,y+t,r-l,b-t
    height = sole-y+1
    marks = row.get("marks",{})
    require(isinstance(marks,dict) and all(text(k) and finite(v) and y<v<sole for k,v in marks.items()),
            "marks 用可比较的同名标志点 y 坐标")
    return dict(head=[x,y,w,h], sole=sole, height=height, headWidth=w/height,
                marks={k:(v-y)/height for k,v in marks.items()}, **evidence)


def compare(groups, base, note, count=None):
    require(isinstance(groups,list), "figureChecks 用数组")
    reports = []
    for spec in groups:
        require(isinstance(spec,dict) and isinstance(spec.get("poses"),list) and spec["poses"],
                "比例检查需 reference 和非空 poses")
        ref = measure(spec.get("reference"),base)
        width, level = spec.get("widthTolerance",.18), spec.get("levelTolerance",.055)
        require(all(finite(v) and 0<v<1 for v in (width,level)), "比例复核阈值应在 0 和 1 之间")
        poses = []
        for item in spec["poses"]:
            pose = measure(item,base)
            n = item.get("shot")
            require(type(n) is int and n>0 and (count is None or n<=count), "pose.shot 需为有效镜号")
            shift = pose["headWidth"]/ref["headWidth"]-1
            levels = {k:pose["marks"][k]-v for k,v in ref["marks"].items() if k in pose["marks"]}
            gaps = sorted(set(ref["marks"])-set(levels))
            alerts = []
            if abs(shift)>width:
                alerts.append(f"头部外轮廓宽占身高 {pose['headWidth']:.1%}，参考 {ref['headWidth']:.1%}，相对差 {shift:+.1%}")
            for k,v in levels.items():
                if abs(v)>level:
                    alerts.append(f"{k} 纵向相差 {v:+.1%} 身高")
            if gaps:
                alerts.append("缺少对照点 " + ", ".join(gaps))
            reason = item.get("perspective")
            require(reason is None or text(reason), "perspective 需说明不能直接比较的原因")
            if reason:
                note("figureView",[n],f"不同投影需目视核对，{reason}")
            elif alerts:
                note("figureRatio",[n],"，".join(alerts)+"。看等高对照，确认姿势、透视及服装影响")
            poses.append(dict(shot=n, **pose, widthChange=shift, levels=levels, missing=gaps,
                              status="view" if reason else "review" if alerts else "measured"))
        reports.append(dict(reference=ref,poses=poses))
    return reports


def sheet(groups,reports,base,dest):
    from PIL import Image, ImageDraw, ImageFont, ImageOps
    require(not dest.exists(), "比例对照图请指定新文件")
    cols=max(len(g['poses'])+1 for g in groups)
    require(1<len(groups)*cols<=40, "一次最多输出四十格，请拆页")
    W,H=500,742
    board=Image.new("RGB",(cols*W,len(groups)*H),"#101b2c")
    draw=ImageDraw.Draw(board)
    big=ImageFont.load_default(size=21)
    small=ImageFont.load_default(size=15)
    for j,(g,rep) in enumerate(zip(groups,reports)):
        for i,(row,m) in enumerate(zip([g['reference'],*g['poses']],[rep['reference'],*rep['poses']])):
            require(text(row.get("image")), "等高对照需每项 image")
            with Image.open(base/row["image"]) as im:
                img=im.convert('RGBA')
            x,y,w,h=m["head"]
            if "column" in row:
                limits=row["column"]
                require(isinstance(limits,list) and len(limits)==2 and all(type(v) is int for v in limits)
                        and 0<=limits[0]<=x<x+w<=limits[1]<=img.width, "column 需在原图内并包含头框")
                img=img.crop((limits[0],0,limits[1],img.height))
                x-=limits[0]
            if row.get("mirror"):
                img=ImageOps.mirror(img)
                x=img.width-x-w
            scale=606/m["height"]
            ox,oy=i*W,j*H
            panel=Image.new("RGB",(W-2,H-100),"#ced8e5")
            left=round((W-2)/2-(x+w/2)*scale)
            top=round(17-y*scale)
            # Crop to the displayed area before resampling even for large sheets.
            box=(max(0,-left/scale),max(0,-top/scale),min(img.width,(W-left)/scale),min(img.height,(H-100-top)/scale))
            a,b,c,d=[round(u) for u in box]
            image=img.crop((a,b,c,d)).resize((max(1,round((c-a)*scale)), max(1,round((d-b)*scale))),Image.Resampling.LANCZOS)
            panel.paste(image,(left+round(a*scale),top+round(b*scale)),image)
            board.paste(panel,(ox,oy+60))
            col="#f69964" if m.get("status") in ("review","view") else "#89e5e0"
            label=row.get("label","REF" if not i else "SHOT "+str(m["shot"]))
            draw.text((ox+17,oy+16),str(label),font=big,fill="#f6f5f1")
            draw.text((ox+W-94,oy+16),f"{m['headWidth']:.1%}",font=big,fill=col)
            cx=ox+(W-2)/2
            for q in (17,623,*[17+v*606 for v in m["marks"].values()]):
                for u in range(ox+4,ox+W-7,13):
                    draw.line((u,oy+60+q,u+6,oy+60+q),fill="#427d99")
            for sign in (-1,1):
                edge=cx+sign*w*scale/2
                draw.line((edge,oy+77,edge,oy+77+h*scale),fill="#c54828",width=2)
                draw.line((edge-sign*8,oy+77,edge,oy+77),fill="#c54828",width=2)
            change=f"    delta {m['widthChange']:+.1%}" if i else ""
            draw.text((ox+17,oy+712),f"Width {w}px  /  Height {m['height']:g}px{change}",font=small,fill=col)
    dest.parent.mkdir(parents=True,exist_ok=True)
    board.save(dest,format="PNG")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan",type=Path)
    parser.add_argument("--sheet",type=Path)
    parser.add_argument("--strict",action="store_true")
    a=parser.parse_args()
    notes=[]
    def add(code,shots,message):
        notes.append(dict(code=code,shots=shots,message=message))
    try:
        data=json.loads(a.plan.read_text(encoding="utf8"))
        groups=data.get("figureChecks") if isinstance(data,dict) else None
        require(isinstance(groups,list) and groups, "请提供非空 figureChecks")
        reports=compare(groups,a.plan.parent,add)
        if a.sheet:
            sheet(groups,reports,a.plan.parent,a.sheet)
    except (ValueError,OSError,ImportError) as e:
        parser.error(str(e))
    print(json.dumps(dict(figures=reports,notes=notes),indent=2,ensure_ascii=False))
    if notes and a.strict:
        raise SystemExit(1)

