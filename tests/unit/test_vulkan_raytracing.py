"""Ray tracing over Vulkan: shadows and reflections traced, and a scenegraph drawn by an ``api='vulkan'`` context.

Runs with the validation layer watching, on lavapipe or a GPU as
``OPENGLCONTEXT_VULKAN_ADAPTER`` and ``LIBGL_ALWAYS_SOFTWARE`` choose; skipped
where there is no Vulkan device with ray tracing or no ``OpenGL.vk``.
"""

import gc
import shutil

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext import renderoptions  # noqa: E402 after the skip
from OpenGLContext.backends.vulkan import shaders  # noqa: E402 after the skip
from OpenGLContext.backends.vulkan.device import VulkanDevice  # noqa: E402 after the skip
from OpenGLContext.backends.vulkan.raytracing import (  # noqa: E402 after the skip
    RayInstance, RayLight, RayMaterial, RayMesh, RayTracer,
)
from OpenGLContext.context import Context  # noqa: E402 after the skip
from OpenGLContext.passes.vulkanraytracepass import linear_from_srgb, material_of  # noqa: E402 after the skip
from OpenGLContext.render.device import DeviceUnavailable, TextureFormat, TextureUsage  # noqa: E402 after the skip
from OpenGLContext.scenegraph.basenodes import (  # noqa: E402 after the skip
    Appearance, Background, Box, DirectionalLight, Material, NavigationInfo, Shape, Transform, Viewpoint,
    sceneGraph,
)
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip

SIZE = 64


@pytest.fixture(scope='module')
def shared():
    reason = vulkan_unavailable(ray_tracing=True)
    if reason:
        pytest.skip(reason)
    device = VulkanDevice.create(validation=True)
    yield device
    device.close()
    assert not device.messages


@pytest.fixture
def device(shared):
    before = len(shared.messages)
    yield shared
    assert not shared.messages[before:], 'the validation layer reported errors'


@pytest.fixture
def validated(monkeypatch):
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')
    renderoptions.reset_env_cache()
    yield
    renderoptions.reset_env_cache()


def square(half, z=0.0, facing=1.0):
    """A square in the plane ``z``, its normal along ``facing`` times z."""
    return RayMesh(
        np.array([(-half, -half, z), (half, -half, z), (half, half, z), (-half, half, z)]),
        np.array([(0.0, 0.0, facing)] * 4), np.array([(0, 1, 2), (0, 2, 3)]))


def placed(mesh, x=0.0, y=0.0, z=0.0, **material):
    transform = np.eye(4)
    transform[3, :3] = (x, y, z)
    return RayInstance(mesh, transform, RayMaterial(**material))


#: An orthographic camera looking down -z at x and y from -2 to 2.
DOWN = np.diag([2.0, 2.0, -5.0, 1.0])


def traced(device, instances, lights=(), **named):
    tracer = RayTracer(device)
    tracer.set_scene(instances)
    target = device.create_texture(SIZE, SIZE, TextureFormat.RGBA8_UNORM, TextureUsage.STORAGE)
    tracer.render(target, DOWN, lights, **named)
    return device.read_texture(target).astype(int)


def at(picture, x, y):
    """The pixel under the world point ``(x, y)`` of the :data:`DOWN` camera."""
    return picture[int((2.0 - y) / 4.0 * SIZE), int((x + 2.0) / 4.0 * SIZE)]


