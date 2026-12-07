"""The levels of a LOD node on the Vulkan pass, which holds pooled static meshes in a store: a level is made before the camera needs it."""
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.scenegraph import basenodes  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context, settled_image  # noqa: E402 after the skip
from tests.unit import webgpu_lod_scenes as scenes  # noqa: E402 after the skip
from tests.unit.test_webgpu_lod import SIZE, centre, is_green, is_red  # noqa: E402 after the skip


def pooled_levels():
    """Three levels that are pooled static meshes, which the pass holds in its store a few frames after it first walks them."""
    from OpenGLContext.bin.showcase import build  # noqa: PLC0415 only these tests build pooled shapes
    from OpenGLContext.scenegraph import surfaces  # noqa: PLC0415 as above

    def level(size, colour):
        return build.static_shape(surfaces.block(size), basenodes.PhysicalMaterial(baseColor=colour, metallic=0.0, roughness=0.6))

    return [level((1.6, 1.6, 1.6), (0.9, 0.15, 0.1)), level((1.8, 1.8, 1.8), (0.1, 0.8, 0.2)), level((2.0, 2.0, 2.0), (0.15, 0.3, 0.95))]


@pytest.mark.parametrize('waited', [0, 1], ids=['at', 'after'])
def test_a_level_the_camera_reaches_is_drawn_in_the_first_frame_that_chooses_it(waited):
    """The pass holds a shape new to its store only on every few frames: the two runs choose the level on consecutive frames, one of which is not one of those."""
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    node = basenodes.LOD(level=pooled_levels(), range=[10.0, 20.0])
    with scene_context([scenes.seen_from(5.0), scenes.sun(), node], size=SIZE, api='vulkan', software=True, ibl='off', tessellationLOD=False) as context:
        assert is_red(centre(settled_image(context)))
        for _ in range(waited):
            drawn_image(context)
        context.getViewPlatform().position = (0, 0.5, 14.0)
        assert is_green(centre(drawn_image(context))), 'the level was made before the frame that draws it'
