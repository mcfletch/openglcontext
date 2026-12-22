"""The Vulkan device's audit: which submission uses which resource, and the rule that nothing is destroyed under one.

Runs on lavapipe or a GPU, as ``test_vulkan_device.py`` does.
"""
import gc
import json
import shutil
import weakref

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGL import vk  # noqa: E402 after the skip
from OpenGL.vk import debug  # noqa: E402 after the skip

from OpenGLContext.backends.vulkan import acceleration  # noqa: E402 after the skip
from OpenGLContext.backends.vulkan import audit as auditing  # noqa: E402 after the skip
from OpenGLContext.backends.vulkan.device import VALIDATION_FEATURES_VARIABLE, VulkanDevice  # noqa: E402 after the skip
from OpenGLContext.render.device import BufferHint, BufferUsage  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import VULKAN_MEMORY, vulkan_memory_id, vulkan_unavailable  # noqa: E402 after the skip


@pytest.fixture(params=VULKAN_MEMORY, ids=vulkan_memory_id)
def memory(request):
    """The memory layout the device of the test places its buffers by."""
    return request.param


@pytest.fixture
def device(memory):
    reason = vulkan_unavailable()
    if reason:
        pytest.skip(reason)
    # Stream buffers the host writes in place, as on a device with one kind of memory, which these tests are of; a memory layout
    # of a discrete card has its own placements, which the device takes from the layout.
    made = VulkanDevice.create(audit='on', memory=memory, placement=None if memory else 'unified')
    yield made
    made.close()


class Thing:
    """Something a record can be made of."""


def bind(frame, buffer):
    """A command that names ``buffer`` by its handle, without the bookkeeping of a frame's encoders."""
    vk.vkCmdBindVertexBuffers(frame.recording(), 0, 1, [buffer.handle], [0])


def copy_eight(frame, source, target):
    """A command that reads the first eight bytes of ``source``, which is where a staging buffer is read."""
    vk.vkCmdCopyBuffer(frame.recording(), source.handle, target.handle, 1, [vk.VkBufferCopy(0, 0, 8)])


def staged_copy(device):
    """``(source, target, frame)``: a frame that copies out of a staging buffer, which the host reaches in place on every memory layout."""
    source = device.create_buffer(BufferUsage.COPY_SRC, 64)
    target = device.create_buffer(BufferUsage.COPY_DST, 64)
    frame = device.begin_frame()
    copy_eight(frame, source, target)
    frame.kept[source] = frame.kept[target] = None
    return source, target, frame


class TestTheModes:
    @pytest.mark.parametrize('text, mode', [
        ('', ''), ('0', ''), ('off', ''), ('1', 'on'), ('yes', 'on'), ('serial', 'serial'), (' Serial ', 'serial'), ('log', 'log')])
    def test_the_variable_names_the_mode(self, text, mode):
        assert auditing.audit_mode(text) == mode

    def test_a_device_without_the_audit_has_none(self):
        reason = vulkan_unavailable()
        if reason:
            pytest.skip(reason)
        plain = VulkanDevice.create(ray_tracing=False, audit='off')
        try:
            assert plain.audit is None
        finally:
            plain.close()


class TestTheCommandHooks:
    def test_the_hooks_are_taken_off_when_the_last_audited_device_closes(self):
        reason = vulkan_unavailable()
        if reason:
            pytest.skip(reason)
        plain = vk.vkCmdBindVertexBuffers
        first, second = VulkanDevice.create(audit='on'), VulkanDevice.create(audit='on')
        hooked = vk.vkCmdBindVertexBuffers
        assert hooked is not plain
        first.close()
        assert vk.vkCmdBindVertexBuffers is hooked
        second.close()
        assert vk.vkCmdBindVertexBuffers is plain
        assert not auditing._ORIGINALS  # noqa: SLF001 what the hooks keep to put the commands back


