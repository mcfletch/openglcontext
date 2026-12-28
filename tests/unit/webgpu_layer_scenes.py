"""Scenes of the layer nodes (terrain, vegetation, particles, the overlay, splats, volumes) the WebGPU parity tests draw on GL and WebGPU.

The layers draw through programs of their own, so each scene stands the layer in a small world and compares the
pictures of the two APIs.  Their pictures are made of textures written in code (:func:`material_files`), so no
scene reads a downloaded material.
"""
import os
import tempfile

import numpy as np
from PIL import Image

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.terrain.heightfield import HeightField
from OpenGLContext.scenegraph.terrain.splat import SplatTerrain

SIZE = (96, 96)

_DIRECTORY = []


def material_files():
    """The detail pictures of four layers (colour and normal each), written once: ``{name: {'color': path, 'normal': path}}``."""
    if not _DIRECTORY:
        _DIRECTORY.append(tempfile.mkdtemp(prefix='webgpu-layers-'))
    directory = _DIRECTORY[0]
    found = {}
    rng = np.random.default_rng(7)
    for index, (name, base) in enumerate((('grass', (60, 130, 50)), ('rock', (130, 125, 120)), ('dirt', (120, 85, 55)), ('sand', (200, 180, 120)))):
        colour = os.path.join(directory, name + '.png')
        normal = os.path.join(directory, name + '_n.png')
        if not os.path.exists(colour):
            noise = rng.integers(-40, 40, (64, 64, 1))
            picture = np.clip(np.array(base)[None, None, :] + noise, 0, 255).astype(np.uint8)
            picture[::8] = (picture[::8] * 0.6).astype(np.uint8)
            Image.fromarray(np.dstack([picture, np.full((64, 64, 1), 255, np.uint8)]), 'RGBA').save(colour)
            slope = np.zeros((64, 64, 4), np.uint8)
            slope[..., 0] = 128 + (np.sin(np.arange(64) * (0.4 + 0.2 * index))[None, :] * 60).astype(np.int32)
            slope[..., 1] = 128 + (np.cos(np.arange(64) * 0.3)[:, None] * 50).astype(np.int32)
            slope[..., 2] = 255
            slope[..., 3] = 255
            Image.fromarray(slope, 'RGBA').save(normal)
        found[name] = {'color': colour, 'normal': normal}
    return found


def lit(geometry, colour=(0.7, 0.7, 0.7)):
    material = basenodes.PhysicalMaterial(baseColor=colour, metallic=0.0, roughness=0.8)
    return basenodes.Shape(appearance=basenodes.Appearance(material=material), geometry=geometry)


def hills(extent=16.0, relief=3.0, resolution=17):
    axis = np.linspace(0.0, 1.0, resolution)
    x, z = np.meshgrid(axis, axis)
    grid = 0.5 + 0.35 * np.sin(x * 5.0) * np.cos(z * 4.0) + 0.15 * np.sin(x * 11.0 + z * 7.0)
    return HeightField(np.clip(grid, 0.0, 1.0), extent, relief)


def control(layers, resolution=32):
    """A control map that blends ``layers`` (1 to 4) along the x axis and by a ring about the middle."""
    axis = np.linspace(0.0, 1.0, resolution)
    x, z = np.meshgrid(axis, axis)
    weights = np.zeros((resolution, resolution, 4))
    for channel in range(layers):
        centre = (channel + 0.5) / layers
        weights[..., channel] = np.clip(1.0 - np.abs(x - centre) * layers * 0.9, 0.05, 1.0) * (0.6 + 0.4 * np.cos(z * 6.0 + channel))
    weights /= np.maximum(weights.sum(axis=2, keepdims=True), 1e-6)
    return Image.fromarray((weights * 255).astype(np.uint8), 'RGBA')


def view(height=9.0, distance=14.0):
    return basenodes.Viewpoint(position=(0, height, distance), orientation=(1, 0, 0, -np.arctan2(height - 1.0, distance)), fieldOfView=0.9)


def sun():
    return basenodes.DirectionalLight(direction=(-0.5, -1, -0.4), intensity=1.0)


def ground(layers=2, canopy=None, **named):
    names = ['grass', 'rock', 'dirt', 'sand'][:layers]
    files = material_files()
    terrain = SplatTerrain(hills(), names, control(layers), material_fn=lambda name, _resolution: files[name], canopy=canopy, **named)
    return basenodes.Shape(geometry=terrain)


def one_layer():
    return [view(), sun(), ground(1)]


def two_layers():
    return [view(), sun(), ground(2)]


def four_layers():
    return [view(), sun(), ground(4)]


def under_canopy():
    trees = np.array([[x, 0.0, z] for x in (-5.0, 0.0, 4.0) for z in (-4.0, 1.0, 5.0)], 'd')
    return [view(), sun(), ground(2, canopy=trees)]


def a_tilted_ground():
    placed = basenodes.Transform(translation=(1.5, -0.5, -1.0), rotation=(0, 1, 0, 0.5), children=[ground(3)])
    return [view(), sun(), placed]


def in_fog():
    return [view(), sun(), basenodes.Fog(color=(0.7, 0.75, 0.85), fogType='EXPONENTIAL', visibilityRange=40), ground(2)]


def in_linear_fog():
    return [view(), sun(), basenodes.Fog(color=(0.7, 0.75, 0.85), fogType='LINEAR', visibilityRange=30), ground(2)]


