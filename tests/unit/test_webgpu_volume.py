"""X3D volume rendering drawn on WebGPU as on desktop GL.

``volume.wgsl`` is generated from the same :class:`~OpenGLContext.scenegraph.volumestyles.Plan` as ``volume.frag``, so each scene of
``webgpu_volume_scenes.py`` is compared with its desktop picture; the tolerance is the one of ``test_webgpu_layers_parity.py``
unless a scene is listed here with what its two rasterisers need.
"""
from typing import NamedTuple

import numpy as np
import pytest

from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit import webgpu_volume_scenes as scenes
from tests.unit.test_webgpu_parity import render


class Tolerance(NamedTuple):
    """What a scene's two pictures may differ by: the largest channel difference, the mean, the share of pixels over 1."""

    largest: int = 2
    mean: float = 0.5
    share: float = 0.001


#: Measured on the CPU rasterisers every scene is within 2 of 255 with a mean under 0.45 (the 8-bit rounding of each blend, on most of
#: the covered pixels), except the bloom of a tone-mapped volume: the bloom composite inverts the tone curve, which is steep for a colour
#: near 1, so a difference of one part in 2^16 in a colour of the march lights the halo up to 4 levels apart on 2% of the picture.
TOLERANCE: dict[str, Tolerance] = {'volume with tone mapping in bloom': Tolerance(4, 0.3, 0.025)}


@pytest.fixture(autouse=True)
def both_apis_are_available():
    for api in ('gl', 'webgpu'):
        reason = api_unavailable(api)
        if reason:
            pytest.skip(reason)


@pytest.mark.parametrize('name', sorted(scenes.SCENES))
def test_the_picture_matches_desktop_gl(name):
    definition = scenes.DEFINITIONS[name]
    desktop, desktop_errors = render('gl', scenes.SCENES[name](), size=scenes.SIZE, **definition)
    webgpu, webgpu_errors = render('webgpu', scenes.SCENES[name](), size=scenes.SIZE, **definition)
    assert not desktop_errors, 'the desktop render logged errors: %s' % (desktop_errors,)
    assert not webgpu_errors, 'the WebGPU render logged errors: %s' % (webgpu_errors,)
    assert desktop.any(), 'the desktop picture is empty'
    assert webgpu.any(), 'the WebGPU picture is empty: the scene draws nothing on WebGPU'
    tolerance = TOLERANCE.get(name, Tolerance())
    difference = np.abs(desktop - webgpu).max(axis=2)
    assert difference.max() <= tolerance.largest, '%s: the largest difference is %d' % (name, difference.max())
    assert float(difference.mean()) <= tolerance.mean, '%s: the mean difference is %.3f' % (name, difference.mean())
    assert float((difference > 1).mean()) <= tolerance.share, '%s: %.3f%% of the pixels differ by more than 1' % (name, 100 * (difference > 1).mean())


# -- the generated WGSL ----------------------------------------------------------------------------------------------------

def every_plan():
    """One plan of each kind of node and style the scenes draw, by the scene's name."""
    from OpenGLContext.scenegraph import volumestyles
    from OpenGLContext.scenegraph.volumedata import _VolumeData

    found = {}
    for name, make in scenes.SCENES.items():
        for node in make():
            if isinstance(node, _VolumeData):
                found.setdefault(name, volumestyles.plan(node))
    return found


PLANS = every_plan()


@pytest.fixture(scope='module')
def device():
    reason = api_unavailable('webgpu')
    if reason:
        pytest.skip(reason)
    from OpenGLContext.renderapi.webgpu.device import WebGPUDevice

    made = WebGPUDevice.create()
    yield made
    made.close()