class TestTracing:
    def test_a_ray_that_misses_takes_the_sky(self, device):
        picture = traced(device, [placed(square(0.5), unlit=True, base=(1.0, 0.0, 0.0))], sky=(0.0, 0.0, 1.0))
        assert tuple(at(picture, 0.0, 0.0)[:3]) == (255, 0, 0)
        assert tuple(at(picture, 1.5, 1.5)[:3]) == (0, 0, 255)

    def test_the_top_of_the_picture_is_up(self, device):
        picture = traced(device, [placed(square(0.4), y=1.0, unlit=True, base=(0.0, 1.0, 0.0))])
        assert tuple(at(picture, 0.0, 1.0)[:3]) == (0, 255, 0)
        assert tuple(at(picture, 0.0, -1.0)[:3]) == (0, 0, 0)

    def test_an_occluder_casts_a_shadow(self, device):
        floor = placed(square(2.0), base=(0.8, 0.8, 0.8))
        # The light travels toward +x and down, so the shadow lies one unit to the right.
        occluder = placed(square(0.4), x=-1.0, z=1.0, base=(0.8, 0.8, 0.8))
        picture = traced(device, [floor, occluder], [RayLight(direction=(1.0, 0.0, -1.0))])
        shadow, lit = at(picture, 0.0, 0.0)[0], at(picture, 1.4, 0.0)[0]
        assert shadow < 60 < 180 < lit

    def test_a_point_light_falls_off(self, device):
        light = RayLight(kind='point', position=(-1.5, 0.0, 0.5), attenuation=(0.0, 0.0, 1.0), floor=1e-4)
        picture = traced(device, [placed(square(2.0))], [light])
        assert at(picture, -1.5, 0.0)[0] > at(picture, 0.0, 0.0)[0] > at(picture, 1.5, 0.0)[0]

    def test_a_polished_metal_reflects(self, device):
        mirror = placed(square(2.0), metallic=1.0, roughness=0.0, base=(1.0, 1.0, 1.0))
        # Behind the camera: seen only in the mirror.
        behind = placed(square(10.0, facing=-1.0), z=8.0, unlit=True, base=(0.0, 1.0, 0.0))
        picture = traced(device, [mirror, behind])
        assert tuple(at(picture, 0.0, 0.0)[:3]) == (0, 255, 0)
        without = traced(device, [mirror, behind], bounces=0)
        assert at(without, 0.0, 0.0)[1] < 60

    def test_the_scene_is_rebuilt_only_when_it_changes(self, device):
        tracer = RayTracer(device)
        mesh = square(0.5)
        scene = [placed(mesh), placed(mesh, x=1.0)]
        assert tracer.set_scene(scene)
        assert tracer.mesh_count() == 1
        assert not tracer.set_scene(list(scene))
        assert tracer.set_scene([placed(mesh), placed(mesh, x=1.5)])
        assert tracer.set_scene([placed(square(0.25))])
        del mesh, scene
        gc.collect()
        assert tracer.mesh_count() == 1

    def test_an_empty_scene_is_all_sky(self, device):
        picture = traced(device, [], sky=(1.0, 0.0, 0.0))
        assert (picture[..., 0] == 255).all()


class TestRefusals:
    def test_a_mesh_without_a_normal_for_each_position(self):
        with pytest.raises(ValueError, match='normal for each'):
            RayMesh(np.zeros((3, 3)), np.zeros((2, 3)), np.array([(0, 1, 2)]))

    def test_an_index_past_the_positions(self):
        with pytest.raises(ValueError, match='names no position'):
            RayMesh(np.zeros((3, 3)), np.zeros((3, 3)), np.array([(0, 1, 3)]))

    def test_a_light_of_no_kind(self):
        with pytest.raises(ValueError, match='directional, point or spot'):
            RayLight(kind='area')

    def test_drawing_before_a_scene(self, device):
        target = device.create_texture(4, 4, TextureFormat.RGBA8_UNORM, TextureUsage.STORAGE)
        with pytest.raises(ValueError, match='after set_scene'):
            RayTracer(device).render(target, DOWN)

    def test_a_device_without_ray_tracing(self, shared):
        plain = VulkanDevice.create(ray_tracing=False)
        try:
            with pytest.raises(DeviceUnavailable, match='ray tracing'):
                RayTracer(plain)
        finally:
            plain.close()


def test_the_engine_shaders_compile_and_each_ships_its_spirv(tmp_path):
    if not (shutil.which('glslangValidator') or shutil.which('glslang')):
        pytest.skip('no GLSL to SPIR-V compiler')
    names = shaders.build_engine_shaders(str(tmp_path))
    assert set(names) >= {'trace.rgen', 'trace.rmiss', 'shadow.rmiss', 'trace.rchit'}
    for name in names:
        assert shaders.engine_shader(name)[:4] == (tmp_path / (name + '.spv')).read_bytes()[:4]


