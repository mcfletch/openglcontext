"""The G-buffer of a WebGPU context: the cases of ``test_gbuffer.py`` (GL) on a device.

A metallic sphere is drawn with ``occlusion.method`` on, which makes the frame draw its opaque lit surfaces again into the G-buffer's
targets (:mod:`OpenGLContext.passes.webgpugbuffer`), and the targets are read back from the device.
"""
import numpy as np
import pytest

from OpenGLContext.loaders.loader import Loader
from OpenGLContext.passes import gbuffer, normalcoding, webgpugbuffer
from OpenGLContext.passes.renderpass import webgpu_pass
from OpenGLContext.passes.webgpuambientocclusion import WebGPUAmbientOcclusion
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit import webgpu_mirror_scenes as mirrors
from tests.unit import webgpu_scenes as scenes
from tests.unit.test_gbuffer import sphere

SIZE = 96


@pytest.fixture(autouse=True)
def webgpu_is_available():
    reason = api_unavailable('webgpu')
    if reason:
        pytest.skip(reason)


class Frame:
    """A drawn frame of a context and the G-buffer's textures read from its device, top row first."""

    def __init__(self, context):
        self.context = context
        self.device = context.windowsystem.liveDevice()
        self.textures = webgpu_pass(context).screen.gbuffer_textures
        assert self.textures is not None

    def read(self, name):
        """The attachment as floats, an 8-bit one as the 0 to 1 a shader wrote."""
        texels = self.device.read_texture(getattr(self.textures, name))
        return texels.astype('d') / 255.0 if texels.dtype == np.uint8 else texels.astype('d')


@pytest.fixture
def frame():
    with scene_context(sphere(), size=(SIZE, SIZE), api='webgpu', occlusion={'method': 'screen'}) as context:
        drawn_image(context)
        yield Frame(context)


