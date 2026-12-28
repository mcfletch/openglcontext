"""Skinned meshes."""

import numpy as np

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from tests.helpers.scenes.basic import DEFINITIONS, SCENES, lit, sun
from tests.helpers.scenes.picking import PICK_POINTS, PICK_SCENES
from tests.helpers.scenes.shading_edges import WIRE_SCENES
from tests.helpers.scenes.shadow_casting import shadow_ground


def skinned_bar(pose=None, material=None, rings=9, height=4.0, three_joints=False):
    """A square bar standing on the y axis, skinned to joints at its base, middle and top.

    The vertices of the lower third follow joint 0, the upper third joint 1, and the rings between
    blend the two; ``pose`` is the list of joint matrices (row-vector, 4 by 4) the mesh is posed
    with, or None to leave it unposed.  With ``three_joints`` the top third follows joint 2 and the
    bar blends through the middle.
    """
    half = 0.6
    corners = [(-half, -half), (half, -half), (half, half), (-half, half)]
    outward = [(0, -1), (1, 0), (0, 1), (-1, 0)]
    positions, normals, tangents, texcoords, joints, weights = [], [], [], [], [], []
    for ring in range(rings):
        along = ring / (rings - 1)
        y = (along - 0.5) * height
        blend = float(np.clip((along - 0.35) / 0.3, 0.0, 1.0))
        for side in range(4):
            for corner, (x, z) in enumerate((corners[side], corners[(side + 1) % 4])):
                positions.append((x, y, z))
                normals.append((outward[side][0], 0.0, outward[side][1]))
                tangents.append((-outward[side][1], 0.0, outward[side][0], -1.0))
                texcoords.append((corner, along))
                if three_joints:
                    joints.append((0, 1, 2, 0))
                    weights.append((max(0.0, 1.0 - 2.0 * along), 1.0 - abs(2.0 * along - 1.0), max(0.0, 2.0 * along - 1.0), 0.0))
                else:
                    joints.append((0, 1, 0, 0))
                    weights.append((1.0 - blend, blend, 0.0, 0.0))
    indices = []
    for ring in range(rings - 1):
        for side in range(4):
            a = ring * 8 + side * 2
            b = (ring + 1) * 8 + side * 2
            indices += [a, b + 1, a + 1, a, b, b + 1]
    mesh = PBRMesh(
        positions=np.array(positions, 'f'), normals=np.array(normals, 'f'), tangents=np.array(tangents, 'f'),
        texcoords=np.array(texcoords, 'f'),
        indices=np.array(indices, 'u4'), skin_joints=np.array(joints, 'u4'), skin_weights=np.array(weights, 'f'))
    if pose is not None:
        mesh.set_skin_matrices(np.array(pose, dtype=np.float64))
    material = material or basenodes.PhysicalMaterial(baseColor=(0.8, 0.5, 0.2), metallic=0.0, roughness=0.5)
    return basenodes.Shape(appearance=basenodes.Appearance(material=material), geometry=mesh)


def bar_camera():
    """A view that fills the picture with a bar four units tall."""
    return basenodes.Viewpoint(position=(0, 0, 6), fieldOfView=0.8)


def bend(angle, about=(0.0, 0.0, 0.0), slide=(0.0, 0.0, 0.0)):
    """A row-vector joint matrix that turns by ``angle`` about the z axis through ``about`` and then slides."""
    cos, sin = np.cos(angle), np.sin(angle)
    turn = np.eye(4)
    turn[:2, :2] = ((cos, sin), (-sin, cos))
    before = np.eye(4)
    before[3, :3] = -np.asarray(about)
    after = np.eye(4)
    after[3, :3] = np.asarray(about) + np.asarray(slide)
    return before @ turn @ after


def a_skinned_bar_bent_at_the_middle():
    return [bar_camera(), sun(), skinned_bar([np.eye(4), bend(0.9)])]


def a_skinned_bar_before_it_is_posed():
    return [bar_camera(), sun(), skinned_bar(None)]


def a_skinned_bar_in_the_rest_pose():
    return [bar_camera(), sun(), skinned_bar([np.eye(4), np.eye(4)])]


def a_skinned_bar_with_three_joints():
    return [bar_camera(), sun(), skinned_bar([np.eye(4), bend(0.5, slide=(0.3, 0.0, 0.0)), bend(-0.7, about=(0.0, 1.0, 0.0))], three_joints=True)]


