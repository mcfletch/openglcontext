"""Neighbouring instanced groups of one mesh pool drawn with one multi-draw call"""
from __future__ import annotations

import numpy as np
import pytest

from OpenGLContext.render import draws
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.appearance import Appearance
from OpenGLContext.scenegraph.basenodes import PointLight, Zone, ZoneLights
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.glcontext import profile_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit.test_depth_prepass import _quad
from tests.unit.test_draw_runs_gl import drawruns_available

#: The lit pass alone, instancing on, and no pre-pass.
ENVIRONMENT = {'OPENGLCONTEXT_RENDERER': 'pbr', 'OPENGLCONTEXT_DEPTH_PREPASS': '0', 'OPENGLCONTEXT_INSTANCING': '1',
               'OPENGLCONTEXT_SHADOWS': '0', 'OPENGLCONTEXT_IBL': 'off'}

#: Groups of this many shapes each share one mesh, and a mesh to a group.
MEMBERS = 5


@pytest.fixture
def core():
    refused = profile_unavailable('core')
    if refused:
        pytest.skip(refused)
    if not drawruns_available():
        pytest.skip('the driver has no gl_DrawID')
    from OpenGLContext.render.capabilities import RenderCapabilities
    from OpenGLContext.testing.glcontext import hidden_window
    with hidden_window('instance-runs-caps', size=(32, 32)):
        if not RenderCapabilities.detect().has('multi_draw_indirect'):
            pytest.skip('the driver has no multi-draw indirect')


def _scene(groups=4, apart=False, zoned=False):
    """``groups`` meshes of different sizes, each shared by ``MEMBERS`` shapes of different materials

    With ``apart``, the second group is drawn with a texture of its own, which no neighbour shares. With
    ``zoned`` the first two groups stand on the left and the last two on the right, where a zone gives a lamp to what it reaches.
    """
    from PIL import Image
    from OpenGLContext.scenegraph.imagedata import ImageDataTexture
    children = []
    for group in range(groups):
        mesh = _quad(half=0.25 + 0.05 * group)
        mesh.static = True
        for member in range(MEMBERS):
            shade = (member + 1) / (MEMBERS + 1)
            look = {'baseColor': (shade, 0.9 - 0.15 * group, 1.0 - shade), 'roughness': 0.3 + 0.1 * member}
            if apart and group == 1:
                pixels = np.full((4, 4, 4), 200, np.uint8)
                look['baseTexture'] = ImageDataTexture(image=Image.fromarray(pixels, 'RGBA'))
            appearance = Appearance(material=PhysicalMaterial(**look))
            x = (-2.4 + 0.3 * member if group < 2 else 0.9 + 0.3 * member) if zoned else -1.6 + 0.7 * member
            children.append(basenodes.Transform(
                translation=(x, -1.5 + 0.9 * group, -0.2 * member),
                children=[basenodes.Shape(geometry=mesh, appearance=appearance)]))
    if zoned:
        lamp = PointLight(location=(1.5, 0.0, 2.0), color=(1.0, 0.2, 0.2), intensity=40.0, radius=30.0, on=True)
        children += [lamp, basenodes.Transform(translation=(2.0, 0.0, 0.0), children=[
            Zone(size=(4.0, 20.0, 20.0), settings=[ZoneLights(lights=[lamp])])])]
    return children


def _frame(monkeypatch, runs, **scene):
    """The image of the scene, and how many instances each multi-draw call it made drew"""
    made = []
    real = draws.multi_draw_indirect

    def counting(topology, count, *args, **named):
        made.append(count)
        return real(topology, count, *args, **named)

    with scene_context(_scene(**scene), size=(96, 96), drawing={'meshPool': True, 'materialPool': True, 'drawRuns': runs},
                       environment=ENVIRONMENT) as context:
        for _ in range(3):
            context.OnDraw(force=1)
        with monkeypatch.context() as patched:
            patched.setattr(draws, 'multi_draw_indirect', counting)
            made.clear()
            image = drawn_image(context)
            sizes = list(made)
            context.OnDraw(force=1)
    return image, sizes


def same_picture(runs, singly):
    """Whether two frames differ by no more than the rounding of a normal matrix made in the vertex shader rather than in NumPy"""
    return bool(np.abs(runs.astype(int) - singly.astype(int)).max() <= 1)


def test_groups_of_one_pool_are_drawn_with_one_call(core, monkeypatch):
    _image, sizes = _frame(monkeypatch, runs=True)
    assert sizes == [4]


def test_a_frame_drawn_in_runs_is_the_frame_drawn_a_group_at_a_time(core, monkeypatch):
    singly, none = _frame(monkeypatch, runs=False)
    runs, sizes = _frame(monkeypatch, runs=True)
    assert none == []
    assert sizes
    assert singly.any()
    assert same_picture(runs, singly)


def test_a_group_with_a_texture_of_its_own_is_left_out_of_the_run_of_the_others(core, monkeypatch):
    singly, _ = _frame(monkeypatch, runs=False, groups=4, apart=True)
    runs, sizes = _frame(monkeypatch, runs=True, groups=4, apart=True)
    assert sizes == [3]

    assert same_picture(runs, singly)


def test_a_frame_that_changes_nothing_uploads_nothing_to_the_runs(core, monkeypatch):
    from OpenGLContext.passes import instanceruns
    written = []
    real = instanceruns.RunBuffers.write

    def counting(self, instances, found):
        written.append(1)
        return real(self, instances, found)

    with scene_context(_scene(), size=(96, 96), drawing={'meshPool': True, 'materialPool': True, 'drawRuns': True}, environment=ENVIRONMENT) as context:
        for _ in range(3):
            context.OnDraw(force=1)
        monkeypatch.setattr(instanceruns.RunBuffers, 'write', counting)
        context.OnDraw(force=1)
    assert written == [1]


def test_the_instances_of_a_run_have_the_motion_they_have_drawn_a_group_at_a_time(core, monkeypatch):
    from OpenGLContext.passes import renderpass
    from tests.unit.test_motion_frame import SIZE, differing, motion_image

    found = []
    calls = []
    real = draws.multi_draw_indirect
    monkeypatch.setattr(draws, 'multi_draw_indirect', lambda *args, **named: calls.append(args[1]) or real(*args, **named))
    for runs in (False, True):
        scene = _scene()
        movers = [(node, node.translation) for node in scene]
        calls.clear()
        with scene_context(scene, size=(SIZE, SIZE), drawing={'meshPool': True, 'materialPool': True, 'drawRuns': runs}, quality={'temporalAA': 'taa'},
                           environment=ENVIRONMENT) as context:
            for step in range(4):
                for node, place in movers:
                    node.translation = (place[0] + 0.05 * step, place[1], place[2])
                drawn_image(context)
            found.append(motion_image(renderpass.current_pass()._bloom_pass.gbuffer_textures.motion))  # noqa: SLF001 the pass's own target
        assert bool(calls) is runs
    singly, grouped = found
    assert np.abs(singly).max() > 0.0
    assert differing(singly, grouped) < 0.01


def test_groups_a_zone_reaches_are_a_run_apart_from_those_it_does_not(core, monkeypatch):
    singly, _ = _frame(monkeypatch, runs=False, zoned=True)
    runs, sizes = _frame(monkeypatch, runs=True, zoned=True)
    plain, _ = _frame(monkeypatch, runs=True)
    assert sizes == [2, 2]
    assert not np.array_equal(singly, plain), 'the zone changed nothing, so the test shows nothing'
    assert same_picture(runs, singly)
