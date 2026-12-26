"""Shared base for the GPU-instanced vegetation nodes.

:class:`InstancedVegBase` factors out the render preamble the instanced veg nodes
repeat: the shadow/visible guard, lazy GL init, program save/restore (so the node
composes with whatever driving pass is bound), the per-frame matrix and eye-space
sun/up uploads, and the local draw-state wrapping. Subclasses supply only their
staged-instance upload, their constant uniforms, and their specific instanced draw.

:data:`LOD_NEAR`/:data:`LOD_FAR` are the single mesh-to-impostor cross-fade window.
The near mesh dithers OUT and the impostor billboard dithers IN across the SAME
window; sharing one constant pair keeps the two shaders complementary so the
handoff never shows a seam or a double-draw.
"""
from typing import TYPE_CHECKING, Any, Optional

import numpy as np
from vrml.vrml97 import basenodes as vnodes
from OpenGLContext.passes import tonemapping
from OpenGLContext.render import blocks, programs, uniforms
from OpenGLContext.render.device import FrontFace
from OpenGLContext.scenegraph import boundingvolume
from OpenGLContext.scenegraph.instancedgl import (
    GLLayer, ViewPrograms, frame_fog, upload_fog, view_copies)

#: node AABB kept large so a camera-following field is never frustum-culled whole.
_BIG = (1.0e6, 1.0e6, 1.0e6)

#: eye-distance window (world units) over which the near mesh hands off to the
#: impostor billboard. Both shaders read it, so the two sides cannot drift apart.
#: Draws a node makes before its block's ring starts over.
RING_RECORDS = 64

LOD_NEAR = 38.0
LOD_FAR = 52.0

_UP_WORLD = np.array([0.0, 1.0, 0.0])


