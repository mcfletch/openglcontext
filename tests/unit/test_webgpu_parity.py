"""The same scene drawn on desktop GL and on WebGPU comes out the same.

Both draw the scene with the engine's own camera, lights and material factors,
with image-based light off (the analytic sky scenes ask for it) and the shadow
cascades pinned (GL adapts the count to the frame rate).  The two
pictures are compared pixel by pixel.  Measured in this suite on the CPU
rasterisers (llvmpipe for GL, lavapipe for WebGPU), 37 of the first 51 cases are
identical, text, the analytic sky and seven of the nine shadow scenes among them;
the bloom scenes are within 1, and so are the 15 material map scenes except the
emissive map, which differs by 2 on 0.01% of its pixels.  The 8 instancing scenes are within 1 except
the spheres among glass, which differs by 2 on 0.03% of its pixels.  Outside the
line scenes the largest difference of any channel is 2 of 255 (the moved shapes, on 0.01% of their pixels) and the
mean is under 0.08: two shader compilers round the last bit of a float
differently (the 28 MultiTexture, 13 texture projector and 7 specular-glossiness scenes are within 1, with a mean under 0.22, the 11 prefiltered-probe scenes and the face-set scene are within 1, with a mean under 0.01, the 20 glass scenes are within 1, 19 of them identical, and the 13 transparency scenes identical), and a sky's gradient is interpolated at 1 level apart on about 6%
of its pixels.  Line scenes differ at the end pixels of a segment, 1 or 2
pixels a scene, where the two rasterisers' end rules disagree.  The tolerance
allows 2, a mean of 0.1, and 0.1% of the pixels differing by more than 1, so a
change in the lighting maths fails and a compiler's rounding does not.
"""

import functools
import logging

import numpy as np
import pytest

from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit import webgpu_mirror_scenes as mirror_scenes
from tests.unit import webgpu_lod_scenes as lod_scenes
from tests.unit import webgpu_scenes as scenes
from tests.unit import webgpu_water_scenes as water_scenes
from tests.unit import webgpu_zone_scenes as zone_scenes

MAX_DIFFERENCE = 2
MAX_MEAN = 0.1
MAX_SHARE_OVER_ONE = 0.001
#: Scenes of lines, and how many pixels may differ by more than MAX_DIFFERENCE.  GL ends a
#: line by the diamond-exit rule and Vulkan by its own, so a segment's end pixel is lit
#: by one and not the other: measured 1 to 2 pixels per scene, at segment ends only.
LINE_END_PIXELS = {'solid lines': 4, 'coloured lines': 4, 'lines in front of a box': 4, 'the shadow of a line': 6,
                   'a line that casts no shadow': 4, 'shadows of a line and a sphere': 6}
#: Scenes with a zone whose edge is hard (a ``blend`` of 0): a fragment is in or out by the sign of its interpolated distance, so a pixel
#: on the edge of the floor's zone is dark in one picture and lit in the other where the two rasteriser's positions differ in the last bit.
#: The pixels that may differ by more than MAX_DIFFERENCE.
HARD_ZONE_EDGES = {'a zone dims the environment': 12, 'a zone dims a metal': 12, 'a zone that is not enabled': 16,
                   'a zone lit by an image light': 12, 'a zone that captures its probe': 12}
#: Scenes of a mirror in front of a sphere: one texel of the sphere's silhouette in the atlas is covered by one rasteriser and not the
#: other (the left edge of the red ball, 1 texel of 6400), and the mirror reads it bilinearly over a few pixels of the picture.
#: The pixels that may differ by more than MAX_DIFFERENCE.
MIRROR_EDGES = {'a mirror on the wall': 16, 'a mirror that replaces the surface': 16, 'a dim mirror': 16, 'a mirror with distortion': 16,
                'two mirrors in one plane': 16, 'two mirrors facing each other': 16, 'a ball in front of a mirror': 16,
                'a mirror a zone names': 16, 'a mirror showing shadows': 16, 'a mirror in fog': 16, 'two mirrors in a corner': 16,
                'a mirror under a sky': 16}