class TestWhatASubmissionHolds:
    def test_a_command_that_names_what_its_frame_keeps_is_accepted(self, device):
        buffer = device.create_buffer(BufferUsage.VERTEX, 64)
        frame = device.begin_frame()
        bind(frame, buffer)
        frame.kept[buffer] = None
        device.submit(frame, counted=False)
        device.wait_idle()
        assert not device.audit.violations

    def test_a_command_that_names_what_its_frame_does_not_keep_is_refused(self, device):
        buffer = device.create_buffer(BufferUsage.VERTEX, 64, hint=BufferHint.STREAM)
        frame = device.begin_frame()
        bind(frame, buffer)
        with pytest.raises(auditing.LifetimeError, match=r'uses what it does not hold: buffer 64 bytes'):
            device.submit(frame, counted=False)

    def test_what_a_held_bind_group_names_is_held_with_it(self, device):
        from OpenGLContext.render.device import (
            BindingKind, BindingLayout, BufferBinding, ComputePipelineDescription, ProgramDescription, ShaderStage,
            ShaderStages, ShaderStageSource, SourceProgram,
        )
        source = """#version 450
layout(local_size_x = 4) in;
layout(set = 0, binding = 0, std430) buffer Values { uint values[]; };
void main() { values[gl_GlobalInvocationID.x] *= 2u; }
"""
        slots = (BindingLayout(0, BindingKind.STORAGE_READ_WRITE, ShaderStages.COMPUTE),)
        if not (shutil.which('glslangValidator') or shutil.which('glslang')):
            pytest.skip('no GLSL to SPIR-V compiler')
        pipeline = device.create_compute_pipeline(ComputePipelineDescription(
            SourceProgram(ProgramDescription((ShaderStageSource(ShaderStage.COMPUTE, source),))), (slots,)))
        values = device.create_buffer(BufferUsage.STORAGE, data=np.arange(4, dtype=np.uint32))
        group = device.create_bind_group(pipeline, 0, [BufferBinding(0, values)])
        frame = device.begin_frame()
        with frame.compute_pass() as encoder:
            encoder.set_pipeline(pipeline)
            encoder.set_bind_group(0, group)
            encoder.dispatch(1)
        assert device.audit.record_of(values) in device.audit.closure([device.audit.record_of(group)])
        device.submit(frame, counted=False)
        device.wait_idle()
        assert not device.audit.violations


class TestTheReleaseRule:
    def test_a_resource_used_by_a_submission_that_has_not_run_is_not_released(self, device):
        buffer = device.create_buffer(BufferUsage.VERTEX, 64)
        frame = device.begin_frame()
        bind(frame, buffer)
        frame.kept[buffer] = None
        device.submit(frame, counted=False)
        record = device.audit.record_of(buffer)
        with pytest.raises(auditing.LifetimeError, match=r'released while submissions \[1\] uses it: buffer 64 bytes'):
            device.audit.released(record)

    def test_a_resource_used_by_a_command_buffer_being_recorded_is_not_released(self, device):
        buffer = device.create_buffer(BufferUsage.VERTEX, 64)
        frame = device.begin_frame()
        bind(frame, buffer)
        with pytest.raises(auditing.LifetimeError, match='a command buffer being recorded uses it'):
            device.audit.released(device.audit.record_of(buffer))

    def test_a_resource_the_finished_submissions_used_is_released(self, device):
        buffer = device.create_buffer(BufferUsage.VERTEX, 64)
        frame = device.begin_frame()
        bind(frame, buffer)
        frame.kept[buffer] = None
        device.submit(frame, counted=False)
        device.wait_idle()
        record = device.audit.record_of(buffer)
        device.audit.released(record)
        assert record.released == (device.timeline.submitted, device.timeline.completed)

    def test_a_resource_named_by_a_frame_collected_without_being_submitted_is_released(self, device):
        buffer = device.create_buffer(BufferUsage.VERTEX, 64)
        frame = device.begin_frame()
        bind(frame, buffer)
        del frame
        gc.collect()
        device.audit.released(device.audit.record_of(buffer))
        assert not device.audit.violations

    def test_what_a_resource_holds_is_not_named_after_its_release(self, device):
        buffer = device.create_buffer(BufferUsage.VERTEX, 64)
        holder = Thing()
        device.audit.track(holder, 'group')
        device.audit.hold(holder, [buffer])
        device.audit.released(device.audit.record_of(buffer))
        frame = device.begin_frame()
        with pytest.raises(auditing.LifetimeError, match='used after it was released'):
            device.audit.uses_resources(frame.recording(), [holder])

    def test_a_destruction_that_breaks_the_rule_is_raised_where_the_device_runs_it(self, device):
        buffer = device.create_buffer(BufferUsage.VERTEX, 64)
        buffer.write(b'\0' * 8)
        frame = device.begin_frame()
        bind(frame, buffer)
        frame.kept[buffer] = None
        del buffer
        device.submit(frame, counted=False)
        device.wait_idle()
        assert not device.audit.violations


