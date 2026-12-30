"""Import timed glyph tracks as editable VSE strips. No changes to unrelated channels."""
import bpy
import json
from pathlib import Path
import runpy
import sys


def color(text):
    return tuple(int(text[i:i+2],16)/255 for i in (1,3,5))+(1.0,)


def add(scene, data, font_path, first=1, front=12, back=3):
    r=scene.render
    if (r.resolution_x,r.resolution_y,r.fps/r.fps_base)!=(data['w'],data['h'],data['fps']):
        raise ValueError("Match canvas and frame rate first")
    strips=scene.sequence_editor_create().strips
    occupied=[(s.channel,s.left_handle,s.right_handle) for s in strips]
    planned=[]
    for track in data['tracks']:
        keys=track['keys']
        lo,hi=first+keys[0][0],first+keys[-1][0]+1
        if hi-lo != len(keys):
            raise ValueError("Only contiguous glyph tracks supported")
        layer=track['layer']
        channels=range(back,front-1) if layer=='back' else range(front,129)
        channel=next((k for k in channels if not any(
            k==c and a<hi and b>lo for c,a,b in occupied)),None)
        if channel is None:
            raise ValueError("Need more free text channels")
        occupied.append((channel,lo,hi))
        planned.append((track,channel,lo,hi))
    font=bpy.data.fonts.load(str(Path(font_path).resolve()),check_existing=True)
    created=[]
    for track,ch,lo,hi in planned:
        t=strips.new_effect('Lyrics · '+track['text'],'TEXT',ch,lo,length=hi-lo)
        created.append(t)
        t.font=font
        t.text=track['text']
        t.font_size=100
        t.color=color(track['color'])
        t.use_outline=bool(track.get('outline'))
        if t.use_outline:
            t.outline_color=color(track['outline'])
            t.outline_width=.10
        for frame,x,y,angle,sx,sy,alpha in track['keys']:
            for field,value in (('offset_x',x),('offset_y',y),('scale_x',sx/100),
                                ('scale_y',sy/100),('rotation',angle)):
                setattr(t.transform,field,value)
                t.transform.keyframe_insert(data_path=field,frame=first+frame)
            t.blend_alpha=alpha
            t.keyframe_insert(data_path="blend_alpha",frame=first+frame)
    scene.frame_set(scene.frame_current)
    return created


if __name__=='__main__':
    source,font,dest=sys.argv[sys.argv.index('--')+1:]
    s=bpy.context.scene
    target=Path(dest).absolute()
    if not bpy.app.background or bpy.data.filepath or target.exists() or (s.sequence_editor and s.sequence_editor.strips):
        raise ValueError("Use factory startup and an unused output path")
    data=json.loads(Path(source).read_text(encoding='utf8'))
    r=s.render
    r.resolution_x,r.resolution_y,r.fps=data['w'],data['h'],data['fps']
    r.resolution_percentage,r.fps_base=100,1
    s.frame_start,s.frame_end=1,data['frames']
    r.use_sequencer=True
    s.view_settings.view_transform='Standard'
    add(s,data,font)
    s.frame_set(min(25,s.frame_end))
    guard=runpy.run_path(str(Path(__file__).with_name('blender_project.py')))
    print(guard['first_save'](target,s.name))
