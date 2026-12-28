"""X3D's ParticleSystem drawn: each geometry type, through the PBR pass.

A system of particles held at the origin, in front of the default viewpoint,
is drawn as quads, triangles, sprites, lines, points and copies of a box, by
the PBR renderer and in the compatibility profile, and the
middle of the picture is the appearance's colour. A frame of a running system
makes no GL objects and compiles nothing.
"""
import numpy as np
import pytest
from vrml.x3d import nodes as x3d

from OpenGLContext import entropy
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.x3dparticles import (
    ExplosionEmitter, ParticleSystem, PointEmitter,
)
from OpenGLContext.testing.glcontext import profile_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from OpenGLContext.testing.stillframe import check_still_frame



def _red(**named):
    return basenodes.Appearance(material=basenodes.Material(
        diffuseColor=(1, 0, 0), emissiveColor=(1, 0, 0)), **named)


def _system(kind):
    """A system of ``kind`` whose particles sit at the origin"""
    common = dict(maxParticles=40, particleLifetime=100.0, lifetimeVariation=0.0,
                  appearance=_red())
    if kind == 'LINE':
        return ParticleSystem(geometryType='LINE', particleSize=(0.1, 6.0),
                              emitter=ExplosionEmitter(speed=0.01, variation=0.0), **common)
    if kind == 'POINT':
        common['appearance'] = _red(pointProperties=x3d.PointProperties(
            pointSizeScaleFactor=12, pointSizeMaxValue=12))
        return ParticleSystem(geometryType='POINT', emitter=ExplosionEmitter(), **common)
    if kind == 'GEOMETRY':
        return ParticleSystem(geometryType='GEOMETRY', geometry=basenodes.Box(size=(3, 3, 3)),
                              emitter=ExplosionEmitter(), **common)
    return ParticleSystem(geometryType=kind, particleSize=(3.0, 3.0),
                          emitter=ExplosionEmitter(), **common)


def _drawn(system, environment):
    """The frame `system` draws in: a node in a scene of its own, or a loaded document"""
    root = system if hasattr(system, 'getDEF') else [system]
    with scene_context(root, environment=environment) as context:
        for _ in range(2):
            context.renderQueue.run()
            context.OnDraw(force=1)
        context.renderQueue.run()
        return drawn_image(context)


