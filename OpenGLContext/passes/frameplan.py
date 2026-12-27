"""The options a frame is drawn with and the stages it has, settled once a frame.

:func:`read_options` reads the context definition into a :class:`FrameOptions`.
:class:`FramePlanner` turns those and what the pass can do
(:class:`FrameConditions`) into a :class:`FramePlan`, which the stages of the
frame read in place of the options and of each other's flags. The planner hands
back the plan it made before while both inputs are unchanged.

A plan is a value. A pass whose target cannot be started, or has been
composited, takes a changed copy (:meth:`FramePlan.direct`,
:meth:`FramePlan.composited`, :meth:`FramePlan.abandoned`).

No graphics API is called here.
"""
from __future__ import annotations

from typing import Any, NamedTuple, Optional

from OpenGLContext import renderoptions

__all__ = ('STUDIO_FILL', 'FrameOptions', 'FrameConditions', 'FramePlan', 'FramePlanner',
           'DIRECT', 'read_options', 'make_plan', 'plan_of')

#: The default of ``ContextDefinition.iblStudioFill``: the factor on what the
#: studio probe supplies while the scene carries lights of its own.
STUDIO_FILL = 0.15


class FrameOptions(NamedTuple):
    """What the context definition and the environment ask of a frame."""

    bloom: bool = False
    temporal_aa: str = 'off'
    ambient_occlusion: str = 'off'
    reflections: bool = False
    bounce: bool = False
    ssr_max_roughness: float = 0.0
    occlusion_radius: float = 0.0
    ibl_intensity: float = 1.0
    studio_fill: float = STUDIO_FILL
    debug_view: str = 'off'
    debug_selection: bool = False
    pick_async: bool = True

    @property
    def screen_space(self) -> bool:
        """Whether ambient occlusion, reflections or bounce light are asked for."""
        return self.ambient_occlusion != 'off' or self.reflections or self.bounce

    @property
    def hdr_wanted(self) -> bool:
        """Whether an option that draws into floating-point targets is on."""
        return self.bloom or self.temporal_aa != 'off' or self.screen_space


def read_options(source: Any, bloom: bool) -> FrameOptions:
    """The frame's options, from the definition ``source`` finds and the environment.

    ``bloom`` is :func:`OpenGLContext.passes.bloom.bloom_enabled` of ``source``.
    """
    definition = renderoptions.definition(source)
    # pickEnabled=False suppresses the whole selection subsystem, debugSelection with it
    debug = bool(getattr(definition, 'debugSelection', False)
                 and getattr(definition, 'pickEnabled', True))
    return FrameOptions(
        bloom=bloom,
        temporal_aa=renderoptions.option_choice(source, 'temporalAA'),
        ambient_occlusion=renderoptions.option_choice(source, 'ambientOcclusion'),
        reflections=renderoptions.option_flag(source, 'screenSpaceReflections'),
        bounce=renderoptions.option_flag(source, 'screenSpaceGI'),
        ssr_max_roughness=float(renderoptions.option_number(source, 'ssrMaxRoughness')),
        occlusion_radius=float(renderoptions.option_number(source, 'ambientOcclusionRadius')),
        ibl_intensity=float(renderoptions.number(
            source, 'iblIntensity',
            renderoptions.env_number('OPENGLCONTEXT_IBL_INTENSITY', 1.0))),
        studio_fill=float(renderoptions.number(
            source, 'iblStudioFill',
            renderoptions.env_number('OPENGLCONTEXT_IBL_STUDIO_FILL', STUDIO_FILL))),
        debug_view=renderoptions.option_choice(source, 'debugView'),
        debug_selection=debug,
        pick_async=bool(getattr(definition, 'pickAsync', True)),
    )


class FrameConditions(NamedTuple):
    """What the pass and its context allow a frame, beside its options."""

    #: The window's size in pixels, (0, 0) where it has none.
    window: tuple[int, int] = (0, 0)
    #: Bloom is on and the pass's colour can be composited through it.
    glow: bool = False
    #: The temporal resolve is on and has not failed.
    temporal: bool = False
    #: Screen-space lighting is on and the program and context can feed it.
    screen_space: bool = False
    #: The frame's views are ones a history can describe: one view, no layer.
    one_view: bool = False
    #: The size the views are drawn at, where it is not the window's.
    scene_size: Optional[tuple[int, int]] = None
    #: A resolved frame can write the motion of shapes into a G-buffer.
    motion: bool = False
    #: Picks can be answered from an object-id buffer.
    id_buffer: bool = False
    #: The HDR target has failed before, and is not tried again.
    failed: bool = False