class TestTheModule:
    @pytest.mark.parametrize('name', sorted(PLANS))
    def test_the_module_of_each_plan_compiles(self, device, name):
        from OpenGLContext.passes import volumewgsl

        text = volumewgsl.source(PLANS[name])
        lines = [line.strip() for line in text.split('\n')]
        assert not any(line.startswith(('// @VOLUME', '// #')) for line in lines)
        device.wgpu.create_shader_module(code=text)

    def test_a_module_with_an_error_does_not_compile(self, device):
        from OpenGLContext.passes import volumewgsl

        broken = volumewgsl.source(PLANS['volume with the default style']).replace('fn seen(', 'fn seen_(', 1)
        with pytest.raises(Exception, match='seen'):
            device.wgpu.create_shader_module(code=broken)

    def test_the_conditional_lines_keep_the_text_the_defines_choose(self):
        from OpenGLContext.passes.volumewgsl import conditioned

        text = '\n'.join(['a', '// #if X', 'b', '// #if Y == 2', 'c', '// #endif', '// #else', 'd', '// #endif', 'e'])
        assert conditioned(text, {'X': 1, 'Y': 2}).split('\n') == ['a', 'b', 'c', 'e']
        assert conditioned(text, {'X': 1, 'Y': 3}).split('\n') == ['a', 'b', 'e']
        assert conditioned(text, {'X': 0, 'Y': 2}).split('\n') == ['a', 'd', 'e']

    def test_each_mode_declares_only_what_it_reads(self):
        from OpenGLContext.passes import volumewgsl

        composite = volumewgsl.source(PLANS['volume with the default style'])
        projection = volumewgsl.source(PLANS['volume with a maximum projection'])
        isosurface = volumewgsl.source(PLANS['isosurface'])
        assert 'projectionType' not in composite and 'isoCount' not in composite
        assert 'projectionType' in projection and 'isoCount' not in projection
        assert 'isoCount' in isosurface and 'projectionType' not in isosurface

    def test_the_block_is_the_plan_s_members_then_the_display_and_the_lights(self):
        from OpenGLContext.passes import volumewgsl

        plan = PLANS['volume with a cartoon style']
        layout = volumewgsl.block_layout(plan)
        assert layout.offset('uClip') == 0 and layout.size % 16 == 0
        assert layout.stride('s0_palette') == 16 and layout.slot('s0_palette[63]').offset > layout.offset('s0_steps')
        assert 'array<vec4<f32>, 64>' in volumewgsl.block_declaration(plan)

    def test_each_texture_has_a_texture_and_a_sampler_binding(self):
        from OpenGLContext.passes import volumewgsl

        plan = PLANS['volume blended by a table']
        found = volumewgsl.texture_bindings(plan)
        assert [name for name, _texture, _sampler in found] == [slot.name for slot in plan.textures]
        bindings = [each for _name, texture, sampler in found for each in (texture, sampler)]
        assert bindings == list(range(volumewgsl.FIRST_TEXTURE_BINDING, volumewgsl.FIRST_TEXTURE_BINDING + len(bindings)))


# -- the drawer --------------------------------------------------------------------------------------------------------------

def drawn_webgpu(children, frames=3):
    with scene_context(children, size=scenes.SIZE, api='webgpu', ibl='off') as context:
        image = None
        for _ in range(frames):
            image = drawn_image(context)
        pass_ = context.drawingPass()
        return image.astype(int), pass_


@pytest.fixture
def webgpu_is_available():
    reason = api_unavailable('webgpu')
    if reason:
        pytest.skip(reason)


@pytest.mark.usefixtures('webgpu_is_available')
class TestTheDrawer:
    def test_the_textures_are_kept_while_the_pixels_are_the_node_s(self):
        children = scenes.SCENES['volume blended by a table']()
        node = next(each for each in children if hasattr(each, 'plan'))
        with scene_context(children, size=scenes.SIZE, api='webgpu', ibl='off') as context:
            drawn_image(context)
            drawer = context.drawingPass()._drawers[node]
            first = [(texture, held.texture) for texture, held in drawer._held.items()]
            for _ in range(3):
                drawn_image(context)
            again = [(texture, held.texture) for texture, held in drawer._held.items()]
        assert len(first) == 3 and first == again

    def test_new_voxels_are_uploaded(self):
        children = scenes.default_style()
        node = children[1]
        with scene_context(children, size=scenes.SIZE, api='webgpu', ibl='off') as context:
            before = drawn_image(context).astype(int)
            drawer = context.drawingPass()._drawers[node]
            held = drawer._held[node.voxels].texture
            node.voxels = scenes.voxels(scenes.ring())
            after = drawn_image(context).astype(int)
            assert drawer._held[node.voxels].texture is not held
        assert np.abs(before - after).max() > 50

    def test_a_value_of_a_style_reaches_the_picture(self):
        style = scenes.x3d.BoundaryEnhancementVolumeStyle(retainedOpacity=0.05, boundaryOpacity=0.0, opacityFactor=1.0)
        children = [scenes.view(), scenes.volume(style=style)]
        with scene_context(children, size=scenes.SIZE, api='webgpu', ibl='off') as context:
            before = drawn_image(context).astype(int)
            style.retainedOpacity = 0.3
            after = drawn_image(context).astype(int)
        assert after.sum() > 2 * before.sum()

    def test_a_new_transfer_table_is_uploaded(self):
        table = scenes.table(0x00000000, 0xFF0000FF)
        children = [scenes.view(), scenes.volume(style=scenes.x3d.OpacityMapVolumeStyle(transferFunction=table))]
        with scene_context(children, size=scenes.SIZE, api='webgpu', ibl='off') as context:
            before = drawn_image(context).astype(int)
            table.image = [2, 1, 4, 0x00000000, 0x00FF00FF]
            after = drawn_image(context).astype(int)
        assert before[..., 0].sum() > 5 * before[..., 1].sum()
        assert after[..., 1].sum() > 5 * after[..., 0].sum()

    def test_a_volume_without_pixels_draws_nothing(self):
        empty = scenes.texture3d.PixelTexture3D()
        image, _pass = drawn_webgpu([scenes.view(), scenes.VolumeData(dimensions=scenes.DIMENSIONS, voxels=empty)])
        assert not image.any()

    def test_a_volume_that_is_switched_off_draws_nothing(self):
        children = scenes.default_style()
        children[1].drawn = False
        image, _pass = drawn_webgpu(children)
        assert not image.any()

    def test_a_volume_that_is_not_visible_has_no_draws(self):
        children = scenes.default_style()
        children[1].visible = False
        image, _pass = drawn_webgpu(children)
        assert not image.any()

    def test_a_volume_draws_in_a_step_of_its_own_that_holds_the_depth_read_only(self):
        from OpenGLContext.passes.webgpunodes import NodeDraw
        from OpenGLContext.passes.webgpupass import WebGPUPass

        def draws(*reads):
            return [WebGPUPass.node_draw(NodeDraw(lambda _e, _t: None, float(index), blended=True, reads_depth=flag), False)
                    for index, flag in enumerate(reads)]

        with scene_context([scenes.view()], size=scenes.SIZE, api='webgpu', ibl='off') as context:
            drawn_image(context)
            pass_ = context.drawingPass()
            steps = pass_.plan_steps([], [], draws(False, True, True, False))
        assert [(step.kind, len(step.draws)) for step in steps] == [('colour', 1), ('sampled', 2), ('colour', 1)]


