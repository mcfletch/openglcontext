"""The WebGPU backend draws the same pictures on each graphics backend wgpu reaches.

wgpu runs WebGPU over Vulkan, Metal, Direct3D 12 and its own OpenGL backend.  Each of the
six pairings of hardware or software with a backend below is a column of the matrix, and a machine
runs the ones it has: a pairing with no adapter skips with the adapters the machine does offer.  The
scenes are a sample of the parity suites (lit meshes, textures and material maps, the three
kinds of shadow, bloom, image-based light, weighted blended transparency, glass, instancing,
skinned meshes, text, terrain, vegetation, the overlay, volumes) and each is compared with
the desktop GL picture by the tolerance its parity suite gives it, widened for the pairings whose
rasterisers round differently from lavapipe, the one the suites were measured on.

Desktop GL is the CPU rasteriser (llvmpipe) for every pairing but one, wherever the machine's own GL is a GPU
(``scene_context(software=True)``), because a GPU's own GL differs from every other rasteriser by up to
175 of 255 on a few pixels of a minified texture or a zone's edge.  ``hardware:opengl`` is the exception: the OpenGL backend of wgpu on the GPU
draws as the GPU's own desktop GL does, so it is compared with that and skips where desktop GL is a CPU rasteriser.
``LIBGL_ALWAYS_SOFTWARE`` makes wgpu's OpenGL backend find llvmpipe and no GPU, so a run with it set has no ``hardware:opengl``.
``OPENGLCONTEXT_WEBGPU_ADAPTER`` outranks the adapter a case asks for, so the fixture clears it.
"""
from typing import NamedTuple, Optional

import numpy as np
import pytest

from OpenGLContext.testing.glcontext import api_unavailable
from tests.unit import test_webgpu_layers_parity as layer_parity
from tests.unit import test_webgpu_parity as parity
from tests.unit import test_webgpu_volume as volume_parity
from tests.unit import webgpu_layer_scenes as layer_scenes
from tests.unit import webgpu_scenes as scenes
from tests.unit import webgpu_volume_scenes as volume_scenes

#: The pairings of kind and backend, in the spelling ``choose_adapter`` takes.
BACKENDS = ('hardware:vulkan', 'software:vulkan', 'hardware:opengl', 'software:opengl', 'hardware:metal', 'hardware:d3d12')

#: One scene of the parity suites for each feature the backends differ in, as (suite, scene name).
SCENES = [
    ('parity', 'two lights'),
    ('parity', 'image texture'),
    ('parity', 'every map'),
    ('parity', 'sun shadow'),
    ('parity', 'spot shadow'),
    ('parity', 'point light shadow'),
    ('parity', 'bloom of a glowing sphere'),
    ('parity', 'probe of an image light'),
    ('parity', 'weighted veils'),
    ('parity', 'clear glass'),
    ('parity', 'instanced spheres'),
    ('parity', 'a skinned bar bent at the middle'),
    ('parity', 'text'),
    ('parity', 'probe of the studio'),
    ('parity', 'a mirror on the wall'),
    ('parity', 'still water'),
    ('parity', 'a zone that hides a shape from inside'),
    ('parity', 'soft spot shadow'),
    ('parity', 'two spheres that scatter'),
    ('parity', 'one layer'),
    ('parity', 'a rendered texture of its depth'),
    ('layers', 'terrain of two layers'),
    ('layers', 'grass clumps'),
    ('layers', 'overlay of a panel of widgets'),
    ('volume', 'volume with the default style'),
    ('volume', 'volume behind an opaque box'),
]

