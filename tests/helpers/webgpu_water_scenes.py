"""Scenes of water the WebGPU parity tests draw on both desktop GL and WebGPU.

Water is a mesh built flat (``on_gpu=True``) that the vertex stage moves as the wave field says, with a ripple in the fragment
stage's normal, a planar reflection of the scene around it, and, for a camera inside it, the exponential fog of the medium.  The
scenes hold ``wave_time`` still, so that both APIs draw the same instant, and stand coloured shapes at the shore so that what the
sheet reflects has edges.
"""
import numpy as np

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.water import BREEZE, CHOPPY, FLOWING, LAKE, STILL
from OpenGLContext.scenegraph.water.submersion import apply, medium_fog
from OpenGLContext.scenegraph.water.surface import water_ribbon, water_surface

SIZE = (96, 96)


def lit(geometry, colour):
    material = basenodes.PhysicalMaterial(baseColor=colour, metallic=0.0, roughness=0.7)
    return basenodes.Shape(appearance=basenodes.Appearance(material=material), geometry=geometry)


def body(mesh):
    """A shape that wears the mesh's own water material."""
    return basenodes.Shape(appearance=mesh.appearance, geometry=mesh)


def sheet(style=STILL, when=0.0, extent=6.0, level=0.0, resolution=33, **named):
    return water_surface(-extent, extent, -extent, extent, level=level, resolution=resolution, style=style, when=when, on_gpu=True, **named)


def bed(depth=-1.5, extent=12.0, colour=(0.75, 0.65, 0.45)):
    return basenodes.Transform(translation=(0, depth, 0), children=[lit(basenodes.Box(size=(extent, 0.2, extent)), colour)])


def shore():
    """A red post and a green ball standing on the bed behind the water, and a blue crate to one side."""
    return [
        basenodes.Transform(translation=(-1.6, -0.2, -2.5), children=[lit(basenodes.Cylinder(radius=0.3, height=2.6), (0.9, 0.15, 0.1))]),
        basenodes.Transform(translation=(1.4, 0.3, -2.0), children=[lit(basenodes.Sphere(radius=0.7), (0.1, 0.75, 0.2))]),
        basenodes.Transform(translation=(3.2, -0.1, 0.4), children=[lit(basenodes.Box(size=(1.0, 1.2, 1.0)), (0.15, 0.3, 0.95))]),
    ]


def seen_from(position=(0, 3.0, 7.0), angle=-0.42, field=0.9):
    return basenodes.Viewpoint(position=position, orientation=(1, 0, 0, angle), fieldOfView=field)


def sun():
    return basenodes.DirectionalLight(direction=(-0.4, -1, -0.6), intensity=1.0)


def pond(style=STILL, when=0.0, **named):
    return [seen_from(), sun(), bed(), body(sheet(style, when, **named))]


def still_water():
    return pond(STILL)


def breeze_water():
    return pond(BREEZE, when=0.7)


def choppy_water():
    return pond(CHOPPY, when=1.3)


def flowing_water():
    return pond(FLOWING, when=2.1)


def choppy_water_later():
    return pond(CHOPPY, when=5.9)


def water_at_a_level():
    """A sheet half a metre up, so that the plane the reflection is made in is not the origin's."""
    return [seen_from(), sun(), bed(), body(sheet(STILL, level=0.5))]


def water_of_a_style_of_the_scene():
    """A higher, shorter wave, with its ripple tilting the normals harder."""
    style = CHOPPY.varied(name='storm', amplitude=0.8, wavelength=3.0, steepness=0.2)
    return pond(style, when=0.9)


def water_with_the_wave_built_in():
    """The wave in the vertices at the time, and no style for the card: a plain mesh."""
    mesh = water_surface(-6, 6, -6, 6, level=0.0, resolution=33, style=CHOPPY, when=1.3)
    return [seen_from(), sun(), bed(), body(mesh)]


def water_with_a_shore():
    return [seen_from(), sun(), bed(), *shore(), body(sheet(STILL))]


def choppy_water_with_a_shore():
    return [seen_from(), sun(), bed(), *shore(), body(sheet(CHOPPY, when=1.3))]