# -- picking ---------------------------------------------------------------------------------------------------------------

POINTS = [(x, y) for y in (30, 40, 48, 56, 66) for x in (30, 40, 48, 56, 66)]
PICK_SCENES = ('volume with the default style', 'volume behind an opaque box', 'volume around an opaque box', 'volume in front of an opaque box',
               'volume of a ring', 'isosurface', 'volume with a maximum projection', 'two volumes')


def picked(api, children, points=POINTS):
    """For each point, the index among the scene's nodes of the one picked (None for none) and the pick's window depth."""
    from OpenGLContext.events.mouseevents import MouseButtonEvent

    found = {}

    def hit(event):
        paths = event.getObjectPaths()
        node = paths[0][-1] if paths and paths[0] else None
        found[tuple(int(v) for v in event.getPickPoint())] = (None if node is None else next(i for i, each in enumerate(everything) if each is node),
                                                              float(event.viewCoordinate[2]))

    everything = []

    def collect(nodes):
        for node in nodes:
            everything.append(node)
            geometry = getattr(node, 'geometry', None)
            if geometry:
                everything.append(geometry)
            collect(getattr(node, 'children', None) or [])
    collect(children)
    with scene_context(children, size=scenes.SIZE, api=api, ibl='off') as context:
        context.addEventHandler('mousebutton', button=0, state=1, function=hit)
        context.OnDraw(force=1)
        for x, y in points:
            event = MouseButtonEvent()
            event.button, event.state, event.modifiers, event.pickPoint = 0, 1, (0, 0, 0), (x, y)
            context.addPickEvent(event)
            context.OnDraw(force=1)
            context.flushPendingPicks()
    return found


@pytest.mark.parametrize('name', PICK_SCENES)
def test_the_volume_and_depth_under_each_point_match_desktop_gl(both_apis_are_available, name):
    desktop = picked('gl', scenes.SCENES[name]())
    webgpu = picked('webgpu', scenes.SCENES[name]())
    assert desktop.keys() == set(POINTS) and webgpu.keys() == set(POINTS), 'every event was delivered'
    assert any(index is not None for index, _depth in desktop.values()), 'the scene has something to pick'
    for point in POINTS:
        assert webgpu[point][0] == desktop[point][0], 'the node at %s' % (point,)
        assert webgpu[point][1] == pytest.approx(desktop[point][1], abs=1e-4), 'the depth at %s' % (point,)


@pytest.mark.usefixtures('webgpu_is_available')
def test_a_volume_that_cannot_be_picked_is_passed_through():
    children = scenes.default_style()
    children[1].pickable = False
    found = picked('webgpu', children)
    assert all(index is None for index, _depth in found.values())
