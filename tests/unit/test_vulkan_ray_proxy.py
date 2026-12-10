"""A RayProxy holds shapes the ray scene meets and the frame does not draw; ``Shape.visibleToRays`` takes a drawn shape out of the ray scene.

The scene of ``test_vulkan_ray_shadows``: a floor seen from above, an occluder two units over its middle and a sun at 45 degrees.
"""
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.scenegraph.basenodes import Appearance, Box, Shape, Transform  # noqa: E402 after the skip
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 after the skip
from OpenGLContext.scenegraph.rayproxy import RayProxy  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from tests.unit.test_vulkan_ray_shadows import SHADED, SIZE, scene, sun  # noqa: E402 after the skip


def red():
    return Appearance(material=PhysicalMaterial(baseColor=(0.8, 0.1, 0.1), metallic=0.0, roughness=0.9))


def occluder(**fields):
    return Transform(translation=(0.0, 2.0, 0.0), children=[Shape(geometry=Box(size=(2.0, 0.2, 2.0)), appearance=red(), **fields)])


def floor_scene(*extra):
    return scene(sun())[:4] + list(extra)


def traced(children, **definition):
    """The picture of the scene with traced shadows, and the ray scene's number of placements and triangles."""
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', rayTracedShadows=True, **definition) as context:
        for _ in range(4):
            picture = drawn_image(context)
        if not context.windowsystem.device.ray_queries:
            pytest.skip('the device offers no ray queries')
        placed = list(context._webgpuPass._scene_rays._placed)
    return picture.astype(float), len(placed), sum(len(geometry.indices) for geometry, _world in placed)


def middle(picture):
    """How red the middle of the picture is: the occluder's top where it is drawn, the white floor where it is not."""
    red_, green, _blue = picture[SIZE[1] // 2, SIZE[0] // 2]
    return red_ - green


def shade(picture):
    return picture[SIZE[1] // 2, SHADED].mean()


def test_the_ray_scene_holds_the_drawn_shapes():
    _picture, count, _triangles = traced(floor_scene(occluder()))
    assert count == 2


def test_a_drawn_shape_that_is_not_visible_to_rays_is_not_in_the_ray_scene():
    picture, count, _triangles = traced(floor_scene(occluder(visibleToRays=False)))
    assert count == 1
    assert middle(picture) > 40, 'it is drawn'


def test_a_shape_under_a_proxy_is_in_the_ray_scene_and_casts_its_shadow_and_is_not_drawn():
    plain, _count, triangles = traced(floor_scene(occluder()))
    picture, count, proxied = traced(floor_scene(RayProxy(children=[occluder()])))
    assert (count, proxied) == (2, triangles)
    assert shade(picture) == pytest.approx(shade(plain), abs=2.0), 'the shadow is where the drawn shape casts it'
    assert middle(plain) > 40 and middle(picture) < 5, 'the occluder is not in the frame'


def test_a_proxy_stands_in_for_a_drawn_shape_that_is_not_visible_to_rays():
    plain, _count, triangles = traced(floor_scene(occluder()))
    picture, count, placed = traced(floor_scene(occluder(visibleToRays=False), RayProxy(children=[occluder()])))
    assert (count, placed) == (2, triangles)
    assert middle(picture) > 40, 'the drawn occluder is in the frame'


def stored_occluder(**fields):
    from OpenGLContext.bin.showcase import build  # noqa: PLC0415 only this test builds a pooled shape
    from OpenGLContext.scenegraph import surfaces  # noqa: PLC0415 as above

    shape = build.static_shape(surfaces.moved(surfaces.block((2.0, 0.2, 2.0)), (0.0, 2.0, 0.0)), PhysicalMaterial(baseColor=(0.8, 0.1, 0.1), roughness=0.9))
    for name, value in fields.items():
        setattr(shape, name, value)
    return shape


def test_a_pooled_shape_that_is_not_visible_to_rays_is_shadowed_by_the_maps_instead():
    traced_picture, traced_count, _triangles = traced(floor_scene(stored_occluder()))
    picture, count, _triangles = traced(floor_scene(stored_occluder(visibleToRays=False)))
    assert (traced_count, count) == (2, 1)
    assert shade(picture) == pytest.approx(shade(traced_picture), abs=4.0)
    unshadowed, _count, _triangles = traced(floor_scene(stored_occluder(visibleToRays=False, castShadow=False)))
    assert shade(unshadowed) > 1.5 * shade(picture)


def test_the_ray_scene_does_not_change_when_a_level_of_detail_does():
    from OpenGLContext.bin.showcase import build  # noqa: PLC0415 only this test builds pooled shapes
    from OpenGLContext.scenegraph import basenodes, surfaces  # noqa: PLC0415 as above
    from OpenGLContext.testing.scenes import settled_image  # noqa: PLC0415 as above

    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)

    def level(size):
        shape = build.static_shape(surfaces.moved(surfaces.block((size, 0.2, size)), (0.0, 2.0, 0.0)), PhysicalMaterial(baseColor=(0.8, 0.1, 0.1), roughness=0.9))
        shape.visibleToRays = False
        return shape

    chain = basenodes.LOD(level=[level(2.0), level(1.0)], range=[30.0])
    stand_in = RayProxy(children=[build.static_shape(surfaces.moved(surfaces.block((2.0, 0.2, 2.0)), (0.0, 2.0, 0.0)), PhysicalMaterial(baseColor=(0.8, 0.8, 0.8)))])
    with scene_context(floor_scene(chain, stand_in), size=SIZE, api='vulkan', software=True, ibl='off', rayTracedShadows=True) as context:
        settled_image(context)
        rays = context._webgpuPass._scene_rays
        version, placed = rays.version, len(rays._placed)
        context.getViewPlatform().position = (0.0, 40.0, 0.0)
        for _ in range(4):
            drawn_image(context)
        assert chain.whichLevel == 1, 'the level changed'
        assert (rays.version, len(rays._placed)) == (version, placed), 'the ray scene did not'


def test_a_proxy_shape_that_is_moved_or_added_is_placed_where_it_is_now():
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    held = occluder()
    proxy = RayProxy(children=[held])
    with scene_context(floor_scene(proxy), size=SIZE, api='vulkan', software=True, ibl='off', rayTracedShadows=True) as context:
        def frames():
            for _ in range(4):
                picture = drawn_image(context).astype(float)
            if not context.windowsystem.device.ray_queries:
                pytest.skip('the device offers no ray queries')
            rays = context._webgpuPass._scene_rays
            return picture, rays.version, len(rays._placed)

        shadowed, version, count = frames()
        assert frames()[1:] == (version, count), 'a still proxy changes nothing'
        held.translation = (20.0, 2.0, 0.0)
        moved, after, _count = frames()
        assert after != version
        assert shade(moved) > shade(shadowed) + 20, 'its shadow went with it'
        proxy.children.append(occluder())
        added, _version, now = frames()
        assert now == count + 1
        assert shade(added) == pytest.approx(shade(shadowed), abs=4.0)
