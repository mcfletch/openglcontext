"""The frames an option is drawn flipped before its toggle is pressed (no GL)."""
from types import SimpleNamespace

import pytest

from OpenGLContext.warmup import OptionWarmup


def definition(**options):
    return SimpleNamespace(**options)


def test_the_options_are_flipped_for_the_frames_asked_for_and_then_put_back():
    flags = definition(shadows=True, reflections=False)
    warmup = OptionWarmup(flags, ('shadows', 'reflections'), frames=3)
    seen = []
    for _ in range(6):
        warmup.update(0.016)
        seen.append((flags.shadows, flags.reflections))
    assert seen == [(False, True)] * 3 + [(True, False)] * 3
    assert warmup.done and not warmup.flipped


def test_nothing_is_flipped_before_the_scene_is_ready():
    flags = definition(shadows=True)
    loading = [True]
    warmup = OptionWarmup(flags, ('shadows',), ready=lambda: not loading[0])
    for _ in range(5):
        warmup.update()
    assert flags.shadows is True and not warmup.flipped
    loading[0] = False
    warmup.update()
    assert flags.shadows is False and warmup.flipped


def test_an_option_the_definition_lacks_or_that_is_not_a_boolean_is_left_alone():
    flags = definition(shadows=True, quality='high', level=1)
    warmup = OptionWarmup(flags, ('shadows', 'quality', 'level', 'missing'))
    warmup.update()
    assert (flags.shadows, flags.quality, flags.level) == (False, 'high', 1)
    assert not hasattr(flags, 'missing')


def test_a_warmup_of_no_options_is_done_at_once():
    assert OptionWarmup(definition(), ('shadows',)).done


def test_restore_puts_the_options_back_early_and_ends_the_warming():
    flags = definition(shadows=True)
    warmup = OptionWarmup(flags, ('shadows',), frames=5)
    warmup.update()
    warmup.restore()
    assert flags.shadows is True and warmup.done
    warmup.update()
    assert flags.shadows is True


def test_a_finished_warmup_leaves_the_options_to_their_owner():
    flags = definition(shadows=True)
    warmup = OptionWarmup(flags, ('shadows',), frames=1)
    for _ in range(3):
        warmup.update()
    flags.shadows = False
    for _ in range(3):
        warmup.update()
    assert flags.shadows is False


def test_attached_to_a_context_it_runs_each_frame_and_leaves_the_animation_list_when_done():
    from OpenGLContext.events.animations import Animations

    class Clocked:
        def __init__(self):
            self.animations = Animations()

        def animate(self, thing):
            return self.animations.animate(thing)

    context = Clocked()
    flags = definition(shadows=True)
    OptionWarmup(flags, ('shadows',), frames=2).attach(context)
    states = []
    for tick in range(5):
        running = context.animations.frame(tick * 0.016)
        states.append((flags.shadows, running))
    assert states == [(False, True), (False, True), (True, False), (True, False), (True, False)]


def test_no_frames_is_refused():
    with pytest.raises(ValueError):
        OptionWarmup(definition(shadows=True), ('shadows',), frames=0)
