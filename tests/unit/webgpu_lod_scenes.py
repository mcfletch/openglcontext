"""Scenes of levels of detail and impostors the WebGPU parity tests draw on both desktop GL and WebGPU.

An LOD node draws one of its levels, chosen by its distance from the camera (``LOD``) or by the share of the window it covers
(``ScreenCoverageLOD``).  The levels here differ in shape and colour, so that the picture says which was drawn: a red sphere, a green box, a blue cone.

An octahedral impostor is a card turned to the viewer that shows the baked view of an atlas which matches the direction it is seen from.  The atlases
here paint each tile a colour that names its row and column (or a disc in it), so that the picture says which tile was read.
"""
import numpy as np
from PIL import Image

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.imagedata import ImageDataTexture
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.unlitmaterial import UnlitMaterial

SIZE = (96, 96)


def lit(geometry, colour):
    material = basenodes.PhysicalMaterial(baseColor=colour, metallic=0.0, roughness=0.6)
    return basenodes.Shape(appearance=basenodes.Appearance(material=material), geometry=geometry)


def levels():
    return [
        lit(basenodes.Sphere(radius=1.0), (0.9, 0.15, 0.1)),
        lit(basenodes.Box(size=(1.6, 1.6, 1.6)), (0.1, 0.8, 0.2)),
        lit(basenodes.Cone(bottomRadius=0.9, height=1.8), (0.15, 0.3, 0.95)),
    ]


def floor():
    return basenodes.Transform(translation=(0, -1.6, 0), children=[lit(basenodes.Box(size=(14, 0.2, 14)), (0.7, 0.7, 0.7))])


def sun():
    return basenodes.DirectionalLight(direction=(-0.4, -1, -0.6), intensity=1.0)


def seen_from(distance):
    return basenodes.Viewpoint(position=(0, 0.5, distance), fieldOfView=0.9)


def by_distance(distance, ranges=(10.0, 20.0)):
    return [seen_from(distance), sun(), floor(), basenodes.LOD(level=levels(), range=list(ranges))]


def by_coverage(distance, coverage=(0.3, 0.1, 0.02)):
    return [seen_from(distance), sun(), floor(), basenodes.ScreenCoverageLOD(level=levels(), screenCoverage=list(coverage), radius=1.0)]


def a_distance_lod_near():
    return by_distance(5.0)


def a_distance_lod_in_the_middle():
    return by_distance(14.0)


def a_distance_lod_far():
    return by_distance(24.0)


def a_distance_lod_with_a_centre():
    """The distance is measured to the node's centre, three units behind the origin."""
    return [seen_from(8.0), sun(), floor(), basenodes.LOD(level=levels(), range=[10.0, 20.0], center=(0, 0, -5))]


def a_coverage_lod_near():
    return by_coverage(3.0)


def a_coverage_lod_in_the_middle():
    return by_coverage(9.0)


def a_coverage_lod_far():
    return by_coverage(30.0)


def a_coverage_lod_that_is_culled():
    """Below the last coverage nothing is drawn: the floor alone."""
    return by_coverage(6.0, coverage=(0.9, 0.8, 0.7))


def a_row_of_lods():
    """Five nodes along the line of sight, each choosing its own level."""
    row = [basenodes.Transform(translation=(0.8 * (index - 2), 0, -6.0 * index), children=[
        basenodes.LOD(level=levels(), range=[8.0, 18.0])]) for index in range(5)]
    return [seen_from(6.0), sun(), floor(), *row]


def a_distance_lod_in_a_scaled_group():
    """The coverage counts the group's scale: a node five times larger holds its detail five times farther out."""
    node = basenodes.ScreenCoverageLOD(level=levels(), screenCoverage=[0.3, 0.1, 0.02], radius=1.0)
    return [seen_from(30.0), sun(), floor(), basenodes.Transform(scale=(5, 5, 5), translation=(0, 3, 0), children=[node])]


def the_shadow_of_a_far_level():
    """The shadow map holds the level the camera chose, a box at this distance."""
    return [seen_from(24.0), basenodes.DirectionalLight(direction=(-0.4, -1, -0.6), intensity=1.0), floor(),
            basenodes.LOD(level=levels(), range=[10.0, 30.0])]


GRID = 4
ATLAS = 128


def atlas(disc=False):
    """An atlas of ``GRID`` views a side: each tile a flat colour naming its own column (red) and row (green), or a disc of it on a clear ground."""
    tile = ATLAS // GRID
    pixels = np.zeros((ATLAS, ATLAS, 4), dtype=np.uint8)
    pixels[..., 3] = 255
    rows, columns = np.mgrid[0:tile, 0:tile]
    inside = (rows - tile / 2.0 + 0.5) ** 2 + (columns - tile / 2.0 + 0.5) ** 2 <= (tile * 0.42) ** 2
    for row in range(GRID):
        for column in range(GRID):
            block = pixels[row * tile:(row + 1) * tile, column * tile:(column + 1) * tile]
            block[..., 0] = int(round((column + 0.5) / GRID * 255.0))
            block[..., 1] = int(round((row + 0.5) / GRID * 255.0))
            block[..., 2] = 128
            if disc:
                block[..., 3] = np.where(inside, 255, 0)
    return Image.fromarray(pixels, 'RGBA')


def card(size=1.0):
    positions = np.array([(-size, -size, 0), (size, -size, 0), (size, size, 0), (-size, size, 0)], 'f')
    texcoords = np.array([(0, 0), (1, 0), (1, 1), (0, 1)], 'f')
    normals = np.tile(np.array([0, 0, 1], 'f'), (4, 1))
    return PBRMesh(positions=positions, normals=normals, texcoords=texcoords, indices=np.array([0, 1, 2, 0, 2, 3], 'uint32'), solid=False)