def a_moved_skinned_bar():
    return [bar_camera(), sun(), basenodes.Transform(translation=(0.8, -0.3, 0), rotation=(0, 1, 0, 0.7), scale=(1.2, 0.8, 1.0), children=[
        skinned_bar([np.eye(4), bend(-0.8, slide=(0, 0.2, 0))])])]


def two_skinned_bars_in_two_poses():
    """One shape's mesh posed twice over: two bars of their own meshes beside each other."""
    left = basenodes.Transform(translation=(-1.2, 0, 0), children=[skinned_bar([np.eye(4), bend(0.9)])])
    right = basenodes.Transform(translation=(1.2, 0, 0), children=[skinned_bar([np.eye(4), bend(-0.5)])])
    return [bar_camera(), sun(), left, right]


def a_skinned_bar_with_a_normal_map():
    texture = basenodes.PixelTexture(image=[2, 2, 3, 0x8080FF, 0xB0B0FF, 0x5050FF, 0x8080FF])
    material = basenodes.PhysicalMaterial(baseColor=(0.8, 0.8, 0.8), metallic=0.0, roughness=0.5, normalTexture=texture)
    return [bar_camera(), sun(), skinned_bar([np.eye(4), bend(0.9)], material=material)]


def a_skinned_bar_with_a_texture():
    texture = basenodes.PixelTexture(image=[2, 2, 3, 0xFF0000, 0x00FF00, 0x0000FF, 0xFFFF00])
    material = basenodes.PhysicalMaterial(baseColor=(1, 1, 1), metallic=0.0, roughness=0.5, baseTexture=texture)
    return [bar_camera(), sun(), skinned_bar([np.eye(4), bend(0.9)], material=material)]


def a_skinned_bar_in_glass():
    material = basenodes.PhysicalMaterial(baseColor=(0.2, 0.7, 0.9), metallic=0.0, roughness=0.3, transparency=0.5)
    return [bar_camera(), sun(), lit(basenodes.Box(size=(3, 3, 3)), (0.1, 0.6, 0.2)), skinned_bar([np.eye(4), bend(0.9)], material=material)]


def the_shadow_of_a_skinned_bar():
    bar = skinned_bar([np.eye(4), bend(1.1, about=(0.0, 0.0, 0.0))])
    bar.castShadow = True
    return shadow_ground(basenodes.Transform(translation=(0, -0.5, 0), children=[bar]))


def skinned_bars_of_their_own(count=6):
    """``count`` bars, each its own geometry with the same vertices, joints and weights, each in a pose of its own."""
    shapes = [basenodes.Transform(translation=(-3.0 + 1.2 * index, 0.0, 0.0), scale=(0.5, 0.5, 0.5), children=[
        skinned_bar([np.eye(4), bend(0.2 * index)])]) for index in range(count)]
    return [basenodes.Viewpoint(position=(0, 0, 9), fieldOfView=0.8), sun(), *shapes]


def the_shadows_of_skinned_bars_of_their_own(count=5):
    """Bars of one build, each in a pose of its own, casting onto a floor."""
    bars = []
    for index in range(count):
        bar = skinned_bar([np.eye(4), bend(0.25 * index - 0.4)])
        bar.castShadow = True
        bars.append(basenodes.Transform(translation=(-3.0 + 1.5 * index, -0.5, 0.2 * index), scale=(0.5, 0.5, 0.5), children=[bar]))
    return shadow_ground(*bars)


SKIN_SCENES = {
    'six skinned bars of their own in six poses': skinned_bars_of_their_own,
    'the shadows of skinned bars of their own': the_shadows_of_skinned_bars_of_their_own,
    'a skinned bar bent at the middle': a_skinned_bar_bent_at_the_middle,
    'a skinned bar before it is posed': a_skinned_bar_before_it_is_posed,
    'a skinned bar in the rest pose': a_skinned_bar_in_the_rest_pose,
    'a skinned bar of three joints': a_skinned_bar_with_three_joints,
    'a moved skinned bar': a_moved_skinned_bar,
    'two skinned bars in two poses': two_skinned_bars_in_two_poses,
    'a skinned bar with a normal map': a_skinned_bar_with_a_normal_map,
    'a skinned bar with a texture': a_skinned_bar_with_a_texture,
    'a skinned bar of glass': a_skinned_bar_in_glass,
    'the shadow of a skinned bar': the_shadow_of_a_skinned_bar,
}
SCENES.update(SKIN_SCENES)


def a_skinned_bar_in_wireframe():
    """A bar bent at the middle drawn as the edges of its triangles, in its pose."""
    return [bar_camera(), sun(), skinned_bar([np.eye(4), bend(0.9)])]