#: What wgpu's OpenGL backend cannot draw as desktop GL does, by scene, and why.  Each is a fallback of the WebGPU pass
#: (docs/renderapi.rst, "WebGPU on each backend"): the scene draws, differently, and the cases expect the difference so that a
#: backend that gains the feature fails them until the entry goes.
OPENGL_GAPS = {
    'soft spot shadow': 'the blocker search needs a depth texture read texel by texel, which wgpu\'s OpenGL backend cannot do',
    'one layer': 'the texture layers are 6 of the 22 textures the lit pipelines bind and the backend allows 16',
    'a rendered texture of its depth': 'the depth picture is made by reading a depth texture texel by texel',
    'volume behind an opaque box': 'the march stops at an opaque surface by reading the depth texture texel by texel',
}
GAPS = {(spec, name): reason for spec in ('hardware:opengl', 'software:opengl') for name, reason in OPENGL_GAPS.items()}
#: Pairings and scenes that differ with the driver and not with wgpu: llvmpipe's OpenGL and some hardware Mesa drivers (Intel
#: iris) have no 32-bit float colour target, which the scatter buffer is, and a newer Mesa may have one, so the case does not
#: insist on the difference.
DRIVER_GAPS = {
    (spec, 'two spheres that scatter'): 'the scatter buffer is rgba32float and this driver cannot render to it'
    for spec in ('software:opengl', 'hardware:opengl')
}

SUITES = {
    'parity': (parity.CASES, scenes.DEFINITIONS, scenes.SIZES, scenes.CONTEXTS),
    'layers': (layer_scenes.SCENES, layer_scenes.DEFINITIONS, layer_scenes.SIZES, layer_scenes.CONTEXTS),
    'volume': (volume_scenes.SCENES, volume_scenes.DEFINITIONS, {}, {}),
}
SIZE = {'parity': scenes.SIZE, 'layers': layer_scenes.SIZE, 'volume': volume_scenes.SIZE}


class Tolerance(NamedTuple):
    """What a scene's two pictures may differ by, as its parity suite gives it: pixels may differ by more than ``over`` up to
    ``pixels`` of them, no pixel by more than ``largest`` where that is given, the mean difference is at most ``mean`` and the
    share of pixels differing by more than 1 at most ``share``."""

    over: int
    pixels: int
    largest: Optional[int]
    mean: float
    share: float


class Slack(NamedTuple):
    """What a pairing of adapter and desktop GL may differ by beyond the scene's own tolerance."""

    largest: int
    pixels: int
    mean: float
    share: float


#: lavapipe against llvmpipe is the pairing the parity suites were measured on.  The OpenGL backend's shaders pass through naga's GLSL
#: and the driver, which round the last bit of a float differently (1 pixel of 9216 by 3 of 255 on the image-based probe, a
#: mean of 0.34 on the zones).  A GPU filters a texture with 8-bit weights and a CPU in floats, which moves a few pixels of a
#: sharp map by up to 17.
STRICT = Slack(0, 0, 0.0, 0.0)
SOFTWARE_OPENGL = Slack(2, 2, 0.3, 0.02)
HARDWARE = Slack(22, 32, 0.3, 0.06)
#: The pairings and scenes with a slack of their own.  A GPU and a CPU rasteriser round a smooth gradient a level or two apart
#: over much of a frame: on the image-lit floor of the hidden zone a GPU differs from llvmpipe by no channel more than 2, on 22%
#: (NVIDIA) to 33% (AMD RADV, Intel ANV) of the pixels by 2.
#: Desktop GL measures a glass sphere's volume thickness against its back faces, which narrows the glass along the rim; the
#: WebGPU shaders use the declared thickness, so the rim of ``clear glass`` differs by up to 69 levels over about 27 pixels.
GLASS_RIM = Slack(72, 32, 0.3, 0.02)
SCENE_SLACK = {
    ('hardware:vulkan', 'a zone that hides a shape from inside'): Slack(22, 32, 0.6, 0.35),
    **{(spec, 'clear glass'): GLASS_RIM for spec in BACKENDS},
}


def slack_of(spec):
    """The slack of the adapter ``spec`` names."""
    kind, _, backend = spec.partition(':')
    if kind == 'hardware':
        return HARDWARE
    return STRICT if backend == 'vulkan' else SOFTWARE_OPENGL