def a_tile_of_a_streamed_ground():
    """A mesh drawn with a world's ground shading, placed away from the origin by its tile's transform."""
    from OpenGLContext.scenegraph.terrain.ground import GroundPatch, GroundShading

    files = material_files()
    field = hills()
    shading = GroundShading(extent=32.0, layers=['grass', 'rock'], control=control(2), shading=np.ones((8, 8), 'f'),
                            material_fn=lambda name, _resolution: files[name])
    vertices, indices = field.mesh()
    model = np.eye(4)
    model[3, :3] = (6.0, 0.0, -2.0)
    patch = GroundPatch(shading, vertices, indices, model=model)
    placed = basenodes.Transform(translation=(6.0, 0.0, -2.0), children=[basenodes.Shape(geometry=patch)])
    return [view(distance=20.0), sun(), placed]


def close_to_the_ground():
    """The camera 0.3 m above flat ground, so that each texel of a detail layer is several pixels."""
    flat = SplatTerrain(HeightField(np.zeros((9, 9)), 16.0, 1.0), ['grass', 'rock'], control(2),
                        material_fn=lambda name, _resolution: material_files()[name])
    return [basenodes.Viewpoint(position=(0, 0.3, 0), orientation=(1, 0, 0, -1.2), fieldOfView=0.9), sun(), basenodes.Shape(geometry=flat)]


def casting_a_shadow():
    floor = basenodes.Transform(translation=(0, -2.0, 0), children=[lit(basenodes.Box(size=(30, 0.2, 30)))])
    light = basenodes.DirectionalLight(direction=(-0.6, -1, -0.2), intensity=1.0, shadows=True)
    return [view(height=14.0, distance=18.0), light, floor, ground(2)]


# -- vegetation ---------------------------------------------------------------------------------------

def leaf_texture(name='leaf', size=64):
    """A picture of a green blob with a transparent surround, as an alpha cutout reads it."""
    directory = (_DIRECTORY or [tempfile.mkdtemp(prefix='webgpu-layers-')])[0]
    if not _DIRECTORY:
        _DIRECTORY.append(directory)
    path = os.path.join(directory, name + '.png')
    if not os.path.exists(path):
        y, x = np.mgrid[0:size, 0:size] / (size - 1.0)
        inside = ((x - 0.5) ** 2 / 0.16 + (y - 0.55) ** 2 / 0.3) < 1.0
        picture = np.zeros((size, size, 4), np.uint8)
        picture[..., 0] = 40 + (60 * y).astype(np.uint8)
        picture[..., 1] = 110 + (90 * x).astype(np.uint8)
        picture[..., 2] = 30
        picture[..., 3] = np.where(inside, 255, 0)
        Image.fromarray(picture, 'RGBA').save(path)
    return path


def scatter(count, spread=10.0, seed=3, height=(0.8, 1.6)):
    rng = np.random.default_rng(seed)
    positions = np.zeros((count, 3), np.float32)
    positions[:, 0] = rng.uniform(-spread, spread, count)
    positions[:, 2] = rng.uniform(-spread, spread, count)
    return positions, rng.uniform(0, 6.28, count).astype(np.float32), rng.uniform(*height, count).astype(np.float32)


def floor(size=40.0, depth=-0.05):
    return basenodes.Transform(translation=(0, depth, 0), children=[lit(basenodes.Box(size=(size, 0.1, size)), (0.35, 0.3, 0.2))])


def seen_from(position=(0, 4.0, 14.0), pitch=-0.3, field=0.9):
    return basenodes.Viewpoint(position=position, orientation=(1, 0, 0, pitch), fieldOfView=field)


def cards(count=120, **named):
    from OpenGLContext.scenegraph.vegetation.billboards import InstancedBillboards

    positions, yaws, scales = scatter(count)
    return basenodes.Shape(geometry=InstancedBillboards(positions, yaws, scales, leaf_texture(), **named))


def clump_mesh():
    """Two crossed quads, one unit high."""
    corners = []
    for angle in (0.0, np.pi / 2):
        c, s = np.cos(angle), np.sin(angle)
        for x, y, u, v in ((-0.5, 0, 0, 1), (0.5, 0, 1, 1), (0.5, 1, 1, 0), (-0.5, 1, 0, 0)):
            corners.append((x * c, y, x * s, 0.0, 0.0, 1.0, u, v))
    data = np.array(corners, np.float32)
    indices = np.array([0, 1, 2, 0, 2, 3, 4, 5, 6, 4, 6, 7], np.uint32)
    return data[:, :3], data[:, 3:6], data[:, 6:8], indices


def clumps(count=100, **named):
    from OpenGLContext.scenegraph.vegetation.clumps import InstancedClumps

    P, N, UV, idx = clump_mesh()
    node = InstancedClumps(P, N, UV, idx, leaf_texture(), **named)
    positions, yaws, scales = scatter(count, seed=5)
    node.update_instances(positions, yaws, scales)
    return basenodes.Shape(geometry=node)