class TestMaterials:
    def test_an_x3d_materials_colour_is_made_linear(self):
        shape = Shape(geometry=Box(), appearance=Appearance(material=Material(diffuseColor=(0.5, 0.5, 0.5))))
        assert material_of(shape).base[0] == pytest.approx(0.5, abs=0.3)
        assert linear_from_srgb((0.5, 0.5, 0.5))[0] == pytest.approx(0.214, abs=0.001)


def scene():
    return sceneGraph(children=[
        Viewpoint(position=(0.0, 0.0, 6.0)),
        NavigationInfo(headlight=False),
        Background(skyColor=[(0.0, 0.0, 1.0)]),
        DirectionalLight(direction=(0.0, 0.0, -1.0)),
        Transform(children=[Shape(
            geometry=Box(size=(2.0, 2.0, 2.0)),
            appearance=Appearance(material=Material(diffuseColor=(1.0, 0.0, 0.0))))]),
    ])


@pytest.fixture
def context(shared, validated):
    made = Context(api='vulkan', windowsystem='vulkan', size=(SIZE, SIZE), rayTracing=True)
    yield made
    messages = made.windowsystem.device.messages
    made.releaseWindow()
    assert not messages


class TestTheContext:
    def test_it_opens_the_vulkan_window_system_with_no_gl(self, context):
        assert context.windowsystem.name == 'vulkan'
        assert context.contextDefinition.api == 'vulkan'
        assert context.contextDefinition.profile == 'core'
        assert context.windowsystem.drawsWithGL is False

    def test_a_scenegraph_is_ray_traced(self, context):
        context.sg = scene()
        context.OnDraw(force=1)
        picture = context.windowsystem.readFrame().astype(int)
        red, green, blue = picture[SIZE // 2, SIZE // 2]
        assert red > 180 and green < 80 and blue < 80
        assert tuple(picture[2, 2]) == (0, 0, 255)
        drawn = context.backend.drawing_pass(context)
        assert len(drawn.instances) == 1 and len(drawn.lights) == 1

    def test_each_frame_is_presented(self, context):
        presented = []
        present = context.presentFrame
        context.presentFrame = lambda *args, **kwargs: (presented.append(1), present(*args, **kwargs))[1]
        context.sg = scene()
        context.OnDraw(force=1)
        assert presented == [1]

    def test_a_scene_with_no_light_gets_a_headlight(self, context):
        context.sg = sceneGraph(children=[
            Viewpoint(position=(0.0, 0.0, 6.0)),
            Shape(geometry=Box(), appearance=Appearance(material=Material(diffuseColor=(0.0, 1.0, 0.0))))])
        context.OnDraw(force=1)
        assert context.windowsystem.readFrame()[SIZE // 2, SIZE // 2, 1] > 150

    def test_a_resize_traces_at_the_new_size(self, context):
        context.sg = scene()
        context.OnResize(40, 20)
        context.OnDraw(force=1)
        assert context.windowsystem.readFrame().shape == (20, 40, 3)


class TestTheRasterContext:
    """An ``api='vulkan'`` context draws by raster unless ``rayTracing`` asks otherwise."""

    @pytest.fixture
    def raster(self, shared, validated):
        if not shaders.translator_found():
            pytest.skip('no WGSL to SPIR-V translator (naga)')
        made = Context(api='vulkan', windowsystem='vulkan', size=(SIZE, SIZE))
        yield made
        messages = made.windowsystem.device.messages
        made.releaseWindow()
        assert not messages

    def test_a_scenegraph_is_drawn_by_the_raster_pass(self, raster):
        raster.sg = scene()
        raster.OnDraw(force=1)
        raster.OnDraw(force=1)
        red, green, blue = raster.windowsystem.readFrame().astype(int)[SIZE // 2, SIZE // 2]
        assert red > 120 and green < 80 and blue < 80
        assert type(raster.backend.drawing_pass(raster)).__name__ == 'WebGPUPass'
