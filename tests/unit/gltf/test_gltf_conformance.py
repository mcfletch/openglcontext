"""Full glTF sample-model conformance regression.

Every scene in the shared roster (:mod:`OpenGLContext.loaders.gltf_demos`) is
rendered through the deterministic capture path and diffed against our blessed
baseline (the sibling ``reference-images/gltf_baseline`` repo), reusing the exact
machinery of ``oglc-gltf-regression`` -- :func:`render_view` / :func:`compare` /
:func:`is_regression` -- and the same :class:`ComparisonResult` pixel gate as the
rest of the visual suite (:mod:`OpenGLContext.testing.framebuffer_comparison`).

This closes the loop the hand-verified conformance work left open: the ~120
Khronos samples were brought to reference parity by eye, but nothing stored a
baseline, so a later shader/loader change could regress one silently. Now each
sample is a test.

Two levels:

* :func:`test_view_has_baseline_or_is_waived` -- fast, no GL. Every non-waived view
  must have a committed baseline. Guards against adding a roster scene without a
  baseline, and is the red/green anchor while baselines are being blessed.
* :func:`test_view_matches_baseline` -- the actual regression gate (``slow`` +
  ``visual``): render the view and fail if it diverges from its baseline beyond
  tolerance. Skips cleanly when there is no display or the model can't be fetched.
  The baselines are drawn on a GPU, so on a CPU rasteriser the view is rendered
  and the comparison skipped.
* :func:`test_view_matches_baseline_on_vulkan` -- the same gate for the view drawn
  on Vulkan, against the Vulkan baseline in the ``vulkan`` folder beside desktop
  GL's (``oglc-gltf-regression --api vulkan --bless``).
* :func:`test_ray_traced_view_matches_baseline` -- the same gate for the
  ray-traced view of each scene that asks for one (``SceneSpec.rays``), drawn on
  Vulkan with traced shadows, reflections and bounce light, against the
  ``vulkan_rays`` folder (``oglc-gltf-regression --rays --bless``).

``gltfconformance.waiver`` names the views not yet drawn to reference parity. Each is drawn and
compared under a strict ``xfail``: one that matches its baseline fails the run, so that its waiver
is removed. To (re)establish baselines after reviewing renders
against the upstream Khronos references::

    oglc-gltf-regression --bless
"""
import json
import os

import pytest


from OpenGLContext.bin import gltf_regression as R
from OpenGLContext.testing import gltfconformance as standing
from OpenGLContext.testing import glcontext
from OpenGLContext.testing import renderregression as RR
from OpenGLContext.loaders import gltf_demos
from OpenGLContext.loaders.gltf import fastdecode
from OpenGLContext.testing.display import display_available
from OpenGLContext.testing.plugin import skip_without_gpu


def _tolerance_for(spec, camera, api=None):
    """How much of this view's frame may differ from its baseline, drawn with ``api`` (None for the viewer's own, desktop GL)."""
    return standing.tolerance_for(spec.name, api, spec.slug(camera))


_BASELINE_ROOT = R.default_baseline_root()
_BASELINE_IS_FROM_A_GPU = 'the view drew, and its baseline was drawn on a GPU'
_HAS_DISPLAY = display_available()
_TOO_HEAVY_FOR_A_CPU = 'the scene is from the research pack, whose scenes take a CPU rasteriser minutes a frame'


def _skip_a_scene_too_heavy_for_a_cpu(spec, api='gl'):
    """Skip before the render where the device that draws ``api`` is a CPU rasteriser and the scene is a research scene.

    The result of such a render is skipped afterwards in any case, since the
    baseline is a GPU's; the render itself exceeds the test timeout.
    """
    if spec.pack == gltf_demos.RESEARCH_PACK:
        skip_without_gpu(_TOO_HEAVY_FOR_A_CPU, api)