def impostor(hemi=True, disc=False, lit_material=False, size=1.0):
    """A card wearing an atlas as an octahedral impostor: unlit by default, so that the colour is the tile's."""
    texture = ImageDataTexture(image=atlas(disc))
    if lit_material:
        material = basenodes.PhysicalMaterial(baseColor=(1, 1, 1), baseTexture=texture, octahedralViews=GRID, octahedralHemi=hemi, roughness=1.0)
    else:
        material = UnlitMaterial(emissiveColor=(1, 1, 1), emissiveTexture=texture, octahedralViews=GRID, octahedralHemi=hemi)
    appearance = basenodes.Appearance(material=material)
    if disc:
        appearance.alphaMode = 'MASK'
    return basenodes.Shape(geometry=card(size), appearance=appearance)


def turned(about, angle, *children, at=(0, 0, 0)):
    return basenodes.Transform(translation=at, rotation=(*about, angle), children=list(children))


def seen_from_in_front(distance=6.0, height=0.0):
    """A camera ``distance`` in front of the origin and ``height`` above it, looking at it."""
    return basenodes.Viewpoint(position=(0, height, distance), orientation=(1, 0, 0, -np.arctan2(height, distance)), fieldOfView=0.9)


def an_impostor_facing_the_camera():
    return [seen_from_in_front(), impostor()]


def an_impostor_turned_about_y():
    return [seen_from_in_front(), turned((0, 1, 0), 0.8, impostor())]


def an_impostor_turned_further():
    return [seen_from_in_front(), turned((0, 1, 0), 1.9, impostor())]


def an_impostor_turned_about_x():
    return [seen_from_in_front(), turned((1, 0, 0), 0.6, impostor())]


def an_impostor_seen_from_below():
    """Below the horizon a hemisphere atlas folds up onto the horizon; a full sphere reads the lower half."""
    return [seen_from_in_front(height=-5.0), turned((0, 1, 0), 0.5, impostor(hemi=True))]


def a_full_sphere_impostor_seen_from_below():
    return [seen_from_in_front(height=-5.0), turned((0, 1, 0), 0.5, impostor(hemi=False))]


def an_impostor_with_a_cut_out():
    """A disc in each tile on a clear ground, over a wall: the alpha mask leaves the wall between the discs' edge and the card's."""
    wall = basenodes.Transform(translation=(0, 0, -2), children=[lit(basenodes.Box(size=(8, 8, 0.2)), (0.6, 0.6, 0.7))])
    return [seen_from_in_front(), sun(), wall, impostor(disc=True)]


def a_lit_impostor():
    return [seen_from_in_front(), sun(), turned((0, 1, 0), 1.1, impostor(lit_material=True, disc=True))]


def a_scaled_impostor():
    return [seen_from_in_front(), basenodes.Transform(scale=(1.6, 1.6, 1.6), children=[turned((0, 1, 0), 0.8, impostor())])]


def a_field_of_impostors():
    """Six cards of one material, drawn as one instanced batch, each seen from its own direction."""
    spread = [turned((0, 1, 0), 0.5 * index, impostor(size=0.7), at=(-3.0 + 1.2 * index, 0.0, -0.8 * index)) for index in range(6)]
    return [seen_from_in_front(distance=9.0), *spread]


def an_impostor_as_the_last_level():
    """A chain whose coarsest level is the impostor, seen far enough for it to be drawn."""
    chain = basenodes.ScreenCoverageLOD(level=[lit(basenodes.Sphere(radius=1.0), (0.9, 0.15, 0.1)), impostor()], screenCoverage=[0.3, 0.0], radius=1.0)
    return [seen_from(30.0), sun(), chain]


IMPOSTOR_SCENES = {
    'an impostor facing the camera': an_impostor_facing_the_camera,
    'an impostor turned about y': an_impostor_turned_about_y,
    'an impostor turned further': an_impostor_turned_further,
    'an impostor turned about x': an_impostor_turned_about_x,
    'an impostor seen from below': an_impostor_seen_from_below,
    'a full sphere impostor seen from below': a_full_sphere_impostor_seen_from_below,
    'an impostor with a cut out': an_impostor_with_a_cut_out,
    'a lit impostor': a_lit_impostor,
    'a scaled impostor': a_scaled_impostor,
    'a field of impostors': a_field_of_impostors,
    'an impostor as the last level': an_impostor_as_the_last_level,
}

SCENES = {
    'a distance lod near': a_distance_lod_near,
    'a distance lod in the middle': a_distance_lod_in_the_middle,
    'a distance lod far': a_distance_lod_far,
    'a distance lod with a centre': a_distance_lod_with_a_centre,
    'a coverage lod near': a_coverage_lod_near,
    'a coverage lod in the middle': a_coverage_lod_in_the_middle,
    'a coverage lod far': a_coverage_lod_far,
    'a coverage lod that is culled': a_coverage_lod_that_is_culled,
    'a row of lods': a_row_of_lods,
    'a coverage lod in a scaled group': a_distance_lod_in_a_scaled_group,
    'the shadow of a far level': the_shadow_of_a_far_level,
}

SCENES.update(IMPOSTOR_SCENES)
DEFINITIONS = {name: {'ibl': 'off', 'tessellationLOD': False} for name in SCENES}
DEFINITIONS['the shadow of a far level'] = {'ibl': 'off', 'tessellationLOD': False, 'shadowCascades': 2}