#: Scenes of water: the ripple is six trains of sines and cosines of the world position over the wavelength and the vertex stage sums three more, which the two
#: compilers round differently, so most of the sheet differs by 1 (the mean) and up to 11 pixels by up to 9 where a crest, a reflected edge or a shadow's
#: edge stands.  The largest difference, the pixels over MAX_DIFFERENCE and the mean allowed.
WATER = {'largest': 10, 'pixels': 16, 'mean': 0.6}
#: Scenes with the edge of a sun's shadow in view, and the pixels that may differ by more than MAX_DIFFERENCE (for water, the largest
#: difference and those pixels). The two rasterisers filter a shadow comparison differently where a lookup falls on the boundary
#: between two texels, so a pixel on a shadow's edge comes out a few levels apart; which pixels fall there depends on where the
#: cascade's texel grid stands in the world (``shadowmath.GRID_PHASE``).
SHADOW_EDGES = {'shadows in a rendered texture': 4}
WATER_SHADOW_EDGES = {'water over a bed': (14, 40)}
#: A node a zone hides still moves the desktop picture: 56 pixels in the middle of the floor are up to 3 levels darker than in the
#: same scene without the node, which the WebGPU picture, drawn without the node, does not show.
HIDDEN_NODE = {}
#: Scenes whose pixels differ by 1 over much of the picture, and the mean difference allowed: a colour blended
#: at a fraction or taken through a half float (a depth picture) is rounded to 8 bits one way by one rasteriser and the other by
#: the other.  The largest difference stays 1 of 255.
ROUNDED_MEAN = {'transparent background': 1.0, 'cube background of part transparent sides': 1.0,
                'hdr background with the hill curve': 1.0, 'a generated cube map as the environment': 0.2,
                'a generated environment turned and scaled': 0.2,
                'a rendered texture of its depth': 0.5, 'lit shapes in a rendered texture': 0.5,
                'lit shapes in a rendered texture with a headlight': 0.5}
#: Scenes read through the backdrop's mip chain at a fractional level, and the mean difference allowed.  The weights of that
#: read are quantised to the device's sub-texel and mipmap precision, which GL and WebGPU leave to the implementation, so two
#: rasterisers put many pixels of the sphere a level apart: a mean of 0.12 on Mesa 26.2's llvmpipe and lavapipe.
MIP_ROUNDED = {'glass of full roughness': 0.2}
#: Scenes whose extension maps differ in size.  WebGPU reads the maps of one material from one array, so a
#: smaller picture is resampled to the largest bilinearly and then filtered again by the sampler, where GL
#: filters the picture itself once.  The largest difference allowed for each, and the mean.
RESAMPLED = {'extension maps of two sizes': (16, 0.3)}
#: Scenes whose texture is filtered where the two APIs filter differently: a generated cube map read across a sphere (WebGPU filters
#: across the edges of a cube's faces and GL does not, so the pixels along each seam differ), and a picture of stripes minified to a
#: few pixels (the two rasterisers choose a different mip level at the edges of a stripe).  The pixels that may differ by more than
#: MAX_DIFFERENCE, and the mean allowed.
CUBE_SEAMS = {'a generated cube map on a sphere': (450, 2.0), 'a generated cube map on a lit sphere': (300, 0.5),
              'a minified rendered texture': (500, 1.5), 'a generated environment of a metal': (400, 0.5),
              'a generated cube read from far away': (200, 1.5), 'weighted veils in a generated cube': (600, 1.5),
              'veils in a generated cube blended in order': (600, 1.5), 'shadows in a generated cube': (200, 1.0),
              'billboards in a generated cube in a layer set': (48, 0.2)}
#: Scenes whose polygons are drawn as edges.  GL rasterises a line by the diamond-exit rule and Vulkan as a
#: one pixel wide rectangle, which lights the pixels of a diagonal line differently, so the edges are
#: compared as coverage: each lit pixel has a lit pixel of the other picture within one pixel, the counts of lit
#: pixels differ by at most 12%, and the mean brightness of the lit pixels by at most 10%.
WIRE_SCENES = {name for name in scenes.WIRE_SCENES if not name.startswith('points')}


class _Errors(logging.Handler):
    """The engine's ERROR records during a render."""

    def __init__(self):
        super().__init__(logging.ERROR)
        self.messages = []

    def emit(self, record):
        self.messages.append('%s: %s' % (record.name, record.getMessage()[:400]))