class TestTheReport:
    def test_an_address_in_a_buffer_is_found_in_the_dump(self, device, tmp_path):
        buffer = device.create_buffer(BufferUsage.STORAGE, 4096, device_address=True)
        path = device.audit.dump(str(tmp_path / 'audit.json'))
        with open(path, encoding='utf-8') as source:
            document = json.load(source)
        lines = auditing.locate_in(document, buffer.address + 100)
        assert any('buffer of 4096 bytes' in each or 'buffer' in each and '4096' in each for each in lines), lines
        assert 'no block holds' in auditing.locate_in(document, 8)[0]

    def test_the_dump_lists_what_the_last_submissions_read(self, device, tmp_path):
        buffer = device.create_buffer(BufferUsage.VERTEX, 64)
        frame = device.begin_frame()
        bind(frame, buffer)
        frame.kept[buffer] = None
        device.submit(frame, counted=False)
        device.wait_idle()
        with open(device.audit.dump(str(tmp_path / 'audit.json')), encoding='utf-8') as source:
            document = json.load(source)
        assert any('buffer 64 bytes' in line for line in document['journal'][-1]['reads'])

    def test_the_report_lists_the_submissions(self, device):
        frame = device.begin_frame()
        device.submit(frame, counted=False)
        device.wait_idle()
        report = device.audit.report()
        assert 'submission 1 uncounted' in report

    def test_a_lost_device_writes_the_report(self, device, tmp_path, monkeypatch, caplog):
        monkeypatch.setenv(auditing.DUMP_VARIABLE, str(tmp_path / 'lost.json'))
        with caplog.at_level('ERROR'):
            device.note_lost('test')
        assert (tmp_path / 'lost.json').exists()
        assert 'allocations written to' in caplog.text


class TestSerialMode:
    def test_each_submission_has_run_when_submit_returns(self):
        reason = vulkan_unavailable()
        if reason:
            pytest.skip(reason)
        serial = VulkanDevice.create(ray_tracing=False, audit='serial')
        try:
            frame = serial.begin_frame()
            serial.submit(frame, counted=False)
            assert serial.timeline.completed == serial.timeline.submitted == 1
        finally:
            serial.close()


class TestSynchronizationValidation:
    def test_a_name_that_is_no_check_is_refused(self, monkeypatch):
        reason = vulkan_unavailable()
        if reason:
            pytest.skip(reason)
        monkeypatch.setenv(VALIDATION_FEATURES_VARIABLE, 'sync,speed')
        with pytest.raises(ValueError, match='speed'):
            VulkanDevice.create(ray_tracing=False)

    def test_the_check_enables_the_layer(self, monkeypatch):
        reason = vulkan_unavailable()
        if reason:
            pytest.skip(reason)
        if not debug.validation_available():
            pytest.skip('no validation layer')
        monkeypatch.setenv(VALIDATION_FEATURES_VARIABLE, 'sync')
        checked = VulkanDevice.create(ray_tracing=False)
        try:
            assert checked.messages == []
            assert checked._messenger is not None
        finally:
            checked.close()

    def test_two_copies_into_one_buffer_with_no_barrier_between_are_reported(self, monkeypatch):
        reason = vulkan_unavailable()
        if reason:
            pytest.skip(reason)
        if not debug.validation_available():
            pytest.skip('no validation layer')
        monkeypatch.setenv(VALIDATION_FEATURES_VARIABLE, 'sync')
        checked = VulkanDevice.create(ray_tracing=False, audit='off')
        try:
            source = checked.create_buffer(BufferUsage.COPY_SRC, 64)
            target = checked.create_buffer(BufferUsage.COPY_DST, 64)
            frame = checked.begin_frame()
            for _ in range(2):
                vk.vkCmdCopyBuffer(frame.recording(), source.handle, target.handle, 1, [vk.VkBufferCopy(0, 0, 64)])
            frame.kept[source] = frame.kept[target] = None
            checked.submit(frame, counted=False)
            checked.wait_idle()
            assert any('SYNC-HAZARD-WRITE-AFTER-WRITE' in message for message in checked.messages), checked.messages
        finally:
            checked.close()


