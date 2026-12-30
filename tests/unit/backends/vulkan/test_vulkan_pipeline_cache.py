"""The pipeline cache a Vulkan device keeps between runs.

The header and storage checks need no device.  The device checks run on lavapipe
or a GPU, whichever is present, and skip where there is neither.
"""

import struct
import threading
from types import SimpleNamespace

import pytest

from OpenGLContext import diskcache

pytest.importorskip('OpenGL.vk')

from OpenGL import vk  # noqa: E402 after the skip
from OpenGLContext.backends.vulkan import pipelinecache  # noqa: E402 after the skip
from OpenGLContext.backends.vulkan.device import VulkanDevice  # noqa: E402 after the skip
from OpenGLContext.render import slang  # noqa: E402 after the skip


def properties_of(vendor=0x10DE, device=0x2486, driver=0x1234, uuid=bytes(range(16))):
    return SimpleNamespace(vendorID=vendor, deviceID=device, driverVersion=driver, pipelineCacheUUID=uuid)


def blob_for(properties, payload=b''):
    header = struct.pack('<IIII', pipelinecache.HEADER_SIZE, 1, properties.vendorID, properties.deviceID)
    return header + bytes(properties.pipelineCacheUUID) + payload


class TestTheHeader:
    def test_a_blob_the_device_wrote_matches(self):
        properties = properties_of()
        assert pipelinecache.header_matches(blob_for(properties, b'compiled'), properties)

    @pytest.mark.parametrize('other', [
        {'vendor': 0x1002}, {'device': 0x1}, {'uuid': bytes(16)},
    ])
    def test_a_blob_of_another_device_does_not(self, other):
        assert not pipelinecache.header_matches(blob_for(properties_of(**other)), properties_of())

    def test_a_blob_cut_short_or_not_a_cache_does_not(self):
        properties = properties_of()
        assert not pipelinecache.header_matches(blob_for(properties)[:20], properties)
        assert not pipelinecache.header_matches(b'x' * 64, properties)

    def test_a_blob_of_another_header_version_does_not(self):
        properties = properties_of()
        blob = bytearray(blob_for(properties))
        blob[4:8] = struct.pack('<I', 2)
        assert not pipelinecache.header_matches(bytes(blob), properties)


class TestTheStoredBlob:
    def test_a_saved_blob_is_loaded_back(self):
        properties = properties_of()
        blob = blob_for(properties, b'compiled shaders')
        assert pipelinecache.save(properties, blob)
        assert pipelinecache.load(properties) == blob

    def test_a_device_with_nothing_stored_loads_nothing(self):
        assert pipelinecache.load(properties_of()) == b''

    @pytest.mark.parametrize('other', [
        {'vendor': 1}, {'device': 1}, {'driver': 0x1235}, {'uuid': bytes(16)},
    ])
    def test_each_property_of_the_device_names_its_own_blob(self, other):
        properties = properties_of()
        pipelinecache.save(properties, blob_for(properties, b'compiled'))
        assert pipelinecache.load(properties_of(**other)) == b''

    def test_bytes_that_are_not_this_devices_cache_are_not_stored(self):
        properties = properties_of()
        assert not pipelinecache.save(properties, b'not a cache' * 8)
        assert pipelinecache.load(properties) == b''

    def test_a_stored_blob_of_the_wrong_header_is_not_given_to_the_driver(self):
        properties = properties_of()
        key = pipelinecache.entry_key(properties)
        import numpy as np
        diskcache.default('vulkan-pipelines').store(key, diskcache.Entry({'data': np.zeros(64, 'u1')}))
        assert pipelinecache.load(properties) == b''

    def test_nothing_is_stored_or_read_while_the_cache_is_disabled(self):
        properties = properties_of()
        blob = blob_for(properties, b'compiled')
        pipelinecache.save(properties, blob)
        diskcache.disable()
        try:
            assert pipelinecache.load(properties) == b''
            assert not pipelinecache.save(properties, blob)
        finally:
            diskcache.enable()


class TestAnotherBuildOfTheShaders:
    def test_its_pipelines_are_stored_apart(self, monkeypatch):
        """A driver's cache only grows, so one kept across shader builds holds every pipeline of every build."""
        properties = properties_of()
        monkeypatch.setattr(slang, 'digest', lambda directory: 'one build')
        first = pipelinecache.entry_key(properties)
        assert first == pipelinecache.entry_key(properties)
        monkeypatch.setattr(slang, 'digest', lambda directory: 'another build')
        assert pipelinecache.entry_key(properties) != first


@pytest.fixture
def device(open_vulkan_device):
    with open_vulkan_device(prefer='', ray_tracing=False) as made:
        yield made