def render(api, children, size=scenes.SIZE, base=None, software=False, **definition):
    """The frame after three, and after the frames more that the pass has shapes to prepare for (the levels of a LOD node are each drawn once first), as ints, and the errors the engine logged drawing them.

    ``software`` draws on a CPU rasteriser (``scene_context``'s), which every picture a parity test compares is made on."""
    errors = _Errors()
    root = logging.getLogger('OpenGLContext')
    root.addHandler(errors)
    definition = {'ibl': 'off', 'shadowCascades': 2, **definition}
    try:
        with scene_context(children, size=size, api=api, base=base, software=software, **definition) as context:
            image = None
            for _ in range(3):
                image = drawn_image(context)
            while context.shapesPreparing():
                image = drawn_image(context)
    finally:
        root.removeHandler(errors)
    return image.astype(int), errors.messages


@pytest.fixture(autouse=True)
def no_environment_is_left_registered():
    """An HDRBackground registers its panorama as the image-based light's environment for the process."""
    from OpenGLContext.passes import ibl

    yield
    ibl.set_equirect_env(None)


@pytest.fixture(autouse=True)
def both_apis_are_available():
    for api in ('gl', 'webgpu'):
        reason = api_unavailable(api, software=True)
        if reason:
            pytest.skip(reason)


CASES = {**scenes.SCENES, **scenes.EXTRA_SCENES, **zone_scenes.SCENES, **mirror_scenes.SCENES, **water_scenes.SCENES, **lod_scenes.SCENES}
scenes.DEFINITIONS.update(zone_scenes.DEFINITIONS)
scenes.DEFINITIONS.update(mirror_scenes.DEFINITIONS)
scenes.DEFINITIONS.update(water_scenes.DEFINITIONS)
scenes.DEFINITIONS.update(lod_scenes.DEFINITIONS)


def where_drawn(name):
    """The size and the context case ``name`` is drawn in, and its definition's fields."""
    made = scenes.CONTEXTS.get(name)
    return {'size': scenes.SIZES.get(name, scenes.SIZE), 'base': made() if made is not None else None,
            **scenes.DEFINITIONS.get(name, {})}


@functools.lru_cache(maxsize=None)
def _desktop(name):
    image, errors = render('gl', CASES[name](), software=True, **where_drawn(name))
    return image.astype(np.uint8), tuple(errors)


def desktop_picture(name):
    """Case ``name`` drawn on desktop GL's CPU rasteriser, as ints, and the errors drawing it logged.

    Drawn once a process: the WebGPU cases here and the Vulkan cases of ``test_vulkan_parity`` compare with the same picture, and
    :func:`by_case` puts a case's tests of both in one worker of a ``--dist loadgroup`` run.
    """
    image, errors = _desktop(name)
    return image.astype(int), list(errors)


def by_case(names):
    """``names`` as parameters, each in the xdist group of its case."""
    return [pytest.param(name, marks=pytest.mark.xdist_group('parity: %s' % name)) for name in names]


@pytest.mark.parametrize('name', by_case(sorted(CASES)))
def test_the_picture_matches_desktop_gl(name):
    desktop, desktop_errors = desktop_picture(name)
    webgpu, webgpu_errors = render('webgpu', CASES[name](), software=True, **where_drawn(name))
    assert not desktop_errors, 'the desktop render logged errors: %s' % (desktop_errors,)
    assert not webgpu_errors, 'the WebGPU render logged errors: %s' % (webgpu_errors,)
    assert_the_pictures_match(name, desktop, webgpu)


def near(lit):
    """``lit`` and the pixels next to it."""
    found = lit.copy()
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            found |= np.roll(np.roll(lit, dy, axis=0), dx, axis=1)
    return found


def assert_the_wires_match(name, desktop, webgpu):
    gl_lit, wg_lit = desktop.sum(axis=2) > 0, webgpu.sum(axis=2) > 0
    stray = int((wg_lit & ~near(gl_lit)).sum() + (gl_lit & ~near(wg_lit)).sum())
    assert stray <= 0.01 * gl_lit.sum(), '%s: %d lit pixels have none of the other picture beside them' % (name, stray)
    assert abs(int(wg_lit.sum()) - int(gl_lit.sum())) <= 0.12 * gl_lit.sum(), (
        '%s: %d lit pixels on WebGPU, %d on GL' % (name, wg_lit.sum(), gl_lit.sum()))
    gl_mean, wg_mean = desktop[gl_lit].mean(), webgpu[wg_lit].mean()
    assert abs(gl_mean - wg_mean) <= 0.1 * gl_mean, '%s: mean brightness %.1f on WebGPU, %.1f on GL' % (name, wg_mean, gl_mean)


