"""Reading a rendering feature's setting from the context that is rendering.

Every switchable feature -- shadows, bloom, image-based lighting, transmission,
instancing, level of detail -- is a **field on the**
:class:`~OpenGLContext.contextdefinition.ContextDefinition`, whose default comes
from the matching environment variable.  That means one source of truth: a shell
variable pins a feature for a script or a CI run, while a settings screen can
show it, change it and have the change take effect on the next frame.

A render pass asks through here rather than reading the environment itself,
because a pass knows its context and the context knows its definition::

    if renderoptions.flag(self, 'shadows', True):
        ...

Anything with no definition behind it -- a bare pass in a unit test -- gets the
default, so nothing has to construct a context to render.

Three-valued settings use ``'auto'``, which means "the engine decides": IBL and
transmission both degrade themselves on a software rasteriser, and a screen that
forced a choice would take that away.

This module is also where the engine reads the process environment at all
(:func:`env_flag`, :func:`env_number`, :func:`env_choice`, :func:`env_text`,
their ``_once`` forms, and :func:`environment`), and where a program writes a
variable it pins before opening a context (:func:`set_env`,
:func:`default_env`), so a write reaches a setting already read once.
"""

from __future__ import annotations

import logging
import os
import contextlib
from collections.abc import Callable, Iterator, Mapping, Sequence
from types import MappingProxyType
from typing import Any, Optional

from vrml import field, protofunctions

log = logging.getLogger(__name__)

__all__ = ['hidden_window', 'fullscreen_window',
           'definition', 'flag', 'choice', 'number', 'option_flag', 'option_choice', 'option_number', 'option_default',
           'LIGHTING_OPTIONS', 'was_set', 'env_flag', 'env_choice',
           'env_number', 'env_text', 'env_flag_once', 'env_number_once',
           'env_choice_once', 'env_once', 'env_text_once', 'reset_env_cache', 'set_env',
           'default_env', 'scoped_env', 'environment', 'rendering_settings',
           'clean_environment', 'is_render_configuration', 'CHOICES', 'LABELS',
           'CONFIGURATION_PREFIXES', 'ENVIRONMENT', 'INHERITED', 'PRESENTATION',
           'is_rendering_setting']

#: What marks a variable as saying *which kind of render a program gets*, as
#: against which machine it is running on.  ``OPENGLCONTEXT_`` is this module's
#: own; ``PYOPENGL_`` covers the platform module, the dispatcher and error
#: checking, each of which changes what a context is and what a call through it
#: does.
#:
#: A prefix rather than a list, because the thing a list does is fall behind: the deny-list that
#: ``tests/test_all_scripts.py`` kept had no ``PYOPENGL_PLATFORM`` in it, and
#: that one absence handed every script the suite launched a platform module
#: that does not exist on the machine it ran on.
#:
#: :mod:`OpenGLContext.testing.gl_env` asks this rather than keeping a second
#: answer, so the engine and its test suite cannot disagree about what a child
#: process may inherit.
CONFIGURATION_PREFIXES: tuple[str, ...] = ('OPENGLCONTEXT_', 'PYOPENGL_')


#: The engine's variables that say where this machine keeps what it compiled
#: (:mod:`OpenGLContext.backends.common.programbinaries`). They change nothing a
#: program draws, so they are the machine's, as the drivers' own cache variables are.
MACHINE: tuple[str, ...] = ('OPENGLCONTEXT_PROGRAM_CACHE',)


def is_render_configuration(name: str) -> bool:
    """Whether ``name`` says what kind of render a program gets.

    As against what machine it is running on, which every child needs all of.
    """
    return name.startswith(CONFIGURATION_PREFIXES) and name not in MACHINE

#: The ``OPENGLCONTEXT_`` variables a child process **keeps** when it draws a
#: picture to compare (:func:`clean_environment`).  Each changes what is logged,
#: collected or checked, or says where this machine keeps a file, and none
#: changes what a frame holds.  Every other ``OPENGLCONTEXT_`` variable is a
#: rendering setting (:func:`is_rendering_setting`), so a new one is dropped
#: without being listed anywhere.
INHERITED: tuple[str, ...] = (
    # Sound.
    'OPENGLCONTEXT_AUDIO', 'OPENGLCONTEXT_AUDIO_VOLUME', 'OPENGLCONTEXT_AUDIO_MICROPHONE',
    # Whether a physics handler's exception is raised from the frame or only logged.
    'OPENGLCONTEXT_PHYSICS_HANDLER_ERRORS',
    # Which physics engine a whole run is made on: a suite run on one engine makes
    # its captures on that engine.  A capture that needs one pins it.
    'OPENGLCONTEXT_PHYSICS_ENGINE',
    # Diagnostics: when a log line is written and what counts as a stall.
    'OPENGLCONTEXT_DEBUG_WHEEL', 'OPENGLCONTEXT_STALL_MS', 'OPENGLCONTEXT_TRACE_STALLS',
    'OPENGLCONTEXT_STALL_TRACE', 'OPENGLCONTEXT_DEBUG_TARGETS',
    # Which tests are collected, how a test is given a context, whether a pytest run
    # refuses desktop GL imports and whether a process releases its contexts on exit.
    'OPENGLCONTEXT_PERFORMANCE_TESTS', 'OPENGLCONTEXT_TEST_WINDOWING',
    'OPENGLCONTEXT_FORBID_DESKTOP_GL', 'OPENGLCONTEXT_GLFW_TEARDOWN',
    # Whether the driver's vertex-stage culling is switched off (testing.drivercull).
    'OPENGLCONTEXT_NGG_CULLING',
    # When garbage is collected.
    'OPENGLCONTEXT_GC_BETWEEN_FRAMES',
    # What the Vulkan device audits and validates, where it places its buffers and
    # which driver workarounds it records: the same frames either way.
    'OPENGLCONTEXT_VULKAN_AUDIT', 'OPENGLCONTEXT_VULKAN_AUDIT_FILE',
    'OPENGLCONTEXT_VULKAN_VALIDATION', 'OPENGLCONTEXT_VULKAN_VALIDATION_FEATURES',
    'OPENGLCONTEXT_VULKAN_PLACEMENT', 'OPENGLCONTEXT_VULKAN_MEMORY', 'OPENGLCONTEXT_VULKAN_QUIRKS',
    # Where tools and data are: the same files whichever process reads them, and a
    # child without them would fail or go to the network.
    'OPENGLCONTEXT_SLANGC', 'OPENGLCONTEXT_NAGA', 'OPENGLCONTEXT_CONTENT', 'OPENGLCONTEXT_PARTHENON',
    *MACHINE,
)

