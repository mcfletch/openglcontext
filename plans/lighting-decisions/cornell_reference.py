"""The box room of ``cornell_engine.py`` path traced by Cycles: the reference the engine's lighting modes are judged against.

Run inside Blender with the ``scene.json`` the engine script wrote::

    blender --background --python openglcontext/plans/lighting-decisions/cornell_reference.py -- /tmp/cornell/cornell

It writes ``reference.npy`` (every bounce) and ``reference-direct.npy`` (the lamp's light alone, for calibrating the
lamp's units between the two renderers): float32 linear RGB, top row first, with the size ``scene.json`` gives. The
engine's Y axis is up and its camera looks down -Z; Blender's Z is up, so engine (x, y, z) is Blender (x, -z, y).
"""
import json
import math
import os
import sys

import bpy
import numpy as np


def blender_point(point):
    return (point[0], -point[2], point[1])


def make_face(index, corners, color, emissive):
    mesh = bpy.data.meshes.new('face%d' % index)
    mesh.from_pydata([blender_point(c) for c in corners], [], [(0, 1, 2, 3)])
    mesh.update()
    shape = bpy.data.objects.new('face%d' % index, mesh)
    bpy.context.collection.objects.link(shape)
    material = bpy.data.materials.new('material%d' % index)
    material.use_nodes = True
    bsdf = material.node_tree.nodes['Principled BSDF']
    bsdf.inputs['Base Color'].default_value = (color[0], color[1], color[2], 1.0)
    bsdf.inputs['Roughness'].default_value = 1.0
    bsdf.inputs['Specular IOR Level'].default_value = 0.0
    bsdf.inputs['Emission Color'].default_value = (emissive[0], emissive[1], emissive[2], 1.0)
    bsdf.inputs['Emission Strength'].default_value = 1.0 if max(emissive) > 0.0 else 0.0
    mesh.materials.append(material)


def render(spec, bounces, path):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for index, face in enumerate(spec['faces']):
        make_face(index, face['corners'], face['color'], face.get('emissive', [0.0, 0.0, 0.0]))
    for index, ball in enumerate(spec.get('balls', [])):
        bpy.ops.mesh.primitive_uv_sphere_add(radius=ball['radius'], location=blender_point(ball['center']), segments=64, ring_count=32)
        sphere = bpy.context.active_object
        bpy.ops.object.shade_smooth()
        material = bpy.data.materials.new('ball%d' % index)
        material.use_nodes = True
        bsdf = material.node_tree.nodes['Principled BSDF']
        bsdf.inputs['Base Color'].default_value = (ball['color'][0], ball['color'][1], ball['color'][2], 1.0)
        bsdf.inputs['Roughness'].default_value = 1.0
        bsdf.inputs['Specular IOR Level'].default_value = 0.0
        sphere.data.materials.append(material)
    lamp = spec['lamp']
    if lamp['intensity'] > 0.0:
        light = bpy.data.lights.new('lamp', 'POINT')
        light.shadow_soft_size = 0.0
        light.color = lamp['color']
        light.energy = 1000.0 * lamp['intensity']
        lamp_object = bpy.data.objects.new('lamp', light)
        lamp_object.location = blender_point(lamp['location'])
        bpy.context.collection.objects.link(lamp_object)
    camera = bpy.data.cameras.new('camera')
    camera.sensor_fit = 'VERTICAL'
    camera.angle_y = math.radians(spec['camera']['fov_degrees'])
    camera_object = bpy.data.objects.new('camera', camera)
    camera_object.location = blender_point(spec['camera']['position'])
    camera_object.rotation_euler = (math.pi / 2.0, 0.0, 0.0)
    bpy.context.collection.objects.link(camera_object)
    scene = bpy.context.scene
    scene.camera = camera_object
    scene.world = bpy.data.worlds.new('black')
    scene.world.color = (0.0, 0.0, 0.0)
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = 1024
    scene.cycles.use_denoising = False
    scene.cycles.max_bounces = bounces
    scene.cycles.diffuse_bounces = bounces
    scene.cycles.glossy_bounces = 0
    scene.cycles.transmission_bounces = 0
    scene.cycles.caustics_reflective = False
    scene.cycles.caustics_refractive = False
    scene.render.resolution_x, scene.render.resolution_y = spec['size']
    scene.render.resolution_percentage = 100
    scene.view_settings.view_transform = 'Standard'
    scene.render.image_settings.file_format = 'OPEN_EXR'
    scene.render.filepath = path + '.exr'
    bpy.ops.render.render(write_still=True)
    image = bpy.data.images.load(path + '.exr')
    width, height = image.size
    pixels = np.empty(width * height * 4, dtype=np.float32)
    image.pixels.foreach_get(pixels)
    rgb = pixels.reshape(height, width, 4)[::-1, :, :3]
    np.save(path + '.npy', rgb)
    os.remove(path + '.exr')


def main():
    out = sys.argv[sys.argv.index('--') + 1]
    with open(os.path.join(out, 'scene.json')) as handle:
        spec = json.load(handle)
    render(spec, 0, os.path.join(out, 'reference-direct'))
    render(spec, 12, os.path.join(out, 'reference'))


main()
