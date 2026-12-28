"""What an instanced group costs a frame in which nothing has changed.

Each test counts the calls a frame makes into work that scales with the number of
shapes, so a per-shape query shows as a count that grows with the scene.
"""
import numpy as np

from OpenGLContext.passes import instancing, pbrpass
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scaling import check_scaling
from tests.helpers.frame_costs import counting as _counting
from tests.helpers.frame_costs import sphere_field


def _records(count):
    """``count`` ordinary shapes as the records a pass draws: ``(key, modelview, world, volume, path, node)``"""
    shapes = [basenodes.Shape(geometry=basenodes.Sphere()) for _ in range(count)]
    return [(None, np.eye(4) * (1 + index), np.eye(4), None, [], shape) for index, shape in enumerate(shapes)]


def test_the_matrices_of_ordinary_shapes_ask_for_no_placements_at_any_size(monkeypatch):
    asked = _counting(monkeypatch, instancing, 'record_placements')

    def prepare(n):
        records = _records(n)

        def work():
            asked.clear()
            instancing.instance_counts(records)
            instancing.instance_matrices(records)
            return len(asked)
        return work
    check_scaling(prepare, n=20, most=1.0, measure='count')


def test_the_matrices_of_ordinary_shapes_are_the_stack_of_their_own():
    records = _records(5)
    found = instancing.instance_matrices(records)
    assert found.shape == (5, 4, 4) and found.dtype == np.float32
    assert [row[0][0] for row in found] == [1, 2, 3, 4, 5]
    assert instancing.instance_counts(records) == [1] * 5
    assert instancing.per_instance(list('abcde'), [1] * 5) == list('abcde')
    assert instancing.instance_matrices([]).shape == (0, 4, 4)


def test_a_still_frame_packs_no_material(scene_context, monkeypatch):
    packed = _counting(monkeypatch, pbrpass, 'pack_material_block')
    with scene_context(sphere_field(), size=(64, 64), ibl='off', shadows=False) as context:
        for _ in range(4):
            context.OnDraw(force=1)
        assert packed
        packed.clear()
        context.OnDraw(force=1)
        assert not packed


def test_a_material_edited_between_frames_is_packed_again(scene_context, monkeypatch):
    packed = _counting(monkeypatch, pbrpass, 'pack_material_block')
    scene = sphere_field()
    material = scene[0].children[0].appearance.material
    with scene_context(scene, size=(64, 64), ibl='off', shadows=False) as context:
        for _ in range(4):
            context.OnDraw(force=1)
        packed.clear()
        material.baseColor = (1, 0, 0)
        context.OnDraw(force=1)
        assert packed
        packed.clear()
        material.baseColor[0] = 0.5      # a component written in place
        material.factorsChanged()
        context.OnDraw(force=1)
        assert packed
