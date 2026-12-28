"""RayProxy: shapes the ray scene holds and the frame does not draw, and Shape.visibleToRays (no GL)."""
from OpenGLContext.loaders.loader import Loader
from OpenGLContext.passes.device import framescene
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
    walked = framescene.walk([Group(children=[drawn, proxy])])
    assert [path[-1] for path in walked.ray_proxies] == [proxy]
    assert [found for found, _path in walked.shapes] == [drawn]


def test_a_proxy_is_a_node_a_file_can_name():
    world = b"""#VRML V2.0 utf8
RayProxy { children [ Shape { visibleToRays FALSE geometry Box { } } ] }
"""
    node = Loader.loads(world, 'world.wrl').children[0]
    assert type(node) is rayproxy.RayProxy
    assert node.children[0].visibleToRays is False


class TestTheShapesUnderTheProxiesOfAFrame:
    """:class:`~OpenGLContext.scenegraph.rayproxy.ProxyShapes`: found once, and again where a field they were found through is set."""

    def frame(self, proxy):
        walked = framescene.walk([Group(children=[proxy])])
        return rayproxy.ProxyShapes(), walked.ray_proxies

    def test_each_shape_comes_with_the_path_that_places_it(self):
        inner = shape()
        proxy = rayproxy.RayProxy(children=[Transform(translation=(3.0, 0.0, 0.0), children=[inner])])
        shapes, paths = self.frame(proxy)
        (found, path), = shapes.of(paths)
        assert found is inner
        assert path.transformMatrix()[3][0] == 3.0

    def test_the_paths_are_the_same_while_nothing_is_set(self):
        shapes, paths = self.frame(rayproxy.RayProxy(children=[shape()]))
        first = shapes.of(paths)
        assert shapes.of(list(paths)) is first

    def test_a_child_added_to_the_proxy_or_a_group_below_it_is_found(self):
        group = Group(children=[shape()])
        proxy = rayproxy.RayProxy(children=[group])
        shapes, paths = self.frame(proxy)
        assert len(shapes.of(paths)) == 1
        proxy.children.append(shape())
        assert len(shapes.of(paths)) == 2
        group.children.append(shape())
        assert len(shapes.of(paths)) == 3

    def test_a_geometry_set_or_taken_away_is_found(self):
        bare = Shape()
        shapes, paths = self.frame(rayproxy.RayProxy(children=[bare]))
        assert shapes.of(paths) == []
        bare.geometry = Box(size=(1.0, 1.0, 1.0))
        assert len(shapes.of(paths)) == 1
        bare.geometry = None
        assert shapes.of(paths) == []

    def test_other_paths_are_walked(self):
        shapes, paths = self.frame(rayproxy.RayProxy(children=[shape()]))
        _unused, others = self.frame(rayproxy.RayProxy(children=[shape(), shape()]))
        assert (len(shapes.of(paths)), len(shapes.of(others)), len(shapes.of(paths))) == (1, 2, 1)
