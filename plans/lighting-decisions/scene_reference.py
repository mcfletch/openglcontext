"""A scene description path traced by Cycles: the reference the engine's lighting and reflection modes are judged against.

Run inside Blender with the directory holding the ``scene.json`` an engine script wrote::

    blender --background --python openglcontext/plans/lighting-decisions/scene_reference.py -- /tmp/spike [NAME ...]

``scene.json`` holds ``size`` (width, height), ``camera`` (``position``, ``target``, ``fov_degrees`` vertical), ``objects`` and
``lights``, and may hold ``sky`` (``color``, ``strength``) and ``renders``, a list of ``{"name", "diffuse", "glossy", "samples"}``
(one ``reference`` of 12 diffuse and 8 glossy bounces where it is absent). An object is ``positions`` and ``triangles`` in the
engine's world, optional ``normals`` (smooth shading), ``uv``, and ``base_color``, ``base_texture``, ``emissive``,
``emissive_texture``, ``metallic`` and ``roughness``. A light is a ``sun`` (``direction`` the light travels, ``color``,
``strength`` in watts a square metre, ``angle_degrees``) or a ``point`` (``location``, ``color``, ``power`` in watts).

Each render writes ``NAME.npy``: float32 linear RGB, top row first. The engine's Y axis is up and its camera looks down -Z;
Blender's Z is up, so engine (x, y, z) is Blender (x, -z, y).
"""
import json
import math
import os
import sys

import bpy
import mathutils
import numpy as np


def blender_point(point):
    return (point[0], -point[2], point[1])


def texture_node(tree, path):
    node = tree.nodes.new('ShaderNodeTexImage')
    node.image = bpy.data.images.load(path)
    node.image.colorspace_settings.name = 'sRGB'
    node.interpolation = 'Linear'
    return node


def make_material(index, spec, directory):
    material = bpy.data.materials.new('material%d' % index)
    material.use_nodes = True
    tree = material.node_tree
    bsdf = tree.nodes['Principled BSDF']
    color = spec.get('base_color', [0.8, 0.8, 0.8])
    emissive = spec.get('emissive', [0.0, 0.0, 0.0])
    bsdf.inputs['Base Color'].default_value = (color[0], color[1], color[2], 1.0)
    bsdf.inputs['Metallic'].default_value = spec.get('metallic', 0.0)
    bsdf.inputs['Roughness'].default_value = spec.get('roughness', 1.0)
    bsdf.inputs['Specular IOR Level'].default_value = 0.5 if spec.get('metallic', 0.0) > 0.0 else spec.get('specular', 0.0)
    bsdf.inputs['Emission Color'].default_value = (emissive[0], emissive[1], emissive[2], 1.0)
    bsdf.inputs['Emission Strength'].default_value = 1.0 if (max(emissive) > 0.0 or spec.get('emissive_texture')) else 0.0
    if spec.get('base_texture'):
        tree.links.new(texture_node(tree, os.path.join(directory, spec['base_texture'])).outputs['Color'], bsdf.inputs['Base Color'])
    if spec.get('emissive_texture'):
        tree.links.new(texture_node(tree, os.path.join(directory, spec['emissive_texture'])).outputs['Color'], bsdf.inputs['Emission Color'])
    return material


def make_object(index, spec, directory):
    mesh = bpy.data.meshes.new('mesh%d' % index)
    mesh.from_pydata([blender_point(p) for p in spec['positions']], [], [tuple(t) for t in spec['triangles']])
    mesh.update()
    if spec.get('uv'):
        layer = mesh.uv_layers.new(name='uv')
        for polygon in mesh.polygons:
            for loop in polygon.loop_indices:
                u, v = spec['uv'][mesh.loops[loop].vertex_index]
                layer.data[loop].uv = (u, v)
    if spec.get('normals'):
        for polygon in mesh.polygons:
            polygon.use_smooth = True
        mesh.normals_split_custom_set_from_vertices([blender_point(n) for n in spec['normals']])
    shape = bpy.data.objects.new(spec.get('name', 'object%d' % index), mesh)
    bpy.context.collection.objects.link(shape)
    mesh.materials.append(make_material(index, spec, directory))


