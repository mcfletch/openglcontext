"""The pipeline cache a Vulkan device compiles through, kept between runs.

A driver compiles each pipeline's shaders when the pipeline is made, which takes
seconds for a scene with hundreds of pipelines. The driver can give the compiled
result back as an opaque blob (``vkGetPipelineCacheData``) and take it again
when a cache is made (``pInitialData``), so a second run of the same program on
the same driver compiles nothing it compiled before.

The blob is stored through :mod:`OpenGLContext.diskcache`, in the user's cache
directory, under a key made from the device's vendor, device id, driver version
and pipeline cache UUID: a different GPU or a driver update reads a different
entry. ``diskcache.disable()`` turns the storing and the reading off.
"""

from __future__ import annotations

import logging
from typing import Any

import numpy as np

from OpenGLContext import diskcache

__all__ = ['HEADER_SIZE', 'entry_key', 'header_matches', 'load', 'save']

log = logging.getLogger(__name__)

#: ``VkPipelineCacheHeaderVersionOne``: length, version, vendor, device and the 16-byte cache UUID.
HEADER_SIZE = 32
#: The most the cache's directory holds of pipeline blobs, one per device and driver the user has run.
LIMIT = 512 * 1024 * 1024


def _store() -> diskcache.DiskCache:
    return diskcache.default('vulkan-pipelines', LIMIT)


def entry_key(properties: Any) -> str:
    """The name a device's blob is stored under: its vendor, device, driver version and cache UUID."""
    return _store().key(
        'vulkan-pipeline-cache', int(properties.vendorID), int(properties.deviceID),
        int(properties.driverVersion), bytes(properties.pipelineCacheUUID))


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


def save(properties: Any, data: bytes) -> bool:
    """Store ``data`` as this device's blob; False when the cache is disabled or the write failed."""
    store = _store()
    if not store.enabled or not header_matches(data, properties):
        return False
    return store.store(entry_key(properties), diskcache.Entry({'data': np.frombuffer(data, 'u1')}))
