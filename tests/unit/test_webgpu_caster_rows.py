"""The world points and boxes of shadow casters are worked out for the casters a frame adds, not for every caster (``CasterRows``)."""
import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.passes import shadowmath, webgpushadow  # noqa: E402 after the skip
from OpenGLContext.passes.renderpass import webgpu_pass  # noqa: E402 after the skip
from OpenGLContext.scenegraph import basenodes  # noqa: E402 after the skip
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from tests.unit import webgpu_scenes as scenes  # noqa: E402 after the skip
from tests.unit.test_webgpu_mesh_pool import triangle  # noqa: E402 after the skip


class _Volume:
    def __init__(self, points):
        self.points = np.asarray(points, dtype=np.float64)

    def getPoints(self):
        return self.points


class _Owner:
    """What a record names as its node: anything that can be held weakly."""


def _record(owner, matrix, volume):
    return (None, None, matrix, volume, None, owner)


def _unit_box():
    return _Volume([[x, y, z, 1.0] for x in (0.0, 1.0) for y in (0.0, 1.0) for z in (0.0, 1.0)])


def test_rows_of_casters_that_stand_where_they_stood_are_not_worked_out_again():
    rows = webgpushadow.CasterRows()
    volume = _unit_box()
    owners = [_Owner() for _ in range(5)]
    matrices = [np.eye(4) for _ in owners]
    records = [_record(owner, matrix, volume) for owner, matrix in zip(owners, matrices)]
    first = webgpushadow.caster_arrays(records, rows=rows)
    assert rows.made == 5
    again = webgpushadow.caster_arrays(records, rows=rows)
    assert rows.made == 5
    assert np.array_equal(first[0], again[0]) and np.array_equal(first[1], again[1])
    later = [*records, _record(_Owner(), np.eye(4), volume)]
    webgpushadow.caster_arrays(later, rows=rows)
    assert rows.made == 6


def test_a_caster_that_moved_or_changed_volume_has_its_row_worked_out_again():
    rows = webgpushadow.CasterRows()
    volume = _unit_box()
    owner, other = _Owner(), _Owner()
    matrix = np.eye(4)
    webgpushadow.caster_arrays([_record(owner, matrix, volume), _record(other, matrix, volume)], rows=rows)
    moved = np.eye(4)
    moved[3, :3] = (5.0, 0.0, 0.0)
    found = webgpushadow.caster_arrays([_record(owner, moved, volume), _record(other, matrix, volume)], rows=rows)
    assert rows.made == 3
    assert found[1][:, :, 0].max() == pytest.approx(6.0)
    bigger = _Volume(volume.points * (2.0, 2.0, 2.0, 1.0))
    found = webgpushadow.caster_arrays([_record(owner, moved, bigger), _record(other, matrix, volume)], rows=rows)
    assert rows.made == 4
    assert found[1][0, :, 0].max() == pytest.approx(7.0)


def test_rows_answer_what_the_batch_of_shadowmath_answers():
    rows = webgpushadow.CasterRows()
    volumes = [_unit_box(), _Volume([[0.0, 0.0, 0.0, 1.0], [2.0, 3.0, 1.0, 1.0]]), None]
    records = []
    for n, volume in enumerate(volumes * 3):
        matrix = np.eye(4)
        matrix[3, :3] = (n, 0.0, 0.0)
        records.append(_record(_Owner(), matrix, volume))
    expected = webgpushadow.caster_arrays(records)
    kept = webgpushadow.caster_arrays(records, rows=rows)
    assert np.array_equal(expected[0], kept[0]) and np.array_equal(expected[1], kept[1])
    assert shadowmath.caster_geometry_batch(records)[2] is None


@pytest.fixture
def available(monkeypatch):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)


def _shape(n, y, alpha=0.0):
    material = PhysicalMaterial(baseColor=(0.1 * (n % 9), 0.6, 0.5), roughness=0.9, metallic=0.0, transparency=alpha)
    return basenodes.Shape(geometry=triangle(0.05 * n, y, 0.04), appearance=basenodes.Appearance(material=material))


def _rows_made_by_an_arrival(settled, arrivals):
    """How many rows of casters the frames that follow ``arrivals`` shapes joining a scene of ``settled`` stored and ``settled`` loose shapes work out."""
    stored = [_shape(n, 0.0) for n in range(settled)]
    loose = [_shape(n, 0.5, 0.5) for n in range(settled)]
    more = [_shape(n, 1.0) for n in range(arrivals)]
    with scene_context([scenes.sun(), *stored, *loose], size=(64, 64), api='vulkan', software=True, ibl='off', shadows=True,
                       orderIndependentTransparency=False) as context:    # which leaves the blended shapes out of the store
        for _ in range(40):
            drawn_image(context)
        pool = webgpu_pass(context)
        before = pool.shadows._caster_rows.made
        context.getSceneGraph().children.extend(more)
        for _ in range(24):
            drawn_image(context)
        assert len(pool.last_view.stored) == settled + arrivals
        return pool.shadows._caster_rows.made - before


def test_a_shape_arriving_in_a_scene_costs_rows_for_the_shape_and_not_for_the_scene(available):
    small = _rows_made_by_an_arrival(16, 4)
    large = _rows_made_by_an_arrival(64, 4)
    assert 0 < small <= 4 * 4
    assert large == small
