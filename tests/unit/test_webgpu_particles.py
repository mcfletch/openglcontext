"""Particles on WebGPU: what a system draws as each shape, from its rows and its look, and what it does when it has none."""
import numpy as np
import pytest

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit import webgpu_layer_scenes as scenes

SIZE = (64, 64)


@pytest.fixture(autouse=True)
def webgpu_is_available():
    reason = api_unavailable('webgpu')
    if reason:
        pytest.skip(reason)


def picture(children):
    with scene_context(children, size=SIZE, api='webgpu', ibl='off') as context:
        return drawn_image(context).astype(int)


def one_point(**named):
    from OpenGLContext.scenegraph.x3dparticles import ParticleSystem

    appearance = basenodes.Appearance(
        material=basenodes.Material(emissiveColor=(0, 1, 0), diffuseColor=(0, 1, 0)),
        pointProperties=basenodes.PointProperties(pointSizeScaleFactor=named.pop('pixels', 10.0), pointSizeMinValue=1.0, pointSizeMaxValue=40.0,
                                                  attenuation=(1, 0, 0)))
    system = ParticleSystem(geometryType='POINT', particleSize=(1.0, 1.0), maxParticles=1, particleLifetime=100.0, appearance=appearance)
    system.pool.spawn(np.zeros((1, 3), np.float32), np.zeros((1, 3), np.float32), lifetime=100.0)
    system.advance = lambda now: True
    return system


class TestAPoint:
    def test_it_is_a_square_of_the_pixels_its_size_says(self):
        found = picture([scenes.particle_view(), one_point(pixels=10.0)])
        lit = (found[..., 1] > 200)
        assert int(lit.sum()) == 100

    def test_its_size_is_clamped_to_the_most_the_properties_allow(self):
        found = picture([scenes.particle_view(), one_point(pixels=100.0)])
        assert int((found[..., 1] > 200).sum()) == 40 * 40

    def test_the_square_is_centred_on_the_particle(self):
        centred = basenodes.Viewpoint(position=(0, 0, 9), fieldOfView=0.9)
        lit = np.argwhere(picture([centred, one_point(pixels=10.0)])[..., 1] > 200)
        assert lit.mean(axis=0) == pytest.approx((31.5, 31.5), abs=0.6)


class TestASystemWithNothingToDraw:
    def test_an_emitter_with_no_particles_draws_nothing(self):
        from OpenGLContext.scenegraph.particles import ParticleEmitter

        bare = picture([scenes.particle_view()])
        assert (picture([scenes.particle_view(), ParticleEmitter(rate=0.0, burst=0, burstOnStart=False)]) == bare).all()

    def test_a_system_that_is_switched_off_draws_nothing(self):
        system = one_point()
        system.enabled = False
        assert (picture([scenes.particle_view(), system]) == picture([scenes.particle_view()])).all()

    def test_a_node_that_is_not_drawn_is_not_drawn(self):
        node = scenes.emitter()
        node.drawn = False
        assert (picture([scenes.particle_view(), node]) == picture([scenes.particle_view()])).all()


class TestTheDrawOfAFrame:
    def test_a_system_drawn_in_two_parts_uploads_its_rows_once(self):
        node = scenes.emitter()
        with scene_context([scenes.particle_view(), node], size=SIZE, api='webgpu', ibl='off') as context:
            drawn_image(context)
            drawer = context.drawingPass().layer_nodes.drawers[node]
            writes = []
            real = drawer._rows.write
            drawer._rows.write = lambda *arguments, **named: (writes.append(1), real(*arguments, **named))[1]
            frame = context.drawingPass().frame_state.frames
            from OpenGLContext.passes.webgpunodes import NodeFrame

            for _ in range(2):
                drawer.upload(NodeFrame(None, np.eye(4), np.eye(4), np.eye(4), 1.0, 0, False, False, (0, 0.0, (0, 0, 0)), SIZE, serial=frame + 1),
                              node.pool.instances())
        assert len(writes) == 1

    def test_blended_particles_are_drawn_over_what_is_behind_them(self):
        behind = basenodes.Transform(translation=(0, 0, -2), children=[scenes.lit(basenodes.Box(size=(8, 8, 0.2)), (0.1, 0.1, 0.9))])
        with_particles = picture([scenes.particle_view(), scenes.sun(), behind, scenes.emitter(blending='alpha', alpha=1.0, endAlpha=1.0)])
        without = picture([scenes.particle_view(), scenes.sun(), behind])
        assert (with_particles != without).any()

    def test_an_opaque_system_writes_depth_so_a_box_behind_it_is_hidden(self):
        from OpenGLContext.scenegraph.x3dparticles import ParticleSystem

        system = ParticleSystem(geometryType='QUAD', particleSize=(3.0, 3.0), maxParticles=1, particleLifetime=100.0,
                                appearance=basenodes.Appearance(material=basenodes.Material(emissiveColor=(1, 0, 0), diffuseColor=(1, 0, 0))))
        system.pool.spawn(np.zeros((1, 3), np.float32), np.zeros((1, 3), np.float32), lifetime=100.0)
        system.advance = lambda now: True
        box = scenes.lit(basenodes.Box(size=(1, 1, 0.1)), (0.1, 0.9, 0.1))
        moved = basenodes.Transform(translation=(0, 0, -2), children=[box])
        found = picture([scenes.particle_view(), moved, system])
        assert found[32, 32, 1] < 20