def not_yet_run(device, monkeypatch):
    """Make every submission seem not to have run yet, as one the GPU is still busy with is."""
    monkeypatch.setattr(device.timeline, 'finished', lambda number: number == 0)


class TestHostWrites:
    def test_a_buffer_a_submission_that_has_yet_to_run_uses_is_not_written_in_place(self, device, monkeypatch):
        buffer, _target, frame = staged_copy(device)
        device.submit(frame, counted=False)
        not_yet_run(device, monkeypatch)
        with pytest.raises(auditing.LifetimeError, match=r'written by the host while submission 1, which has yet to run'):
            buffer.fill(memoryview(bytes(8)), 0)

    def test_a_buffer_the_finished_submissions_used_is_written_in_place(self, device):
        buffer, _target, frame = staged_copy(device)
        device.submit(frame, counted=False)
        device.wait_idle()
        buffer.fill(memoryview(bytes(8)), 0)
        assert not device.audit.violations


class TestAccelerationStructureInputs:
    """The instances a top level structure is built from are read by a build that runs with the next submission."""

    @pytest.fixture(autouse=True)
    def _needs_acceleration_structures(self, device):
        if not (device.ray_tracing or device.ray_queries):
            pytest.skip('%s offers no VK_KHR_acceleration_structure' % (device.description,))

    @staticmethod
    def structures(device):
        positions = np.array([(0, 0, 0), (1, 0, 0), (0, 1, 0)], np.float32)
        below = acceleration.bottom_level(device, positions, np.array([(0, 1, 2)], np.uint32))[0]
        top = acceleration.TopLevel(device, 64)
        transform = np.eye(4, dtype=np.float32)
        return below, top, transform

    def test_a_bottom_level_keeps_neither_its_scratch_nor_its_vertices_once_they_are_built_from(self, device, monkeypatch):
        made = []
        create = device.create_buffer

        def noting(usage, *arguments, **keywords):
            buffer = create(usage, *arguments, **keywords)
            if usage != BufferUsage.COPY_SRC:
                made.append(weakref.ref(buffer))
            return buffer

        monkeypatch.setattr(device, 'create_buffer', noting)
        positions = np.array([(0, 0, 0), (1, 0, 0), (0, 1, 0)], np.float32)
        below = acceleration.bottom_level(device, positions, np.array([(0, 1, 2)], np.uint32))[0]
        assert len(made) == 4
        assert below.scratch is None and below.inputs == ()
        device.timeline.wait_all()
        gc.collect()
        # The structure's own storage is the one buffer left.
        assert sorted(each() is not None for each in made) == [False, False, False, True]
        assert not device.audit.violations

    def test_the_instance_buffer_is_in_use_by_the_submission_its_build_is_in(self, device):
        below, top, transform = self.structures(device)
        top.build(acceleration.instance_records([(below.address, transform, 0, 255)]), [below])
        assert top.inputs.used == device.timeline.next_number

    def test_the_instances_are_written_again_behind_the_build_that_has_yet_to_run(self, device, monkeypatch):
        below, top, transform = self.structures(device)
        records = acceleration.instance_records([(below.address, transform, 0, 255)])
        top.build(records, [below])
        frame = device.begin_frame()
        device.submit(frame, counted=False)
        not_yet_run(device, monkeypatch)
        moved = transform.copy()
        moved[3, 0] = 2.0
        top.build(acceleration.instance_records([(below.address, moved, 0, 255)]), [below])
        assert not device.audit.violations



