"""What a device pass has made and holds, as :meth:`~OpenGLContext.passes.device.devicepass.DevicePass.report` returns
it.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PassReport:
    """The state of a device pass at one moment.  It is a copy: nothing in it changes as the pass draws."""

    #: The targets and stages the pass has made and holds: ``'ambient_occlusion'``, ``'backdrop'``, ``'motion'``,
    #: ``'oit'``, ``'pick'``, ``'probe'``, ``'scatter'``, ``'screen_apply'``, ``'screen_space_gi'``,
    #: ``'screen_space_reflections'``, ``'shadow_cubes'``, ``'shadow_maps'`` and ``'temporal'``.
    stages: frozenset[str]
    #: The shapes whose buffers are held.
    meshes: int
    #: The pictures uploaded for texture nodes.
    textures: int
    pipelines: int
    bind_groups: int
    #: The rows of the tables of draw states, of zones and of mirrors.
    states: int
    zone_states: int
    mirror_states: int
    #: The picks asked for that have not been answered.
    picks_in_flight: int
    #: The groups the crowd is drawn in from columns, and the shapes in them.
    crowd_groups: int
    crowd_members: int
    #: Whether the shadows of the last frame were traced with rays.
    traced: bool
    #: Whether the scene is still being loaded, so that a frame may be drawn without some of it.
    loading: bool