class TestASystemOutOfSight:
    """A system with a sphere it stays in is left alone while that sphere is out of the view."""

    def emitter(self, position):
        from OpenGLContext.scenegraph.particles import ParticleEmitter

        fire = ParticleEmitter(rate=200.0, lifetime=1.0, speed=1.0, size=0.2, prewarm=0.5)
        return fire, basenodes.Transform(translation=position, children=[fire])

    def test_one_behind_the_camera_is_neither_stepped_nor_drawn(self):
        behind, placed = self.emitter((0, 0, 60))
        ahead, shown = self.emitter((0, 0, 0))
        picture([scenes.particle_view(), placed, shown])
        assert ahead.pool.live > 0
        assert behind.pool.live == 0

    def test_its_sphere_holds_its_reach_and_its_living_particles(self):
        fire, _ = self.emitter((0, 0, 0))
        matrix = np.identity(4)
        matrix[3, :3] = (5.0, 0.0, 0.0)
        centre, radius = fire.worldSphere(matrix)
        assert centre.tolist() == [5.0, 0.0, 0.0]
        assert radius >= 1.0
        fire.pool.spawn(np.array([(25.0, 0.0, 0.0)]), np.zeros((1, 3)), lifetime=10.0)
        assert fire.worldSphere(matrix)[1] >= 20.0


def test_a_burst_far_from_an_emitter_that_has_drawn_nothing_is_drawn():
    """A burst places particles by where it is, so it is seen where the node is off the screen."""
    from OpenGLContext.scenegraph.particles import ParticleEmitter

    node = ParticleEmitter(rate=0.0, burst=0, burstOnStart=False, lifetime=10.0, speed=0.01, size=1.0, gravity=(0, 0, 0))
    away = basenodes.Viewpoint(position=(30, 0, 9), fieldOfView=0.9)
    with scene_context([away, node], size=SIZE, api='webgpu', ibl='off') as context:
        empty = drawn_image(context).astype(int)
        drawn_image(context)
        node.burst_at((30.0, 0.0, 0.0), count=200)
        found = drawn_image(context).astype(int)
    assert int((np.abs(found - empty).max(axis=2) > 12).sum()) > 0


class TestASpriteCarriedInTheNode:
    def test_a_data_uri_is_decoded_and_drawn(self):
        import base64
        import io

        from PIL import Image

        from OpenGLContext.scenegraph.particles import ParticleEmitter

        stream = io.BytesIO()
        Image.new('RGBA', (8, 8), (0, 255, 0, 255)).save(stream, format='PNG')
        fire = ParticleEmitter(texture='data:image/png;base64,' + base64.b64encode(stream.getvalue()).decode('ascii'), rate=60.0,
                               speed=0.0, size=3.0, endSize=3.0, lifetime=10.0, prewarm=1.0, color=(1, 1, 1), endColor=(1, 1, 1),
                               alpha=1.0, endAlpha=1.0, blending='alpha')
        assert picture([scenes.particle_view(), fire])[32, 32, 1] > 150