def trees(count=30, **named):
    """Trees drawn as meshes: a trunk of two crossed quads and a crown of two more, with the leaf picture on each."""
    from OpenGLContext.scenegraph.vegetation.nearmesh import InstancedMeshLOD

    directory = (_DIRECTORY or [tempfile.mkdtemp(prefix='webgpu-layers-')])[0]
    if not _DIRECTORY:
        _DIRECTORY.append(directory)
    P, N, UV, idx = clump_mesh()
    crown = P * np.array([2.0, 1.5, 2.0], np.float32) + np.array([0, 1.2, 0], np.float32)
    path = os.path.join(directory, 'tree.npz')
    np.savez(path, op=P * np.array([0.4, 3.0, 0.4], np.float32), on=N, ou=UV, oi=idx, bp=crown, bn=N, bu=UV, bi=idx)
    species = [dict(npz=path, o_keys=('op', 'on', 'ou', 'oi'), o_tex=leaf_texture('trunk'), b_keys=('bp', 'bn', 'bu', 'bi'), b_tex=leaf_texture())]
    positions, yaws, scales = scatter(count, spread=8.0, seed=9, height=(1.0, 1.6))
    node = InstancedMeshLOD(positions, yaws, scales, species, **named)
    node.update(0.0, 0.0, radius=30.0)
    return basenodes.Shape(geometry=node)


def some_cards():
    return [seen_from(), sun(), floor(), cards()]


def impostor_cards():
    return [seen_from(), sun(), floor(), cards(near_fade=True)]


def grass_cards():
    return [seen_from(position=(0, 1.5, 6.0), pitch=-0.2), sun(), floor(), cards(count=300, far_fade=14.0, near_cut=3.0, sun_level=0.3)]


def cards_in_a_disc():
    node = cards()
    node.geometry.disc = (2.0, -1.0, 6.0)
    return [seen_from(), sun(), floor(), node]


def cards_not_culled():
    return [seen_from(), sun(), floor(), cards(cull=False)]


def cards_in_a_narrow_view():
    return [seen_from(field=0.3, pitch=-0.15), sun(), floor(), cards(count=400)]


def cards_with_shade():
    node = cards()
    count = len(node.geometry.pos)
    node.geometry.update_instances(node.geometry.pos, node.geometry.yaws, node.geometry.scales, np.linspace(0.0, 1.0, count))
    return [seen_from(), sun(), floor(), node]


def cards_in_fog():
    return [seen_from(), sun(), basenodes.Fog(color=(0.7, 0.75, 0.85), fogType='EXPONENTIAL', visibilityRange=30), floor(), cards()]


def some_clumps():
    return [seen_from(), sun(), floor(), clumps()]


def faded_clumps():
    return [seen_from(), sun(), floor(), clumps(fade_start=8.0, fade_end=14.0, cut_start=3.0, cut_end=6.0)]


def some_trees():
    return [seen_from(position=(0, 5.0, 14.0)), sun(), floor(), trees()]


def trees_casting_shadows():
    light = basenodes.DirectionalLight(direction=(-0.6, -1, -0.3), intensity=1.0, shadows=True)
    return [seen_from(position=(0, 7.0, 12.0), pitch=-0.5), light, floor(), trees()]


VEGETATION = {
    'cards': some_cards,
    'cards as tree impostors': impostor_cards,
    'grass cards dissolving by distance': grass_cards,
    'cards in a disc': cards_in_a_disc,
    'cards that are not culled': cards_not_culled,
    'cards in a narrow view': cards_in_a_narrow_view,
    'cards in shade': cards_with_shade,
    'cards in fog': cards_in_fog,
    'grass clumps': some_clumps,
    'grass clumps that dither out': faded_clumps,
    'tree meshes': some_trees,
    'tree meshes casting shadows': trees_casting_shadows,
}


# -- particles ----------------------------------------------------------------------------------------

class FrozenClock:
    """A particle system's clock that never advances, so both APIs draw the particles the burst made."""

    def step(self, now):
        return 0.0


