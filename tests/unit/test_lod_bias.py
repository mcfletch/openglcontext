"""The level-of-detail bias of mipmapped textures: the registry, and a texture rendered sharper with it (GL)."""
import numpy as np
import pytest
from OpenGL import GL
from PIL import Image

from OpenGLContext.render import lodbias, resources
from OpenGLContext.render.device import (
    FilterMode, MipmapMode, SamplerDescription, TextureDescription, TextureFormat, TextureUsage,
)
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.imagedata import ImageDataTexture
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.glcontext import gl_available, hidden_window
from OpenGLContext.testing.scenes import drawn_image, scene_context

MIPPED = SamplerDescription(FilterMode.LINEAR, FilterMode.LINEAR, MipmapMode.LINEAR)
FLAT = SamplerDescription(FilterMode.LINEAR, FilterMode.LINEAR, MipmapMode.NONE)


@pytest.fixture
def window():
    if not gl_available():
        pytest.skip('no GL context can be made here')
    with hidden_window('lod bias', size=(32, 32)):
        yield
        lodbias.forget()


def texture(sampling):
    made = resources.create_texture(TextureDescription(
        8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED, mip_levels=4))
    made.set_sampling(sampling)
    return made


def stored(made):
    made.bind()
    return float(GL.glGetTexParameterfv(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_LOD_BIAS))


class TestTheRegistry:
    def test_a_mipmapped_texture_takes_the_bias_applied_after_it_was_made(self, window):
        made = texture(MIPPED)
        assert lodbias.apply(-1.0) >= 1
        assert stored(made) == -1.0
        assert made.lod_bias == -1.0

    def test_a_texture_given_its_sampling_later_takes_the_bias_in_force(self, window):
        lodbias.apply(-0.5)
        assert stored(texture(MIPPED)) == -0.5

    def test_a_texture_with_no_mip_filter_is_left_alone(self, window):
        flat = texture(FLAT)
        lodbias.apply(-1.0)
        assert stored(flat) == 0.0

    def test_applying_what_is_in_force_writes_nothing(self, window):
        texture(MIPPED)
        lodbias.apply(-1.0)
        assert lodbias.apply(-1.0) == 0

    def test_a_bias_of_nothing_puts_the_textures_back(self, window):
        made = texture(MIPPED)
        lodbias.apply(-1.0)
        lodbias.apply(0.0)
        assert stored(made) == 0.0

    def test_a_deleted_texture_is_not_written(self, window):
        gone = texture(MIPPED)
        gone.delete()
        del gone
        assert lodbias.apply(-1.0) == 0


class FakeTexture:
    """A texture that records the bias it is given."""

    def __init__(self):
        self.lod_bias = 0.0
        self.writes = []

    def set_lod_bias(self, bias):
        self.lod_bias = bias
        self.writes.append(bias)


class TestContextsThatShare:
    """Textures are kept by the context that owns them, and a context made to share is one with its parent."""

    @pytest.fixture
    def current(self, monkeypatch):
        held = {'handle': 'window'}
        monkeypatch.setattr(lodbias, '_handle', lambda: held['handle'])
        yield held
        for handle in ('window', 'uploader', 'other'):
            lodbias.forget(handle)

    def test_a_texture_of_one_context_is_not_written_for_another(self, current):
        mine, theirs = FakeTexture(), FakeTexture()
        lodbias.noticed(mine)
        current['handle'] = 'other'
        lodbias.noticed(theirs)
        lodbias.apply(-1.0)
        assert theirs.writes == [-1.0]
        assert mine.writes == []

    def test_a_texture_made_on_a_context_that_shares_is_written_for_its_parent(self, current):
        lodbias.share('uploader', 'window')
        current['handle'] = 'uploader'
        made_on_the_thread = FakeTexture()
        lodbias.noticed(made_on_the_thread)
        current['handle'] = 'window'
        assert lodbias.apply(-1.0) == 1
        assert made_on_the_thread.writes == [-1.0]

    def test_a_texture_the_sharing_context_makes_later_takes_the_parents_bias(self, current):
        lodbias.share('uploader', 'window')
        lodbias.apply(-0.5)
        current['handle'] = 'uploader'
        assert lodbias.noticed(FakeTexture()) == -0.5
        assert lodbias.bias() == -0.5

    def test_the_sharing_context_going_away_leaves_the_parents_textures(self, current):
        lodbias.share('uploader', 'window')
        kept = FakeTexture()
        lodbias.noticed(kept)
        lodbias.forget('uploader')
        assert lodbias.apply(-1.0) == 1
        assert kept.writes == [-1.0]

    def test_the_parent_going_away_takes_the_links_to_it(self, current):
        lodbias.share('uploader', 'window')
        lodbias.noticed(FakeTexture())
        lodbias.forget('window')
        assert lodbias.apply(-1.0) == 0
        current['handle'] = 'uploader'
        assert lodbias.bias() == 0.0


def stripes(period=1, size=256):
    """A vertical stripe pattern of ``period`` texels, which the coarser mip levels average to grey."""
    columns = (np.arange(size) // period) % 2
    pixels = np.repeat((columns * 255).astype('u1')[None, :], size, axis=0)
    return Image.fromarray(np.dstack([pixels] * 3), 'RGB')


def slanted_plane(image):
    material = PhysicalMaterial(baseTexture=ImageDataTexture(image=image), baseColor=(1, 1, 1),
                                emissiveColor=(0, 0, 0), roughness=1.0, metallic=0.0)
    shape = basenodes.Shape(geometry=basenodes.Box(size=(8, 0.1, 40)),
                            appearance=basenodes.Appearance(material=material))
    return [basenodes.Viewpoint(position=(0, 1.5, 6), orientation=(1, 0, 0, -0.12)), shape]


def contrast(bias):
    """The standard deviation of the plane's pixels, at ``quality.textureLodBias`` ``bias``."""
    with scene_context(slanted_plane(stripes()), size=(96, 96), quality={'temporalAA': 'taa', 'textureLodBias': bias}) as context:
        drawn_image(context)
        image = drawn_image(context).astype(float).mean(axis=2)
    return float(image[40:90].std())


def test_a_fine_texture_is_sharper_with_a_negative_bias_than_without():
    plain, sharp = contrast(0.0), contrast(-2.0)
    assert sharp > plain * 1.15, (plain, sharp)


class TestWhatAFrameApplies:
    def bias_after(self, **definition):
        with scene_context(slanted_plane(stripes()), size=(64, 64), **definition) as context:
            drawn_image(context)
            return lodbias.bias()

    def test_a_taau_frame_takes_log2_of_the_scale_and_the_authored_sharpening(self):
        assert self.bias_after(quality={'temporalAA': 'taau', 'renderScale': 0.5, 'textureLodBias': (-0.25)}) == pytest.approx(-1.25)

    def test_a_taa_frame_takes_the_authored_sharpening_alone(self):
        assert self.bias_after(quality={'temporalAA': 'taa', 'renderScale': 0.5, 'textureLodBias': (-0.5)}) == -0.5

    def test_a_frame_with_the_option_off_takes_none(self):
        assert self.bias_after(quality={'renderScale': 0.5, 'textureLodBias': (-0.5)}) == 0.0

    def test_a_bias_that_was_applied_is_taken_off_when_the_option_is(self):
        with scene_context(slanted_plane(stripes()), size=(64, 64), quality={'temporalAA': 'taau', 'renderScale': 0.5}) as context:
            drawn_image(context)
            assert lodbias.bias() == -1.0
            context.contextDefinition.quality.temporalAA = 'off'
            drawn_image(context)
            assert lodbias.bias() == 0.0