class FramePlan(NamedTuple):
    """The stages of one frame."""

    options: FrameOptions = FrameOptions()
    #: The window's size, the size of the HDR target.
    window: tuple[int, int] = (0, 0)
    #: The scene is drawn into a linear HDR target, and written with linear colour.
    hdr: bool = False
    #: The target gets its bloom, as against only its tone curve.
    glow: bool = False
    #: The temporal resolve is on.
    temporal: bool = False
    #: This frame is jittered and resolved.
    resolved: bool = False
    #: Occlusion, reflections or bounce light correct this frame's colour.
    screen_space: bool = False
    #: The G-buffer's attachments are bound.
    gbuffer: bool = False
    #: The size the views are drawn at while a resolve upscales them, else None.
    scene_size: Optional[tuple[int, int]] = None
    #: How a pick is answered: 'async' or 'sync' from the id buffer, 'region' by drawing about the pointer.
    picking: str = 'region'

    def direct(self, conditions_id_buffer: bool) -> 'FramePlan':
        """The plan for drawing straight to the window."""
        return FramePlan(options=self.options, window=self.window,
                         picking=_picking(self.options, conditions_id_buffer, False, False))

    def composited(self) -> 'FramePlan':
        """The plan once the HDR target has been composited onto the window."""
        return self._replace(hdr=False)

    def abandoned(self) -> 'FramePlan':
        """The plan once the HDR target has failed and the window is bound."""
        return self._replace(hdr=False, gbuffer=False, resolved=False, scene_size=None)


#: A frame drawn straight to the window with no option on.
DIRECT = FramePlan()


def plan_of(mode: Any) -> FramePlan:
    """The plan of the frame ``mode`` is drawing; :data:`DIRECT` for a mode that plans none."""
    plan: FramePlan = getattr(mode, 'framePlan', DIRECT)
    return plan


def _picking(options: FrameOptions, id_buffer: bool, resolved: bool, gbuffer: bool) -> str:
    """How a pick is answered.

    An id buffer drawn into a jittered frame names the neighbouring object at a
    silhouette, so a resolved frame picks by the region render, with the
    camera's own projection. A frame writing the G-buffer has no id buffer to
    draw into, and picks by the region render too.
    """
    if not id_buffer or options.debug_selection or resolved or gbuffer:
        return 'region'
    return 'async' if options.pick_async else 'sync'


def make_plan(options: FrameOptions, conditions: FrameConditions) -> FramePlan:
    """The plan for a frame of ``options`` under ``conditions``."""
    width, height = conditions.window
    wanted = conditions.glow or conditions.temporal or conditions.screen_space
    hdr = bool(wanted and width and height and not conditions.failed)
    plan = FramePlan(options=options, window=conditions.window)
    if not hdr:
        return plan.direct(conditions.id_buffer)
    resolved = conditions.temporal and conditions.one_view
    # A resolved frame carries the motion of the shapes that move on their own in the G-buffer
    gbuffer = conditions.screen_space or (resolved and conditions.motion)
    return plan._replace(
        hdr=True, glow=conditions.glow, temporal=conditions.temporal, resolved=resolved,
        screen_space=conditions.screen_space, gbuffer=gbuffer,
        scene_size=conditions.scene_size,
        picking=_picking(options, conditions.id_buffer, resolved, gbuffer))


class FramePlanner:
    """The plan of each frame of one pass, made again only when an input changes."""

    __slots__ = ('_inputs', '_plan')

    def __init__(self) -> None:
        self._inputs: Optional[tuple[FrameOptions, FrameConditions]] = None
        self._plan = DIRECT

    def plan(self, options: FrameOptions, conditions: FrameConditions) -> FramePlan:
        """The plan for ``options`` under ``conditions``."""
        inputs = (options, conditions)
        if inputs != self._inputs:
            self._inputs, self._plan = inputs, make_plan(options, conditions)
        return self._plan