def make_light(index, spec):
    if spec['type'] == 'sun':
        light = bpy.data.lights.new('light%d' % index, 'SUN')
        light.energy = spec['strength']
        light.angle = math.radians(spec.get('angle_degrees', 0.0))
        light_object = bpy.data.objects.new('light%d' % index, light)
        # a sun shines along its object's -Z
        toward = mathutils.Vector(blender_point(spec['direction'])).normalized()
        light_object.rotation_euler = toward.to_track_quat('-Z', 'Y').to_euler()
    else:
        light = bpy.data.lights.new('light%d' % index, 'POINT')
        light.energy = spec['power']
        light.shadow_soft_size = spec.get('radius', 0.0)
        light_object = bpy.data.objects.new('light%d' % index, light)
        light_object.location = blender_point(spec['location'])
    light.color = spec.get('color', [1.0, 1.0, 1.0])
    bpy.context.collection.objects.link(light_object)


def render(spec, directory, name, diffuse, glossy, samples):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for index, item in enumerate(spec['objects']):
        make_object(index, item, directory)
    for index, item in enumerate(spec.get('lights', [])):
        make_light(index, item)
    camera = bpy.data.cameras.new('camera')
    camera.sensor_fit = 'VERTICAL'
    camera.angle_y = math.radians(spec['camera']['fov_degrees'])
    camera_object = bpy.data.objects.new('camera', camera)
    camera_object.location = blender_point(spec['camera']['position'])
    look = mathutils.Vector(blender_point(spec['camera']['target'])) - camera_object.location
    camera_object.rotation_euler = look.to_track_quat('-Z', 'Y').to_euler()
    bpy.context.collection.objects.link(camera_object)
    scene = bpy.context.scene
    scene.camera = camera_object
    scene.world = bpy.data.worlds.new('sky')
    scene.world.use_nodes = True
    sky = spec.get('sky', {'color': [0.0, 0.0, 0.0], 'strength': 0.0})
    background = scene.world.node_tree.nodes['Background']
    background.inputs['Color'].default_value = (sky['color'][0], sky['color'][1], sky['color'][2], 1.0)
    background.inputs['Strength'].default_value = sky['strength']
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = samples
    scene.cycles.use_denoising = False
    scene.cycles.max_bounces = max(diffuse, glossy)
    scene.cycles.diffuse_bounces = diffuse
    scene.cycles.glossy_bounces = glossy
    scene.cycles.transmission_bounces = 0
    scene.cycles.caustics_reflective = glossy > 0
    scene.cycles.caustics_refractive = False
    scene.cycles.sample_clamp_indirect = 0.0
    scene.render.resolution_x, scene.render.resolution_y = spec['size']
    scene.render.resolution_percentage = 100
    scene.view_settings.view_transform = 'Standard'
    scene.render.image_settings.file_format = 'OPEN_EXR'
    path = os.path.join(directory, name)
    scene.render.filepath = path + '.exr'
    bpy.ops.render.render(write_still=True)
    image = bpy.data.images.load(path + '.exr')
    width, height = image.size
    pixels = np.empty(width * height * 4, dtype=np.float32)
    image.pixels.foreach_get(pixels)
    np.save(path + '.npy', pixels.reshape(height, width, 4)[::-1, :, :3])
    os.remove(path + '.exr')
    print('rendered', name, flush=True)


def main():
    arguments = sys.argv[sys.argv.index('--') + 1:]
    directory, only = arguments[0], set(arguments[1:])
    with open(os.path.join(directory, 'scene.json')) as handle:
        spec = json.load(handle)
    renders = spec.get('renders') or [{'name': 'reference', 'diffuse': 12, 'glossy': 8, 'samples': 1024}]
    for item in renders:
        if not only or item['name'] in only:
            render(spec, directory, item['name'], item.get('diffuse', 12), item.get('glossy', 8), item.get('samples', 1024))


main()
