"""The physics tutorials after a long first frame.

A window's first frame is slow while shaders compile and the window maps. The
world runs on its own thread in real time, from the frame that starts it, so
the first draw is a stretch in which it runs unobserved. These give the first
draw a stall and then draw frames until the world has reached the time a test
reads, however long the frames before took: a deadline counted in wall-clock
time from the first frame would end the run before a cold shader cache had
finished compiling.
"""
import time

import pytest

from OpenGLContext.testing import physics as physics_testing
from tests.unit.test_physics_tutorials import TUTORIALS, is_red, running


def stall_first_draw(context, seconds):
    """Make the next ``context.OnDraw`` sleep ``seconds`` before it draws."""
    draw = context.OnDraw

    def slow(*arguments, **named):
        del context.OnDraw
        time.sleep(seconds)
        return draw(*arguments, **named)

    context.OnDraw = slow


def slow_cooking(physics, seconds):
    """Keep the scenery the cooking thread has finished out of ``physics`` until ``seconds`` have passed.

    The world does not step until its scenery has joined, so this is a cooking
    thread that took ``seconds`` longer to finish, as it does on a busy machine.
    """
    pump = physics._pump_cooked
    first = []

    def held():
        first.append(time.monotonic())
        if time.monotonic() - first[0] >= seconds:
            pump()

    physics._pump_cooked = held


def world_reached(run, seconds):
    """Whether the world has run ``seconds`` of its time, or has gone to sleep short of it.

    A world with no awake body stops ticking, so its clock stands at the time
    it slept and nothing more happens however long the frames go on.
    """
    return run.physics.time >= seconds or (
        physics_testing.ticks(run.physics) > 0 and physics_testing.idle(run.physics))


#: Seconds of world time the ball's hits are compared over: it is on the floor by then.
HITS_OVER = 3.0


def ball_hits(stall, fps, cooking=0.0):
    """The impact speeds the colour tutorial's ball strikes at in its first :data:`HITS_OVER`
    seconds, how many hits it heard in all, and how many its own handler counted.

    The first draw takes ``stall`` seconds, frames come at ``fps`` and the scenery
    joins the world ``cooking`` seconds after the first frame.
    """
    with running('physics', 'physics_stairs_colour', mode='thread') as run:
        slow_cooking(run.physics, cooking)
        speeds = []
        heard_times = []

        class Heard:
            def hit(self, hit):
                heard_times.append(hit.time)
                if hit.time < HITS_OVER:
                    speeds.append(float(hit.speed))

        heard = Heard()
        run.context.body.addEventHandler('hit', function=heard.hit, above=1.0)
        stall_first_draw(run.context, stall)
        assert run.wait_for(lambda: run.physics.time > HITS_OVER, fps=fps)
        return speeds, len(heard_times), run.context.impacts


@pytest.mark.parametrize('stall, fps', [(0.1, 60), (1.0, 30), (1.0, 60), (1.0, 144), (3.0, 60)])
def test_the_ball_changes_colour_at_each_hit_whatever_the_first_frame_took(gl_context, stall, fps):
    expected, _, _ = ball_hits(0.0, 60)
    speeds, heard, impacts = ball_hits(stall, fps)
    assert impacts == heard                                  # a colour for every hit
    assert len(speeds) == len(expected) >= 4
    assert speeds == pytest.approx(expected, abs=0.05)       # m/s


@pytest.mark.parametrize('cooking', [2.0, 6.0])
def test_the_ball_changes_colour_at_each_hit_whatever_the_scenery_took_to_cook(gl_context, cooking):
    expected, _, _ = ball_hits(0.0, 60)
    speeds, heard, impacts = ball_hits(0.0, 60, cooking)
    assert impacts == heard
    assert len(speeds) == len(expected) >= 4
    assert speeds == pytest.approx(expected, abs=0.05)       # m/s


@pytest.mark.parametrize('cooking', [2.0, 6.0])
def test_a_physics_thread_handler_hears_the_first_hit_whatever_the_scenery_took_to_cook(
        gl_context, cooking):
    with running('physics', 'physics_stairs_thread', mode='thread') as run:
        slow_cooking(run.physics, cooking)
        calls = []
        render = run.physics.render
        setter = render.set

        def recording(node, **fields):
            calls.append(node)
            return setter(node, **fields)

        render.set = recording
        assert run.wait_for(lambda: is_red(run.context.skin))
        assert calls


def lowest_scenery(context):
    """The lowest point, in metres, of what the scene draws before anything moves."""
    from OpenGLContext.physics.gltf_world import iter_meshes, site_mesh

    lows = [float(found[0][:, 1].min()) for found in
            (site_mesh(site) for site in iter_meshes(context.getSceneGraph()))
            if found is not None and len(found[0])]
    return min(lows)


PHYSICS_TUTORIALS = sorted(path.stem for path in (TUTORIALS / 'physics').glob('*.py'))


def fallen(name, stall):
    """The ids of the bodies of tutorial ``name`` below its scenery after 3 s of world time."""
    with running('physics', name, mode='thread') as run:
        floor = lowest_scenery(run.context) - 0.5
        if stall:
            stall_first_draw(run.context, stall)
        assert run.wait_for(lambda: world_reached(run, 3.0))
        return {body.uid for body in list(run.physics._bodies.values())
                if body.kind == 'dynamic' and body.alive and float(body.position[1]) < floor}


@pytest.mark.parametrize('name', PHYSICS_TUTORIALS)
def test_nothing_falls_through_the_scenery_after_a_long_first_frame(gl_context, name):
    # A body that leaves the scenery by design (a box sliding off the end of a ramp)
    # leaves it in the run with no stall too.
    assert fallen(name, 1.0) <= fallen(name, 0.0)


@pytest.mark.parametrize('stall', [0.2, 0.5, 1.0, 1.5])
def test_the_ball_rolls_down_to_the_floor_whatever_the_first_frame_took(gl_context, stall):
    with running('physics', 'physics_stairs', mode='thread') as run:
        ball = run.context.ball
        stall_first_draw(run.context, stall)
        lowest = [float('inf')]

        def landed_or_fallen():
            lowest[0] = min(lowest[0], float(ball.translation[1]))
            return lowest[0] <= -0.5 or (ball.translation[1] < 0.3 and ball.translation[2] > 4.8)

        assert run.wait_for(landed_or_fallen)
        assert lowest[0] > -0.5                                # never through the floor
        assert ball.translation[1] < 0.3                       # on the floor
        assert ball.translation[2] > 4.8                       # beyond the last step


@pytest.mark.parametrize('stall', [0.2, 0.5, 1.0, 1.5])
def test_the_lanes_balls_and_crates_stay_on_their_stairs_whatever_the_first_frame_took(
        gl_context, stall):
    with running('physics', 'physics_stairs_material', mode='thread') as run:
        nodes = [*run.context.balls.values(), *run.context.crates.values()]
        stall_first_draw(run.context, stall)
        lowest = [float('inf')]

        def watched():
            lowest[0] = min(lowest[0], *(float(node.translation[1]) for node in nodes))
            return world_reached(run, 3.0)

        assert run.wait_for(watched)
        assert lowest[0] > -0.5                                # never through the floor