#: Every environment variable the engine reads that changes what a frame looks like
#: or how it is produced, for a caller that wants the names.  A test holds it to
#: the names in the package.  :func:`clean_environment` goes by the prefix
#: (:func:`is_rendering_setting`), so it also drops a variable not listed here.
ENVIRONMENT: tuple[str, ...] = (
    'OPENGLCONTEXT_PROFILE', 'OPENGLCONTEXT_API', 'OPENGLCONTEXT_BACKEND', 'OPENGLCONTEXT_RENDERER',
    'OPENGLCONTEXT_LIGHTING',
    'OPENGLCONTEXT_VOLUMETRIC_FOG', 'OPENGLCONTEXT_FOG_HALO_LIGHTS',
    'OPENGLCONTEXT_QUALITY_LADDER', 'OPENGLCONTEXT_QUALITY_TARGET_MS', 'OPENGLCONTEXT_LIT_SHADING_RATE', 'OPENGLCONTEXT_LEVEL_DETAIL',
    'OPENGLCONTEXT_RAY_SHADOWS', 'OPENGLCONTEXT_RAY_MASK_LIGHTS', 'OPENGLCONTEXT_RAY_FIGURES', 'OPENGLCONTEXT_RAY_REFLECTIONS', 'OPENGLCONTEXT_RAY_REFLECTION_SHARE', 'OPENGLCONTEXT_RAY_OCCLUSION', 'OPENGLCONTEXT_RAY_OCCLUSION_SHARE', 'OPENGLCONTEXT_RAY_ALPHA', 'OPENGLCONTEXT_RAY_JOIN', 'OPENGLCONTEXT_RAY_WATER', 'OPENGLCONTEXT_WATER_REFLECTION_SHARE', 'OPENGLCONTEXT_WATER_REFLECTION_REACH', 'OPENGLCONTEXT_WATER_REFLECTION_RIPPLE', 'OPENGLCONTEXT_WATER_REFLECTION_SCALE', 'OPENGLCONTEXT_RAY_GI', 'OPENGLCONTEXT_RAY_GI_RANGE', 'OPENGLCONTEXT_RAY_GI_RAYS', 'OPENGLCONTEXT_RAY_GI_INTENSITY', 'OPENGLCONTEXT_RAY_GI_CELL', 'OPENGLCONTEXT_RAY_GI_REFERENCE', 'OPENGLCONTEXT_RAY_GI_FAR', 'OPENGLCONTEXT_EMISSIVE_LIGHTS', 'OPENGLCONTEXT_EMISSIVE_THRESHOLD', 'OPENGLCONTEXT_EMISSIVE_MERGE_DISTANCE', 'OPENGLCONTEXT_SAMPLE_LIGHTS_FROM', 'OPENGLCONTEXT_SAMPLE_LIGHTS_SHARE', 'OPENGLCONTEXT_SAMPLE_LIGHTS_NEAREST', 'OPENGLCONTEXT_WEATHER', 'OPENGLCONTEXT_SHADOWS', 'OPENGLCONTEXT_SHADOWS_SOFT',
    'OPENGLCONTEXT_SHADOW_CASCADES', 'OPENGLCONTEXT_SHADOW_DISTANCE',
    'OPENGLCONTEXT_SHADOW_FAR_INTERVAL', 'OPENGLCONTEXT_LAYERED_CUBE_SHADOWS', 'OPENGLCONTEXT_SHADOW_SOURCE_READS',
    'OPENGLCONTEXT_MAXIMUM_LIGHTS',
    'OPENGLCONTEXT_BLOOM', 'OPENGLCONTEXT_TONE_MAPPING', 'OPENGLCONTEXT_EXPOSURE',
    'OPENGLCONTEXT_COLOR_SPACE', 'OPENGLCONTEXT_SHADING', 'OPENGLCONTEXT_MULTISAMPLING',
    'OPENGLCONTEXT_PRIMITIVE_QUALITY', 'OPENGLCONTEXT_TEXTURE_QUALITY',
    'OPENGLCONTEXT_ORDER_INDEPENDENT_TRANSPARENCY',
    'OPENGLCONTEXT_IBL', 'OPENGLCONTEXT_IBL_INTENSITY',
    'OPENGLCONTEXT_IBL_STUDIO_FILL',
    'OPENGLCONTEXT_ENV_HDR', 'OPENGLCONTEXT_ENV_CUBEMAP',
    'OPENGLCONTEXT_TRANSMISSION', 'OPENGLCONTEXT_PLANAR_REFLECTIONS',
    'OPENGLCONTEXT_SHADER_FEATURES',
    'OPENGLCONTEXT_REFLECTION_VIEWS', 'OPENGLCONTEXT_REFLECTION_SEPARATE_VIEWS',
    'OPENGLCONTEXT_REFLECTION_BOUNCES',
    'OPENGLCONTEXT_REFLECTION_ATLAS', 'OPENGLCONTEXT_REFLECTION_MS', 'OPENGLCONTEXT_MIRROR_PROBES',
    'OPENGLCONTEXT_ZONE_CAPTURE_FACES',
    'OPENGLCONTEXT_INSTANCING',
    # The temporal and screen-space lighting pipeline: each changes what a frame holds, and a capture
    # comparing frames must not inherit one. See docs/lighting-pipeline.rst.
    'OPENGLCONTEXT_TAA', 'OPENGLCONTEXT_RENDER_SCALE', 'OPENGLCONTEXT_DYNAMIC_RESOLUTION', 'OPENGLCONTEXT_TEXTURE_LOD_BIAS',
    'OPENGLCONTEXT_VERTEX_LIGHTING', 'OPENGLCONTEXT_SHADOW_READS',
    'OPENGLCONTEXT_AO', 'OPENGLCONTEXT_AO_RADIUS', 'OPENGLCONTEXT_SSGI', 'OPENGLCONTEXT_SSR', 'OPENGLCONTEXT_SSR_MAX_ROUGHNESS',
    'OPENGLCONTEXT_PROBE_GRID', 'OPENGLCONTEXT_SCENE_PROBE_GRID', 'OPENGLCONTEXT_DEBUG_VIEW',
    # How a streamed world's draws and GL objects are made: the same pixels by a different route, and
    # a capture comparing routes must not inherit one. See docs/renderpasses.rst and docs/loading.rst.
    'OPENGLCONTEXT_DEPTH_PREPASS', 'OPENGLCONTEXT_DEPTH_PREPASS_CUTOUTS', 'OPENGLCONTEXT_DEPTH_PREPASS_AUTO', 'OPENGLCONTEXT_OPAQUE_DEPTH_BLIT', 'OPENGLCONTEXT_MESH_POOL', 'OPENGLCONTEXT_DRAW_RUNS', 'OPENGLCONTEXT_SHAPE_RECORDS', 'OPENGLCONTEXT_MATERIAL_POOL', 'OPENGLCONTEXT_TEMPORAL_VISIBILITY', 'OPENGLCONTEXT_TEMPORAL_FRAMES',
    'OPENGLCONTEXT_UPLOAD_MS',
    'OPENGLCONTEXT_BACKGROUND_UPLOADS',
    'OPENGLCONTEXT_INSTANCE_MIN', 'OPENGLCONTEXT_INSTANCE_COLLAPSE',
    'OPENGLCONTEXT_MAP_TABLE', 'OPENGLCONTEXT_STORED_FIGURES', 'OPENGLCONTEXT_MIRROR_RAYS',
    'OPENGLCONTEXT_INSTANCE_CLUSTER_CULL', 'OPENGLCONTEXT_LOD',
    'OPENGLCONTEXT_GPU_SKINNING', 'OPENGLCONTEXT_GPU_SKELETON',
    'OPENGLCONTEXT_GPU_BLEND', 'OPENGLCONTEXT_GPU_CULL',
    'OPENGLCONTEXT_UI_SCALE', 'OPENGLCONTEXT_PICKING',
    # Which way several views are drawn changes how a frame is produced, and a
    # capture comparing strategies must not inherit one.
    # See OpenGLContext.multiview.strategy.
    'OPENGLCONTEXT_MULTIVIEW',
    'OPENGLCONTEXT_AUTO_EXIT_FRAMES', 'OPENGLCONTEXT_AUTO_EXIT_CAPTURE_DIR',
    'OPENGLCONTEXT_AUTO_EXIT_CAPTURE_NAME', 'OPENGLCONTEXT_CAPTURE_DELAY',
    # What a capture's world clock advances by per frame decides where every
    # animation in the scene has got to by the frame that is read back. See
    # OpenGLContext.video.clock.capture_clock.
    'OPENGLCONTEXT_CAPTURE_FPS', 'OPENGLCONTEXT_CAPTURE_START', 'OPENGLCONTEXT_LOAD_WAIT',
    'OPENGLCONTEXT_DISABLE_FPS_DISPLAY', 'OPENGLCONTEXT_HIDDEN',
    'OPENGLCONTEXT_NO_VSYNC', 'OPENGLCONTEXT_GLTF_BASELINE', 'OPENGLCONTEXT_X3D_BASELINE',
    # Filling the screen changes the resolution and the aspect ratio a frame is
    # rendered at, so it is not merely presentation and a child capture must
    # not inherit it -- a comparison against a reference rendered in a window
    # would differ for a reason that has nothing to do with the scene.
    'OPENGLCONTEXT_FULLSCREEN',
    # Which EGL device the offscreen context renders on.  A capture inheriting
    # it would be rendered by a different GPU -- or by a CPU rasteriser -- than
    # the reference it is compared against.
    'OPENGLCONTEXT_EGL_DEVICE',
    'OPENGLCONTEXT_VULKAN_ADAPTER', 'OPENGLCONTEXT_WEBGPU_ADAPTER',
    # Whether the native core makes the static store's runs, or NumPy.
    'OPENGLCONTEXT_NATIVE',
    # The same question on Windows: accepting a pixel format that is not fully
    # accelerated can put a capture on a different renderer from the reference
    # it is compared against.  See OpenGLContext.windowsystem.wgl.
    'OPENGLCONTEXT_WGL_ANY_ACCELERATION',
    # A session journal names one file for one session, so a child process
    # that inherited the name would overwrite its parent's; and a replay
    # drives the camera, which would make a reference image depend on a
    # recording. See OpenGLContext.telemetry.
    'OPENGLCONTEXT_TELEMETRY', 'OPENGLCONTEXT_TELEMETRY_REPLAY',
    'OPENGLCONTEXT_TELEMETRY_MAX_MB',
    # A seed decides where scattered vegetation stands and which way a spark
    # flies, so a reference image rendered under an inherited one is a
    # reference for whatever the parent happened to be carrying. A capture
    # that wants a fixed sequence pins it. See OpenGLContext.entropy.
    'OPENGLCONTEXT_SEED',
    # Both of these decide where the camera ends up.  Physics drops the avatar
    # under gravity and collides it with the scene; the framing yaw turns the
    # model on the turntable a model with no camera of its own is framed
    # against.  A reference image rendered with either inherited is a
    # reference for whatever the parent process happened to be carrying.  The
    # physics mode decides which step a body is in when a frame is drawn.
    'OPENGLCONTEXT_PHYSICS', 'OPENGLCONTEXT_PHYSICS_MODE',
    'OPENGLCONTEXT_VIEW_YAW',
    # Whether an OGLC_hook tag in a glTF is read decides what the file's
    # materials and nodes become -- a lake either moves or is a flat sheet --
    # so a reference image rendered under an inherited one is a reference for
    # a different scene. See OpenGLContext.loaders.gltf.hooks.
    'OPENGLCONTEXT_GLTF_HOOKS',
)

