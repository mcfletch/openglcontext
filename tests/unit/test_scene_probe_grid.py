"""A light-probe grid the pass lays over the whole scene and keeps fresh (``gi.sceneProbeGrid``), and the arithmetic of its layout."""
import numpy as np
import pytest

from OpenGLContext import contextdefinition, renderoptions
from OpenGLContext.passes import probegridbake, scenegrid
from OpenGLContext.scenegraph.basenodes import Appearance, Box, NavigationInfo, Shape, Transform, Viewpoint
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import drawn_image, scene_context, settled_image


@pytest.fixture(autouse=True)
def captures_at_the_rate_asked(monkeypatch):
    """What a capture costs on a software rasteriser does not set how many a frame takes."""
    monkeypatch.setattr(probegridbake, 'CAPTURE_BUDGET', 1e9)


def test_a_room_takes_probes_at_the_spacing_inside_its_walls():
    layout = scenegrid.grid_layout((-1.0, 0.0, -1.0), (1.0, 2.0, 1.0), spacing=0.5)
    assert layout is not None
    assert layout.center == pytest.approx((0.0, 1.0, 0.0))
    # Half a spacing in from each face, so no probe stands in a wall: 1.5 m across, at 0.5 m.
    assert layout.size == pytest.approx((1.5, 1.5, 1.5))
    assert layout.resolution == (4, 4, 4)
    assert layout.margin == pytest.approx(0.25)


def test_the_scene_grid_lights_the_walls_of_its_box_fully():
    node = scenegrid.SceneGrid().grid_for(((-1.0, 0.0, -1.0), (1.0, 2.0, 1.0)))
    assert node is not None
    corners = np.array([[-1.0, 0.0, -1.0], [1.0, 2.0, 1.0], [0.0, 0.0, 0.0]])
    assert node.layout.coverage(corners) == pytest.approx([1.0, 1.0, 1.0])


def test_a_large_scene_spreads_its_probes_out_to_the_budget():
    layout = scenegrid.grid_layout((0.0, 0.0, 0.0), (200.0, 20.0, 100.0), spacing=0.5, most=4096)
    assert layout is not None
    count = int(np.prod(layout.resolution))
    assert 2048 < count <= 4096, layout.resolution
    spacing = np.asarray(layout.size) / (np.asarray(layout.resolution) - 1)
    assert spacing.max() / spacing.min() < 1.5, spacing


def test_a_grid_spread_past_the_spacing_moves_its_receivers_out_as_far_in_spacings():
    """A probe behind a wall lights through it when the receiver sits close to the wall against the probes' spacing, so the
    bias keeps its share of a spacing: the default at the default spacing, and more as the budget spreads the probes."""
    from OpenGLContext.passes import probegrid  # noqa: PLC0415 the default the scene grid scales
    room = scenegrid.SceneGrid().grid_for(((-1.0, 0.0, -1.0), (1.0, 2.0, 1.0)))
    assert room is not None and float(room.bias) == pytest.approx(probegrid.DEFAULT_BIAS)
    spread = scenegrid.SceneGrid().grid_for(((-9.6, 0.0, -7.6), (7.4, 3.8, 0.6)))
    assert spread is not None
    spacing = 2.0 * float(spread.margin)
    assert spacing > 1.5 * scenegrid.SPACING
    assert float(spread.bias) == pytest.approx(probegrid.DEFAULT_BIAS * spacing / scenegrid.SPACING)


def test_a_flat_scene_has_one_layer_of_probes_above_it():
    layout = scenegrid.grid_layout((-4.0, 0.0, -4.0), (4.0, 0.0, 4.0), spacing=1.0)
    assert layout is not None
    assert layout.resolution[1] == 1
    assert layout.center[1] == pytest.approx(0.5)


@pytest.mark.parametrize('low, high', [((0.0, 0.0, 0.0), (0.0, 0.0, 0.0)), ((0.0, 0.0, 0.0), (np.inf, 1.0, 1.0)),
                                       ((0.0, 0.0, 0.0), (np.nan, 1.0, 1.0)), ((1.0, 1.0, 1.0), (0.0, 0.0, 0.0))])
def test_a_box_with_no_room_in_it_has_no_grid(low, high):
    assert scenegrid.grid_layout(low, high, spacing=0.5) is None


def test_the_held_grid_is_the_same_node_while_the_scene_keeps_its_box():
    held = scenegrid.SceneGrid()
    first = held.grid_for(((-1.0, 0.0, -1.0), (1.0, 2.0, 1.0)))
    assert first is not None and int(first.probesPerFrame) == scenegrid.PER_FRAME
    assert held.grid_for(((-1.0, 0.0, -1.0), (1.0, 2.0, 1.0))) is first
    moved = held.grid_for(((-1.0, 0.0, -1.0), (3.0, 2.0, 1.0)))
    assert moved is not None and moved is not first
    assert held.grid_for(None) is None


def test_the_option_is_a_rendering_field_with_its_variable(monkeypatch):
    assert 'gi.sceneProbeGrid' in contextdefinition.ContextDefinition.RENDERING_FIELDS
    assert 'gi.sceneProbeGrid' in contextdefinition.ContextDefinition.UI_HINTS
    assert renderoptions.option_default('gi.sceneProbeGrid') is False
    monkeypatch.setenv('OPENGLCONTEXT_SCENE_PROBE_GRID', '1')
    renderoptions.reset_env_cache()
    assert renderoptions.option_default('gi.sceneProbeGrid') is True