# The baselines live in a sibling repository rather than in this one, so a
# checkout that does not have it has nothing at all to compare against. That is
# one missing repository, not three hundred missing baselines, and three hundred
# assertion failures name neither the repository nor the way to point at a copy
# of it -- so say it once, here, and leave the per-view gate below to mean what
# it says: this roster view has no baseline yet.
if not os.path.isdir(_BASELINE_ROOT):
    pytest.skip(
        'no glTF baselines at %s -- check out the reference-images repository '
        'beside this one, or set OPENGLCONTEXT_GLTF_BASELINE to a copy of it'
        % (_BASELINE_ROOT,),
        allow_module_level=True)

# (spec, camera) per rendered view -- a scene with baked cameras contributes one
# view per camera; an auto-framed scene contributes a single (spec, None).
_VIEWS = [(spec, camera)
          for spec in gltf_demos.iter_scenes()
          for camera in spec.camera_ids()]
_IDS = [spec.slug(camera) for spec, camera in _VIEWS]

# The views of the scenes drawn ray traced as well.
_RAY_VIEWS = [(spec, camera) for spec, camera in _VIEWS if spec.rays]
_RAY_IDS = [spec.slug(camera) for spec, camera in _RAY_VIEWS]

def _rendered_view(spec, camera, marks=(), api=None, rays=False):
    """The parameters of a test that renders this view with ``api`` (None for desktop GL), ray traced with ``rays``.

    A research scene takes gigabytes of GPU memory, so its renders share one ``xdist_group`` and a run over
    several workers draws one of them at a time.
    """
    marks = list(marks)
    if spec.pack == gltf_demos.RESEARCH_PACK:
        marks.append(pytest.mark.xdist_group('research-render'))
    waived = standing.waiver(spec.name, api, rays)
    if waived:
        marks.append(pytest.mark.xfail(reason='waived: %s' % waived, raises=AssertionError, strict=True))
    return pytest.param(spec, camera, id=spec.slug(camera), marks=marks)


#: The views drawn on desktop GL. One lit by a probe grid over the scene waits for the grid's light to settle, which
#: its render is given longer for than the suite gives a test.
_GL_VIEWS = [_rendered_view(spec, camera,
                            [pytest.mark.timeout(R.PROBE_GRID_TIMEOUT + 60)] if spec.probe_grid else [])
             for spec, camera in _VIEWS]
_VULKAN_VIEWS = [_rendered_view(spec, camera, api='vulkan') for spec, camera in _VIEWS]
_TRACED_VIEWS = [_rendered_view(spec, camera, api='vulkan', rays=True) for spec, camera in _RAY_VIEWS]


def _baseline_path(spec, camera, api=None, rays=False):
    """The baseline of this view drawn with ``api``: desktop GL's (None), Vulkan's in its own folder,
    or the ray-traced view's in its own"""
    return os.path.join(R.baseline_root_for(_BASELINE_ROOT, api, rays), spec.slug(camera) + '.png')


def _recorded(spec, camera, api=None, rays=False):
    """What the sidecar says this baseline was rendered with, or ``{}``.

    ``oglc-gltf-regression --bless`` writes one JSON file beside each image
    holding the parameters of the render and the driver that made it.
    """
    path = os.path.splitext(_baseline_path(spec, camera, api, rays))[0] + '.json'
    if not os.path.exists(path):
        return {}
    with open(path, encoding='utf-8') as handle:
        return json.load(handle)


