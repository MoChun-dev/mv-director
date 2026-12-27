"""Original, silent tracking study. Run only with factory startup in background."""
from pathlib import Path
import math, random, sys, runpy
import bpy
from math import cos, sin, pi

out = Path(sys.argv[sys.argv.index('--')+1]).resolve()
if not bpy.app.background or bpy.data.filepath or out.exists() or out.suffix != '.blend':
    raise RuntimeError("Use a new .blend path in a fresh background process")
out.parent.mkdir(parents=True, exist_ok=True)
flight = runpy.run_path(str(Path(__file__).resolve().parents[2]/'scripts/blender_camera.py'))['flight']
s = bpy.context.scene
s.name = "TIDE  /  24"
for obj in list(s.objects):
    bpy.data.objects.remove(obj, do_unlink=True)
r = s.render
r.engine='BLENDER_WORKBENCH'
r.resolution_x, r.resolution_y, r.resolution_percentage, r.fps = 1280, 720, 100, 24
r.image_settings.file_format='PNG'
r.filepath='//frames/tide-'
s.frame_end=144
s.view_settings.view_transform='Standard'
sh=s.display.shading
sh.light='FLAT'
sh.color_type='MATERIAL'
sh.show_object_outline=False
sh.show_cavity=False
sh.show_specular_highlight=False
s.display.render_aa='16'
rng=random.Random(66)
mats={}
def color(h):
    if h not in mats:
        m=bpy.data.materials.new(h)
        m.diffuse_color=tuple((int(h[i:i+2],16)/255)**2.2 for i in (0,2,4))+(1,)
        mats[h]=m
    return mats[h]

def mesh(name, faces):
    # One mesh per logical layer. Each face has its own flat ink.
    verts,indices=[],[]
    for col,pts in faces:
        indices.append(list(range(len(verts),len(verts)+len(pts))))
        verts.extend(pts)
    geo=bpy.data.meshes.new(name)
    geo.from_pydata(verts,[],indices)
    ids={}
    for i,(col,_) in enumerate(faces):
        if col not in ids:
            ids[col]=len(ids)
            geo.materials.append(color(col))
        geo.polygons[i].material_index=ids[col]
    obj=bpy.data.objects.new(name,geo)
    s.collection.objects.link(obj)
    return obj

def box(x,y,z,w,d,h,front,side,top):
    ring=[(x+i*w/2,y+j*d/2,z) for i,j in ((-1,-1),(1,-1),(1,1),(-1,1))]
    roof=[(u,v,z+h) for u,v,_ in ring]
    for i in range(4):
        j=(i+1)%4
        yield (side if i%2 else front),[ring[i],ring[j],roof[j],roof[i]]
    yield top,roof
    yield side,ring[::-1]

def disc(x,y,z,radius,col,sy=1):
    return col,[(x+radius*cos(i*pi/64),y,z+radius*sy*sin(i*pi/64)) for i in range(128)]

def arc(x,y,z,r,w,col):
    for i in range(160):
        yield col,[(x+a*cos(t*pi/80),y,z+a*sin(t*pi/80))
                   for t,a in ((i,r),(i+1,r),(i+1,r+w),(i,r+w))]

ink,mid,edge='142447','23577A','82CABF'
red,white='FF493D','FFF5D6'
# Distance layers, cloud fragments and cut-paper ridgelines.
sky=[]
s.world.color=color('3BA5BE').diffuse_color[:3]
sh.background_type='WORLD'
for i in range(140):
    h=i*1.4-1
    u=min(1,i/39)
    col=''.join('%02x'%int(a+(b-a)*u) for a,b in zip((255,220,171),(59,165,190)))
    sky.append((col,[(-900,151,h),(900,151,h),(900,151,h+1.4),(-900,151,h+1.4)]))
sky.append(disc(0,136,13,12,red))
sky.extend(arc(0,137,13,13.2,.12,white))
for i in range(65):
    x,z=rng.uniform(-103,103),rng.uniform(1,38)
    w=rng.uniform(1,16)
    sky.append(('FFE7BE',[(x-w,123,z),(x,123,z+rng.uniform(.07,.53)),(x+w,123,z)]))
mesh('01  /  Distant sun',sky)
state=rng.getstate()
for j,c in enumerate(('E8A78D','BC8490','536288','2B5776')):
    ridge=[]
    y=113-j*12
    def height(x):
        return 1.4+min(1,abs(x)/32)**1.6*(10+5*cos(x*.14+j)+rng.random()*1.5)+sin(x*.4+j)
    a=height(-440)
    for x in range(-440,440):
        b=height(x+1)
        ridge.append((c,[(x,y,-1),(x+1,y,-1),(x+1,y,b),(x,y,a)]))
        a=b
    mesh('02  /  Ridge %d'%j,ridge)
