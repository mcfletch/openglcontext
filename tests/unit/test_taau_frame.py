"""A context drawing with temporalAA='taau' (GL): the scene is drawn at renderScale and shown at the window's size."""
import numpy as np
import pytest

from OpenGLContext.loaders.loader import Loader
from OpenGLContext.passes import taapass
from OpenGLContext.testing.scenes import drawn_image, scene_context

SPHERE = b"""<X3D version='4.0'><Scene><Shape><Appearance><Material emissiveColor='1 1 1'/></Appearance>
<Sphere radius='1.2'/></Shape></Scene></X3D>"""

WINDOW = (96, 64)


@pytest.fixture
def resolves(monkeypatch):
    """What each resolve of the run was given: the sizes of the scene, its depth and the frame's two sizes."""
    seen = []
    real = taapass.TemporalResolve.resolve

    def recording(self, scene, depth, frame, view_projection, *given, **named):
        seen.append(((scene.width, scene.height), (depth.width, depth.height), frame.internal_size, frame.output_size))
        return real(self, scene, depth, frame, view_projection, *given, **named)

    monkeypatch.setattr(taapass.TemporalResolve, 'resolve', recording)
    return seen


def frames(count, size=WINDOW, **definition):
    scene = Loader.loads(SPHERE, 'sphere.x3d')
    with scene_context(scene, size=size, **definition) as context:
        return [drawn_image(context).astype('d').mean(axis=2) for _ in range(count)]


def test_the_scene_is_drawn_at_half_size_and_resolved_to_the_window(resolves):
    images = frames(3, quality={'temporalAA': 'taau', 'renderScale': 0.5})
    assert images[-1].shape == (WINDOW[1], WINDOW[0])
    assert resolves[0] == ((48, 32), (48, 32), (48, 32), WINDOW)


def test_the_scene_target_follows_the_render_scale(resolves):
    frames(1, quality={'temporalAA': 'taau', 'renderScale': 0.667})
    assert resolves[0][0] == (64, 43)


def test_the_picture_fills_the_window_and_the_sphere_is_centred(resolves):
    image = frames(24, quality={'temporalAA': 'taau', 'renderScale': 0.5})[-1]
    assert image[32, 48] > 240
    assert image[2, 2] < 12
    inside = image > 128
    ys, xs = np.nonzero(inside)
    assert abs(xs.mean() - 47.5) < 1.0
    assert abs(ys.mean() - 31.5) < 1.0


def test_a_converged_half_size_frame_is_as_large_as_a_full_size_one(resolves):
    plain = frames(1)[0]
    upscaled = frames(40, quality={'temporalAA': 'taau', 'renderScale': 0.5})[-1]
    assert abs((upscaled > 128).sum() - (plain > 128).sum()) < 0.03 * (plain > 128).sum()
    assert abs(upscaled.mean() - plain.mean()) < 3.0


def test_a_window_of_two_views_is_drawn_whole_and_not_resolved(resolves):
    from OpenGLContext.move.viewplatform import ViewPlatform
    from OpenGLContext.multiview.views import View, ViewLayout
    scene = Loader.loads(SPHERE, 'sphere.x3d')
    with scene_context(scene, size=WINDOW, quality={'temporalAA': 'taau', 'renderScale': 0.5}) as context:
        context.viewLayout = ViewLayout.split(
            View(ViewPlatform(position=(0, 0, 6), orientation=(0, 1, 0, 0)), name='left'),
            View(ViewPlatform(position=(0, 0, 6), orientation=(0, 1, 0, 0)), name='right'))
        image = drawn_image(context).astype('d').mean(axis=2)
    assert resolves == []
    assert image.shape == (WINDOW[1], WINDOW[0])
    assert image[32, 24] > 240
    assert image[32, 72] > 240


def _pick(context, point):
    """The paths an event at ``point`` of the window names, over a few frames: the id buffer of a plain frame
    is read a frame after it is drawn, and a frame resolved over time is picked by its own region render."""
    from OpenGLContext.events.mouseevents import MouseButtonEvent
    found = []

    def hit(event):
        found.append(event.getObjectPaths())

    context.addEventHandler('mousebutton', button=0, state=1, function=hit)
    for _ in range(4):
        event = MouseButtonEvent()
        event.button, event.state, event.modifiers, event.pickPoint = 0, 1, (0, 0, 0), point
        context.addPickEvent(event)
        context.triggerPick()
        context.OnDraw(force=1)
    return found


def _named(found):
    return [paths for paths in found if paths and paths[0]]


@pytest.mark.parametrize('definition', [{}, {'quality': {'temporalAA': 'taa'}}, {'quality': {'temporalAA': 'taau', 'renderScale': 0.5}}],
                         ids=['plain', 'taa', 'taau'])
@pytest.mark.parametrize('point, hits', [((48, 32), True), ((3, 3), False), ((48, 62), False)], ids=['centre', 'corner', 'above'])
def test_a_pick_names_the_object_under_the_pointer_in_the_windows_pixels(definition, point, hits):
    scene = Loader.loads(SPHERE, 'sphere.x3d')
    with scene_context(scene, size=WINDOW, **definition) as context:
        context.contextDefinition.pickAsync = False
        for _ in range(3):
            context.OnDraw(force=1)
        assert bool(_named(_pick(context, point))) is hits


class CostModel:
    """A stand-in for the GPU timer: each frame costs ``fixed`` plus ``variable`` times the square of its scale."""

    def __init__(self, fixed, variable):
        self.fixed, self.variable = fixed, variable
        self.milliseconds = None
        self.reading = 0
        self.tag = None
        self.open = 0

    def begin(self, tag=None):
        self.tag = tag
        self.milliseconds = self.fixed + self.variable * float(tag) ** 2
        self.reading += 1
        self.open += 1

    def end(self):
        self.open -= 1

    def release(self):
        pass


def test_the_render_scale_settles_where_the_frame_fits_the_target(resolves):
    scene = Loader.loads(SPHERE, 'sphere.x3d')
    with scene_context(scene, size=(160, 96), quality={'adapt': 'resolution', 'temporalAA': 'taau'}) as context:
        context.OnDraw(force=1)
        pass_ = context.drawingPass()
        timer = pass_._temporal_timer = CostModel(4.0, 25.0)  # noqa: SLF001 stands in for the GPU timer
        for _ in range(120):
            context.OnDraw(force=1)
        assert timer.open == 0
    sizes = [seen[2] for seen in resolves]
    assert sizes[0] == (160, 96)
    assert sizes[-1] == (94, 56)
    assert sizes[-30:] == [(94, 56)] * 30
    widths = [size[0] for size in sizes]
    assert widths == sorted(widths, reverse=True)


def test_no_timer_is_made_where_the_scale_is_the_definitions(resolves):
    scene = Loader.loads(SPHERE, 'sphere.x3d')
    with scene_context(scene, size=WINDOW, quality={'temporalAA': 'taau', 'renderScale': 0.5}) as context:
        context.OnDraw(force=1)
        assert context.drawingPass()._temporal_timer is None  # noqa: SLF001 whether the pass made one