def stale_reason(spec, recorded):
    """Why this baseline is not a picture of this view, or ``None``.

    A baseline is a picture of one scene under one set of parameters.  Change
    the parameters -- pin an animation to a different second, move the camera,
    reframe -- and the committed image is a picture of a view that no longer
    exists, so the comparison against it is not a regression gate but a
    guaranteed failure whose message says only that pixels differ.

    Reading the parameters back out of the sidecar turns that into what it is:
    a baseline that needs re-blessing, named as such, and caught without
    rendering anything.
    """
    problems = []
    if recorded.get('anim_time') != spec.anim_time:
        problems.append('the animation was pinned at %r and the roster now asks '
                        'for %r' % (recorded.get('anim_time'), spec.anim_time))
    framing = recorded.get('framing') or {}
    # A scene with an explicit eye/look_at is framed by those instead, and the
    # sidecar records them under their own keys.
    if spec.eye is None or spec.look_at is None:
        for key, wanted in (('yaw', spec.yaw), ('elevation', spec.elevation),
                            ('tilt', spec.tilt), ('margin', spec.margin)):
            if key in framing and float(framing[key]) != float(wanted):
                problems.append('%s was %r and the roster now asks for %r'
                                % (key, framing[key], wanted))
    size = tuple(recorded.get('size') or ())
    if size and size != tuple(R.DEFAULT_SIZE):
        problems.append('it was rendered at %dx%d and the suite renders at %dx%d'
                        % (size + tuple(R.DEFAULT_SIZE)))
    return '; '.join(problems) or None


@pytest.mark.parametrize('views,api,rays', [(_GL_VIEWS, None, False), (_VULKAN_VIEWS, 'vulkan', False), (_TRACED_VIEWS, 'vulkan', True)],
                         ids=['gl', 'vulkan', 'rays'])
def test_a_waived_view_that_passes_fails_its_waiver(views, api, rays):
    """A waived view is drawn and compared under a strict ``xfail``, so one that matches its baseline is reported.

    The waiver expects the comparison's ``AssertionError`` alone: a view that draws nothing still fails.
    """
    for view in views:
        marks = [mark.kwargs for mark in view.marks if mark.name == 'xfail']
        if standing.waiver(view.values[0].name, api, rays):
            assert [(mark['strict'], mark['raises']) for mark in marks] == [(True, AssertionError)], view.id
        else:
            assert not marks, view.id


@pytest.mark.parametrize("spec,camera", _VIEWS, ids=_IDS)
def test_view_has_baseline_or_is_waived(spec, camera):
    """Every roster view is either baselined or explicitly waived (no GL needed)."""
    if standing.waiver(spec.name):
        return
    baseline = _baseline_path(spec, camera)
    assert os.path.exists(baseline), (
        "no baseline for %s -- render it, review against the Khronos reference, "
        "then: oglc-gltf-regression --bless --only %s" % (spec.slug(camera), spec.name))


@pytest.mark.parametrize("spec,camera", _VIEWS, ids=_IDS)
def test_baseline_was_rendered_for_this_view(spec, camera):
    """The committed image is of the view the roster now describes (no GL needed).

    The companion to the test above, and the same kind of anchor: that one
    catches a view with no baseline, this one catches a baseline whose view has
    moved out from under it.
    """
    _assert_the_baseline_is_of_this_view(spec, camera, None)


@pytest.mark.parametrize("spec,camera", _VIEWS, ids=_IDS)
def test_vulkan_baseline_was_rendered_for_this_view(spec, camera):
    """The committed Vulkan image is of the view the roster now describes, and was drawn on Vulkan (no GL needed)."""
    _assert_the_baseline_is_of_this_view(spec, camera, 'vulkan')


@pytest.mark.parametrize("spec,camera", _RAY_VIEWS, ids=_RAY_IDS)
def test_ray_traced_view_has_baseline_or_is_waived(spec, camera):
    """Every ray-traced view is either baselined or waived on every API (no GL needed)."""
    if standing.waiver(spec.name, 'vulkan', rays=True):
        return
    assert os.path.exists(_baseline_path(spec, camera, 'vulkan', rays=True)), (
        "no ray-traced baseline for %s -- draw it (oglc-gltf-regression --rays --only %s), review it, "
        "then: oglc-gltf-regression --rays --bless %s" % (spec.slug(camera), spec.name, spec.name))