def a_skinned_bar_as_points():
    return [bar_camera(), sun(), skinned_bar([np.eye(4), bend(0.9)])]


def a_skinned_bar_in_wireframe_of_two_poses():
    """Two bars sharing the pose of one palette range each, drawn as edges: each in its own pose."""
    first = basenodes.Transform(translation=(-1.6, 0, 0), children=[skinned_bar([np.eye(4), bend(0.9)])])
    second = basenodes.Transform(translation=(1.6, 0, 0), children=[skinned_bar([np.eye(4), bend(-0.6)])])
    return [bar_camera(), sun(), first, second]


def skinned_placements(pose, count=3):
    """One skinned bar put down ``count`` times along x, a little smaller each time."""
    from OpenGLContext.scenegraph.instancedshape import InstancedShape, placement_matrices

    bar = skinned_bar(pose)
    where = np.stack([np.linspace(-2.4, 2.4, count), np.zeros(count), np.linspace(0.0, -1.0, count)], axis=1)
    scale = np.linspace(1.0, 0.7, count)[:, None].repeat(3, 1)
    return InstancedShape(geometry=bar.geometry, appearance=bar.appearance, placements=placement_matrices(translations=where, scales=scale))


def a_skinned_bar_at_three_placements():
    return [basenodes.Viewpoint(position=(0, 0, 9), fieldOfView=0.8), sun(), skinned_placements([np.eye(4), bend(0.9)])]


def a_skinned_bar_at_three_placements_before_it_is_posed():
    return [basenodes.Viewpoint(position=(0, 0, 9), fieldOfView=0.8), sun(), skinned_placements(None)]


def five_skinned_bars_of_one_mesh():
    """Five shapes that share one posed mesh: one instanced draw, each bar in the one pose."""
    bar = skinned_bar([np.eye(4), bend(0.9)])
    shapes = [basenodes.Transform(translation=(-2.4 + 1.2 * index, 0.0, -0.4 * index), scale=(0.6, 0.6, 0.6), children=[
        basenodes.Shape(appearance=bar.appearance, geometry=bar.geometry)]) for index in range(5)]
    return [basenodes.Viewpoint(position=(0, 0, 9), fieldOfView=0.8), sun(), *shapes]


def the_shadow_of_a_skinned_bar_at_three_placements():
    ground = basenodes.Transform(translation=(0, -2.5, 0), children=[skinned_placements([np.eye(4), bend(0.9)])])
    return shadow_ground(ground)


SKIN_PLACEMENT_SCENES = {
    'a skinned bar in wireframe': a_skinned_bar_in_wireframe,
    'points of a skinned bar': a_skinned_bar_as_points,
    'a skinned bar in wireframe of two poses': a_skinned_bar_in_wireframe_of_two_poses,
    'a skinned bar at three placements': a_skinned_bar_at_three_placements,
    'a skinned bar at three placements before it is posed': a_skinned_bar_at_three_placements_before_it_is_posed,
    'the shadow of a skinned bar at three placements': the_shadow_of_a_skinned_bar_at_three_placements,
    'five skinned bars of one mesh': five_skinned_bars_of_one_mesh,
}
SCENES.update(SKIN_PLACEMENT_SCENES)
DEFINITIONS['a skinned bar in wireframe'] = {'shading': 'wireframe'}
DEFINITIONS['points of a skinned bar'] = {'shading': 'point'}
DEFINITIONS['a skinned bar in wireframe of two poses'] = {'shading': 'wireframe'}
DEFINITIONS['the shadow of a skinned bar at three placements'] = {'shadowCascades': 2}
WIRE_SCENES['a skinned bar in wireframe'] = a_skinned_bar_in_wireframe
WIRE_SCENES['points of a skinned bar'] = a_skinned_bar_as_points
WIRE_SCENES['a skinned bar in wireframe of two poses'] = a_skinned_bar_in_wireframe_of_two_poses


def pick_a_skinned_bar():
    """A bar bent at its middle in front of a wall: the points over the bent bar find it, and those over where it stood at rest find the wall."""
    wall = basenodes.Transform(translation=(0.0, 0.0, -3.0), children=[lit(basenodes.Box(size=(14.0, 10.0, 0.2)), (0.5, 0.5, 0.6))])
    return [bar_camera(), sun(), skinned_bar([np.eye(4), bend(0.9)]), wall]


PICK_SCENES['a skinned bar'] = pick_a_skinned_bar
PICK_POINTS['a skinned bar'] = [(x, y) for y in range(6, 96, 12) for x in range(6, 96, 12)]