class TestCompaction:
    """A structure that was copied into a smaller one is held by the submission that copies it, and by nothing after it."""

    @staticmethod
    def scene_with_a_structure_to_move(device):
        from OpenGLContext.render.device import RayGeometry, RayPlacement

        if not device.ray_queries:
            pytest.skip('%s offers no ray queries' % (device.description,))
        line = np.linspace(-0.4, 0.4, 41, dtype=np.float32)
        x, y = np.meshgrid(line, line)
        positions = np.stack([x, y, np.zeros_like(x)], -1).reshape(-1, 3)
        low = (np.arange(40)[:, None] * 41 + np.arange(40)[None, :]).ravel()
        indices = np.concatenate([np.stack([low, low + 1, low + 42], 1), np.stack([low, low + 42, low + 41], 1)]).astype(np.uint32)
        mesh = RayGeometry(positions, indices)
        scene = device.create_ray_scene()
        scene.set([RayPlacement(mesh, np.eye(4), data=1)])
        scene.compact()
        device.wait_idle()
        return scene, mesh

    def test_the_structure_that_was_copied_lives_until_the_submission_that_copies_it_has_run(self, device):
        scene, mesh = self.scene_with_a_structure_to_move(device)
        source = weakref.ref(scene._below[mesh])
        assert scene.compact() == 1
        assert scene._below[mesh] is not source()
        gc.collect()
        assert source() is not None, 'the uploads that copy it hold it'
        device.submit(device.begin_frame(), counted=False)
        device.wait_idle()
        gc.collect()
        device.wait_idle()
        assert source() is None
        assert not device.audit.violations

    def test_a_source_destroyed_before_the_submission_that_copies_it_is_refused(self, device):
        scene, mesh = self.scene_with_a_structure_to_move(device)
        assert scene.compact() == 1
        # What holds the uploads' resources, taken away as the frame before would have done.
        device.timeline._upload_kept.clear()  # noqa: SLF001 the list the uploads hold what they use in
        gc.collect()
        with pytest.raises(auditing.LifetimeError):
            device.submit(device.begin_frame(), counted=False)


class TestWhatUsingAResourceReads:
    def test_a_bind_group_is_read_with_its_buffers_and_a_structure_without_the_buffers_it_was_built_from(self, device):
        inputs = device.create_buffer(BufferUsage.STORAGE, 64)
        storage = device.create_buffer(BufferUsage.STORAGE, 64)
        structure, group = Thing(), Thing()
        audit = device.audit
        audit.track(structure, 'structure')
        audit.track(group, 'group')
        audit.hold(structure, [storage], [inputs])
        audit.hold(group, [structure])
        everything = audit.closure([audit.record_of(group)])
        read = audit.closure([audit.record_of(group)], reads=True)
        assert {audit.record_of(inputs), audit.record_of(storage)} <= everything
        assert audit.record_of(storage) in read
        assert audit.record_of(inputs) not in read


class TestLogMode:
    def test_a_violation_is_logged_and_the_work_goes_on(self, memory, monkeypatch, caplog):
        reason = vulkan_unavailable()
        if reason:
            pytest.skip(reason)
        logging_device = VulkanDevice.create(ray_tracing=False, audit='log', memory=memory, placement=None if memory else 'unified')
        try:
            buffer, _target, frame = staged_copy(logging_device)
            logging_device.submit(frame, counted=False)
            not_yet_run(logging_device, monkeypatch)
            with caplog.at_level('ERROR'):
                buffer.fill(memoryview(bytes(8)), 0)
            assert len(logging_device.audit.violations) == 1
            assert 'written by the host while submission 1' in caplog.text
        finally:
            monkeypatch.undo()
            logging_device.close()