def tolerance_of(suite, name):
    """The tolerance the parity suite of ``suite`` gives the scene ``name``."""
    if suite == 'layers':
        found = layer_parity.TOLERANCE.get(name, layer_parity.Tolerance())
        return Tolerance(found.largest, found.edges, None if found.edges else found.largest, found.mean, found.share)
    if suite == 'volume':
        found = volume_parity.TOLERANCE.get(name, volume_parity.Tolerance())
        return Tolerance(found.largest, 0, found.largest, found.mean, found.share)
    edges = {**parity.HARD_ZONE_EDGES, **parity.MIRROR_EDGES}
    if name in edges:
        return Tolerance(parity.MAX_DIFFERENCE, edges[name], None, parity.MAX_MEAN * 2, 1.0)
    if name in parity.water_scenes.SCENES:
        water = parity.WATER
        return Tolerance(parity.MAX_DIFFERENCE, water['pixels'], water['largest'], water['mean'], 1.0)
    return Tolerance(parity.MAX_DIFFERENCE, 0, parity.MAX_DIFFERENCE, parity.ROUNDED_MEAN.get(name, parity.MAX_MEAN), parity.MAX_SHARE_OVER_ONE)


def assert_within(name, desktop, picture, tolerance, slack):
    """``picture`` is the desktop picture to the scene's tolerance widened by ``slack``."""
    assert desktop.any(), 'the desktop picture is empty'
    assert picture.any(), 'the WebGPU picture is empty: the scene draws nothing on this adapter'
    difference = np.abs(desktop - picture).max(axis=2)
    over = int((difference > tolerance.over).sum())
    assert over <= tolerance.pixels + slack.pixels, (
        '%s: %d pixels differ by more than %d, the largest by %d' % (name, over, tolerance.over, difference.max()))
    if tolerance.largest is not None:
        assert difference.max() <= tolerance.largest + slack.largest, '%s: the largest difference is %d' % (name, difference.max())
    assert float(difference.mean()) <= tolerance.mean + slack.mean, '%s: the mean difference is %.3f' % (name, difference.mean())
    assert float((difference > 1).mean()) <= tolerance.share + slack.share, (
        '%s: %.3f%% of the pixels differ by more than 1' % (name, 100 * (difference > 1).mean()))


def the_adapters():
    """The adapters wgpu lists, as ``(device, adapter type, backend)``, or the reason it lists none."""
    from OpenGLContext.renderapi.webgpu import glbackend

    try:
        import wgpu
    except ImportError as err:
        return [], 'the wgpu package is not installed: %s' % (err,)
    try:
        listed = glbackend.enumerate_adapters(wgpu)
    except Exception as err:  # noqa: BLE001 wgpu raises its own errors for a missing loader or driver
        return [], 'wgpu lists no adapters: %s' % (err,)
    return [(a.info.get('device'), a.info.get('adapter_type'), a.info.get('backend_type')) for a in listed], ''


def refusal(spec):
    """Why this machine has no device for ``spec``, or ``None``: no such adapter, naming the adapters it does have, or one that makes no device."""
    from OpenGLContext.renderapi.webgpu import glbackend
    from OpenGLContext.renderapi.webgpu.device import choose_adapter
    from OpenGLContext.render.device import DeviceUnavailable
    from OpenGLContext.testing.glcontext import webgpu_unavailable

    try:
        import wgpu
        choose_adapter(glbackend.enumerate_adapters(wgpu), spec, environ={})
    except ImportError as err:
        return 'the wgpu package is not installed: %s' % (err,)
    except DeviceUnavailable as err:
        return 'no %s adapter: %s' % (spec, str(err).split('adapters: ', 1)[-1].split('.  Name ', 1)[0])
    return webgpu_unavailable(spec)


@pytest.fixture(autouse=True)
def the_environment_names_no_adapter(monkeypatch):
    """The adapter the case asks for outranks nothing: the variable CI sets for the other suites would."""
    monkeypatch.delenv('OPENGLCONTEXT_WEBGPU_ADAPTER', raising=False)