@pytest.mark.parametrize("spec,camera", _RAY_VIEWS, ids=_RAY_IDS)
def test_ray_traced_baseline_was_rendered_for_this_view(spec, camera):
    """The committed ray-traced image is of the view the roster now describes, drawn ray traced on Vulkan."""
    _assert_the_baseline_is_of_this_view(spec, camera, 'vulkan', rays=True)


def _assert_the_baseline_is_of_this_view(spec, camera, api, rays=False):
    recorded = _recorded(spec, camera, api, rays)
    if not recorded:
        pytest.skip('no sidecar beside this baseline to read')
    reason = stale_reason(spec, recorded)
    if api is not None and recorded.get('api', 'gl') != api:
        reason = '; '.join(filter(None, (reason, 'it was drawn on %s' % recorded.get('api', 'gl'))))
    if bool(recorded.get('rays', False)) != rays:
        reason = '; '.join(filter(None, (reason, 'it was %sray traced' % ('' if recorded.get('rays') else 'not '))))
    flag = ' --rays' if rays else ' --api %s' % api if api else ''
    assert reason is None, (
        "the %s baseline%s is of a different view: %s. Re-render it with oglc-gltf-regression%s --only %s, "
        "review it, then: oglc-gltf-regression%s --bless %s"
        % (spec.slug(camera), ' on %s' % api if api else '', reason, flag, spec.name, flag, spec.name))


_SCENES = list(gltf_demos.iter_scenes())


@pytest.mark.slow
@pytest.mark.parametrize("spec", _SCENES, ids=[spec.name for spec in _SCENES])
def test_an_animated_scene_pins_its_time(spec):
    """A scene whose model animates is captured at a time the roster names.

    Unpinned, the capture shows the pose the animation had reached when the
    settle ended, which is later on a busy machine than on an idle one.
    """
    path = R.resolve_model(spec, gltf_demos.find_parthenon())
    if path is None:
        pytest.skip("model unavailable (offline / download failed)")
    with open(path, 'rb') as handle:
        data = handle.read()
    document = (fastdecode.load_glb(data) if data[:4] == b'glTF'
                else fastdecode.decode_gltf(data))
    if document.animations:
        assert spec.anim_time is not None, (
            "%s animates and its roster entry pins no anim_time" % spec.name)


@pytest.mark.slow
@pytest.mark.visual
@pytest.mark.skipif(not _HAS_DISPLAY, reason="no display available for GL rendering")
def test_a_view_is_given_longer_than_its_render(request):
    """A view's test outlasts the render it waits for, so a slow render fails that view with its reason
    instead of the suite's watchdog ending the process the view runs in."""
    suite = float(request.config.getini('timeout') or 0)
    short = []
    for view in _GL_VIEWS:
        spec = view.values[0]
        render = R.PROBE_GRID_TIMEOUT if spec.probe_grid else R.RENDER_TIMEOUT
        marked = [mark.args[0] for mark in view.marks if mark.name == 'timeout']
        if (marked[0] if marked else suite) <= render:
            short.append(view.id)
    assert not short, short


def _viewer_backend():
    """The window system the viewer draws a desktop GL view with: the offscreen one where the suite runs with no window
    (``OPENGLCONTEXT_TEST_WINDOWING=offscreen``), GLFW otherwise"""
    return glcontext.offscreen_backend() if glcontext.windowing() == 'offscreen' else 'glfw'


@pytest.mark.parametrize('views', [_GL_VIEWS, _VULKAN_VIEWS, _TRACED_VIEWS], ids=['gl', 'vulkan', 'rays'])
def test_research_views_are_rendered_one_at_a_time(views):
    """The research scenes' renders share one ``xdist_group``, so a run over several workers has one of them on the GPU."""
    groups = {view.id: [mark.args[0] for mark in view.marks if mark.name == 'xdist_group'] for view in views}
    research = {spec.slug(camera) for spec, camera in _VIEWS if spec.pack == gltf_demos.RESEARCH_PACK}
    for name, group in groups.items():
        assert group == (['research-render'] if name in research else []), name