class TestTheDevicesCache:
    def test_the_driver_takes_the_blob_an_earlier_run_stored(self, device, monkeypatch):
        properties = device.properties
        empty = bytes(vk.vkGetPipelineCacheData(device.handle, device.pipeline_cache))
        if len(empty) < pipelinecache.HEADER_SIZE:
            # Mesa 26.2's lavapipe writes the header and reports 20 bytes of it.
            pytest.skip('this driver reports %d bytes of the %d byte pipeline cache header' % (len(empty), pipelinecache.HEADER_SIZE))
        assert pipelinecache.header_matches(empty, properties)
        pipelinecache.save(properties, empty)
        second = VulkanDevice.create(ray_tracing=False)
        try:
            assert second._cache_baseline == len(empty)
        finally:
            second.close()

    def test_a_cache_grown_past_what_was_loaded_is_stored_at_close(self, device, monkeypatch):
        properties = device.properties
        grown = blob_for(properties, b'more compiled shaders')
        real = pipelinecache.compiled
        monkeypatch.setattr(pipelinecache, 'compiled', lambda handle, cache: grown)
        assert device.save_pipeline_cache()
        monkeypatch.setattr(pipelinecache, 'compiled', real)
        assert pipelinecache.load(properties) == grown

    def test_a_cache_that_gained_nothing_is_not_written_again(self, device, monkeypatch):
        grown = blob_for(device.properties, b'compiled')
        monkeypatch.setattr(pipelinecache, 'compiled', lambda handle, cache: grown)
        assert device.save_pipeline_cache()
        assert not device.save_pipeline_cache()

    def test_an_empty_cache_is_not_written(self, device):
        assert not device.save_pipeline_cache()
        assert pipelinecache.load(device.properties) == b''

    def test_a_closed_device_saves_nothing(self, device):
        device.close()
        assert not device.save_pipeline_cache()


class TestPipelinesCompiledThroughIt:
    def test_a_pipeline_made_on_a_driver_that_keeps_them_grows_the_cache(self, device):
        import shutil

        if device.software:
            pytest.skip('this software rasteriser puts nothing in the pipeline cache')
        if not (shutil.which('glslangValidator') or shutil.which('glslang')):
            pytest.skip('no GLSL to SPIR-V compiler')
        from tests.helpers.vulkan_device import pipeline_of

        pipeline_of(device)
        assert device.save_pipeline_cache()
        assert len(pipelinecache.load(device.properties)) == device._cache_baseline


class TestSavedBeforeTheProcessEnds:
    """A bounded run ends through ``processexit.flush_and_exit``, which skips ``close()``."""

    @staticmethod
    def grown(device, monkeypatch):
        blob = blob_for(device.properties, b'compiled shaders')
        monkeypatch.setattr(pipelinecache, 'compiled', lambda handle, cache: blob)
        return blob

    def test_the_exit_path_stores_the_cache(self, device, monkeypatch):
        from OpenGLContext import processexit

        blob = self.grown(device, monkeypatch)
        monkeypatch.setattr('os._exit', lambda code: None)
        processexit.flush_and_exit(0)
        assert pipelinecache.load(device.properties) == blob

    def test_a_closed_device_is_no_longer_called_at_exit(self, device):
        from OpenGLContext import processexit

        assert any(hook.callback() == device.save_pipeline_cache for hook in processexit._HOOKS)
        device.close()
        assert not any(hook.callback() == device.save_pipeline_cache for hook in processexit._HOOKS)

    def test_the_cache_is_stored_once_pipelines_stop_being_made(self, device, monkeypatch):
        import shutil

        if not (shutil.which('glslangValidator') or shutil.which('glslang')):
            pytest.skip('no GLSL to SPIR-V compiler')
        from tests.helpers.vulkan_device import pipeline_of

        pipeline_of(device)
        blob = self.grown(device, monkeypatch)
        device.pipeline_quiet = 3600.0
        device.submit(device.begin_frame())
        device.wait_for_store()
        assert pipelinecache.load(device.properties) == b''  # pipelines were made a moment ago
        device.pipeline_quiet = 0.0
        device.submit(device.begin_frame())
        device.wait_for_store()
        assert pipelinecache.load(device.properties) == blob

    def test_a_quiet_cache_that_did_not_grow_is_asked_for_once(self, device, monkeypatch):
        import shutil

        if not (shutil.which('glslangValidator') or shutil.which('glslang')):
            pytest.skip('no GLSL to SPIR-V compiler')
        from tests.helpers.vulkan_device import pipeline_of

        pipeline_of(device)
        asked = []
        real = pipelinecache.compiled
        monkeypatch.setattr(pipelinecache, 'compiled', lambda handle, cache: asked.append(1) or real(handle, cache))
        device.pipeline_quiet = 0.0
        for _ in range(3):
            device.submit(device.begin_frame())
        device.wait_for_store()
        assert len(asked) == 1