class InstancedVegBase(vnodes.PointSet, GLLayer):
    """Base for the instanced vegetation nodes; drives the shared render preamble.

    A subclass sets ``self._prog`` (its program), ``self.bounds``, and — for mesh nodes
    lit by an eye-space sun — ``self.sun`` (a normalized world-space direction), then
    calls :meth:`_commit_constants` with its two shader files. It implements
    :meth:`_constants`, :meth:`_stream`, and :meth:`_draw`, drawing each
    instanced call as many times over as :func:`view_copies` says. The program reads
    its matrices, light and constants from the ``VegBlock`` that :meth:`render` writes.

    One draw of a node serves every view of a shared draw that sees it
    (``multiviewShared``): it draws with its program compiled for those views,
    which :attr:`programs` keeps.
    """
    _BIG = _BIG
    #: The node draws with a program of its own, so a Shape holding it sets none of the
    #: pass's material, texture or fill style state for it.
    drawsOwnProgram = True
    #: Whether the node's program writes the G-buffer while the pass does (``_layer_gbuffer_inc.glsl``).
    writesGBuffer = False
    #: One draw serves every view that sees the node.
    multiviewShared = True
    #: The locations of the per-instance attributes, which a shared draw by the
    #: ``vertex`` strategy stretches across each instance's copies.
    INSTANCE_LOCATIONS: "tuple[int, ...]" = (3, 4, 5)
    #: world-space sun direction, or None for the camera-faced billboards, which use
    #: a flat sun term rather than a per-fragment eye-space sun vector.
    sun: "Optional[np.ndarray]" = None
    #: The x and z of a centre and a radius, in metres, outside which the node streams no
    #: instances; None streams the whole set. A layer that is handed everything scattered
    #: about a camera and draws the plants within some radius of it moves this with the
    #: camera, which costs the clusters it reaches and not the whole set.
    disc: "Optional[tuple[float, float, float]]" = None

    #: Whether the layer's last GL or device objects cull its instances on the GPU, for each
    #: view and within the :attr:`disc`. False until the layer has been drawn. A layer that does
    #: can be staged with everything it will ever draw, once.
    culledOnGPU: bool = False

    #: The texture unit each sampler of the node's program reads.
    SAMPLERS: "dict[str, int]" = {}

    if TYPE_CHECKING:
        # What the preamble needs of the subclass, declared for a checker and
        # nothing else: each is set by the subclass's own GL init, and a real
        # declaration here would give every node a shared default.
        #: The node's own program name.
        _prog: int
        #: The node's block of values, which :meth:`_commit_constants` makes.
        _block: uniforms.BlockState
        #: The node's axis-aligned extent, as an (x, y, z) size.
        bounds: Any
        #: The node's program and its forms for shared draws.
        programs: ViewPrograms

    def boundingVolume(self, mode: Any) -> "boundingvolume.AABoundingBox":
        return boundingvolume.AABoundingBox(size=self.bounds, center=(0, 0, 0))

    def _commit_constants(self, vert: str, frag: str) -> None:
        """Make the programs' sampler units and the node's block, at GL init.

        Every form of the program compiled later for a shared draw is given its
        sampler units as it is made.
        """
        units = self.SAMPLERS
        uniforms.set_sampler_units(self._prog, units)
        self.programs = ViewPrograms(vert, frag, self._prog,
                                     setup=lambda program: uniforms.set_sampler_units(program, units))
        self._block = uniforms.BlockState(blocks.VEG, records=RING_RECORDS)

    def _constants(self) -> "dict[str, Any]":
        """The members of the ``VegBlock`` that change only when a setting does, by name.

        Written before each draw, so a setting changed since the last one is the one drawn.
        """
        return {}

    def _stream(self) -> bool:
        """Upload any staged per-instance data; return True if there is anything to draw."""
        raise NotImplementedError

    def _show(self, mode: Any) -> bool:
        """Prepare the instances for the view of ``mode``; whether any are to be drawn.

        A node that streams only the instances a view can see, within its :attr:`disc`, does it
        here (:class:`~OpenGLContext.scenegraph.vegetation.viewcull.CulledRows`), and a draw in
        a view that sees none of them goes no further.
        """
        return True

    def _draw(self, mode: Any) -> None:
        """Bind VAO(s)/textures + per-frame uniforms and issue the instanced draw."""
        raise NotImplementedError

    def _instanced(self, mode: Any) -> Any:
        """The instance-count multiplier for the draw about to be issued; see :func:`view_copies`."""
        return view_copies(mode, self.INSTANCE_LOCATIONS)

    def render(self, mode: Any = None, **kw: Any) -> int:
        if getattr(mode, 'shadow_pass', False) or not getattr(mode, 'visible', True):
            return 1
        if not self.ensure_gl():
            return 1
        if not self._stream() or not self._show(mode):
            return 1
        # Import here (not at module load) to avoid a passes<->scenegraph import cycle;
        # this is the same deferral PBRMesh._apply_draw_state uses.
        from OpenGLContext.passes.instancing import set_cull_state
        form = self.programs.for_mode(mode)
        if form is None:
            return 1
        program = form
        prev = mode.current_program() if hasattr(mode, "current_program") else 0
        programs.use_program(program)
        tonemapping.commit_display(tonemapping.frame_display(mode))
        ViewPrograms.apply_views(mode)
        upload_fog(frame_fog(mode))
        block = self._block
        block.set("uModelView", mode.matrix)
        block.set("uProjection", mode.projection)
        block.set("uDitherShift", float(getattr(mode, "ditherShift", 0.0)))
        nm = np.asarray(mode.matrix)[:3, :3].T   # normal-matrix path shared by sun and up
        if self.sun is not None:
            se = nm @ self.sun
            se /= np.linalg.norm(se)
            block.set("sunDirEye", se)
        ue = nm @ _UP_WORLD
        ue /= np.linalg.norm(ue)
        block.set("uUpEye", ue)
        for name, value in self._constants().items():
            block.set(name, value)
        block.commit()
        # Foliage draws double-sided. Cull goes through the pass's CPU state memo so
        # the pass re-issues its own winding on its next mesh, instead of this node
        # snapshotting live GL with glGet and restoring it. The pass restores the
        # program the node borrowed via current_program().
        set_cull_state(mode, False, FrontFace.CCW)
        self._draw(mode)
        programs.use_program(prev)
        return 1