@pytest.mark.parametrize("spec,camera", _GL_VIEWS)
def test_view_matches_baseline(spec, camera, tmp_path):
    """Render each view and fail if it diverges from its blessed baseline."""
    waived = standing.waiver(spec.name)
    slug = spec.slug(camera)
    baseline = _baseline_path(spec, camera)
    if not os.path.exists(baseline) and not waived:
        pytest.fail("no baseline for %s -- bless it first "
                    "(oglc-gltf-regression --bless --only %s)" % (slug, spec.name))
    # Before rendering rather than after: comparing a frame against a baseline
    # of another view can only fail, and two minutes of rendering buys a
    # pixel count in place of the reason.
    reason = stale_reason(spec, _recorded(spec, camera))
    if reason is not None:
        pytest.fail("the %s baseline is of a different view: %s. Re-bless it "
                    "(oglc-gltf-regression --bless --only %s)"
                    % (slug, reason, spec.name))

    # Load in the same context as an end user: a Khronos sample over its http(s)
    # URL through the resolver, not as a trusted local file.
    url, _is_url = R.resolve_model_url(spec, gltf_demos.find_parthenon())
    if url is None:
        pytest.skip("model unavailable (offline / download failed)")
    _skip_a_scene_too_heavy_for_a_cpu(spec)

    out = str(tmp_path / (slug + '.png'))
    diff = str(tmp_path / (slug + '_diff.png'))
    rendered, stats = R.render_view(spec, camera, url, out, R.DEFAULT_SIZE,
                                    R.DEFAULT_FRAMES, R.DEFAULT_DELAY, backend=_viewer_backend())
    if not rendered:
        pytest.fail("%s drew no frame: %s" % (slug, stats.get('error')))
    skip_without_gpu(_BASELINE_IS_FROM_A_GPU)

    if not os.path.exists(baseline):
        pytest.xfail('drawn; waived and left without a baseline: %s' % waived)
    result, stats = RR.compare(baseline, out, diff, RR.DIFF_THRESHOLD)
    assert not RR.is_regression(result, _tolerance_for(spec, camera)), (
        "%s regressed vs baseline: %s" % (slug, result))


@pytest.mark.slow
@pytest.mark.visual
@pytest.mark.parametrize("spec,camera", _VULKAN_VIEWS)
def test_view_matches_baseline_on_vulkan(spec, camera, tmp_path):
    """Render each view on Vulkan and fail if it diverges from the baseline blessed on Vulkan.

    Vulkan draws with passes and shaders of its own, so its picture of a view is compared with
    its own baseline, under the same tolerance as desktop GL's. Whether that picture shows what
    desktop GL's does, which is checked against Khronos' own pictures, is reviewed when the
    Vulkan baseline is blessed: ``oglc-gltf-regression --api vulkan`` shows desktop GL's
    baseline beside each render with the difference, and never fails on it.
    """
    from OpenGLContext.testing.glcontext import vulkan_unavailable

    reason = vulkan_unavailable()
    if reason:
        pytest.skip(reason)
    waived = standing.waiver(spec.name, 'vulkan')
    slug = spec.slug(camera)
    baseline = _baseline_path(spec, camera, 'vulkan')
    if not os.path.exists(baseline) and not waived:
        pytest.fail("no Vulkan baseline for %s -- draw it (oglc-gltf-regression --api vulkan --only %s), review it "
                    "beside desktop GL's in the report, then: oglc-gltf-regression --api vulkan --bless %s"
                    % (slug, spec.name, spec.name))
    reason = stale_reason(spec, _recorded(spec, camera, 'vulkan'))
    if reason is not None:
        pytest.fail("the Vulkan %s baseline is of a different view: %s. Re-bless it "
                    "(oglc-gltf-regression --api vulkan --bless %s)" % (slug, reason, spec.name))
    url, _is_url = R.resolve_model_url(spec, gltf_demos.find_parthenon())
    if url is None:
        pytest.skip("model unavailable (offline / download failed)")
    _skip_a_scene_too_heavy_for_a_cpu(spec, 'vulkan')

    out = str(tmp_path / (slug + '.png'))
    diff = str(tmp_path / (slug + '_diff.png'))
    rendered, stats = R.render_view(spec, camera, url, out, R.DEFAULT_SIZE, R.DEFAULT_FRAMES, R.DEFAULT_DELAY, 'vulkan', 'vulkan')
    if not rendered:
        pytest.fail("%s drew no frame on Vulkan: %s" % (slug, stats.get('error')))
    skip_without_gpu(_BASELINE_IS_FROM_A_GPU, 'vulkan')

    if not os.path.exists(baseline):
        pytest.xfail('drawn; waived and left without a baseline: %s' % waived)
    result, stats = RR.compare(baseline, out, diff, RR.DIFF_THRESHOLD)
    assert not RR.is_regression(result, _tolerance_for(spec, camera, 'vulkan')), (
        "%s on Vulkan regressed vs its Vulkan baseline: %s" % (slug, result))