#: The two rendering settings that say **how a render is presented** rather than what it
#: contains.  Whether the window is mapped and whether the swap waits on a
#: compositor change nothing about the pixels, so :func:`clean_environment`
#: carries them across rather than dropping them: a caller that forgot to pin
#: them opened a window on somebody's desktop, and a suite of several hundred
#: GL tests opened several hundred.
PRESENTATION: tuple[str, ...] = (
    'OPENGLCONTEXT_HIDDEN', 'OPENGLCONTEXT_NO_VSYNC',
)


def is_rendering_setting(name: str) -> bool:
    """Whether the variable ``name`` may change what a frame holds or how it is produced:
    an ``OPENGLCONTEXT_`` variable that is not one of :data:`INHERITED`."""
    return name.startswith(CONFIGURATION_PREFIXES[0]) and name not in INHERITED


def clean_environment(base: Optional[dict[str, str]] = None,
                      **pinned: str) -> dict[str, str]:
    """``base`` with every rendering setting (:func:`is_rendering_setting`) dropped, then ``pinned`` set.

    For anything that **spawns a renderer and then compares its pixels**: a
    reference image whose content depends on which variables the parent
    process happens to be carrying is not a reference for anything.  A test
    module that sets ``OPENGLCONTEXT_SHADOWS`` before importing OpenGL, or a
    tool under test that writes ``OPENGLCONTEXT_IBL`` into its own process,
    leaves it in ``os.environ`` for the rest of the run, and every capture
    started afterwards inherits it -- so the same command renders differently
    depending on what ran before it.

    The whole ``OPENGLCONTEXT_`` family is dropped but :data:`INHERITED`, which
    includes the choice of graphics device (``OPENGLCONTEXT_EGL_DEVICE``,
    ``OPENGLCONTEXT_VULKAN_ADAPTER``, ``OPENGLCONTEXT_WEBGPU_ADAPTER``): a capture
    is drawn on the machine's default device unless ``pinned`` names one.

    :data:`PRESENTATION` is carried across rather than dropped.  Those two say
    how a render is *shown*, not what it contains, so they cannot make a
    reference image depend on what ran before -- and dropping them meant every
    caller who forgot to pin them opened a window on somebody's desktop.
    ``pinned`` still overrides them.
    """
    source = os.environ if base is None else base
    found = {name: value for name, value in source.items()
             if name in PRESENTATION or not is_rendering_setting(name)}
    found.update({name: str(value) for name, value in pinned.items()})
    return found


