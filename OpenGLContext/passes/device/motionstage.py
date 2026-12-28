"""The motion of a device pass: which draws moved on their own since the frame before, and the pass that draws how far.

:class:`DeviceMotion` keeps where each shape was, the buffers the motion pass reads and its target.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Optional

import numpy as np

from OpenGLContext.passes.device import framescene, statetable, motionbuffers
from OpenGLContext.passes.device.framedraws import (lets_through, Draw, Planned)
from OpenGLContext.passes.device.drawpipelines import (
    DevicePipelines)
from OpenGLContext.passes.device.viewvalues import ViewShapes
from OpenGLContext.passes.device.skinstage import DeviceSkin
from OpenGLContext.backends.common.renderpasses import begin_pass
from OpenGLContext.render.device import (
    Device, Frame, Texture,
)
from OpenGLContext.passes.device import staticstore
from OpenGLContext.passes.device.passstates import PassReads, PassState

log = logging.getLogger(__name__)


class DeviceMotion:
    """The motion of a pass's frames, kept from frame to frame on one device."""

    def __init__(self, store: staticstore.StaticStore, skin: DeviceSkin, drawing: DevicePipelines,
                 pass_state: Callable[..., PassState], pass_reads: Callable[..., PassReads]) -> None:
        self._store = store
        self._skin = skin
        self._pipelines = drawing
        #: The pass's ``pass_state`` and ``pass_reads``: what the frame is and what its draws read.
        self._pass_state = pass_state
        self._pass_reads = pass_reads
        #: The motion of the shapes that move on their own in a frame resolved over time: each shape's place a frame
        #: ago, the texture the motion
        #: pass draws into, and the table of the matrices it reads.
        self._shapes = motionbuffers.ShapeHistory()
        self.texture: Optional[motionbuffers.MotionTexture] = None
        self.buffers: Optional[motionbuffers.MotionBuffers] = None

    def plan_motion(self, planned: 'Planned', shapes: ViewShapes, model_view: np.ndarray,
        projection: np.ndarray) -> None:
        """Find the opaque lit draws of the frame that moved on their own, and make the draws and the table of the
        motion pass.

        ``shapes.draws`` are the shapes' draws before instancing collapses them, ``model_view`` and ``projection`` the
        camera's without a jitter.
        A shape moved when its transform or its pose changed. A draw of one shape is drawn alone; an instanced draw is
        drawn whole where any
        shape it stands for moved, with the model-view each instance had. An impostor, water and a draw of edges or
        corners are left to the
        camera's motion.
        """
        singles = [each for each in shapes.draws
                   if each.kind == 'mesh' and not each.blended and not each.glass and each.placements is None
                   and not each.waved and not each.features & (statetable.WAVES | statetable.CARDS)
                       and not each.grouped
                   and each.motion_token is not None and each.world is not None]
        groups = [each for each in planned.draws
                  if each.instanced and each.kind == 'mesh' and each.movers is not None
                  and not each.features & (statetable.WAVES | statetable.CARDS)]
        tokens = [each.motion_token for each in singles]
        poses = [self._skin.pose_stamp(each.skin) for each in singles]
        worlds = [np.asarray([each.world for each in singles], dtype=np.float64).reshape(-1, 4, 4)]
        for group in groups:
            assert group.movers is not None
            tokens.extend(group.movers.tokens)
            poses.extend(group.movers.poses)
            worlds.append(group.movers.worlds)
        found = self._shapes.step(tokens, np.concatenate(worlds), model_view, projection, poses)
        runs = [each for each in planned.draws if each.dynamic and not lets_through(each)]
        if found.camera is None or not (found.rows or runs):
            return
        place = 0
        for row in found.rows:
            if row >= len(singles):
                break
            draw = singles[row]
            made = Draw(draw.mesh, draw.block, draw.resources, draw.cull, draw.front_face, False, draw.depth,
                         kind='mesh', mapping=draw.mapping, extras=draw.extras)
            made.skin, made.features, made.first_instance, made.wire = draw.skin, draw.features, place, draw.wire
            made.token, made.discards = draw.token, draw.discards
            planned.motion_draws.append(made)
            place += 1
        first = len(singles)
        # What each group's instances had a frame ago is worked out for all of them together: one product and one
        # conversion.
        before = np.ascontiguousarray(np.matmul(found.then, np.asarray(found.camera, dtype=np.float64)),
            dtype=np.float32) if groups else None
        for group in groups:
            assert group.movers is not None
            end = first + len(group.movers.tokens)
            if found.changed[first:end].any():
                assert before is not None
                planned.motion_draws.append(self.instanced_motion_draw(
                    group, found.then[first:end], found.camera, before[first:end].tobytes()
                        if group.movers.placements is None else None))
            first = end
        for run in runs:
            planned.motion_draws.append(self.stored_motion_draw(run, shapes.stored_slots, found.camera))
        planned.motion_table = motionbuffers.table(framescene.device_clip(projection),
            framescene.device_clip(found.projection),
                                                   found.model_views[:place])

    def stored_motion_draw(self, run: Draw, stored_slots: np.ndarray, camera: np.ndarray) -> Draw:
        """The motion pass's draw of the run ``run`` of shapes that moved lately: its records and indirect records are
        the colour pass's, and each
        instance has the model-view it had a frame ago, with ``camera`` the model-view of the camera of that frame."""
        assert run.members is not None
        slots = stored_slots[np.asarray(run.members, dtype=np.intp)]
        made = run.again()
        made.source, made.prepassed, made.dynamic = run, False, False
        made.before = framescene.matrix_bytes(np.matmul(self._store.before(slots),
            np.asarray(camera, dtype=np.float64)))
        return made

    @staticmethod
    def instanced_motion_draw(group: Draw, then: np.ndarray, camera: np.ndarray,
        before: Optional[bytes] = None) -> Draw:
        """The motion pass's draw of the instanced draw ``group``: its records are the ones the colour pass reads, and
        each instance has the model-view it had a frame ago.

        ``then`` is the world transform each shape ``group`` stands for had a frame ago and ``camera`` the model-view of
        that frame.  ``before`` is
        the model-views as the records are, where the caller has worked them out with those of other groups.
        """
        assert group.movers is not None
        made = Draw(group.mesh, b'', group.resources, group.cull, group.front_face, False, group.depth,
                     kind='mesh', mapping=group.mapping, extras=group.extras)
        made.instanced, made.instances = True, group.instances
        made.skin, made.features = group.skin, group.features
        made.token, made.discards = group.token, group.discards
        made.source = group
        made.before = before if before is not None else motionbuffers.instance_bytes(group.movers, then, camera)
        return made

    def encode_motion(self, device: Device, frame: Frame, plan: Planned, depth: Texture, maps: Texture,
        cubes: Texture) -> Optional[Texture]:
        """The motion pass: the draws of ``plan`` that moved on their own, drawn against ``depth`` as the colour passes
        left it.

        The texture is that of ``depth``'s size and holds, where a draw wrote it, how far the surface moved since the
        frame before. None where
        nothing moved.
        """
        if not plan.motion_draws:
            return None
        size = (depth.width, depth.height)
        if self.texture is None or self.texture.size != size:
            self.texture = motionbuffers.MotionTexture(device, size)
        buffers = self.motion_buffers(device)
        buffers.write_table(plan.motion_table)
        spans = []
        for draw in plan.motion_draws:
            if draw.source is not None:
                draw.first_instance = draw.source.first_instance
                draw.parts_at, draw.parts_back_at = draw.source.parts_at, draw.source.parts_back_at
                spans.append((draw.first_instance, draw.before))
        buffers.write_instances(spans)
        if any(draw.skin is not None for draw in plan.motion_draws):
            buffers.prepare(frame, self._skin.palette)
        with begin_pass(frame, self.texture.texture, depth, clear=(0.0, 0.0, 0.0, 0.0),
            depth_read_only=True) as encoder:
            self._pipelines.encode(device, encoder, plan.motion_draws, plan.frame_slot,
                self._pass_reads(None, maps, cubes), self._pass_state(moving=True))
        return self.texture.texture

    def motion_buffers(self, device: Device) -> motionbuffers.MotionBuffers:
        """The buffers the motion pass reads, made on first use."""
        if self.buffers is None:
            self.buffers = motionbuffers.MotionBuffers(device)
        return self.buffers

    def forget(self) -> None:
        """Forget where the shapes were: a frame drawn without motion leaves the next with nothing to compare."""
        self._shapes.forget()
        self.texture = None
        if self.buffers is not None:
            self.buffers.forget()
