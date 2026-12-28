"""The levels of a LOD node on the Vulkan pass, which holds pooled static meshes in a store: a level is made before the camera needs it."""
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.scenegraph import basenodes, surfaces  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context, settled_image  # noqa: E402 after the skip
from tests.helpers.pooled_shapes import static_shape  # noqa: E402 after the skip
from tests.helpers import webgpu_lod_scenes as scenes  # noqa: E402 after the skip
from tests.helpers.webgpu_lod import SIZE, centre, is_green, is_red  # noqa: E402 after the skip


def pooled_levels():
    """Three levels that are pooled static meshes, which the pass holds in its store a few frames after it first walks them."""

    def level(size, colour):
        return static_shape(surfaces.block(size), basenodes.PhysicalMaterial(baseColor=colour, metallic=0.0, roughness=0.6))

    return [level((1.6, 1.6, 1.6), (0.9, 0.15, 0.1)), level((1.8, 1.8, 1.8), (0.1, 0.8, 0.2)), level((2.0, 2.0, 2.0), (0.15, 0.3, 0.95))]


def still_shapes():
    """Two dozen pooled shapes far behind the others: shapes the scene has, whichever level a node chooses."""
    material = basenodes.PhysicalMaterial(baseColor=(0.5, 0.5, 0.5), metallic=0.0, roughness=0.6)
    return [basenodes.Transform(translation=(-3.0 + 0.5 * n, -1.4, -12.0), children=[static_shape(surfaces.block((0.3, 0.3, 0.3 + 0.01 * n)), material)])
            for n in range(24)]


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


def test_a_glowing_level_that_is_not_drawn_lights_nothing():
    """Every level is made once, so the neon of the second is held by the store while the first is the one drawn."""
    from OpenGLContext.passes.renderpass import device_pass  # noqa: PLC0415 only this test reads the lights
    from tests.helpers import webgpu_light_scenes as lights  # noqa: PLC0415 as above

    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)

    children = lights.neon_street()
    neon = static_shape(surfaces.block((5.0, 0.08, 0.08)), lights.neon_appearance((1.0, 0.15, 0.1), 6.0).material)
    chain = basenodes.LOD(level=[basenodes.Group(), basenodes.Transform(translation=(0.0, 1.6, -1.0), children=[neon])], range=[1000.0])
    children[3] = chain
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', lights={'emissive': True}) as context:
        settled_image(context)
        assert chain.whichLevel == 0 and device_pass(context).prepare(context).view_lights.count == 0
        chain.range = [0.001]
        settled_image(context)
        assert chain.whichLevel == 1 and device_pass(context).prepare(context).view_lights.count > 0


def test_a_frame_that_changes_one_level_asks_the_store_about_that_node_and_not_the_whole_scene(monkeypatch):
    from OpenGLContext.passes.device import staticstore  # noqa: PLC0415 only this test reads the store

    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    crowd = still_shapes()
    node = basenodes.LOD(level=pooled_levels(), range=[10.0, 20.0])
    asked = []
    find = staticstore.StaticStore.find
    monkeypatch.setattr(staticstore.StaticStore, 'find', lambda self, shape, at=None: asked.append(shape) or find(self, shape, at))
    with scene_context([scenes.seen_from(5.0), scenes.sun(), *crowd, node], size=SIZE, api='vulkan', software=True, ibl='off', tessellationLOD=False) as context:
        assert is_red(centre(settled_image(context)))
        asked.clear()
        context.getViewPlatform().position = (0, 0.5, 14.0)
        assert is_green(centre(drawn_image(context)))
    assert 0 < len(asked) <= 6, 'one shape of the 25 the scene holds is asked about, not each of them: %d' % len(asked)



@pytest.mark.parametrize('waited', [0, 1, 2], ids=['at', 'after', 'later'])
def test_a_chain_that_arrives_after_the_first_frames_draws_the_level_the_camera_reaches_in_the_frame_that_chooses_it(waited):
    """A streamed tile's chains are mounted while the scene is drawing, after the warm-up of the scene's first nodes has ended."""
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    node = basenodes.LOD(level=pooled_levels(), range=[10.0, 20.0])
    with scene_context([scenes.seen_from(5.0), scenes.sun(), *still_shapes()], size=SIZE, api='vulkan', software=True, ibl='off',
                       tessellationLOD=False) as context:
        settled_image(context)
        context.getSceneGraph().children.append(node)
        assert is_red(centre(settled_image(context)))
        for _ in range(waited):
            drawn_image(context)
        context.getViewPlatform().position = (0, 0.5, 14.0)
        assert is_green(centre(drawn_image(context))), 'the level was made before the frame that draws it'