#: What the PBR shader draws in place of the lit colour for ``debugView``, in the order of the shader's ``debugView`` index:
#: each names one input or one term of the lighting sum. The terms are linear light times the camera's exposure, drawn
#: without the tone curve; the inputs are drawn as they are.
DEBUG_VIEWS: tuple[str, ...] = (
    'off', 'albedo', 'normal', 'roughness', 'metallic', 'occlusion', 'shadow',
    'direct-diffuse', 'direct-specular', 'ambient-diffuse', 'ambient-specular',
)

DEBUG_VIEW_LABELS: tuple[str, ...] = (
    'Off', 'Base colour', 'Normal (world)', 'Roughness', 'Metallic', 'Occlusion', 'Direct light reaching the surface',
    'Direct diffuse', 'Direct specular', 'Ambient diffuse', 'Ambient specular',
)

#: The values each three-valued option accepts, in the order a settings screen
#: cycles them.  ``auto`` is first because it is the default.
CHOICES: dict[str, tuple[str, ...]] = {
    'ibl': ('auto', 'full', 'analytic', 'off'),
    'transmission': ('auto', 'full', 'blend', 'off'),
    'profile': ('compatibility', 'core'),
    'multiview': ('auto', 'vertex', 'geometry', 'sequential'),
    'temporalAA': ('off', 'taa', 'taau'),
    'ambientOcclusion': ('off', 'gtao'),
    'litShadingRate': ('1x1', '2x1', '2x2'),
    'vertexLighting': ('off', 'cutouts', 'all'),
    'shadowReads': ('auto', 'lazy', 'eager'),
    'debugView': DEBUG_VIEWS,
    'renderer': ('pbr','vrml97'),
    'lighting': ('auto', 'x3d', 'engine'),
}

