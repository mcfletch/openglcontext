"""The mirrors among a frame's shapes are found once while the frame's shapes and paths are those of the frame before (no GL)."""
from types import SimpleNamespace

from OpenGLContext.passes import reflection
from OpenGLContext.passes.webgpupass import WebGPUPass


class Shape:
    """A shape that counts how often it is hashed, which a lookup of it by a weak dictionary does."""

    hashed = 0

    def __init__(self, mirror=False):
        self.mirror = mirror

    def __hash__(self):
        Shape.hashed += 1
        return id(self) >> 4


def held(monkeypatch):
    monkeypatch.setattr(reflection, 'shape_reflector', lambda shape: object() if shape.mirror else None)
    monkeypatch.setattr(reflection, 'mirror_generation', lambda: 1)
    return SimpleNamespace(_mirror_cache=None, _mirrors_found=None, _water_traced=False, _mirrors_traced=False)


def frame(shapes):
    return SimpleNamespace(shapes=[(shape, object()) for shape in shapes])


def test_the_mirrors_of_a_frame_with_the_shapes_and_paths_of_the_frame_before_are_not_looked_for_again(monkeypatch):
    shapes = [Shape(mirror=index % 5 == 0) for index in range(40)]
    walk = frame(shapes)
    pass_ = held(monkeypatch)
    first = WebGPUPass.scene_mirrors(pass_, walk)
    assert [pair[0] for pair in first] == shapes[::5]
    Shape.hashed = 0
    again = WebGPUPass.scene_mirrors(pass_, SimpleNamespace(shapes=list(walk.shapes)))
    assert again == first and Shape.hashed == 0


def test_a_path_that_is_another_object_has_the_mirrors_found_again(monkeypatch):
    shapes = [Shape(mirror=index % 5 == 0) for index in range(10)]
    walk = frame(shapes)
    pass_ = held(monkeypatch)
    WebGPUPass.scene_mirrors(pass_, walk)
    Shape.hashed = 0
    WebGPUPass.scene_mirrors(pass_, frame(shapes))
    assert Shape.hashed == len(shapes)


def test_a_mirror_generation_that_moved_has_the_mirrors_found_again(monkeypatch):
    walk = frame([Shape(mirror=True), Shape()])
    pass_ = held(monkeypatch)
    assert len(WebGPUPass.scene_mirrors(pass_, walk)) == 1
    monkeypatch.setattr(reflection, 'shape_reflector', lambda shape: None)
    monkeypatch.setattr(reflection, 'mirror_generation', lambda: 2)
    assert WebGPUPass.scene_mirrors(pass_, SimpleNamespace(shapes=list(walk.shapes))) == []


def test_a_frame_that_traces_its_reflections_has_no_mirror_views_of_the_frame_before(monkeypatch):
    walk = frame([Shape(mirror=True), Shape()])
    pass_ = held(monkeypatch)
    assert len(WebGPUPass.scene_mirrors(pass_, walk)) == 1
    pass_._mirrors_traced = True
    assert WebGPUPass.scene_mirrors(pass_, SimpleNamespace(shapes=list(walk.shapes))) == []