class TestManySystemsInAFrame:
    """What a frame works out once is not worked out again for each system."""

    COUNT = 8

    def scene(self):
        placed = [basenodes.Transform(translation=(x - self.COUNT / 4, 0, 0), children=[scenes.emitter()]) for x in range(self.COUNT)]
        return [scenes.particle_view(), scenes.sun(), *placed]

    def test_the_view_volume_and_the_lights_are_made_once_for_all_of_them(self, monkeypatch):
        from OpenGLContext.passes import webgpuscene, webgpustore

        planes, packs = [], []
        real_planes, real_pack = webgpustore.frustum_planes, webgpuscene.LightRecord.pack
        monkeypatch.setattr(webgpustore, 'frustum_planes', lambda *a, **k: (planes.append(1), real_planes(*a, **k))[1])
        monkeypatch.setattr(webgpuscene.LightRecord, 'pack', lambda self: (packs.append(1), real_pack(self))[1])
        with scene_context(self.scene(), size=SIZE, api='webgpu', ibl='off') as context:
            drawn_image(context)
            planes.clear()
            packs.clear()
            drawn_image(context)
        assert len(planes) <= 3
        assert len(packs) <= 3 * 4

    def test_a_frame_shows_what_each_system_shows_alone(self):
        together = picture(self.scene())
        assert (together != picture([scenes.particle_view(), scenes.sun()])).any()

    def test_a_system_small_on_screen_is_measured_when_it_is_stepped(self, monkeypatch):
        from OpenGLContext.scenegraph.particles import ParticleEmitter

        fire = ParticleEmitter(rate=30.0, lifetime=1.0, speed=1.0, size=0.2, prewarm=0.5)
        spheres, steps = [], []
        real_sphere, real_advance = fire.worldSphere, fire._advance
        monkeypatch.setattr(fire, 'worldSphere', lambda matrix: (spheres.append(1), real_sphere(matrix))[1])
        monkeypatch.setattr(fire, '_advance', lambda *a, **k: (steps.append(1), real_advance(*a, **k))[1])
        far = basenodes.Transform(translation=(0, 0, -150), children=[fire])
        with scene_context([scenes.particle_view(), far], size=SIZE, api='webgpu', ibl='off') as context:
            for _ in range(9):
                drawn_image(context)
        assert 0 < len(steps) < 9
        assert len(spheres) <= len(steps) + 1


class TestEmittersOfOneLook:
    """Emitters that make and move particles alike are stepped, uploaded and drawn once between them."""

    @staticmethod
    def uploads(count, frames=4):
        from OpenGLContext.passes.webgpuparticles import ParticleDrawer
        from OpenGLContext.scenegraph.particles import ParticleEmitter

        steps, nodes = [], []
        real_upload, real_advance = ParticleDrawer.upload, ParticleEmitter._advance
        ParticleDrawer.upload = lambda self, frame, rows: (nodes.append(type(self.node).__name__), real_upload(self, frame, rows))[1]
        ParticleEmitter._advance = lambda self, *a, **k: (steps.append(type(self).__name__), real_advance(self, *a, **k))[1]
        try:
            placed = [basenodes.Transform(translation=(x * 0.25 - count / 8, 0, 0), children=[scenes.emitter()]) for x in range(count)]
            with scene_context([scenes.particle_view(), scenes.sun(), *placed], size=SIZE, api='webgpu', ibl='off') as context:
                for _ in range(frames):
                    drawn_image(context)
        finally:
            ParticleDrawer.upload, ParticleEmitter._advance = real_upload, real_advance
        return nodes, steps

    def test_many_emitters_are_one_upload_a_frame(self):
        nodes, steps = self.uploads(8)
        assert set(nodes) == {'Swarm'}
        assert len(nodes) <= 4
        assert steps == []

    def test_a_few_emitters_are_uploaded_each(self):
        nodes, steps = self.uploads(2)
        assert set(nodes) == {'ParticleEmitter'}
        assert len(nodes) >= 4 and set(steps) == {'ParticleEmitter'}

    def test_a_swarm_small_on_screen_is_stepped_every_third_frame(self):
        from OpenGLContext.passes.webgpuparticles import ParticleDrawer
        from OpenGLContext.scenegraph.particles import FAR_INTERVAL

        uploaded = []
        real = ParticleDrawer.upload
        ParticleDrawer.upload = lambda self, frame, rows: (uploaded.append(type(self.node).__name__), real(self, frame, rows))[1]
        try:
            far = [basenodes.Transform(translation=(x * 0.25, 0, -150), children=[scenes.emitter(rate=30.0, burst=0, burstOnStart=False, lifetime=2.0, speed=1.0, prewarm=0.5)])
                   for x in range(8)]
            with scene_context([scenes.particle_view(), scenes.sun(), *far], size=SIZE, api='webgpu', ibl='off') as context:
                for _ in range(3 * FAR_INTERVAL):
                    drawn_image(context)
        finally:
            ParticleDrawer.upload = real
        assert set(uploaded) == {'Swarm'}
        assert 0 < len(uploaded) <= 3 * FAR_INTERVAL // 2