class TestStoredBesideTheFrames:
    """The store a submitted frame starts reads the cache from the driver and writes it on a thread of its own."""

    @pytest.fixture
    def held(self, device, monkeypatch):
        """``device`` with a pipeline to store, whose write waits until the event given back is set."""
        may_write, written = threading.Event(), []

        def save(properties, data):
            assert may_write.wait(30.0)
            written.append(threading.current_thread())
            return True

        monkeypatch.setattr(pipelinecache, 'compiled',
                            lambda handle, cache: blob_for(device.properties, b'compiled shaders'))
        monkeypatch.setattr(pipelinecache, 'save', save)
        device.pipeline_quiet = 0.0
        device.pipeline_made()
        yield may_write, written
        may_write.set()
        device.wait_for_store()

    def test_a_frame_does_not_wait_for_the_write(self, device, held):
        may_write, written = held
        device.submit(device.begin_frame())
        assert not written  # submit returned with the write still held
        may_write.set()
        device.wait_for_store()
        assert len(written) == 1
        assert written[0] is not threading.current_thread()

    def test_pipelines_made_during_a_write_are_stored_after_it(self, device, held, monkeypatch):
        may_write, written = held
        device.store_rest = 0.0
        device.submit(device.begin_frame())
        device.pipeline_made()
        device.submit(device.begin_frame())  # one write at a time: this frame starts none
        monkeypatch.setattr(pipelinecache, 'compiled',
                            lambda handle, cache: blob_for(device.properties, b'compiled shaders and more'))
        may_write.set()
        device.wait_for_store()
        assert len(written) == 1
        device.submit(device.begin_frame())
        device.wait_for_store()
        assert len(written) == 2

    def test_closing_the_device_waits_for_the_write(self, device, held):
        may_write, written = held
        device.submit(device.begin_frame())
        threading.Timer(0.05, may_write.set).start()
        device.close()
        assert len(written) == 1

    def test_a_write_that_fails_is_logged_and_the_frames_go_on(self, device, monkeypatch, caplog):
        def fail(handle, cache):
            raise vk.VkError(vk.VK_ERROR_OUT_OF_HOST_MEMORY, 'vkGetPipelineCacheData')

        monkeypatch.setattr(pipelinecache, 'compiled', fail)
        device.pipeline_quiet = 0.0
        device.pipeline_made()
        device.submit(device.begin_frame())
        device.wait_for_store()
        device.store_rest = 0.0
        for _ in range(3):
            device.submit(device.begin_frame())
            device.wait_for_store()
        assert caplog.text.count('the pipeline cache was not stored') == 1
        assert device._pipelines_stored == device._pipelines_made  # tried again once another pipeline is made

    def test_a_store_that_fails_as_the_device_closes_leaves_it_closed(self, device, monkeypatch, caplog):
        def fail(handle, cache):
            raise vk.VkError(vk.VK_ERROR_OUT_OF_HOST_MEMORY, 'vkGetPipelineCacheData')

        monkeypatch.setattr(pipelinecache, 'compiled', fail)
        device.close()
        assert device._closed
        assert 'the pipeline cache was not stored' in caplog.text

    def test_a_frame_waits_between_stores_in_proportion_to_what_the_last_took(self, device, held, monkeypatch):
        may_write, written = held
        may_write.set()
        device.store_rest = 1e9
        device.submit(device.begin_frame())
        device.wait_for_store()
        device.pipeline_made()
        device.submit(device.begin_frame())
        device.wait_for_store()
        assert len(written) == 1
        device._next_store = 0.0  # the rest has passed
        monkeypatch.setattr(pipelinecache, 'compiled',
                            lambda handle, cache: blob_for(device.properties, b'compiled shaders and more'))
        device.submit(device.begin_frame())
        device.wait_for_store()
        assert len(written) == 2


class TestReadIntoABuffer:
    def test_it_is_what_the_command_answers(self, device):
        answered = bytes(vk.vkGetPipelineCacheData(device.handle, device.pipeline_cache))
        assert pipelinecache.compiled(device.handle, device.pipeline_cache).tobytes() == answered
        assert pipelinecache.compiled_size(device.handle, device.pipeline_cache) >= len(answered)

    def test_a_driver_that_writes_less_than_the_size_it_gave_is_read_to_what_it_wrote(self, monkeypatch):
        def command(handle, cache, size, data):
            if data is None:
                size.value = 32
            else:
                size.value = 20
                data[:20] = 7
            return vk.VK_SUCCESS

        monkeypatch.setattr(vk, 'vkGetPipelineCacheData', command)
        assert pipelinecache.compiled(None, None).tolist() == [7] * 20

    def test_a_cache_that_grew_since_its_size_was_asked_for_is_read_again(self, monkeypatch):
        sizes = iter([3, 5])
        wanted = []

        def command(handle, cache, size, data):
            if data is None:
                size.value = next(sizes)
                return vk.VK_SUCCESS
            wanted.append(size.value)
            data[:] = 7
            return vk.VK_INCOMPLETE if size.value == 3 else vk.VK_SUCCESS

        monkeypatch.setattr(vk, 'vkGetPipelineCacheData', command)
        assert pipelinecache.compiled(None, None).tolist() == [7] * 5
        assert wanted == [3, 5]