#: Other spellings an environment variable may give a choice by.
SYNONYMS: dict[str, dict[str, str]] = {
    'multiview': {'vs': 'vertex', 'gs': 'geometry', 'loop': 'sequential'},
}

#: What a settings screen shows for each of those values.
LABELS: dict[str, tuple[str, ...]] = {
    'ibl': ('Automatic', 'Full probe', 'Analytic', 'Off'),
    'transmission': ('Automatic', 'Refractive', 'Blended', 'Off'),
    'profile': ('Compatibility', 'Core'),
    'multiview': ('Automatic', 'Vertex shader', 'Geometry shader', 'One view at a time'),
    'temporalAA': ('Off', 'Temporal anti-aliasing', 'Temporal upscaling'),
    'ambientOcclusion': ('Off', 'Ground-truth occlusion'),
    'litShadingRate': ('Every pixel', 'Pairs of pixels', 'Blocks of four'),
    'vertexLighting': ('Every pixel', 'Cutouts at the vertices', 'Everything at the vertices'),
    'shadowReads': ('Automatic', 'Where a light reaches', 'Every slot first'),
    'debugView': DEBUG_VIEW_LABELS,
    'lighting': ('By the scene', 'X3D', 'Engine'),
}


_DEFINITION_CLASS: Optional[type] = None


def _definition_class() -> type:
    """:class:`~OpenGLContext.contextdefinition.ContextDefinition`, imported on first use (it imports this module)"""
    global _DEFINITION_CLASS
    if _DEFINITION_CLASS is None:
        from OpenGLContext import contextdefinition  # noqa: PLC0415 contextdefinition imports this module
        _DEFINITION_CLASS = contextdefinition.ContextDefinition
    return _DEFINITION_CLASS


def definition(source: Any) -> Optional[Any]:
    """The ContextDefinition behind a pass, a render mode or a context.

    A definition answers for itself, because a backend applies the settings
    that are fixed when the window is built -- the swap interval, whether it
    fills the screen -- while it is still building it, and there is no context
    to ask yet.  Left out, every one of those falls back to its environment
    default and the field the application set is the one thing not consulted.

    None when there is nothing to ask, which is the normal case in a unit test
    that instantiates a pass without a window.
    """
    if isinstance(source, _DEFINITION_CLASS or _definition_class()):
        return source
    found = getattr(source, 'contextDefinition', None)
    if found is not None:
        return found
    context = getattr(source, 'context', None)
    if context is not None:
        return getattr(context, 'contextDefinition', None)
    return None


def _value(source: Any, name: str) -> Any:
    """A field's value, but only if something actually set it.

    A field nobody has touched reports None so the caller's default stands --
    and every caller's default reads its environment variable *at call time*.
    That is what keeps a demo that flips ``OPENGLCONTEXT_BLOOM`` between models
    working, while a settings screen that writes the field takes precedence
    from then on.
    """
    found = definition(source)
    if found is None or name not in found.__dict__:
        return None
    try:
        declared = protofunctions.getField(found, name)
    except AttributeError:
        return None
    if not isinstance(declared, field.Field):
        return None
    return getattr(found, name, None)


