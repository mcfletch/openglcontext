"""RayProxy: shapes the ray scene holds and the frame does not draw, and Shape.visibleToRays (no GL)."""
from OpenGLContext.loaders.loader import Loader
from OpenGLContext.passes import webgpuscene
from OpenGLContext.scenegraph import boundingvolume, rayproxy
from OpenGLContext.scenegraph.basenodes import Appearance, Box, Group, Shape, Transform
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial


def shape():
    return Shape(geometry=Box(size=(1.0, 1.0, 1.0)), appearance=Appearance(material=PhysicalMaterial()))


def test_a_shape_is_in_the_ray_scene_unless_it_says_it_is_not():
    found = shape()
    assert found.visibleToRays is True
    found.visibleToRays = False
    assert found.visibleToRays is False


def test_a_shape_casts_its_own_shadow_unless_a_proxy_casts_it():
    found = shape()
    assert found.shadowByProxy is False
    found.shadowByProxy = True
    assert found.shadowByProxy is True


def test_a_proxy_draws_nothing_and_has_no_extent():
    proxy = rayproxy.RayProxy(children=[Transform(translation=(100.0, 0.0, 0.0), children=[shape()])])
    assert proxy.renderedChildren() == []
    assert len(proxy.children) == 1
    volume = proxy.boundingVolume(None)
    assert not len(volume.getPoints())
    assert isinstance(volume, boundingvolume.BoundingVolume)


def test_a_walk_lists_the_proxies_and_not_the_shapes_under_them():
    proxy = rayproxy.RayProxy(children=[shape()])
    drawn = shape()
    walked = webgpuscene.walk([Group(children=[drawn, proxy])])
    assert [path[-1] for path in walked.ray_proxies] == [proxy]
    assert [found for found, _path in walked.shapes] == [drawn]


def test_a_proxy_is_a_node_a_file_can_name():
    world = b"""#VRML V2.0 utf8
RayProxy { children [ Shape { visibleToRays FALSE geometry Box { } } ] }
"""
    node = Loader.loads(world, 'world.wrl').children[0]
    assert type(node) is rayproxy.RayProxy
    assert node.children[0].visibleToRays is False