@pytest.mark.slow
@pytest.mark.visual
@pytest.mark.parametrize("spec,camera", _TRACED_VIEWS)
def test_ray_traced_view_matches_baseline(spec, camera, tmp_path):
    """Draw each ray-traced view and fail if it diverges from the baseline blessed for it.

    The view is the raster pass on Vulkan with ``R.RAY_OPTIONS``: traced shadows,
    reflections and bounce light, and glowing surfaces made into lights. Whether it
    shows what the scene's published picture does is reviewed when it is blessed:
    ``oglc-gltf-regression --rays`` puts that picture beside each render.
    """
    from OpenGLContext.testing.glcontext import vulkan_unavailable

    reason = vulkan_unavailable(ray_tracing=True)
    if reason:
        pytest.skip(reason)
    waived = standing.waiver(spec.name, 'vulkan', rays=True)
    slug = spec.slug(camera)
    baseline = _baseline_path(spec, camera, 'vulkan', rays=True)
    if not os.path.exists(baseline) and not waived:
        pytest.fail("no ray-traced baseline for %s -- draw it (oglc-gltf-regression --rays --only %s), review it, "
                    "then: oglc-gltf-regression --rays --bless %s" % (slug, spec.name, spec.name))
    reason = stale_reason(spec, _recorded(spec, camera, 'vulkan', rays=True))
    if reason is not None:
        pytest.fail("the ray-traced %s baseline is of a different view: %s. Re-bless it "
                    "(oglc-gltf-regression --rays --bless %s)" % (slug, reason, spec.name))
    url, _is_url = R.resolve_model_url(spec, gltf_demos.find_parthenon())
    if url is None:
        pytest.skip("model unavailable (offline / download failed)")
    skip_without_gpu(_BASELINE_IS_FROM_A_GPU, 'vulkan')

    out = str(tmp_path / (slug + '.png'))
    diff = str(tmp_path / (slug + '_diff.png'))
    rendered, stats = R.render_view(spec, camera, url, out, R.DEFAULT_SIZE, R.DEFAULT_FRAMES, R.DEFAULT_DELAY,
                                    'vulkan', 'vulkan', rays=True)
    if not rendered:
        pytest.fail("%s drew no ray-traced frame: %s" % (slug, stats.get('error')))

    if not os.path.exists(baseline):
        pytest.xfail('drawn; waived and left without a baseline: %s' % waived)
    result, stats = RR.compare(baseline, out, diff, RR.DIFF_THRESHOLD)
    assert not RR.is_regression(result, _tolerance_for(spec, camera, 'vulkan')), (
        "%s ray traced regressed vs its baseline: %s" % (slug, result))