def _centre(image):
    height, width = image.shape[:2]
    return image[height // 2 - 2:height // 2 + 3, width // 2 - 2:width // 2 + 3].reshape(-1, 3)


KINDS = ['QUAD', 'TRIANGLE', 'SPRITE', 'LINE', 'POINT', 'GEOMETRY']


@pytest.mark.parametrize('kind', KINDS)
def test_each_geometry_type_draws_in_its_appearances_colour(kind):
    refused = profile_unavailable('core')
    if refused:
        pytest.skip(refused)
    image = _drawn(_system(kind), {})
    centre = _centre(image).astype(int)
    reddest = centre[np.argmax(centre[:, 0] - centre[:, 1])]
    assert reddest[0] > 120 and reddest[1] < 60 and reddest[2] < 60, centre


@pytest.mark.parametrize('kind', ['QUAD', 'SPRITE', 'GEOMETRY'])
def test_the_compatibility_profile_draws_them_too(kind):
    refused = profile_unavailable('compatibility')
    if refused:
        pytest.skip(refused)
    image = _drawn(_system(kind), {'OPENGLCONTEXT_PROFILE': 'compatibility'})
    centre = _centre(image).astype(int)
    assert (centre[:, 0] > 120).any() and (centre[:, 1] < 60).any(), centre


def test_a_colour_ramp_colours_each_particle():
    refused = profile_unavailable('core')
    if refused:
        pytest.skip(refused)
    system = ParticleSystem(geometryType='QUAD', particleSize=(3.0, 3.0), maxParticles=4,
                            particleLifetime=100.0, colorKey=[0],
                            color=basenodes.Color(color=[(0, 0, 1)]),
                            emitter=ExplosionEmitter())
    centre = _centre(_drawn(system, {'OPENGLCONTEXT_RENDERER': 'pbr'})).astype(int)
    assert (centre[:, 2] > 200).all() and (centre[:, 0] < 40).all()


def test_a_running_system_makes_and_compiles_nothing_more():
    refused = profile_unavailable('core')
    if refused:
        pytest.skip(refused)
    systems = [_system('SPRITE'), _system('GEOMETRY'),
               ParticleSystem(maxParticles=200, particleLifetime=2.0, appearance=_red(),
                              particleSize=(0.2, 0.2),
                              emitter=PointEmitter(speed=1.0))]
    with scene_context(systems, environment={'OPENGLCONTEXT_RENDERER': 'pbr'}) as context:
        def frame():
            context.renderQueue.run()
            context.OnDraw(force=1)
        # The two systems of sprites each stream their particles once a frame,
        # each a store orphaned and refilled, and the copies of the box, which
        # do not move, upload nothing.
        work = check_still_frame(frame, uploads=4, warmup=4)
    assert work.allocations == work.compiles == 0, work


@pytest.mark.parametrize('shape', ['sprite', 'line'])
def test_the_engines_emitter_draws_its_colour_ramp_as_sprites_or_streaks(shape):
    from OpenGLContext.scenegraph.particles import ParticleEmitter
    refused = profile_unavailable('core')
    if refused:
        pytest.skip(refused)
    emitter = ParticleEmitter(rate=0.0, burst=60, lifetime=100.0, lifetimeVariation=0.0,
                              speed=0.01, spread=3.1, gravity=(0, 0, 0), size=3.0, endSize=3.0,
                              sizeVariation=0.0, shape=shape, blending='alpha', seed=4,
                              colorKey=[0, 1], colorRamp=basenodes.Color(
                                  color=[(0, 1, 0), (0, 1, 0)]))
    centre = _centre(_drawn(emitter, {'OPENGLCONTEXT_RENDERER': 'pbr'})).astype(int)
    assert (centre[:, 1] > 100).any() and (centre[:, 0] < 40).all(), centre


def _document(system, scene=''):
    """A document of one system at the origin, seen from the default viewpoint"""
    from OpenGLContext.loaders.loader import Loader  # noqa: PLC0415 kept with its use
    text = ('<X3D version="4.0"><Scene><NavigationInfo headlight="false"/>%s'
            '%s</Scene></X3D>' % (scene, system))
    return Loader.loads(text.encode('utf-8'), 'scene.x3d')


QUADS = ('<ParticleSystem geometryType="%s" particleSize="3 3" maxParticles="4" '
         'particleLifetime="100" lifetimeVariation="0">%s'
         '<ExplosionEmitter containerField="emitter" speed="0"/></ParticleSystem>')
RED = '<Appearance><Material diffuseColor="1 0 0"/>%s</Appearance>'


@pytest.mark.parametrize('kind', ['QUAD', 'SPRITE'])
@pytest.mark.parametrize('toward, lit', [('0 0 -1', True), ('0 0 1', False)])
def test_a_document_lights_quads_and_sprites(kind, toward, lit):
    refused = profile_unavailable('core')
    if refused:
        pytest.skip(refused)
    scene = _document(QUADS % (kind, RED % ''),
                      '<DirectionalLight direction="%s"/>' % toward)
    centre = _centre(_drawn(scene, {'OPENGLCONTEXT_RENDERER': 'pbr'})).astype(int)
    if lit:
        assert (centre[:, 0] > 200).all() and (centre[:, 1] < 20).all(), centre
    else:
        assert (centre < 20).all(), centre


def test_the_texture_transform_moves_a_particles_texture():
    refused = profile_unavailable('core')
    if refused:
        pytest.skip(refused)
    texture = '<PixelTexture image="2 1 3 0xFF0000 0x00FF00"/>'
    plain = _document(QUADS % ('QUAD', '<Appearance>%s</Appearance>' % texture))
    moved = _document(QUADS % ('QUAD', '<Appearance>%s<TextureTransform translation="0.5 0"/>'
                               '</Appearance>' % texture))
    environment = {'OPENGLCONTEXT_RENDERER': 'pbr'}

    def left_of_centre(image):
        height, width = image.shape[:2]
        return image[height // 2, width // 2 - 6].astype(int)

    assert left_of_centre(_drawn(plain, environment))[0] > 200
    assert left_of_centre(_drawn(moved, environment))[1] > 200


def test_a_line_is_drawn_as_wide_as_its_line_properties(monkeypatch):
    # The line lies along the particle's random velocity, and one pointing at
    # the camera is foreshortened to a few pixels: the same stream each draw.
    monkeypatch.setattr(entropy, 'generator', lambda stream='': np.random.default_rng(1))
    refused = profile_unavailable('core')
    if refused:
        pytest.skip(refused)

    def covered(properties):
        """The red pixels within six of the middle: a line through it, whichever way"""
        system = ('<ParticleSystem geometryType="LINE" particleSize="0.1 6" maxParticles="1" '
                  'particleLifetime="100" lifetimeVariation="0"><Appearance>'
                  '<Material emissiveColor="1 0 0"/>%s</Appearance>'
                  '<ExplosionEmitter containerField="emitter" speed="0.001"/>'
                  '</ParticleSystem>' % properties)
        image = _drawn(_document(system), {'OPENGLCONTEXT_RENDERER': 'pbr'}).astype(int)
        height, width = image.shape[:2]
        middle = image[height // 2 - 6:height // 2 + 6, width // 2 - 6:width // 2 + 6]
        return int(((middle[:, :, 0] > 120) & (middle[:, :, 1] < 60)).sum())

    thin = covered('')
    assert 8 <= thin <= 24
    assert covered('<LineProperties linewidthScaleFactor="9"/>') > 4 * thin


def test_a_clip_plane_cuts_the_particles():
    refused = profile_unavailable('core')
    if refused:
        pytest.skip(refused)
    system = QUADS % ('QUAD', '<Appearance><Material emissiveColor="1 0 0"/></Appearance>')
    scene = _document('<Group><ClipPlane plane="0 1 0 0"/>%s</Group>' % system)
    image = _drawn(scene, {'OPENGLCONTEXT_RENDERER': 'pbr'}).astype(int)
    height, width = image.shape[:2]
    above = image[height // 2 - 8, width // 2]
    below = image[height // 2 + 8, width // 2]
    assert above[0] > 200 and below[0] < 20, (above, below)


class TestAnEmitterSmallOnScreen:
    """An emitter whose sphere is a few pixels across is stepped on a third of its draws."""

    def test_a_distant_emitter_is_stepped_every_third_frame(self, monkeypatch):
        from OpenGLContext.scenegraph.particles import ParticleEmitter

        fire = ParticleEmitter(rate=30.0, lifetime=1.0, speed=1.0, size=0.2, prewarm=0.5)
        steps = []
        real = fire._advance
        monkeypatch.setattr(fire, '_advance', lambda *a, **k: (steps.append(1), real(*a, **k))[1])
        far = basenodes.Transform(translation=(0, 0, -150), children=[fire])
        view = basenodes.Viewpoint(position=(0, 0.5, 9), fieldOfView=0.9)
        with scene_context([view, far]) as context:
            for _ in range(9):
                context.renderQueue.run()
                context.OnDraw(force=1)
        assert 0 < len(steps) < 9

    def test_a_near_emitter_is_stepped_every_frame(self, monkeypatch):
        from OpenGLContext.scenegraph.particles import ParticleEmitter

        fire = ParticleEmitter(rate=30.0, lifetime=1.0, speed=20.0, size=0.2, prewarm=0.5)
        steps = []
        real = fire._advance
        monkeypatch.setattr(fire, '_advance', lambda *a, **k: (steps.append(1), real(*a, **k))[1])
        near = basenodes.Transform(translation=(0, 0, 4), children=[fire])
        view = basenodes.Viewpoint(position=(0, 0.5, 9), fieldOfView=0.9)
        with scene_context([view, near], size=(256, 256)) as context:
            for _ in range(9):
                context.renderQueue.run()
                context.OnDraw(force=1)
        assert len(steps) >= 9


class TestEmittersOfOneLook:
    """Emitters that make and move particles alike are stepped and drawn once between them."""

    @staticmethod
    def flames(count: int, **look):
        from OpenGLContext.scenegraph.particles import ParticleEmitter

        return [basenodes.Transform(translation=(x * 0.5 - 2.0, 0, 0), children=[
            ParticleEmitter(rate=30.0, lifetime=1.0, speed=1.0, size=0.2, prewarm=0.5, seed=x, **look)]) for x in range(count)]

    def draws_and_steps(self, monkeypatch, count: int, frames: int = 6, **look):
        from OpenGLContext.scenegraph import particles

        drawn = []
        stepped = []
        real_draw = particles.ParticleRenderer.draw
        real_advance = particles.ParticleEmitter._advance
        monkeypatch.setattr(particles.ParticleRenderer, 'draw',
                            lambda self, rows, look, mode, view: (drawn.append(len(rows)), real_draw(self, rows, look, mode, view))[1])
        monkeypatch.setattr(particles.ParticleEmitter, '_advance',
                            lambda self, *a, **k: (stepped.append(1), real_advance(self, *a, **k))[1])
        view = basenodes.Viewpoint(position=(0, 0.5, 9), fieldOfView=0.9)
        with scene_context([view] + self.flames(count, **look), size=(256, 256)) as context:
            for _ in range(frames):
                context.renderQueue.run()
                context.OnDraw(force=1)
        return drawn, stepped

    def test_many_emitters_are_one_draw_a_frame(self, monkeypatch):
        drawn, stepped = self.draws_and_steps(monkeypatch, 8)
        assert 1 <= len(drawn) <= 6, drawn
        assert stepped == []

    def test_two_additive_emitters_are_one_draw_a_frame(self, monkeypatch):
        drawn, stepped = self.draws_and_steps(monkeypatch, 2, blending='additive')
        assert 1 <= len(drawn) <= 6, drawn
        assert stepped == []

    def test_a_few_blended_emitters_are_drawn_each(self, monkeypatch):
        drawn, stepped = self.draws_and_steps(monkeypatch, 2, blending='alpha')
        assert len(drawn) >= 6 and stepped