def test_the_normal_attachment_holds_the_view_space_normal_of_the_visible_surface(frame):
    normals = normalcoding.decode(frame.read('normal'))
    centre = normals[SIZE // 2, SIZE // 2]
    assert centre[2] > 0.99
    right = normals[SIZE // 2, SIZE // 2 + 5]
    left = normals[SIZE // 2, SIZE // 2 - 5]
    assert right[0] > 0.1 > -0.1 > left[0]
    assert np.linalg.norm(right) == pytest.approx(1.0, abs=1e-3)


def test_the_normal_leans_up_in_the_upper_half_of_the_sphere(frame):
    normals = normalcoding.decode(frame.read('normal'))
    above = normals[SIZE // 2 - 5, SIZE // 2]
    below = normals[SIZE // 2 + 5, SIZE // 2]
    assert above[1] > 0.1 > -0.1 > below[1]


def test_the_surface_attachment_holds_roughness_metallic_and_class(frame):
    roughness, metallic, kind = gbuffer.decode_surface(frame.read('surface'))
    assert roughness[SIZE // 2, SIZE // 2] == pytest.approx(0.3, abs=0.01)
    assert metallic[SIZE // 2, SIZE // 2] == pytest.approx(0.8, abs=0.01)
    assert kind[SIZE // 2, SIZE // 2] == gbuffer.SURFACE_OPAQUE


def test_a_pixel_no_surface_covers_is_class_zero_with_no_light(frame):
    _roughness, _metallic, kind = gbuffer.decode_surface(frame.read('surface'))
    assert kind[2, 2] == gbuffer.SURFACE_NONE
    assert frame.read('ambient_diffuse')[2, 2, :3].max() == 0.0
    assert np.abs(frame.read('normal')[2, 2]).max() == 0.0


def test_the_ambient_attachments_hold_the_image_based_light_the_surface_reflects(frame):
    diffuse = frame.read('ambient_diffuse')[SIZE // 2, SIZE // 2, :3]
    specular = frame.read('ambient_specular')[SIZE // 2, SIZE // 2, :3]
    assert diffuse.min() > 0.0
    assert specular.min() > 0.0


def test_the_diffuse_colour_attachment_is_the_base_colour_less_the_metal_share(frame):
    colour = frame.read('diffuse_colour')[SIZE // 2, SIZE // 2, :3]
    # a copper-coloured sphere, 0.8 metallic
    assert colour == pytest.approx(np.array([0.8, 0.5, 0.3]) * 0.2, abs=0.01)
    assert frame.read('diffuse_colour')[2, 2, :3].max() == 0.0


def test_the_specular_weight_is_the_reflectance_the_lobe_applies(frame):
    weight = frame.read('specular_weight')[SIZE // 2, SIZE // 2, :3]
    assert weight.min() > 0.2
    assert weight.max() <= 1.0
    assert frame.read('specular_weight')[2, 2, :3].max() == 0.0


def test_the_attachments_have_the_size_of_the_frame_and_fit_the_bytes_a_device_guarantees(frame):
    assert frame.textures.size == (SIZE, SIZE)
    assert webgpugbuffer.BYTES_PER_SAMPLE == 32
    for texture in frame.textures.attachments:
        assert (texture.width, texture.height) == (SIZE, SIZE)


def test_the_lit_colour_is_the_same_with_the_attachments_as_without(monkeypatch):
    monkeypatch.setattr(WebGPUAmbientOcclusion, 'apply', lambda self, frame, scene, *args, **named: scene)
    with scene_context(sphere(), size=(SIZE, SIZE), api='webgpu') as context:
        plain = drawn_image(context).astype(int)
    with scene_context(sphere(), size=(SIZE, SIZE), api='webgpu', occlusion={'method': 'screen'}) as context:
        written = drawn_image(context).astype(int)
    assert np.abs(plain - written).max() <= 2


def test_a_surface_the_nearer_one_hides_is_not_written():
    wall = basenodes.Transform(translation=(0, 0, -3), children=[basenodes.Shape(
        geometry=basenodes.Box(size=(6, 6, 0.1)),
        appearance=basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.5, 0.5, 0.5), metallic=0.0, roughness=0.9)))])
    with scene_context(sphere() + [wall], size=(SIZE, SIZE), api='webgpu', occlusion={'method': 'screen'}) as context:
        drawn_image(context)
        _roughness, metallic, kind = gbuffer.decode_surface(Frame(context).read('surface'))
    assert kind[SIZE // 2, SIZE // 2] == gbuffer.SURFACE_OPAQUE
    assert metallic[SIZE // 2, SIZE // 2] == pytest.approx(0.0, abs=0.01)


def test_many_copies_of_one_shape_are_written_from_the_one_instanced_draw():
    ball = basenodes.Shape(geometry=basenodes.Sphere(radius=0.8), appearance=basenodes.Appearance(
        material=PhysicalMaterial(baseColor=(0.2, 0.6, 0.3), metallic=0.0, roughness=0.55)))
    copies = [basenodes.Transform(translation=(x, y, -5), children=[ball]) for x in (-2, 0, 2) for y in (-2, 0, 2)]
    with scene_context(copies, size=(SIZE, SIZE), api='webgpu', occlusion={'method': 'screen'}) as context:
        drawn_image(context)
        roughness, _metallic, kind = gbuffer.decode_surface(Frame(context).read('surface'))
        planned = webgpu_pass(context).prepare(context)
    assert [draw.instanced for draw in planned.gbuffer_draws] == [True]
    covered = kind == gbuffer.SURFACE_OPAQUE
    assert covered.sum() > 400
    assert roughness[covered].mean() == pytest.approx(0.55, abs=0.01)


def test_a_frame_with_no_screen_space_option_writes_no_attachments():
    with scene_context(sphere(), size=(SIZE, SIZE), api='webgpu') as context:
        drawn_image(context)
        assert webgpu_pass(context).screen.gbuffer_textures is None


def test_the_attachments_are_given_back_when_the_option_stops():
    with scene_context(sphere(), size=(SIZE, SIZE), api='webgpu', occlusion={'method': 'screen'}) as context:
        drawn_image(context)
        assert webgpu_pass(context).screen.gbuffer_textures is not None
        context.contextDefinition.occlusion.method = 'off'
        drawn_image(context)
        assert webgpu_pass(context).screen.gbuffer_textures is None


def test_a_document_material_is_lit_by_x3d_rules_and_writes_no_surface():
    document = Loader.loads(b"""<X3D version='4.0'><Scene><Shape><Appearance><Material diffuseColor='0.6 0.2 0.2'/></Appearance>
<Sphere radius='1.2'/></Shape></Scene></X3D>""", 'sphere.x3d')
    with scene_context(document, size=(SIZE, SIZE), api='webgpu', occlusion={'method': 'screen'}) as context:
        image = drawn_image(context)
        surface = Frame(context).read('surface')
    assert image[SIZE // 2, SIZE // 2].max() > 20
    assert gbuffer.decode_surface(surface)[2].max() == gbuffer.SURFACE_NONE


def test_a_device_that_cannot_read_depth_texels_writes_none_and_says_so_once(caplog):
    with scene_context(sphere(), size=(SIZE, SIZE), api='webgpu', occlusion={'method': 'screen'}) as context:
        context.windowsystem.liveDevice().depth_texel_reads = False
        with caplog.at_level('INFO', logger='OpenGLContext.passes'):
            for _ in range(3):
                image = drawn_image(context)
        assert webgpu_pass(context).screen.gbuffer_textures is None
    assert image[SIZE // 2, SIZE // 2].min() > 20
    said = [record for record in caplog.records
            if 'occlusion.method is off: the device cannot read a depth texture texel by texel' in record.getMessage()]
    assert len(said) == 1


def test_a_skinned_mesh_is_written_where_its_pose_puts_it():
    covered = {}
    for name, children in (('bent', scenes.a_skinned_bar_bent_at_the_middle()), ('straight', scenes.a_skinned_bar_in_the_rest_pose())):
        with scene_context(children, size=(SIZE, SIZE), api='webgpu', ibl='off', occlusion={'method': 'screen'}) as context:
            image = drawn_image(context).astype(int)
            kind = gbuffer.decode_surface(Frame(context).read('surface'))[2]
        covered[name] = kind == gbuffer.SURFACE_OPAQUE
        lit = np.abs(image - image[1, 1]).max(axis=2) > 20
        assert (covered[name] & lit).sum() > 0.9 * lit.sum()
        assert (covered[name] & ~lit).sum() < 0.1 * covered[name].sum()
    assert (covered['bent'] ^ covered['straight']).sum() > 100


def test_a_planar_reflector_is_written_as_surface_class_five_and_the_objects_before_it_as_class_one():
    with scene_context(mirrors.a_mirror_on_the_wall(), size=(SIZE, SIZE), api='webgpu', ibl='full', reflectionViews=4,
                       occlusion={'method': 'screen'}) as context:
        for _ in range(3):
            drawn_image(context)
        kind = gbuffer.decode_surface(Frame(context).read('surface'))[2]
    assert (kind == gbuffer.SURFACE_REFLECTOR).sum() > 300
    assert (kind == gbuffer.SURFACE_OPAQUE).sum() > 300