def a_lake_to_the_horizon():
    """A sheet 200 m across seen from near the surface: the ripple fades with the size of the pixel it lands in."""
    camera = basenodes.Viewpoint(position=(0, 1.5, 40.0), orientation=(1, 0, 0, -0.06), fieldOfView=0.9)
    far = [basenodes.Transform(translation=(x, 2.0, -60.0), children=[lit(basenodes.Cylinder(radius=3.0, height=8.0), (0.3, 0.35, 0.3))])
           for x in (-40.0, 10.0, 50.0)]
    mesh = water_surface(-100, 100, -100, 100, level=0.0, resolution=33, style=LAKE, when=2.0, on_gpu=True)
    return [camera, sun(), *far, body(mesh)]


def a_river():
    course = np.array([(-6.0, 0.0, -4.0), (-2.0, -0.1, -1.5), (1.0, -0.2, 0.5), (3.0, -0.3, 3.0), (6.0, -0.4, 4.0)])
    mesh = water_ribbon(course, width=3.0, style=FLOWING, when=1.7, on_gpu=True)
    return [seen_from(position=(0, 6.0, 8.0), angle=-0.6), sun(), bed(depth=-1.0, extent=20.0), body(mesh)]


def water_over_a_bed():
    """The sheet is blended, so the bed shows through it."""
    return [seen_from(position=(0, 6.0, 1.0), angle=-1.35), sun(), bed(depth=-0.6, colour=(0.9, 0.2, 0.2)), body(sheet(CHOPPY, when=0.4))]


def moving_water_casts_a_shadow():
    """The depth pass of a shadow map moves the sheet as the wave does, so the bed is shaded by the crests."""
    return [seen_from(position=(0, 3.0, 7.0), angle=-0.4), basenodes.DirectionalLight(direction=(-0.5, -1, -0.3), intensity=1.4),
            bed(depth=-0.9), body(sheet(CHOPPY.varied(name='high', amplitude=0.8), when=0.8))]


def a_camera_under_the_water():
    """The context's medium fog, as ``submerge`` sets it, with the view below the surface looking up."""
    fog = medium_fog()
    apply(fog, 'water')
    below = basenodes.Viewpoint(position=(0, -0.8, 5.0), orientation=(1, 0, 0, 0.25), fieldOfView=0.9)
    return [below, sun(), bed(depth=-1.5), *shore(), fog, body(sheet(STILL))]


def a_camera_under_the_slime():
    fog = medium_fog()
    apply(fog, 'slime')
    below = basenodes.Viewpoint(position=(0, -0.8, 5.0), orientation=(1, 0, 0, 0.1), fieldOfView=0.9)
    return [below, sun(), bed(depth=-1.5), *shore(), fog, body(sheet(CHOPPY, when=1.3))]


def a_camera_above_the_water_with_a_medium():
    """Dry air: the medium fog node is in the scene and switched off."""
    fog = medium_fog()
    apply(fog, '')
    return [seen_from(), sun(), bed(), *shore(), fog, body(sheet(STILL))]


SCENES = {
    'still water': still_water,
    'breeze water': breeze_water,
    'choppy water': choppy_water,
    'flowing water': flowing_water,
    'choppy water later': choppy_water_later,
    'water at a level': water_at_a_level,
    'water of a style of the scene': water_of_a_style_of_the_scene,
    'water with the wave built in': water_with_the_wave_built_in,
    'water with a shore': water_with_a_shore,
    'choppy water with a shore': choppy_water_with_a_shore,
    'a lake to the horizon': a_lake_to_the_horizon,
    'a river': a_river,
    'water over a bed': water_over_a_bed,
    'moving water casts a shadow': moving_water_casts_a_shadow,
    'a camera under the water': a_camera_under_the_water,
    'a camera under the slime': a_camera_under_the_slime,
    'a camera above the water with a medium': a_camera_above_the_water_with_a_medium,
}

DEFINITIONS = {name: {'ibl': 'full', 'reflectionViews': 4} for name in SCENES}
DEFINITIONS['moving water casts a shadow'] = {'ibl': 'full', 'reflectionViews': 4, 'shadowCascades': 2}