@pytest.fixture(scope='module')
def desktop_pictures():
    """The desktop GL picture of each scene on each kind of rasteriser, drawn once for every adapter that is compared with it."""
    reason = api_unavailable('gl')
    if reason:
        pytest.skip(reason)
    return {}


def desktop_is_software():
    """Whether desktop GL rasterises on the CPU here without being asked to, as lavapipe does, or on a GPU."""
    from OpenGLContext.testing.glcontext import describe_gl

    found = describe_gl()
    return found is not None and found.software


def where(suite, name):
    """The size and context class, and the definition fields, the scene of ``suite`` is drawn with."""
    _cases, definitions, sizes, contexts = SUITES[suite]
    made = contexts.get(name)
    return {'size': sizes.get(name, SIZE[suite]), 'base': made() if made is not None else None}, definitions.get(name, {})


def test_the_adapters_wgpu_offers_are_listed(capsys):
    """Prints which pairings run here and which skip, so a log shows what the matrix covered."""
    adapters, reason = the_adapters()
    if reason:
        pytest.skip(reason)
    with capsys.disabled():
        print()
        print('wgpu adapters: %s' % ('; '.join('%s (%s, %s)' % found for found in adapters) or 'none'))
        for spec in BACKENDS:
            print('  %-16s %s' % (spec, refusal(spec) or 'runs'))
    assert adapters, 'wgpu listed no adapter and gave no reason'


def test_the_scenes_have_a_tolerance_this_module_reads():
    """A scene with a rule of its own in ``test_webgpu_parity`` other than the edge, zone and water ones is compared by that rule there and not here."""
    special = set(parity.WIRE_SCENES) | set(parity.RESAMPLED) | set(parity.CUBE_SEAMS) | set(parity.LINE_END_PIXELS) | set(parity.HIDDEN_NODE)
    named = {name for suite, name in SCENES if suite == 'parity'}
    assert not named & special
    assert not any(name in layer_parity.WIRES for suite, name in SCENES if suite == 'layers')


@pytest.mark.parametrize('suite, name', SCENES, ids=['%s: %s' % each for each in SCENES])
@pytest.mark.parametrize('spec', BACKENDS)
def test_the_picture_matches_desktop_gl(spec, suite, name, desktop_pictures, request):
    reason = refusal(spec)
    if reason:
        pytest.skip(reason)
    software = spec != 'hardware:opengl'
    if software:
        reason = api_unavailable('gl', software=True)
        if reason:
            pytest.skip(reason)
    elif desktop_is_software():
        pytest.skip('desktop GL is rasterised by the CPU here, and hardware:opengl is the same GPU\'s own GL: nothing to compare it with')
    if (spec, name) in GAPS:
        request.applymarker(pytest.mark.xfail(reason=GAPS[spec, name], strict=True, raises=AssertionError))
    if (spec, name) in DRIVER_GAPS:
        request.applymarker(pytest.mark.xfail(reason=DRIVER_GAPS[spec, name], strict=False, raises=AssertionError))
    cases = SUITES[suite][0]
    key = (suite, name, software)
    if key not in desktop_pictures:
        place, definition = where(suite, name)
        desktop, errors = parity.render('gl', cases[name](), **place, software=software, **definition)
        assert not errors, 'the desktop render logged errors: %s' % (errors,)
        desktop_pictures[key] = desktop
    place, definition = where(suite, name)
    picture, errors = parity.render('webgpu', cases[name](), **place, webgpuAdapter=spec, **definition)
    assert not errors, 'the WebGPU render on %s logged errors: %s' % (spec, errors)
    assert_within(name, desktop_pictures[key], picture, tolerance_of(suite, name), SCENE_SLACK.get((spec, name), slack_of(spec)))


def test_a_definition_names_the_adapter_a_context_draws_on():
    reason = refusal('software:vulkan')
    if reason:
        pytest.skip(reason)
    from OpenGLContext.testing.scenes import scene_context

    with scene_context([], size=(8, 8), api='webgpu', webgpuAdapter='software:vulkan') as context:
        device = context.windowsystem.device
        assert device.software and device.description.endswith('CPU, Vulkan)')