def was_set(source: Any, name: str, variable: str) -> bool:
    """Whether the application or the shell chose the option ``name``: its field has a value of its own, or ``variable`` is set.

    A field of a definition has a value of its own once it is assigned one.  Reading it also stores one, except on the settings the
    quality ladder may change, so this tells an assignment from a read for those alone.
    """
    return _value(source, name) is not None or bool(env_text(variable))


def flag(source: Any, name: str, default: bool) -> bool:
    """A boolean option, or ``default`` where there is no definition."""
    value = _value(source, name)
    return default if value is None else bool(value)


def choice(source: Any, name: str, default: str) -> str:
    """A named option, or ``default`` where there is no definition."""
    value = _value(source, name)
    return default if not value else str(value)


def number(source: Any, name: str, default: float) -> float:
    """A numeric option, or ``default`` where there is no definition.

    Always a float, whatever the field stores: an ``SFInt32`` hands back an
    int and a numpy-backed field a numpy scalar, and a caller left to convert
    is a caller that sometimes forgets.
    """
    value = _value(source, name)
    return float(default if value is None else value)


def sequence(source: Any, name: str, default: Sequence[float]) -> Sequence[float]:
    """A list option, or ``default`` where there is no definition or nothing set it."""
    value = _value(source, name)
    return default if value is None or not len(value) else [float(each) for each in value]


# -- defaults from the environment ---------------------------------------
# **These are start-up switches, and each is read once.**  A pass that changed
# its mind mid-session because something else edited ``os.environ`` would be
# unpredictable; the ContextDefinition field is the thing meant to change at
# runtime, and it outranks whatever the variable settled.  Use the ``_once``
# forms below wherever the answer is kept; the plain forms are the parsing
# underneath them, for a caller that genuinely wants to look now.
#
# **An unset variable and an empty one mean the same thing**, because that is
# what an unexported shell variable expands to.
#
#: Spellings of "no" accepted by every boolean environment variable.
FALSE_WORDS = ('0', 'off', 'false', 'no', 'none')
TRUE_WORDS = ('1', 'on', 'true', 'yes')

#: The answers already settled, keyed by variable name.  See :func:`env_flag_once`.
_ENV_CACHE: dict[str, Any] = {}


def reset_env_cache() -> None:
    """Forget the settled answers, so the next read consults the environment.

    A process-lifetime memo needs one of these or it is a one-way door: the
    first read decides for the whole session, and a test that sets the variable
    is silently ignored -- or leaves *its* answer behind for every test after
    it.
    """
    _ENV_CACHE.clear()


def env_once(name: str, read: Callable[[], Any]) -> Any:
    """What ``read()`` answered the first time ``name`` was asked, and the same answer after.

    For a setting whose parsing is not one of the ``_once`` forms below.  The
    answer is forgotten by :func:`set_env` of ``name`` and by
    :func:`reset_env_cache`.
    """
    if name not in _ENV_CACHE:
        _ENV_CACHE[name] = read()
    return _ENV_CACHE[name]


def env_flag_once(name: str, default: bool) -> bool:
    """A boolean environment variable, read once and then remembered; ``default`` where it was unset or unrecognised."""
    found = env_once(name, lambda: _parse_flag(name))
    return bool(default if found is None else found)


def env_number_once(name: str, default: float, integer: bool = False) -> float:
    """A numeric environment variable, read once and then remembered; ``default`` where it was unset or unparseable."""
    found = env_once(name, lambda: _parse_number(name, integer))
    return float(default if found is None else found)


def env_choice_once(name: str, allowed: Sequence[str], synonyms: dict[str, str],
                    default: str = 'auto') -> str:
    """A named environment variable, read once and then remembered; ``default`` where it was unset or unrecognised."""
    found = env_once(name, lambda: _parse_choice(name, allowed, synonyms))
    return str(default if found is None else found)


#: How rays meet alpha-masked surfaces (``OPENGLCONTEXT_RAY_ALPHA``): ``exact`` tests the picture at every candidate, ``thinned`` does so for shadow rays
#: and the rays of smooth reflections and gives the rays that are samples of an estimate (the bounce light, occlusion, the reflections of rough surfaces and the
#: soft shadows of sampled lights) a copy of each masked mesh that keeps the share of its triangles the picture keeps, as opaque triangles, ``coarse`` gives the
#: shadow rays the copies too, so that a leaf's shadow is the shadow of a whole card, and ``off`` places masked surfaces as opaque.
RAY_ALPHA_MODES = ('off', 'exact', 'thinned', 'coarse')
#: The mode a ray scene has where the variable names none.
DEFAULT_RAY_ALPHA = 'thinned'


def ray_alpha_mode() -> str:
    """The ray alpha mode (:data:`RAY_ALPHA_MODES`): ``OPENGLCONTEXT_RAY_ALPHA`` read once, where ``1`` and the other spellings of yes name the default."""
    synonyms = {'0': 'off', 'false': 'off', 'no': 'off', '1': DEFAULT_RAY_ALPHA, 'true': DEFAULT_RAY_ALPHA, 'yes': DEFAULT_RAY_ALPHA,
                'on': DEFAULT_RAY_ALPHA}
    return env_choice_once('OPENGLCONTEXT_RAY_ALPHA', RAY_ALPHA_MODES, synonyms, DEFAULT_RAY_ALPHA)


