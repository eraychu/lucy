"""Blender: import a VRM, print its structure and render reference views.

blender -b --python tools/model/inspect_vrm.py -- <in.vrm> <out_dir>
"""
import math
import os
import sys

import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:]
src, out = argv[0], argv[1]
os.makedirs(out, exist_ok=True)

for _o in list(bpy.data.objects):
    bpy.data.objects.remove(_o)
bpy.ops.import_scene.vrm(filepath=src)

arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
print("ARMATURE", arm.name, len(arm.data.bones))
for o in bpy.data.objects:
    if o.type == "MESH":
        me = o.data
        print("MESH", o.name, "verts", len(me.vertices), "faces", len(me.polygons),
              "mats", [m.name for m in me.materials if m],
              "shapekeys", len(me.shape_keys.key_blocks) if me.shape_keys else 0)
for m in bpy.data.materials:
    texs = [n.image.name + f"{tuple(n.image.size)}" for n in (m.node_tree.nodes if m.node_tree else [])
            if n.type == "TEX_IMAGE" and n.image]
    print("MAT", m.name, texs)
for img in bpy.data.images:
    print("IMG", img.name, tuple(img.size))
    if img.size[0] > 0:
        try:
            img.filepath_raw = os.path.join(out, "tex_" + bpy.path.clean_name(img.name) + ".png")
            img.file_format = "PNG"
            img.save()
        except Exception as e:  # packed/odd images
            print("IMGSAVEFAIL", img.name, e)
for b in arm.data.bones:
    print("BONE", b.name, "parent", b.parent.name if b.parent else None,
          "head", tuple(round(v, 3) for v in (arm.matrix_world @ b.head_local)))

# Reference renders.
scene = bpy.context.scene
scene.render.engine = "BLENDER_EEVEE"
scene.render.resolution_x, scene.render.resolution_y = 900, 1200
scene.render.film_transparent = False
world = bpy.data.worlds.new("w")
world.use_nodes = True
world.node_tree.nodes["Background"].inputs[1].default_value = 1.0
world.node_tree.nodes["Background"].inputs[0].default_value = (0.8, 0.8, 0.85, 1)
scene.world = world
light = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
light.data.energy = 3
light.rotation_euler = (math.radians(50), 0, math.radians(20))
scene.collection.objects.link(light)
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
scene.collection.objects.link(cam)
scene.camera = cam


def bone_pos(name):
    for b in arm.data.bones:
        if b.name.lower().endswith(name.lower()):
            return arm.matrix_world @ b.head_local
    return None


def shot(name, target, dist, yaw_deg, pitch_deg=0.0, lens=50):
    yaw, pitch = math.radians(yaw_deg), math.radians(pitch_deg)
    off = Vector((math.sin(yaw) * math.cos(pitch), -math.cos(yaw) * math.cos(pitch), math.sin(pitch))) * dist
    cam.location = target + off
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.lens = lens
    scene.render.filepath = os.path.join(out, name + ".png")
    bpy.ops.render.render(write_still=True)


chest = bone_pos("UpperChest") or bone_pos("Chest")
head = bone_pos("Head")
hips = bone_pos("Hips")
print("POS chest", chest, "head", head, "hips", hips)
mid = (head + hips) / 2
shot("full_front", mid, 3.2, 0)
shot("full_back", mid, 3.2, 180)
shot("full_side", mid, 3.2, 90)
shot("full_34", mid, 3.2, 35, 10)
shot("collar_front", chest + Vector((0, 0, 0.05)), 0.9, 0, 5)
shot("collar_34", chest + Vector((0, 0, 0.05)), 0.9, 40, 10)
shot("back_upper", chest, 1.0, 180, 10)
shot("back_waist", hips + Vector((0, 0, 0.1)), 1.0, 180, 10)
shot("waist_side", hips + Vector((0, 0, 0.1)), 1.0, 120, 10)
shot("face", head + Vector((0, 0, 0.08)), 0.6, 0)
shot("face_34", head + Vector((0, 0, 0.08)), 0.6, 35)
shot("head_back", head + Vector((0, 0, 0.1)), 0.8, 160, 20)
shot("tail_side", hips + Vector((0.05, 0.15, -0.2)), 1.6, 100, 5)
shot("tail_back34", hips + Vector((0.05, 0.15, -0.15)), 1.4, 145, 15)
shot("knee", bone_pos("L_LowerLeg") + Vector((0, 0, -0.03)), 0.35, 10, 5)
shot("clip_side", head + Vector((0.06, 0, 0.1)), 0.45, 70, 15)
shot("cheek", head + Vector((0.03, 0, 0.05)), 0.32, 15, 0)
shot("neck_close", chest + Vector((0, 0, 0.12)), 0.45, 10, 5)
shot("nape_close", chest + Vector((0, 0, 0.12)), 0.55, 180, 5)
shot("thigh_l", Vector((0.08, 0, 0.62)), 0.55, 40, 5)
shot("collar_r", Vector((-0.1, -0.05, 1.36)), 0.35, -25, 10)
shot("ankle_r", Vector((-0.08, 0.03, 0.19)), 0.35, -80, 5)
shot("ear_l", head + Vector((0.08, 0.02, 0.07)), 0.3, 85, 5)
shot("shoulder_r", Vector((-0.2, 0.0, 1.36)), 0.55, -35, 20)
shot("shoulder_r_top", Vector((-0.2, 0.0, 1.36)), 0.55, -80, 55)
shot("shoulder_r_back", Vector((-0.2, 0.0, 1.36)), 0.55, -150, 20)
print("DONE")
