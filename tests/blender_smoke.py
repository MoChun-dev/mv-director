"""blender -b --factory-startup --app-template Video_Editing --python-exit-code 1 -P tests/blender_smoke.py"""
import json
import os
from pathlib import Path
import runpy
import tempfile
import wave

import bpy
from mathutils import Vector

root = Path(__file__).resolve().parents[1]
guard = runpy.run_path(str(root / "scripts/blender_project.py"))
board = runpy.run_path(str(root / "scripts/blender_board.py"))


def rejects(fn, *args):
    try:
        fn(*args)
    except (ValueError, RuntimeError):
        return
    raise AssertionError("unsafe call accepted")


def reopen(path):
    bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
    scene = bpy.context.scene
    tracks = scene.sequence_editor.strips
    assert scene.frame_end == 48 and len(tracks) == 3
    assert [(tracks[k].left_handle, tracks[k].right_handle) for k in ("01 · A", "02 · B")] == [(1, 25), (25, 49)]
    sound = tracks["原曲"]
    assert (sound.content_start, sound.left_handle, sound.right_handle) == (-23, 1, 49)
    for file in (sound.sound.filepath, tracks["01 · A"].directory):
        assert file.startswith("//") and Path(bpy.path.abspath(file)).exists(), file
    return scene


def render(scene, frame):
    scene.frame_set(frame)
    scene.render.image_settings.media_type = "IMAGE"
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = str(folder / "probe.png")
    bpy.ops.render.render(write_still=True)
    image = bpy.data.images.load(scene.render.filepath, check_existing=False)
    pixels = bytes(round(x * 255) for x in image.pixels[:])
    bpy.data.images.remove(image)
    assert max(pixels[0::4]) > 50
    return pixels


if not bpy.app.background or bpy.data.filepath:
    raise RuntimeError("Run in a clean background process only")
with tempfile.TemporaryDirectory() as tmp:
    folder = Path(tmp).resolve()
    target = folder / "cut" / "short.blend"
    source = folder / "timeline.json"
    still = root / "examples/mini-demo/preview.jpg"
    with wave.open(str(folder / "music.wav"), "wb") as wav:
        wav.setparams((1, 2, 8000, 0, "NONE", ""))
        wav.writeframes(bytes(4 * 8000 * 2))
    source.write_text(json.dumps(dict(width=160, height=90, fps=24, duration=2, start=1,
        audio="music.wav", shots=[dict(at=i, image=str(still), name=n) for i, n in enumerate("AB")])))
    target.parent.mkdir()
    target.write_bytes(b"reserved")
    rejects(guard["first_save"], target, bpy.context.scene.name)
    rejects(board["build"], source, target)
    assert target.read_bytes() == b"reserved"
    target.unlink()
    board["build"](source, target)
    scene = reopen(target)
    name = scene.name
    before = render(scene, 12)
    scene.timeline_markers.new("manual", frame=5)
    assert guard["inspect_project"]()["dirty"]
    rejects(guard["before_edit"], folder / "wrong.blend", name)
    rejects(guard["before_edit"], target, "wrong")
    assert bpy.data.is_dirty and not list(target.parent.glob("*.before-*"))
    check = guard["before_edit"](target, name)
    assert check["saved_dirty"]
    assert Path(check["backup"]).read_bytes() == target.read_bytes()
    scene.sequence_editor.strips["02 · B"].transform.offset_x = 32
    out = guard["finish_edit"](check)
    assert Path(out["path"]).resolve() == target.resolve()
    scene = reopen(target)
    assert "manual" in scene.timeline_markers and scene.frame_current == 12
    assert render(scene, 12) == before and render(scene, 30) != before
    # A concurrent save must not be overwritten by the finish step.
    conflict = guard["before_edit"](target, name)
    stamp = target.stat().st_mtime_ns + 2_000_000_000
    os.utime(target, ns=(stamp, stamp))
    rejects(guard["finish_edit"], conflict)
    scene = reopen(Path(check["backup"]))
    assert "manual" in scene.timeline_markers and render(scene, 30) == before
    print("PASS: first save, source offset, relative media, dirty save, scoped edit, reopen and rollback")

flight = runpy.run_path(str(root / "scripts/blender_camera.py"))["flight"]
scene = bpy.data.scenes.new("Tracking check")
bpy.context.window.scene = scene
keys = [(1, (0, -5, 2), (0, 0, 2), 24, 0), (25, (0, -2, 1), (0, 2, 1), 35, 5)]
rejects(flight, scene, keys[::-1])
assert not scene.objects
cam = flight(scene, keys)
assert scene.camera is None
for f, pos, aim, lens, roll in keys:
    scene.frame_set(f)
    assert tuple(cam.location) == pos and cam.data.lens == lens
    assert (cam.rotation_quaternion @ Vector((0, 0, -1))).y > .999
print("PASS: editable tracking camera, keyed poses, focal length, no camera switch")