def default_lighting() -> str:
    """The rules a scene is lit by where its definition names none:
    ``OPENGLCONTEXT_LIGHTING``, one of :data:`CHOICES` ``['lighting']``, else ``auto``"""
    return env_choice_once('OPENGLCONTEXT_LIGHTING', CHOICES['lighting'], {}, 'auto')


def env_text_once(name: str, default: str = '') -> str:
    """A text environment variable, read once and then remembered; ``default`` where it was unset or blank."""
    return str(env_once(name, lambda: env_text(name)) or default)


def set_env(name: str, value: str) -> None:
    """Set an environment variable for this process and the processes it starts.

    The answer :func:`env_flag_once` and its siblings settled for ``name`` is
    forgotten, so the next read sees the new value. A program pins a setting
    this way before it opens a context, as its command line asks.
    """
    os.environ[name] = value
    _ENV_CACHE.pop(name, None)


def default_env(name: str, value: str) -> None:
    """:func:`set_env` ``name`` to ``value`` unless the environment already sets it.

    What a program wants by default, which the user's shell still outranks.
    """
    if not os.environ.get(name, '').strip():
        set_env(name, value)


@contextlib.contextmanager
def scoped_env(changes: Mapping[str, Optional[str]]) -> Iterator[None]:
    """Set the variables of ``changes`` for the body, a value of ``None`` removing one, and put each back as it was afterwards.

    For a library that reads its settings from the environment at each call.  The environment is the
    process's, so another thread reading it during the body sees the changes.
    """
    saved = {name: os.environ.get(name) for name in changes}
    try:
        for name, value in changes.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        yield
    finally:
        for name, value in saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def environment() -> Mapping[str, str]:
    """The process environment, read-only and live.

    For a function that takes the environment as a parameter, so that a test
    can hand it another mapping.
    """
    return MappingProxyType(os.environ)


def rendering_settings() -> dict[str, str]:
    """The rendering settings (:func:`is_rendering_setting`) that are set, and their values."""
    return {name: os.environ[name] for name in sorted(os.environ) if is_rendering_setting(name)}


def hidden_window() -> bool:
    """Whether a context should render without putting a window on the screen.

    One reader, because every backend needs the answer and each was otherwise
    free to spell the question differently -- or, as three of them did, not ask
    it at all and map a window regardless.  A hidden window renders and reads
    back identically, so a suite of several hundred GL tests costs nobody their
    desktop, and on a compositor it is also the only arrangement in which a
    buffer swap is guaranteed not to block waiting to be shown.
    """
    return env_flag('OPENGLCONTEXT_HIDDEN', False)


def fullscreen_window(source: Any) -> bool:
    """Whether the window ``source`` describes should fill the screen.

    One reader for the same reason :func:`hidden_window` is one: every backend
    needs the answer while it is building its window, and the two questions
    interact.  A hidden window is never full-screen -- the platforms take
    "fill the screen" as an instruction to map it, so a capture subprocess that
    honoured both would put itself over the display of whoever started the run.

    ``source`` is a :class:`ContextDefinition`, a context or a render pass;
    the field outranks ``OPENGLCONTEXT_FULLSCREEN``, which is only its default.
    """
    if hidden_window():
        return False
    return flag(source, 'fullscreen',
                env_flag_once('OPENGLCONTEXT_FULLSCREEN', False))


def env_flag(name: str, default: bool) -> bool:
    """A boolean environment variable, unset falling back to ``default``.

    A value that is neither a yes nor a no is **reported**, not swallowed:
    these variables are how a feature is pinned for a CI run, and a typo that
    silently reverses the pin makes the result of that run a lie.
    """
    found = _parse_flag(name)
    return default if found is None else found


def _parse_flag(name: str) -> Optional[bool]:
    """What ``name`` says, or None where it is unset, blank or neither a yes nor a no."""
    raw = os.environ.get(name, '').strip().lower()
    if not raw:
        return None
    if raw in FALSE_WORDS:
        return False
    if raw in TRUE_WORDS:
        return True
    log.warning("ignoring %s=%r: expected one of %s", name, raw,
                ', '.join(TRUE_WORDS + FALSE_WORDS))
    return None