rng.setstate(state)
sea=[('228AA3',[(-900,-40,0),(900,-40,0),(900,140,0),(-900,140,0)])]
for i in range(2900):
    y=rng.uniform(-15,82)
    x=rng.uniform(-1,1)**3*43
    w,d=rng.uniform(.03,1.24),rng.uniform(.016,.17)
    warm=abs(x)<rng.uniform(.2,3.6) and y>27
    c=rng.choice([white,'FFB070','FF7860'] if warm else ['52C5C4','167B97','176489','86D9CB'])
    sea.append((c,[(x-w,y,.01),(x,y-d,.01),(x+w,y,.01),(x+.2*w,y+d,.01)]))
mesh('03  /  Broken reflections',sea)
for i in range(10):
    y=4*i
    pieces=[]
    for sign in (-1,1):
        x=sign*3.1
        pieces.extend(box(x,y,0,.66,.74,7.6,ink,mid,edge))
        pieces.extend(box(x,y,.015,1.25,1.32,.63,ink,mid,edge))
        pieces.extend(box(x,y,5.46,1.01,1.06,.19,red,red,white))
        pieces.extend(box(x-sign*.34,y,1.1,.027,.34,3.9,edge,edge,edge))
        pieces.extend(box(x-sign*.78,y,4.2,.045,.05,1.99,ink,ink,ink))
        pieces.append(disc(x-sign*.78,y-.16,4.2,.155,white,1.5))
        # Tapering shadows painted onto water.
        pieces.append(('194569',[(x-.5,y,.02),(x+.5,y,.02),(x*2.6+1,y-9,.02),(x*2.6-1,y-9,.02)]))
    pieces.extend(box(0,y,6.17,8.9,.72,.4,ink,mid,edge))
    pieces.extend(box(0,y,7.34,10.2,1,.55,ink,mid,edge))
    pieces.extend(box(0,y,7.21,10.2,1,.12,red,red,red))
    mesh('04  /  Arch %02d'%i,pieces)
# A broken circular frame suspended beyond the last gate.
mesh('05  /  Halo',list(arc(0,56,5.1,5.6,.31,ink))+list(arc(0,55.9,5.1,6.04,.06,white)))
# Thin cloth banners recede along the margins.
for sign in (-1,1):
    flags=[]
    for j in range(16):
        x,y=sign*(5.3+rng.uniform(0,5)),j*2.8-1
        z=rng.uniform(3,10)
        flags.extend(box(x,y,0,.08,.08,z,ink,mid,edge))
        flags.append((red,[(x,y,z),(x+sign*1.3,y,z+.27),(x+sign*1.8,y,z-3.4),(x,y,z-2)]))
    mesh('06  /  Flags %d'%sign,flags)
birds=[]
for i in range(18):
    x,y,z=rng.uniform(-14,14),rng.uniform(47,64),rng.uniform(6,12)
    size=rng.uniform(.14,.47)
    for sign in (-1,1):
        birds.append((ink,[(x,y,z),(x+sign*size*.4,y,z+.17),(x+sign*size,y,z+.16),(x+sign*size*.42,y,z+.1)]))
flock=mesh('07  /  Migration',birds)
for f,x,z in [(1,-14,-4),(104,-3,-2),(144,1,0)]:
    flock.location=(x,0,z)
    flock.keyframe_insert(data_path='location',frame=f)

# Approach across the colonnade, bank through the centre, skim, then brake.
keys=[
    (1,(-8,-7,4.9),(0,3,3.2),32,-5),
    (19,(-4.8,-5,3.7),(0,4,2.8),29,-9),
    (37,(-1.4,-1,2.3),(0,10,2.3),22,-7),
    (61,(1.1,10,1.1),(.3,23,3),18,7),
    (79,(-.76,22,.74),(-.4,38,2.6),19,-4),
    (97,(0,36.7,2.2),(0,56,4.7),24,0),
    (115,(0,39,3.1),(0,56,4.95),25,0),
    (144,(0,39.5,3.5),(0,56,5.08),25.5,0),
]
s.camera=flight(s,keys)
s.camera.data.clip_end=400
for f,label in [(1,'01  /  approach'),(37,'02  /  enter'),(61,'03  /  bank'),(79,'04  /  skim'),(97,'05  /  reveal'),(115,'06  /  hold')]:
    s.timeline_markers.new(label,frame=f)
s.frame_set(1)
bpy.ops.wm.save_as_mainfile(filepath=str(out))
