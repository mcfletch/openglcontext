"""A context drawing a white floor beside a glowing red wall with gi.method='screen' (GL): the floor takes the wall's colour."""
import pytest
import numpy as np

from OpenGLContext.passes.screenspacegi import NEW_FRAME, SETTLE_FRAMES, BounceSettling, ScreenSpaceGI
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import drawn_image, scene_context

SIZE = 96


def room():
    """A pale plaster floor in front of a wall that glows red."""
    plaster = basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.85, 0.82, 0.78), metallic=0.0, roughness=0.9))
    glow = basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.0, 0.0, 0.0), metallic=0.0, roughness=0.9,
                                                          emissiveColor=(1.0, 0.05, 0.03), emissiveStrength=3.0))
    floor = basenodes.Transform(translation=(0, -0.1, 0), children=[
        basenodes.Shape(appearance=plaster, geometry=basenodes.Box(size=(10, 0.2, 10)))])
    wall = basenodes.Transform(translation=(0, 2.0, -3.0), children=[
        basenodes.Shape(appearance=glow, geometry=basenodes.Box(size=(10, 4, 0.2)))])
    look = basenodes.Viewpoint(position=(0, 3.5, 5), orientation=(1, 0, 0, -0.55))
    return [look, floor, wall]


def frames(count, **definition):
    with scene_context(room(), size=(SIZE, SIZE), **definition) as context:
        return [drawn_image(context).astype(int) for _ in range(count)]


def floor_pixels(plain):
    """The pixels that are plaster floor: lit, and not red, in the picture drawn without the option."""
    return (plain.sum(axis=2) > 90) & (plain[..., 0] - plain[..., 2] < 40)


def floor_redness(image, where):
    return float((image[..., 0] - image[..., 2])[where].mean())


def test_the_floor_takes_colour_from_the_wall_once_there_is_a_frame_to_gather_from():
    plain = frames(1)[0]
    bounced = frames(6, gi={'method': 'screen'})
    where = floor_pixels(plain)
    assert where.sum() > 300
    assert floor_redness(bounced[-1], where) > floor_redness(plain, where) + 0.7


def test_the_first_frame_has_nothing_to_gather_from_and_draws_as_without_the_option():
    plain = frames(1)[0]
    first = frames(1, gi={'method': 'screen'})[0]
    assert np.abs(plain - first).max() <= 3


def test_bounce_with_the_other_options_and_upscaling_draws():
    sequence = frames(8, reflections={'method': 'screen'}, gi={'method': 'screen'}, occlusion={'method': 'screen'}, quality={'temporalAA': 'taau', 'renderScale': 0.5})
    assert np.isfinite(sequence[-1]).all()
    plain = frames(1)[0]
    assert floor_redness(sequence[-1], floor_pixels(plain)) > floor_redness(plain, floor_pixels(plain)) + 0.4


class TestFramesStillWanted:
    """A window that draws on demand goes on drawing until the bounce light's filter has averaged its frames."""

    def test_a_still_view_asks_for_frames_and_then_stops(self):
        with scene_context(room(), size=(SIZE, SIZE), gi={'method': 'screen'}) as context:
            drawn_image(context)
            assert context.framesToConverge() == SETTLE_FRAMES
            for _ in range(SETTLE_FRAMES):
                drawn_image(context)
            assert context.framesToConverge() == 0

    def test_a_camera_that_moves_starts_the_count_again(self):
        with scene_context(room(), size=(SIZE, SIZE), gi={'method': 'screen'}) as context:
            for _ in range(SETTLE_FRAMES + 1):
                drawn_image(context)
            context.platform.setPosition((0.5, 3.5, 5))
            drawn_image(context)
            assert context.framesToConverge() == SETTLE_FRAMES

    @pytest.mark.tolerates_failures
    def test_a_pass_that_fails_asks_for_no_frames(self, monkeypatch):
        with scene_context(room(), size=(SIZE, SIZE), gi={'method': 'screen'}) as context:
            drawn_image(context)

            def fail(*args, **named):
                raise RuntimeError('refused')

            monkeypatch.setattr(ScreenSpaceGI, 'apply', fail)
            drawn_image(context)
            assert context.framesToConverge() == 0


class TestBounceSettling:
    def test_the_count_runs_down_while_the_camera_stays(self):
        settling = BounceSettling()
        assert settling.wanted == 0
        camera = np.identity(4)
        for count in range(SETTLE_FRAMES + 3):
            settling.frame(camera)
            assert settling.wanted == max(0, SETTLE_FRAMES - count)

    def test_a_reset_and_a_moved_camera_each_start_it_again(self):
        settling = BounceSettling()
        for _ in range(5):
            settling.frame(np.identity(4))
        moved = np.identity(4)
        moved[3, 0] = 1.0
        settling.frame(moved)
        assert settling.wanted == SETTLE_FRAMES
        settling.reset()
        assert settling.wanted == 0

    def test_the_first_frame_is_under_a_thirty_second_of_the_picture_by_the_end(self):
        assert (1.0 - NEW_FRAME) ** SETTLE_FRAMES <= 1.0 / 32.0 < (1.0 - NEW_FRAME) ** (SETTLE_FRAMES - 1)
