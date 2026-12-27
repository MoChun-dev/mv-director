"""Add an editable camera to a scene. No file operations or camera switching."""
import math
import bpy
from mathutils import Vector, Quaternion


def flight(scene, keys, name="Flight"):
    """Keys = (scene frame, eye xyz, aim xyz, focal length mm, roll degrees)."""
    prepared = []
    for frame, eye, aim, lens, roll in keys:
        eye, aim = Vector(eye), Vector(aim)
        if (len(eye) != 3 or len(aim) != 3 or not all(map(math.isfinite, (*eye, *aim, lens, roll)))
                or lens < 1 or type(frame) is not int or (prepared and frame <= prepared[-1][0])):
            raise ValueError("Check eye, aim, lens and ascending frame numbers")
        direction = aim - eye
        if direction.length < 1e-5 or abs(direction.normalized().z) > .99999:
            raise ValueError("Use distinct camera and target points, away from the vertical pole")
        facing = direction.to_track_quat('-Z', 'Y') @ Quaternion((0, 0, 1), math.radians(roll))
        if prepared and facing.dot(prepared[-1][2]) < 0:
            facing.negate()  # Interpolate along the short arc.
        prepared.append((frame, eye, facing, lens))
    if len(prepared) < 2:
        raise ValueError("Need at least two poses")
    data = bpy.data.cameras.new(name)
    cam = bpy.data.objects.new(name, data)
    scene.collection.objects.link(cam)
    cam.rotation_mode = 'QUATERNION'
    for f, pos, rot, mm in prepared:
        cam.location, cam.rotation_quaternion, data.lens = pos, rot, mm
        cam.keyframe_insert(data_path='location', frame=f)
        cam.keyframe_insert(data_path='rotation_quaternion', frame=f)
        data.keyframe_insert(data_path='lens', frame=f)
    return cam
