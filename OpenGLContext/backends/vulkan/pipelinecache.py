"""The pipeline cache a Vulkan device compiles through, kept between runs.

A driver compiles each pipeline's shaders when the pipeline is made, which takes
seconds for a scene with hundreds of pipelines. The driver can give the compiled
result back as an opaque blob (``vkGetPipelineCacheData``) and take it again
when a cache is made (``pInitialData``), so a second run of the same program on
the same driver compiles nothing it compiled before.

The blob is stored through :mod:`OpenGLContext.diskcache`, in the user's cache
directory, under a key made from the device's vendor, device id, driver version
and pipeline cache UUID, and the digest of the engine's shaders: a different GPU,
a driver update or another build of the shaders reads a different entry.  A
driver's cache only grows, so one kept from build to build would hold the
pipelines of all of them. ``diskcache.disable()`` turns the storing and the reading off.
"""

from __future__ import annotations

import ctypes
import logging
from typing import Any

import numpy as np
from OpenGL import vk

from OpenGLContext import diskcache
from OpenGLContext.render import slang

__all__ = ['HEADER_SIZE', 'compiled', 'compiled_size', 'entry_key', 'header_matches', 'load', 'save']

log = logging.getLogger(__name__)

#: ``VkPipelineCacheHeaderVersionOne``: length, version, vendor, device and the 16-byte cache UUID.
HEADER_SIZE = 32
#: The most the cache's directory holds of pipeline blobs, one per device, driver and build of the shaders the user has run.
LIMIT = 512 * 1024 * 1024


def _store() -> diskcache.DiskCache:
    return diskcache.default('vulkan-pipelines', LIMIT)


def entry_key(properties: Any) -> str:
    """The name a device's blob is stored under: its vendor, device, driver version and cache UUID, and the engine's shaders."""
    return _store().key(
        'vulkan-pipeline-cache', int(properties.vendorID), int(properties.deviceID),
        int(properties.driverVersion), bytes(properties.pipelineCacheUUID), slang.digest(slang.SLANG_DIR))


def compiled_size(device: Any, cache: Any) -> int:
    """The most bytes the driver has for the ``VkPipelineCache`` ``cache`` of the ``VkDevice`` ``device``.

    :func:`compiled` can be shorter: Mesa's lavapipe gives 32 for an empty cache and writes 20.
    """
    size = ctypes.c_size_t(0)
    vk.vkGetPipelineCacheData(device, cache, size, None)
    return int(size.value)


def compiled(device: Any, cache: Any) -> np.ndarray:
    """What the driver has compiled into ``cache``, as an array of bytes.

    The driver writes into the array, so a thread that calls this leaves the interpreter to the others: the ``bytes``
    the command answers when it is given no buffer is a copy made while holding the interpreter, a tenth of a second for
    a cache of 400 MB.
    """
    while True:
        size = ctypes.c_size_t(compiled_size(device, cache))
        data = np.empty(size.value, 'u1')
        if vk.vkGetPipelineCacheData(device, cache, size, data) != vk.VK_INCOMPLETE:
            return data[:size.value]
        # A pipeline made since the size was asked for has made the cache larger.


def header_matches(data: bytes, properties: Any) -> bool:
    """Whether ``data`` begins with the header of a cache this device's driver wrote.

    The driver checks the same fields and refuses a cache that is not its own; the
    check here keeps bytes that are not a pipeline cache at all from reaching it.
    """
    if len(data) < HEADER_SIZE:
        return False
    length, version, vendor, device = (int.from_bytes(data[at:at + 4], 'little') for at in (0, 4, 8, 12))
    return (
        length == HEADER_SIZE and version == 1
        and vendor == int(properties.vendorID) and device == int(properties.deviceID)
        and data[16:HEADER_SIZE] == bytes(properties.pipelineCacheUUID))


def load(properties: Any) -> bytes:
    """The blob an earlier run stored for this device, or empty bytes where there is none usable."""
    store = _store()
    if not store.enabled:
        return b''
    found = store.load(entry_key(properties))
    if found is None:
        return b''
    data = found.arrays['data'].tobytes()
    if not header_matches(data, properties):
        log.warning('Stored Vulkan pipeline cache does not match the device; compiling afresh')
        return b''
    return data


def save(properties: Any, data: bytes | np.ndarray) -> bool:
    """Store ``data`` as this device's blob; False when the cache is disabled or the write failed."""
    store = _store()
    if not store.enabled or not header_matches(bytes(data[:HEADER_SIZE]), properties):
        return False
    return store.store(entry_key(properties), diskcache.Entry({'data': np.frombuffer(data, 'u1')}))