#: The temporal and screen-space lighting options: each one's environment variable, kind, default and the
#: range a number is held to. A field of the definition that nobody set answers from here, and so does a pass that
#: asks for the option (:func:`option_flag`, :func:`option_choice`, :func:`option_number`).
LIGHTING_OPTIONS: dict[str, tuple[str, str, Any, Optional[tuple[float, float]]]] = {
    'temporalAA': ('OPENGLCONTEXT_TAA', 'choice', 'off', None),
    'renderScale': ('OPENGLCONTEXT_RENDER_SCALE', 'number', 1.0, (0.25, 1.0)),
    'dynamicResolution': ('OPENGLCONTEXT_DYNAMIC_RESOLUTION', 'flag', False, None),
    'textureLodBias': ('OPENGLCONTEXT_TEXTURE_LOD_BIAS', 'number', 0.0, None),
    'ambientOcclusion': ('OPENGLCONTEXT_AO', 'choice', 'off', None),
    'ambientOcclusionRadius': ('OPENGLCONTEXT_AO_RADIUS', 'number', 0.6, (0.05, float('inf'))),
    'screenSpaceGI': ('OPENGLCONTEXT_SSGI', 'flag', False, None),
    'rayTracedGI': ('OPENGLCONTEXT_RAY_GI', 'flag', False, None),
    'rayTracedGIRange': ('OPENGLCONTEXT_RAY_GI_RANGE', 'number', 30.0, (1.0, 1000.0)),
    'rayTracedGIRays': ('OPENGLCONTEXT_RAY_GI_RAYS', 'number', 1.0, (1.0, 16.0)),
    'rayTracedGIIntensity': ('OPENGLCONTEXT_RAY_GI_INTENSITY', 'number', 1.0, (0.0, 8.0)),
    'rayTracedGICell': ('OPENGLCONTEXT_RAY_GI_CELL', 'number', 1.0, (0.25, 16.0)),
    'rayTracedGIReference': ('OPENGLCONTEXT_RAY_GI_REFERENCE', 'number', 0.0, (0.0, 16.0)),
    'rayTracedGIFar': ('OPENGLCONTEXT_RAY_GI_FAR', 'number', 6.0, (0.0, 1000.0)),
    'screenSpaceReflections': ('OPENGLCONTEXT_SSR', 'flag', False, None),
    'ssrMaxRoughness': ('OPENGLCONTEXT_SSR_MAX_ROUGHNESS', 'number', 0.6, (0.0, 1.0)),
    'probeGrid': ('OPENGLCONTEXT_PROBE_GRID', 'flag', True, None),
    'sceneProbeGrid': ('OPENGLCONTEXT_SCENE_PROBE_GRID', 'flag', False, None),
    'debugView': ('OPENGLCONTEXT_DEBUG_VIEW', 'choice', 'off', None),
    'qualityLadder': ('OPENGLCONTEXT_QUALITY_LADDER', 'flag', False, None),
    'qualityTarget': ('OPENGLCONTEXT_QUALITY_TARGET_MS', 'number', 15.0, (1.0, 1000.0)),
    'levelDetail': ('OPENGLCONTEXT_LEVEL_DETAIL', 'number', 1.0, (0.05, 1.0)),
    'litShadingRate': ('OPENGLCONTEXT_LIT_SHADING_RATE', 'choice', '1x1', None),
    'vertexLighting': ('OPENGLCONTEXT_VERTEX_LIGHTING', 'choice', 'off', None),
    'shadowReads': ('OPENGLCONTEXT_SHADOW_READS', 'choice', 'auto', None),
}


def option_default(name: str) -> Any:
    """What the environment makes of the lighting option ``name`` now: its variable's value, else its default."""
    variable, kind, default, bounds = LIGHTING_OPTIONS[name]
    if kind == 'flag':
        return env_flag(variable, bool(default))
    if kind == 'choice':
        return env_choice(variable, CHOICES[name], {}, str(default))
    value = env_number(variable, float(default))
    if bounds is not None:
        value = min(bounds[1], max(bounds[0], value))
    return value


def option_flag(source: Any, name: str) -> bool:
    """The lighting option ``name`` of ``source``'s definition, from the environment where nothing set it."""
    return flag(source, name, bool(option_default(name)))


def option_choice(source: Any, name: str) -> str:
    """The lighting option ``name`` of ``source``'s definition, from the environment where nothing set it."""
    return choice(source, name, str(option_default(name)))


def option_number(source: Any, name: str) -> float:
    """The lighting option ``name`` of ``source``'s definition, from the environment where nothing set it."""
    return number(source, name, float(option_default(name)))


def env_choice(name: str, allowed: Sequence[str], synonyms: dict[str, str],
               default: str = 'auto') -> str:
    """A named environment variable, mapped through its accepted spellings."""
    found = _parse_choice(name, allowed, synonyms)
    return default if found is None else found


def _parse_choice(name: str, allowed: Sequence[str], synonyms: dict[str, str]) -> Optional[str]:
    """The choice ``name`` names, or None where it is unset, blank or not one of ``allowed``."""
    raw = os.environ.get(name, '').strip().lower()
    if not raw:
        return None
    raw = synonyms.get(raw, raw)
    if raw not in allowed:
        log.warning("ignoring %s=%r: expected one of %s", name, raw,
                    ', '.join(allowed))
        return None
    return raw


def env_text(name: str, default: str = '') -> str:
    """A text environment variable, stripped; unset or blank is ``default``."""
    raw = os.environ.get(name, '').strip()
    return raw or default


def env_number(name: str, default: float, integer: bool = False) -> float:
    """A numeric environment variable, unparseable falling back to ``default``."""
    found = _parse_number(name, integer)
    return default if found is None else found


def _parse_number(name: str, integer: bool) -> Optional[float]:
    """The number ``name`` holds, or None where it is unset, blank or not one."""
    raw = os.environ.get(name, '')
    if not raw.strip():
        return None
    try:
        return int(raw) if integer else float(raw)
    except ValueError:
        log.warning("ignoring %s=%r: expected a number", name, raw)
        return None