def assert_the_pictures_match(name, desktop, webgpu):
    assert desktop.any(), 'the desktop picture is empty'
    assert webgpu.any(), 'the WebGPU picture is empty: the scene draws nothing on WebGPU'
    if name in WIRE_SCENES:
        return assert_the_wires_match(name, desktop, webgpu)
    difference = np.abs(desktop - webgpu).max(axis=2)
    if name in RESAMPLED:
        largest, mean = RESAMPLED[name]
        assert difference.max() <= largest, '%s: the largest channel difference is %d' % (name, difference.max())
        assert float(difference.mean()) <= mean
        return
    if name in water_scenes.SCENES:
        largest, pixels = WATER_SHADOW_EDGES.get(name, (WATER['largest'], WATER['pixels']))
        assert difference.max() <= largest, '%s: the largest channel difference is %d' % (name, difference.max())
        assert int((difference > MAX_DIFFERENCE).sum()) <= pixels, '%s: %d pixels differ' % (name, (difference > MAX_DIFFERENCE).sum())
        assert float(difference.mean()) <= WATER['mean']
        return
    if name in CUBE_SEAMS:
        pixels, mean = CUBE_SEAMS[name]
        assert int((difference > MAX_DIFFERENCE).sum()) <= pixels, '%s: %d pixels differ' % (name, (difference > MAX_DIFFERENCE).sum())
        assert float(difference.mean()) <= mean
        return
    edges = {**HARD_ZONE_EDGES, **MIRROR_EDGES, **SHADOW_EDGES}
    if name in edges or name in HIDDEN_NODE:
        allowed, largest = (edges[name], MAX_DIFFERENCE) if name in edges else (HIDDEN_NODE[name][0], HIDDEN_NODE[name][1])
        assert int((difference > largest).sum()) <= allowed, '%s: %d pixels differ by more than %d' % (name, (difference > largest).sum(), largest)
        assert float(difference.mean()) <= MAX_MEAN * 2
        return
    if name in LINE_END_PIXELS:
        assert int((difference > MAX_DIFFERENCE).sum()) <= LINE_END_PIXELS[name], (
            '%s: %d pixels differ by more than %d' % (name, (difference > MAX_DIFFERENCE).sum(), MAX_DIFFERENCE))
        assert float(difference.mean()) <= MAX_MEAN
        return
    assert difference.max() <= MAX_DIFFERENCE, (
        '%s: the largest channel difference is %d' % (name, difference.max()))
    assert float((difference > 1).mean()) <= MAX_SHARE_OVER_ONE
    if name in ROUNDED_MEAN:
        assert difference.max() <= 1, '%s: the rounding differs by 1 and no more' % name
    assert float(difference.mean()) <= ROUNDED_MEAN.get(name, MIP_ROUNDED.get(name, MAX_MEAN))


def test_a_face_set_lights_the_scene_as_it_does_on_desktop_gl(tmp_path, monkeypatch):
    """``OPENGLCONTEXT_ENV_CUBEMAP`` names six faces, which both APIs read as the probe's environment."""
    from PIL import Image

    ramp = np.linspace(30, 250, 128, dtype=np.uint8)
    for index, suffix in enumerate(('RT', 'LF', 'UP', 'DN', 'FR', 'BK')):
        pixels = np.zeros((128, 128, 3), np.uint8)
        pixels[..., 0] = ramp[None, :] if index % 2 == 0 else ramp[::-1][None, :]
        pixels[..., 1] = ramp[:, None]
        pixels[..., 2] = 40 + 35 * index
        Image.fromarray(pixels).save(str(tmp_path / ('sky_%s.png' % suffix)))
    monkeypatch.setenv('OPENGLCONTEXT_ENV_CUBEMAP', str(tmp_path / 'sky_'))
    name = 'probe of the studio and a sun'
    desktop, desktop_errors = render('gl', scenes.SCENES[name](), ibl='full', software=True)
    webgpu, webgpu_errors = render('webgpu', scenes.SCENES[name](), ibl='full', software=True)
    assert not desktop_errors and not webgpu_errors
    assert_the_pictures_match(name, desktop, webgpu)
    monkeypatch.delenv('OPENGLCONTEXT_ENV_CUBEMAP')
    plain, _ = render('webgpu', scenes.SCENES[name](), ibl='full', software=True)
    assert np.abs(plain - webgpu).max() > 20, 'the face set changed what the probe lights'
