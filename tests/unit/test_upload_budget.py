"""A frame makes GL objects for what has arrived only for so long, and draws the rest of it in a later frame."""
import numpy as np
import pytest
from PIL import Image

from OpenGLContext.passes import renderpass
from OpenGLContext.passes.uploadbudget import UploadBudget, needs_objects
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.appearance import Appearance
from OpenGLContext.scenegraph.imagedata import ImageDataTexture
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.glcontext import profile_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit.test_depth_prepass import _quad


def test_a_frame_that_has_spent_nothing_is_not_over():
    assert not UploadBudget(4.0).over


def test_a_frame_over_its_time_is_over():
    budget = UploadBudget(4.0)
    budget.spent = 0.005
    assert budget.over


def test_a_budget_of_nothing_never_is():
    budget = UploadBudget(0.0)
    budget.spent = 10.0
    assert not budget.over


def test_a_new_frame_starts_with_nothing_spent():
    budget = UploadBudget(4.0)
    budget.spent = 1.0
    budget.begin_frame(2.0)
    assert (budget.spent, budget.milliseconds) == (0.0, 2.0)


def test_charging_counts_the_time_since_the_start():
    budget = UploadBudget(4.0)
    budget.charge(budget.start() - 0.01)
    assert budget.spent >= 0.01


# --- in the pass ---------------------------------------------------------------

@pytest.fixture
def core():
    refused = profile_unavailable('core')
    if refused:
        pytest.skip(refused)


def _textured(index):
    pixels = np.full((64, 64, 3), (40 + 12 * index, 200 - 10 * index, 90), np.uint8)
    texture = ImageDataTexture(image=Image.fromarray(pixels, 'RGB'))
    material = PhysicalMaterial()
    material.baseTexture = texture
    mesh = _quad(x=-2.4 + 0.6 * (index % 8), y=-0.7 + 1.4 * (index // 8), z=0.0, half=0.27)
    return basenodes.Shape(geometry=mesh, appearance=Appearance(material=material))


def _frames(milliseconds, count, size=(96, 96)):
    scene = [_textured(index) for index in range(16)]
    shown = []
    with scene_context(scene, size=size, drawing={'uploadMilliseconds': milliseconds},
                       environment={'OPENGLCONTEXT_RENDERER': 'pbr', 'OPENGLCONTEXT_DEPTH_PREPASS': '0'}) as context:
        for _ in range(count):
            image = drawn_image(context)
            shown.append((int((image.max(axis=2) > 0).sum()), renderpass.FLAT.uploads.deferred))
    return shown, image


def test_a_shape_that_needs_objects_is_found_so(core):
    drawn, waiting = _textured(0), _textured(1)
    with scene_context([drawn], size=(64, 64), environment={'OPENGLCONTEXT_RENDERER': 'pbr'}) as context:
        context.OnDraw(force=1)
        mode = renderpass.FLAT
        assert not needs_objects(drawn, mode)
        assert needs_objects(waiting, mode)


def test_a_frame_with_no_time_for_uploads_draws_the_shapes_over_several_frames(core):
    shown, last = _frames(0.0001, 24)
    lit = [pixels for pixels, _deferred in shown]
    deferred = [deferred for _pixels, deferred in shown]
    assert lit[0] < lit[-1]
    assert deferred[-1] > 0
    assert deferred[-1] == deferred[-2]
    assert all(later >= earlier for earlier, later in zip(lit, lit[1:]))


def test_the_frames_settle_to_the_frame_with_no_limit(core):
    _shown, limited = _frames(0.0001, 24)
    _shown, free = _frames(0.0, 24)
    assert np.array_equal(limited, free)


def test_with_no_limit_every_shape_is_drawn_in_the_first_frame(core):
    shown, _image = _frames(0.0, 3)
    assert shown[-1][1] == 0