def _panel_room(more=(), glow=4.0):
    """A closed room of 4 m with a glowing panel on its ceiling, ``glow`` its strength, and no light: the walls are lit by the panel alone."""

    def slab(at, size, emissive=(0.0, 0.0, 0.0)):
        material = PhysicalMaterial(baseColor=(0.7, 0.7, 0.7), metallic=0.0, roughness=0.9, emissiveColor=emissive, emissiveStrength=glow)
        return Transform(translation=at, children=[Shape(geometry=Box(size=size), appearance=Appearance(material=material))])

    return [
        Viewpoint(position=(0.0, 2.0, 1.9), orientation=(0.0, 1.0, 0.0, 0.0), fieldOfView=1.3),
        NavigationInfo(headlight=False),
        slab((0.0, -0.1, 0.0), (4.4, 0.2, 4.4)), slab((0.0, 4.1, 0.0), (4.4, 0.2, 4.4)),
        slab((-2.1, 2.0, 0.0), (0.2, 4.0, 4.0)), slab((2.1, 2.0, 0.0), (0.2, 4.0, 4.0)),
        slab((0.0, 2.0, -2.1), (4.0, 4.0, 0.2)), slab((0.0, 2.0, 2.1), (4.0, 4.0, 0.2)),
        slab((0.0, 3.98, 0.0), (1.0, 0.04, 1.0), emissive=(1.0, 1.0, 1.0)),
        *more,
    ]


def _settled(on, more=()):
    """The picture of the panel room with ``gi.sceneProbeGrid`` as ``on``, once the grid has filled and swept again.

    The probes are 1 m apart, 64 of them, so that the grid fills in a few frames.
    """
    layout = scenegrid.grid_layout((-2.2, -0.2, -2.2), (2.2, 4.2, 2.2), spacing=scenegrid.SPACING)
    assert layout is not None
    frames = 2 * int(np.prod(layout.resolution)) // scenegrid.PER_FRAME + 8
    with scene_context(_panel_room(more), size=(96, 96), ibl='off', bloom=False, gi={'sceneProbeGrid': on}) as context:
        for _ in range(frames):
            picture = drawn_image(context)
    return np.asarray(picture, dtype=float)[..., :3]


def _walls(on):
    """The mean level of the back wall below the panel."""
    return _settled(on)[40:80, 16:80].mean()


def test_a_room_lit_only_by_a_glowing_panel_is_lit_by_the_scene_grid(monkeypatch):
    monkeypatch.setattr(scenegrid, 'SPACING', 1.0)
    dark, lit = _walls(False), _walls(True)
    assert dark < 3.0, dark
    assert lit > 30.0, (dark, lit)


def test_a_metal_block_with_no_environment_reflects_the_light_of_the_grid(monkeypatch):
    """A metal has no diffuse light; with no environment to reflect, it reflects the grid's light, blurred to the probes' lobe."""
    monkeypatch.setattr(scenegrid, 'SPACING', 1.0)
    metal = Transform(translation=(0.0, 0.6, 0.0), children=[Shape(geometry=Box(size=(1.6, 1.2, 0.4)), appearance=Appearance(
        material=PhysicalMaterial(baseColor=(0.9, 0.9, 0.9), metallic=1.0, roughness=0.3)))])
    block = _settled(True, [metal])[78:94, 26:70].mean()
    assert block > 15.0, block


def test_a_scene_grid_asks_for_frames_until_its_light_has_settled(monkeypatch):
    """A context drawing only on change, or a settled capture, draws until the grid has swept the scene enough times for its light to settle."""
    monkeypatch.setattr(scenegrid, 'SPACING', 1.0)
    with scene_context(_panel_room(), size=(96, 96), ibl='off', bloom=False, gi={'sceneProbeGrid': True}) as context:
        drawn_image(context)
        assert context.framesToConverge() > 0
        picture = np.asarray(settled_image(context), dtype=float)[..., :3]
        assert context.framesToConverge() == 0
    assert picture[40:80, 16:80].mean() > 30.0


@pytest.mark.parametrize('ibl', ['analytic', 'off'])
def test_a_clear_coat_in_a_dark_closed_room_reflects_the_room_not_the_sky(monkeypatch, ibl):
    """The grid scales the coat's reflection of the environment as it scales the base layer's, and with no environment the coat
    reflects the grid's light: a coated block in a closed room with no light reflects none of the sky outside."""
    monkeypatch.setattr(scenegrid, 'SPACING', 1.0)
    coated = Transform(translation=(0.0, 0.6, 0.0), children=[Shape(geometry=Box(size=(1.6, 1.2, 0.4)), appearance=Appearance(
        material=PhysicalMaterial(baseColor=(0.0, 0.0, 0.0), metallic=0.0, roughness=1.0, specular=0.0, clearcoat=1.0,
                                  clearcoatRoughness=0.3)))])
    layout = scenegrid.grid_layout((-2.2, -0.2, -2.2), (2.2, 4.2, 2.2), spacing=scenegrid.SPACING)
    assert layout is not None
    seen = {}
    for on in (False, True):
        with scene_context(_panel_room([coated], glow=0.0), size=(96, 96), ibl=ibl, iblIntensity=4.0, bloom=False,
                           gi={'sceneProbeGrid': on}) as context:
            picture = np.asarray(settled_image(context), dtype=float)[..., :3]
        seen[on] = picture[78:94, 26:70].mean()
    assert seen[False] > 20.0, seen
    assert seen[True] < 0.2 * seen[False], seen