def emitter(**named):
    """A burst of particles over a square, frozen where it started: the emitter's source is a point and the speed throws them apart."""
    from OpenGLContext.scenegraph.particles import ParticleEmitter

    settings = dict(rate=0.0, burst=80, lifetime=100.0, lifetimeVariation=0.0, speed=0.0, spread=3.1, gravity=(0, 0, 0),
                    size=0.6, endSize=0.6, sizeVariation=0.4, seed=11, spin=1.0, spinVariation=1.0)
    settings.update(named)
    node = ParticleEmitter(**settings)
    node._clock = FrozenClock()
    # A burst at a few places, so that the particles are spread about the view.
    for x, y in ((-2.0, 1.0), (1.5, -0.5), (0.0, 2.0)):
        node.burst_at((x, y, 0.0), count=settings['burst'] // 3)
    pool = node.pool
    pool.age[:pool.live] = np.linspace(0.0, 90.0, pool.live)
    return node


def particle_view(distance=9.0):
    return basenodes.Viewpoint(position=(0, 0.5, distance), fieldOfView=0.9)


def additive_sprites():
    return [particle_view(), emitter(blending='additive')]


def alpha_sprites():
    return [particle_view(), lit(basenodes.Box(size=(5, 1, 1)), (0.3, 0.3, 0.9)), emitter(blending='alpha', alpha=0.8, endAlpha=0.2)]


def ramped_sprites():
    return [particle_view(), emitter(blending='alpha', colorKey=[0, 1], colorRamp=basenodes.Color(color=[(0, 1, 0), (1, 0, 0)]), size=0.5, endSize=1.1)]


def streaks():
    return [particle_view(), emitter(shape='line', blending='alpha', size=1.2, endSize=1.2, speed=0.5)]


def textured_sprites():
    path = leaf_texture('sprite')
    return [particle_view(), emitter(blending='alpha', texture=path, size=1.0, endSize=1.0)]


def sprites_in_front_of_a_box():
    return [particle_view(), lit(basenodes.Box(size=(2, 2, 2)), (0.6, 0.3, 0.2)), sun(), emitter(blending='additive')]


def sprites_of_a_local_system():
    node = emitter(worldSpace=False, burst=30)
    return [particle_view(), basenodes.Transform(translation=(1.0, -1.0, 0.5), rotation=(0, 0, 1, 0.5), children=[node])]


def sprites_cut_by_a_plane():
    """Half the particles are on each side of x = 0.5: a ClipPlane clips a particle whole, by its centre."""
    return [particle_view(), basenodes.Group(children=[basenodes.ClipPlane(plane=(1.0, 0.0, 0.0, -0.5)), emitter(blending='additive')])]


def sprites_cut_by_a_turned_plane():
    node = basenodes.Transform(rotation=(0, 0, 1, 0.6), children=[basenodes.ClipPlane(plane=(0.0, 1.0, 0.0, 0.2)), emitter(blending='alpha', alpha=0.8, endAlpha=0.5)])
    return [particle_view(), node]


def sprites_beside_a_clipped_group():
    """The system outside the group is not clipped."""
    clipped = basenodes.Transform(translation=(0, 1.5, 0), children=[basenodes.ClipPlane(plane=(-1.0, 0.0, 0.0, 0.0)), emitter(blending='additive')])
    free = basenodes.Transform(translation=(0, -1.5, 0), children=[emitter(blending='additive', seed=3)])
    return [particle_view(), clipped, free]


def streaks_cut_by_a_plane():
    return [particle_view(), basenodes.Group(children=[basenodes.ClipPlane(plane=(1.0, 0.0, 0.0, 0.0)),
                                                     emitter(shape='line', blending='alpha', size=1.2, endSize=1.2, speed=0.5)])]


def sprites_of_a_local_system_cut_by_a_plane():
    node = emitter(worldSpace=False, burst=30)
    return [particle_view(), basenodes.Group(children=[basenodes.ClipPlane(plane=(1.0, 0.0, 0.0, 0.0)), basenodes.Transform(
        translation=(1.0, -1.0, 0.5), rotation=(0, 0, 1, 0.5), children=[node])])]


def x3d_quads_cut_by_a_plane():
    return x3d_document('<Group><ClipPlane plane="1 0 0 0"/>' + SYSTEM % ('QUAD', '3 3', RED % ('0', '')) + '</Group>', LIGHT)


def x3d_document(system, scene=''):
    from OpenGLContext.loaders.loader import Loader

    text = '<X3D version="4.0"><Scene><NavigationInfo headlight="false"/><Viewpoint position="0 0 9" fieldOfView="0.9"/>%s%s</Scene></X3D>' % (scene, system)
    return Loader.loads(text.encode('utf-8'), 'scene.x3d')


SYSTEM = ('<ParticleSystem geometryType="%s" particleSize="%s" maxParticles="6" particleLifetime="100" lifetimeVariation="0">%s'
          '<ExplosionEmitter containerField="emitter" speed="0"/></ParticleSystem>')
RED = '<Appearance><Material diffuseColor="1 0 0" transparency="%s"/>%s</Appearance>'


LIGHT = '<DirectionalLight direction="0 0 -1"/>'


def x3d_quads():
    return x3d_document(SYSTEM % ('QUAD', '3 3', RED % ('0', '')), LIGHT)


def x3d_translucent_sprites():
    return x3d_document(SYSTEM % ('SPRITE', '3 3', RED % ('0.5', '')), LIGHT)


def x3d_quads_under_a_point_light():
    material = '<Appearance><Material diffuseColor="0.8 0.8 0.2" specularColor="1 1 1" shininess="0.5"/></Appearance>'
    return x3d_document(SYSTEM % ('QUAD', '5 5', material), '<PointLight location="2 2 3" color="0.4 0.7 1"/><DirectionalLight direction="0 -1 -1" intensity="0.4"/>')


def x3d_textured_quads():
    texture = '<PixelTexture image="2 2 3 0xFF0000 0x00FF00 0x0000FF 0xFFFF00"/>'
    return x3d_document(SYSTEM % ('QUAD', '4 4', '<Appearance>%s</Appearance>' % texture))


def x3d_moved_texture():
    texture = '<PixelTexture image="2 1 3 0xFF0000 0x00FF00"/><TextureTransform translation="0.5 0"/>'
    return x3d_document(SYSTEM % ('QUAD', '4 4', '<Appearance>%s</Appearance>' % texture))


def x3d_points():
    return x3d_document(SYSTEM % ('POINT', '1 1', '<Appearance><Material emissiveColor="0 1 0" diffuseColor="0 1 0"/>'
                                  '<PointProperties pointSizeScaleFactor="12" pointSizeMinValue="1" pointSizeMaxValue="30" '
                                  'attenuation="1 0 0"/></Appearance>'))


def streaks_of_a_system(width):
    """Six particles of a LINE system, placed by hand with velocities that point their lines, and a system that does not step them."""
    from OpenGLContext.scenegraph.x3dparticles import ParticleSystem

    properties = basenodes.LineProperties(linewidthScaleFactor=width, applied=True) if width > 1 else None
    appearance = basenodes.Appearance(material=basenodes.Material(emissiveColor=(1, 1, 0), diffuseColor=(1, 1, 0)), lineProperties=properties)
    system = ParticleSystem(geometryType='LINE', particleSize=(4.0, 4.0), maxParticles=6, particleLifetime=100.0, appearance=appearance)
    positions = np.array([(-2.5, 1.5, 0), (-1.0, -1.5, 0), (0.5, 1.0, 0), (2.0, -1.0, 0), (3.0, 2.0, 0), (-3.0, -2.0, 0)], np.float32)
    # A line of one pixel is axis-aligned, where the two rasterisers' rules for a line's pixels agree.
    velocities = np.array([(1, 0, 0), (0, 1, 0), (0, 1, 0), (1, 0, 0), (1, 0, 0), (0, 1, 0)] if width <= 1
                          else [(1, 1, 0), (1, -1, 0), (0, 1, 0), (1, 0.2, 0.5), (-1, 1, 0), (1, 0, 0)], np.float32)
    system.pool.spawn(positions, velocities, lifetime=100.0)
    system.advance = lambda now: True
    return [particle_view(), system]


def x3d_wide_lines():
    return streaks_of_a_system(6)


def x3d_thin_lines():
    return streaks_of_a_system(1)


PARTICLES = {
    'additive sprites': additive_sprites,
    'alpha sprites over a box': alpha_sprites,
    'sprites by a colour ramp': ramped_sprites,
    'streaks': streaks,
    'textured sprites': textured_sprites,
    'sprites in front of a box': sprites_in_front_of_a_box,
    'sprites of a system in a transform': sprites_of_a_local_system,
    'x3d quads': x3d_quads,
    'x3d translucent sprites': x3d_translucent_sprites,
    'x3d quads under a point light': x3d_quads_under_a_point_light,
    'x3d textured quads': x3d_textured_quads,
    'x3d quads with a moved texture': x3d_moved_texture,
    'x3d points': x3d_points,
    'x3d wide lines': x3d_wide_lines,
    'x3d lines': x3d_thin_lines,
    'sprites cut by a plane': sprites_cut_by_a_plane,
    'sprites cut by a turned plane': sprites_cut_by_a_turned_plane,
    'sprites beside a clipped group': sprites_beside_a_clipped_group,
    'streaks cut by a plane': streaks_cut_by_a_plane,
    'sprites of a system in a transform cut by a plane': sprites_of_a_local_system_cut_by_a_plane,
    'x3d quads cut by a plane': x3d_quads_cut_by_a_plane,
}


# -- the overlay ----------------------------------------------------------------------------------------

def hud_context(build=None, panel=None):
    """A context class that puts the HUD layer ``build()`` makes over its scene, and opens the panel ``panel()`` makes."""
    from OpenGLContext import testingcontext

    Base = testingcontext.getInteractive()

    class WithHUD(Base):
        def __init__(self, *arguments, **named):
            super().__init__(*arguments, **named)
            if build is not None:
                self.addHUDLayer(build())
            if panel is not None:
                self.pushOverlay(panel())

    return WithHUD


def hud_readouts():
    from OpenGLContext.ui.hudwidgets import BarMeter, HUDLayer, Readout, TextBlock

    return HUDLayer(children=[
        Readout(label='AMMO', value='24 / 90', anchor='bottom-right'),
        Readout(label='SCORE', value='001250', anchor='top-left', critical=True),
        BarMeter(value=65, maximum=100, barWidth=90, barHeight=10, anchor='bottom-left'),
        TextBlock(lines=['Hello overlay', 'second line'], anchor='top-right')])


def a_panel_of_widgets():
    """A panel over the HUD: a column of a label, a button, a toggle and a slider."""
    from OpenGLContext.ui.layout import Column
    from OpenGLContext.ui.panel import Panel
    from OpenGLContext.ui.widgets import Button, Label, Slider, Toggle

    panel = Panel(children=[Column(children=[Label(text='Settings'), Button(text='Apply'), Toggle(text='Shadows'), Slider()])])
    return panel


def world_behind_the_overlay():
    return [seen_from(position=(0, 1.5, 8.0), pitch=-0.1), sun(), floor(10.0, -1.0),
            basenodes.Transform(translation=(0, 0, 0), children=[lit(basenodes.Sphere(radius=1.0), (0.9, 0.3, 0.2))])]


def a_hud():
    return world_behind_the_overlay()


def a_hud_over_nothing():
    return [basenodes.Viewpoint(position=(0, 0, 8))]


def a_focused_panel():
    """A panel whose button has the focus, so that the glow is drawn, over a modal scrim."""
    from OpenGLContext.ui.layout import Column
    from OpenGLContext.ui.panel import Panel
    from OpenGLContext.ui.widgets import Button, Label, Slider, Toggle

    button = Button(text='Apply', name='apply')
    panel = Panel(children=[Column(children=[Label(text='Settings'), button, Toggle(text='Shadows', value=True), Slider(value=0.4)])])
    panel.focus(button)
    return panel


OVERLAY = {
    'overlay of a hud over a lit world': a_hud,
    'overlay of a hud over nothing': a_hud_over_nothing,
    'overlay of a panel of widgets': a_hud,
}
CONTEXTS = {
    'overlay of a hud over a lit world': lambda: hud_context(hud_readouts),
    'overlay of a hud over nothing': lambda: hud_context(hud_readouts),
    'overlay of a panel of widgets': lambda: hud_context(panel=a_focused_panel),
}
SIZES = {name: (256, 192) for name in OVERLAY}


# -- Gaussian splats ------------------------------------------------------------------------------------

IDENTITY = (0.0, 0.0, 0.0, 1.0)


def splat_cloud(count=300, seed=21, spread=2.0, degree=0, harmonics=None, **named):
    from OpenGLContext.scenegraph.gaussiansplats import from_arrays

    rng = np.random.default_rng(seed)
    positions = rng.uniform(-spread, spread, (count, 3)).astype(np.float32)
    quaternions = rng.normal(size=(count, 4)).astype(np.float32)
    quaternions /= np.linalg.norm(quaternions, axis=1, keepdims=True)
    scales = rng.uniform(0.05, 0.4, (count, 3)).astype(np.float32)
    opacities = rng.uniform(0.3, 1.0, count).astype(np.float32)
    colours = rng.uniform(-1.0, 1.5, (count, 3)).astype(np.float32)
    coefficients = [colours] + (harmonics(count, rng) if harmonics else [])
    return from_arrays(positions, quaternions, scales, opacities, coefficients, **named)


def view_dependent(count, rng):
    return [rng.normal(scale=0.4, size=(count, 3)).astype(np.float32) for _ in range(3)]


def splat_view(distance=7.0):
    return basenodes.Viewpoint(position=(0, 0.5, distance), fieldOfView=0.9)


def a_cloud():
    return [splat_view(), splat_cloud()]


def a_cloud_with_harmonics():
    return [splat_view(), splat_cloud(harmonics=view_dependent)]


def a_cloud_in_linear_light():
    return [splat_view(), splat_cloud(color_space='LIN_REC709_DISPLAY')]


def a_cloud_placed():
    return [splat_view(), basenodes.Transform(translation=(0.5, -0.5, 0.0), rotation=(0, 1, 0, 0.8), scale=(1.2, 0.8, 1.0), children=[splat_cloud(count=150)])]


def a_cloud_behind_a_box():
    box = lit(basenodes.Box(size=(1.5, 1.5, 1.5)), (0.6, 0.6, 0.3))
    return [splat_view(), sun(), box, splat_cloud(spread=2.5)]


def a_cloud_seen_by_an_orthographic_view():
    return [basenodes.OrthoViewpoint(position=(0, 0, 7), fieldOfView=(-3.0, -3.0, 3.0, 3.0)), splat_cloud()]


def a_cloud_casting_shadows():
    floor = basenodes.Transform(translation=(0, -2.2, 0), children=[lit(basenodes.Box(size=(12, 0.2, 12)))])
    light = basenodes.DirectionalLight(direction=(-0.3, -1, -0.2), intensity=1.0, shadows=True)
    cloud = splat_cloud(count=200)
    return [seen_from(position=(0, 4.0, 8.0), pitch=-0.4), light, floor, cloud]


def a_bright_cloud():
    """Splats whose colours are lit up to above 1, so that the bloom has a glow to spread."""
    cloud = splat_cloud(count=250, seed=5)
    return [splat_view(), cloud]


SPLATS = {
    'splats': a_cloud,
    'splats with view-dependent colour': a_cloud_with_harmonics,
    'splats in linear light': a_cloud_in_linear_light,
    'splats in a transform': a_cloud_placed,
    'splats behind a box': a_cloud_behind_a_box,
    'splats of an orthographic view': a_cloud_seen_by_an_orthographic_view,
    'splats casting shadows': a_cloud_casting_shadows,
    'splats in bloom': a_bright_cloud,
    'splats in bloom with the hill curve': a_bright_cloud,
    'splats in linear light in bloom': a_cloud_in_linear_light,
}


# -- the local state of lines, points and text ------------------------------------------------------------

def local_state_document(body):
    from tests.helpers import scenes as webgpu_scenes

    return webgpu_scenes.generated_document(body, camera=b"<Viewpoint position='0 0 8' fieldOfView='0.9'/>")


LINES = (b"<Shape><Appearance><Material emissiveColor='1 1 0' diffuseColor='1 1 0'/></Appearance><IndexedLineSet coordIndex='0 1 -1 2 3 -1 4 5 -1 6 7 -1'>"
         b"<Coordinate point='-3 -2 0, 3 -2 0, -3 0 0, 3 0 0, -2 -2.5 0, -2 2.5 0, 2.5 -2.5 -5, 2.5 2.5 -5'/></IndexedLineSet></Shape>")
POINTS = (b"<Shape><Appearance><Material emissiveColor='0 1 1' diffuseColor='0 1 1'/><PointProperties pointSizeScaleFactor='9' pointSizeMinValue='1' "
          b"pointSizeMaxValue='20' attenuation='1 0 0'/></Appearance><PointSet><Coordinate point='-3 -2 0, -1 2 -3, 1 -2 -6, 3 2 -9, -3 1 0, 0 -1 0, 3 1 0'/></PointSet></Shape>")
WORDS = (b"<Transform translation='-3 0 -3'><Shape><Appearance><Material diffuseColor='1 1 1' emissiveColor='1 1 1'/></Appearance>"
         b"<Text string='\"Hello WebGPU\"'><FontStyle size='1.2'/></Text></Shape></Transform>")
FOG = b"<LocalFog color='1 0 0' visibilityRange='9'/>"
PLANE = b"<ClipPlane plane='1 0 0 0'/>"


def lines_in_a_local_fog():
    return local_state_document(b"<Group>" + FOG + LINES + b"</Group>")


def points_in_a_local_fog():
    return local_state_document(b"<Group>" + FOG + POINTS + b"</Group>")


def text_in_a_local_fog():
    return local_state_document(b"<Group>" + FOG + WORDS + b"</Group>")


def lines_cut_by_a_plane():
    return local_state_document(b"<Group>" + PLANE + LINES + b"</Group>")


def points_cut_by_a_plane():
    return local_state_document(b"<Group>" + PLANE + POINTS + b"</Group>")


def text_cut_by_a_plane():
    return local_state_document(b"<Group><ClipPlane plane='1 0 0 -1'/>" + WORDS + b"</Group>")


def lines_beside_a_group_with_a_state():
    """A local fog and a plane over one group, and the same lines outside it, unaffected."""
    return local_state_document(b"<Group>" + FOG + PLANE + LINES + b"</Group><Transform translation='0 -3 0'>" + LINES + b"</Transform>")


# -- the furniture of several views -------------------------------------------------------------------------

def views_context(chrome=True, grid=False, arrangement='quad'):
    """A context class whose window is four views, with the editor's furniture (names, axes, buttons and splitters) where ``chrome``, and a grid in each view's plane where ``grid``."""
    import dataclasses

    from OpenGLContext.context import MultiViewContext

    class Views(MultiViewContext):
        def setupViews(self):
            for view in self.startViews(arrangement=arrangement, chrome=chrome).views:
                if grid:
                    view.style = dataclasses.replace(view.style, grid=True)

    return Views


def a_scene_of_views(*extra):
    return [basenodes.DirectionalLight(direction=(-0.4, -0.5, -1.0), intensity=1.0),
            basenodes.Transform(translation=(-1.2, 0, 0), children=[lit(basenodes.Box(size=(1.6, 1.6, 1.6)))]),
            basenodes.Transform(translation=(1.2, 0.4, 0), children=[lit(basenodes.Sphere(radius=0.9), (0.2, 0.6, 0.9))]),
            basenodes.Viewpoint(position=(0, 0, 8), fieldOfView=0.9), *extra]


def views_with_their_chrome():
    return a_scene_of_views()


def views_ruled_by_a_grid():
    from OpenGLContext.multiview.grid import Grid

    return a_scene_of_views(Grid())


def views_ruled_by_a_pinned_grid():
    from OpenGLContext.multiview.grid import Grid

    return a_scene_of_views(Grid(spacing=0.5, colour=(0.9, 0.2, 0.2), heavyColour=(1.0, 1.0, 0.2)))


def views_ruled_by_a_grid_in_fog():
    from OpenGLContext.multiview.grid import Grid

    return a_scene_of_views(Grid(), basenodes.Fog(color=(0.2, 0.3, 0.8), fogType='LINEAR', visibilityRange=30))


VIEWS = {
    'views with their chrome': views_with_their_chrome,
    'views ruled by a grid': views_ruled_by_a_grid,
    'views ruled by a pinned grid': views_ruled_by_a_pinned_grid,
    'views ruled by a grid in fog': views_ruled_by_a_grid_in_fog,
}
VIEWS_SIZE = (256, 256)


# -- the fonts of a Text node ---------------------------------------------------------------------------

def words(string, style, colour=(0.9, 0.6, 0.2), **named):
    from OpenGLContext.scenegraph.text.text import Text

    material = basenodes.Material(diffuseColor=colour, emissiveColor=tuple(0.15 * each for each in colour), specularColor=(0.5, 0.5, 0.5), shininess=0.4)
    return basenodes.Shape(appearance=basenodes.Appearance(material=material), geometry=Text(string=string, fontStyle=style, **named))


def text_view():
    return basenodes.Viewpoint(position=(0, 0, 7), fieldOfView=0.8)


def text_light():
    return basenodes.DirectionalLight(direction=(-0.3, -0.5, -1.0), intensity=1.2)


def solid_text():
    return [text_view(), text_light(), basenodes.Transform(translation=(-2.6, -0.5, 0), children=[words(['Hello'], basenodes.FontStyle3D(size=1.6))])]


def extruded_text():
    style = basenodes.FontStyle3D(size=1.6, thickness=0.5, renderSides=1, renderBack=1)
    return [text_view(), text_light(), basenodes.Transform(translation=(-2.6, -0.5, 0), rotation=(0, 1, 0, 0.5), children=[words(['Wgpu'], style)])]


def solid_text_in_lines():
    style = basenodes.FontStyle3D(size=1.0, justify=['MIDDLE', 'MIDDLE'], spacing=1.3)
    return [text_view(), text_light(), words(['two', 'lines'], style, colour=(0.3, 0.7, 0.9))]


def solid_text_in_a_mirrored_group():
    return [text_view(), text_light(), basenodes.Transform(translation=(2.4, -0.5, 0), scale=(-1, 1, 1), children=[words(['Flip'], basenodes.FontStyle3D(size=1.6))])]


def solid_text_with_the_screen_style():
    style = basenodes.ScreenFontStyle(pointSize=48, format='solid')
    return [text_view(), text_light(), basenodes.Transform(translation=(-1.5, 0, 0), children=[words(['Screen'], style)])]


def bitmap_text():
    return [text_view(), basenodes.Transform(translation=(-1.0, 0.5, 0), children=[words(['Bitmap 123', 'second line'], basenodes.FontStyle(format='bitmap', size=1.0))])]


def bitmap_text_behind_a_box():
    """A bitmap font draws with no depth test, so it shows through the box in front of it."""
    box = basenodes.Transform(translation=(0, 0, 2.0), children=[lit(basenodes.Box(size=(3.0, 2.0, 0.5)), (0.3, 0.5, 0.7))])
    return [text_view(), text_light(), box, basenodes.Transform(translation=(-1.2, 0, -1.0), children=[words(['hidden?'], basenodes.FontStyle(format='bitmap', size=1.0))])]


def bitmap_text_of_a_larger_size():
    return [text_view(), basenodes.Transform(translation=(-2.0, -0.3, 0), children=[words(['Big'], basenodes.FontStyle(format='bitmap', size=3.0))])]


def outline_text():
    """GL's core profile has no outline font; the text is drawn in the texture font, as it is on WebGPU."""
    return [text_view(), text_light(), basenodes.Transform(translation=(-2.2, -0.4, 0), children=[words(['Outline'], basenodes.FontStyle(format='outline', size=1.2))])]


TEXT = {
    'solid text': solid_text,
    'extruded solid text': extruded_text,
    'solid text in two lines': solid_text_in_lines,
    'solid text in a mirrored group': solid_text_in_a_mirrored_group,
    'solid text of the screen style': solid_text_with_the_screen_style,
    'bitmap text': bitmap_text,
    'bitmap text behind a box': bitmap_text_behind_a_box,
    'bitmap text of a larger size': bitmap_text_of_a_larger_size,
    'outline text': outline_text,
}
TEXT_SIZE = (192, 128)


SCENE_FOG = b"<Fog color='0 0 1' visibilityRange='14'/>"


def lines_with_a_fog_coordinate():
    """Neither API reads a FogCoordinate on lines: the Fog fogs them by distance, whatever depths the geometry gives."""
    fogged = LINES.replace(b"</IndexedLineSet>", b"<FogCoordinate depth='0 1 1 0 0 0 1 1'/></IndexedLineSet>")
    return local_state_document(SCENE_FOG + fogged)


def points_with_a_fog_coordinate():
    fogged = POINTS.replace(b"</PointSet>", b"<FogCoordinate depth='1 0 1 0 0 1 0'/></PointSet>")
    return local_state_document(SCENE_FOG + fogged)


LOCAL_STATE = {
    'lines in a local fog': lines_in_a_local_fog,
    'points in a local fog': points_in_a_local_fog,
    'text in a local fog': text_in_a_local_fog,
    'lines cut by a plane': lines_cut_by_a_plane,
    'points cut by a plane': points_cut_by_a_plane,
    'text cut by a plane': text_cut_by_a_plane,
    'lines beside a group with a state': lines_beside_a_group_with_a_state,
    'lines with a fog coordinate': lines_with_a_fog_coordinate,
    'points with a fog coordinate': points_with_a_fog_coordinate,
}


SCENES = {
    'terrain of one layer': one_layer,
    'terrain of two layers': two_layers,
    'terrain of four layers': four_layers,
    'terrain under a canopy': under_canopy,
    'terrain placed by a transform': a_tilted_ground,
    'terrain in exponential fog': in_fog,
    'terrain in linear fog': in_linear_fog,
    'terrain casting a shadow': casting_a_shadow,
    'terrain close to the ground': close_to_the_ground,
    'terrain tile of a streamed ground': a_tile_of_a_streamed_ground,
}

SCENES.update(VEGETATION)
SCENES.update(OVERLAY)
SCENES.update(SPLATS)
SCENES.update(LOCAL_STATE)
SCENES.update(PARTICLES)
SCENES.update(TEXT)
SCENES.update(VIEWS)
DEFINITIONS = {name: {'ibl': 'off', 'shadowCascades': 2} for name in SCENES}
DEFINITIONS['splats in bloom'] = {'ibl': 'off', 'bloom': True}
DEFINITIONS['splats in bloom with the hill curve'] = {'ibl': 'off', 'bloom': True, 'toneMapping': 'aces_hill'}
DEFINITIONS['splats in linear light in bloom'] = {'ibl': 'off', 'bloom': True}
DEFINITIONS['terrain with the hill curve'] = {'ibl': 'off', 'toneMapping': 'aces_hill'}
SCENES['terrain with the hill curve'] = two_layers
DEFINITIONS['terrain at a stronger exposure'] = {'ibl': 'off', 'exposure': 2.0}
SCENES['terrain at a stronger exposure'] = two_layers
SIZES.update({name: TEXT_SIZE for name in TEXT})
SIZES.update({name: VIEWS_SIZE for name in VIEWS})
CONTEXTS.update({
    'views with their chrome': lambda: views_context(),
    'views ruled by a grid': lambda: views_context(chrome=False, grid=True),
    'views ruled by a pinned grid': lambda: views_context(grid=True),
    'views ruled by a grid in fog': lambda: views_context(chrome=False, grid=True),
})
