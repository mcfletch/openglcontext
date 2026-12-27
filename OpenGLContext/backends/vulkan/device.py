"""A render device over Vulkan 1.3, through ``OpenGL.vk``.

:class:`VulkanDevice` implements :class:`~OpenGLContext.render.device.Device`.
Programs are SPIR-V, which :mod:`~OpenGLContext.render.slang` builds, or WGSL
or Vulkan GLSL (``layout(set = group, binding = slot)``, separate textures and samplers),
translated to SPIR-V as a pipeline is made; see
:mod:`OpenGLContext.backends.vulkan.shaders`.  Clip space is the device
interface's: y up and depth 0 to 1, which a viewport of negative height gives.
Rendering is dynamic rendering, with no render pass objects.

The device is chosen as the other offscreen backends choose one:
``OPENGLCONTEXT_VULKAN_ADAPTER`` names it by ``software``, ``hardware`` or text
in its name, joined by ``:``, and ``LIBGL_ALWAYS_SOFTWARE`` asks for the
software rasteriser (lavapipe).  ``OPENGLCONTEXT_VULKAN_VALIDATION=1`` enables
the Khronos validation layer, whose errors collect in
:attr:`VulkanDevice.messages`.

Where the device offers ray queries they are enabled and :attr:`VulkanDevice.ray_queries` is true; see
:mod:`OpenGLContext.backends.vulkan.acceleration`.

Resources share blocks of device memory (:mod:`~OpenGLContext.backends.vulkan.memory`), and a buffer is placed in the memory its use asks for (:mod:`~OpenGLContext.backends.vulkan.placement`).

:meth:`VulkanDevice.submit` does not wait: up to :attr:`VulkanDevice.frames_in_flight`
frames run while the host records the next.  What the host writes meanwhile is
staged behind them (:mod:`~OpenGLContext.backends.vulkan.submission`).
"""
from __future__ import annotations

import collections
import contextlib
import dataclasses
import itertools
import logging
import time
import weakref
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any, Callable, Optional, cast

import numpy as np
from OpenGL import vk
from OpenGL.vk import debug

from OpenGLContext import nativecore, processexit, renderoptions
from OpenGLContext.backends.vulkan import formats, shaders
from OpenGLContext.backends.vulkan import audit as auditing
from OpenGLContext.backends.vulkan import commands as recorders
from OpenGLContext.backends.vulkan import pipelinecache
from OpenGLContext.backends.vulkan import quirks as driver_quirks
from OpenGLContext.backends.vulkan.audit import ints_of as ints_of_native
from OpenGLContext.backends.vulkan.acceleration import VulkanRayScene, scratch_alignment
from OpenGLContext.backends.vulkan.memory import Allocation, MemoryPool
from OpenGLContext.backends.vulkan.placement import (
    HOST_VISIBLE, LAYOUTS, PLACEMENTS, Backing, Kind, MemoryLayout, choose, kind_of)
from OpenGLContext.backends.vulkan.submission import Timeline, noting_loss
from OpenGLContext.render.device import (
    AccelerationBinding, BindGroup, BindingKind, BindingLayout, Buffer, BufferBinding, BufferHint, BufferUsage, CompareFunction,
    ComputePassEncoder, ComputePipelineDescription, Device, DeviceClosed, DeviceUnavailable, FilterMode, Frame,
    GpuTimer, MeshDraw, MeshPlan, MeshSet, OcclusionQueries, RunPlan, IndexFormat, MipmapMode, Pipeline, PipelineDescription, Program, ProgramDescription, RayScene, Readback,
    RenderPassEncoder, Sampler, SamplerBinding, ShaderStage, Texture, TextureBinding, TextureFormat,
    TextureTableBinding, TextureUsage, WrapMode,
)

if TYPE_CHECKING:
    from OpenGLContext.render.framelist import FramePass

log = logging.getLogger(__name__)

__all__ = [
    'ADAPTER_VARIABLE', 'QUERY_EXTENSIONS', 'SURFACE_EXTENSIONS', 'VALIDATION_FEATURES', 'VALIDATION_FEATURES_VARIABLE',
    'VALIDATION_VARIABLE', 'VulkanBuffer', 'VulkanDevice', 'VulkanSwapImage', 'VulkanTexture', 'choose_adapter', 'timestamp_ticks',
]

#: Names the physical device: ``software``, ``hardware`` or text in its name, joined by ``:``.
ADAPTER_VARIABLE = 'OPENGLCONTEXT_VULKAN_ADAPTER'

#: Enables the Khronos validation layer where it is installed.
VALIDATION_VARIABLE = 'OPENGLCONTEXT_VULKAN_VALIDATION'

#: Names where the device's buffers are placed (:mod:`~OpenGLContext.backends.vulkan.placement`): ``auto``, ``discrete`` or ``unified``.
PLACEMENT_VARIABLE = 'OPENGLCONTEXT_VULKAN_PLACEMENT'

#: Names a memory layout of a discrete card (:data:`~OpenGLContext.backends.vulkan.placement.LAYOUTS`) that the device places its buffers by,
#: whatever memory it has, and takes ``auto`` placement as ``discrete``.
MEMORY_VARIABLE = 'OPENGLCONTEXT_VULKAN_MEMORY'

#: Names the extra checks the validation layer makes, joined by ``,``: ``sync`` for hazards between commands and submissions.
#: Setting it enables the layer.
VALIDATION_FEATURES_VARIABLE = 'OPENGLCONTEXT_VULKAN_VALIDATION_FEATURES'

#: The layer's feature each name in :data:`VALIDATION_FEATURES_VARIABLE` turns on.
VALIDATION_FEATURES = {
    'sync': vk.VK_VALIDATION_FEATURE_ENABLE_SYNCHRONIZATION_VALIDATION_EXT,
}

#: The instance extension each kind of window surface is made with.
SURFACE_EXTENSIONS = {
    'headless': 'VK_EXT_headless_surface', 'windows': 'VK_KHR_win32_surface',
    'x11': 'VK_KHR_xlib_surface', 'wayland': 'VK_KHR_wayland_surface',
}

#: What ray queries need.
QUERY_EXTENSIONS = ('VK_KHR_acceleration_structure', 'VK_KHR_ray_query', 'VK_KHR_deferred_host_operations')
#: What a fragment shading rate other than every pixel needs.
SHADING_RATE_EXTENSION = 'VK_KHR_fragment_shading_rate'

_FILTER_WORDS = {'nearest': FilterMode.NEAREST, 'linear': FilterMode.LINEAR}
_WRAP_WORDS = {'repeat': WrapMode.REPEAT, 'clamp': WrapMode.CLAMP_TO_EDGE, 'mirror': WrapMode.MIRROR_REPEAT}


def timestamp_ticks(begin: int, end: int, valid_bits: int) -> Optional[int]:
    """The ticks from the timestamp ``begin`` to the later ``end``; ``None`` where they are no interval.

    A queue family writes ``valid_bits`` of the 64 bits of a result (``timestampValidBits``) and the bits above them are undefined, so
    both are masked to the valid bits and the counter wraps at that width: ``end`` below ``begin`` is a wrap, and the difference is
    taken modulo it.  A counter of 64 bits does not wrap in any run, so there an ``end`` below ``begin`` is no interval, and a queue
    family of no valid bits writes no timestamps.
    """
    if not 0 < valid_bits <= 64:
        return None
    mask = (1 << valid_bits) - 1
    begin, end = int(begin) & mask, int(end) & mask
    if valid_bits == 64 and end < begin:
        return None
    return (end - begin) & mask


def served_platforms(platforms: frozenset[str], driver_id: int) -> frozenset[str]:
    """Those of the loader's ``platforms`` that the driver ``driver_id`` makes surfaces for.

    The loader lists VK_EXT_headless_surface where any installed driver has it.  NVIDIA's does not,
    and segfaults in every query of such a surface.
    """
    if driver_id == vk.VK_DRIVER_ID_NVIDIA_PROPRIETARY:
        return platforms - {'headless'}
    return platforms


def _driver_id(physical: Any) -> int:
    driver = vk.VkPhysicalDeviceDriverProperties()
    vk.vkGetPhysicalDeviceProperties2(physical, vk.VkPhysicalDeviceProperties2(pNext=driver))
    return int(driver.driverID)


def _is_software(properties: Any) -> bool:
    return bool(properties.deviceType == vk.VK_PHYSICAL_DEVICE_TYPE_CPU)


#: How soon a device kind is taken when nothing is asked: a discrete GPU, an integrated one, a virtual one, anything else, a CPU rasteriser.
_KIND_ORDER = (
    int(vk.VK_PHYSICAL_DEVICE_TYPE_DISCRETE_GPU), int(vk.VK_PHYSICAL_DEVICE_TYPE_INTEGRATED_GPU),
    int(vk.VK_PHYSICAL_DEVICE_TYPE_VIRTUAL_GPU), int(vk.VK_PHYSICAL_DEVICE_TYPE_OTHER), int(vk.VK_PHYSICAL_DEVICE_TYPE_CPU),
)


def _kind_rank(properties: Any) -> int:
    kind = int(properties.deviceType)
    return _KIND_ORDER.index(kind) if kind in _KIND_ORDER else len(_KIND_ORDER)


def choose_adapter(candidates: Sequence[tuple[Any, Any]], prefer: str = '') -> tuple[Any, Any]:
    """The ``(physical device, properties)`` to use among ``candidates``; :class:`DeviceUnavailable` naming them otherwise.

    ``prefer`` is words joined by ``:``: ``software`` (a CPU rasteriser), ``hardware`` (anything
    else) or text in a device name.  :data:`ADAPTER_VARIABLE` outranks it, and with neither,
    ``LIBGL_ALWAYS_SOFTWARE`` asks for ``software``.  With nothing asked, a discrete GPU is taken
    before an integrated one and either before a CPU rasteriser; devices of one kind keep the order
    the driver lists them in.
    """
    asked = (renderoptions.env_text(ADAPTER_VARIABLE) or prefer).strip().lower()
    if not asked and renderoptions.env_flag('LIBGL_ALWAYS_SOFTWARE', False):
        asked = 'software'
    pool = sorted(candidates, key=lambda candidate: _kind_rank(candidate[1]))
    for word in filter(None, asked.split(':')):
        if word == 'software':
            pool = [each for each in pool if _is_software(each[1])]
        elif word == 'hardware':
            pool = [each for each in pool if not _is_software(each[1])]
        else:
            pool = [each for each in pool if word in each[1].deviceName.decode('utf-8', 'replace').lower()]
    if not pool:
        listed = ', '.join(each[1].deviceName.decode('utf-8', 'replace') for each in candidates) or 'none'
        raise DeviceUnavailable('no Vulkan 1.3 device matches %r; devices: %s' % (asked or 'any', listed))
    return pool[0]


def available_adapters() -> list[tuple[str, bool]]:
    """``(name, is a CPU rasteriser)`` of each Vulkan 1.3 device; :class:`DeviceUnavailable` where there is none.

    Makes an instance and no device.
    """
    if not vk.loader_available():
        raise DeviceUnavailable('no Vulkan loader (libvulkan) can be opened')
    if vk.instance_version() < vk.VK_API_VERSION_1_3:
        raise DeviceUnavailable('the Vulkan loader provides %s; 1.3 is needed'
                                % (vk.version_string(vk.instance_version()),))
    try:
        instance = vk.vkCreateInstance(vk.VkInstanceCreateInfo(
            pApplicationInfo=vk.VkApplicationInfo(pEngineName='OpenGLContext', apiVersion=vk.VK_API_VERSION_1_3)))
    except vk.VkError as err:
        raise DeviceUnavailable('no Vulkan instance: %s' % (err,)) from err
    try:
        found = []
        for physical in vk.vkEnumeratePhysicalDevices(instance):
            properties = vk.vkGetPhysicalDeviceProperties(physical)
            if properties.apiVersion >= vk.VK_API_VERSION_1_3:
                found.append((properties.deviceName.decode('utf-8', 'replace'), _is_software(properties)))
    except vk.VkError as err:
        raise DeviceUnavailable('the Vulkan devices cannot be listed: %s' % (err,)) from err
    finally:
        vk.vkDestroyInstance(instance)
    if not found:
        raise DeviceUnavailable('no Vulkan 1.3 device')
    return found


#: The most textures a table slot of this device is made with; the descriptor pools are sized by it.
TEXTURE_TABLE_LIMIT = 4096


class VulkanDevice(Device):
    """A Vulkan device with one graphics and compute queue."""

    api = 'vulkan'
    shader_language = 'spirv'
    #: How many submitted frames may be running or waiting to when :meth:`submit` returns.
    frames_in_flight = 2
    #: Seconds without a new pipeline after which a submitted frame stores the pipeline cache (:meth:`save_pipeline_cache`).
    pipeline_quiet = 2.0

    def __init__(self, instance: Any, messenger: Any, physical: Any, properties: Any,
                 surface_platforms: frozenset[str] = frozenset(),
                 ray_queries: bool = False, audit: Optional[str] = None, placement: str = 'auto',
                 memory: Optional[MemoryLayout] = None) -> None:
        self.instance = instance
        #: The kinds of window surface the device presents to; empty where it was not made for one.
        self.surface_platforms = surface_platforms
        self._messenger = messenger
        self.physical = physical
        self.properties = properties
        self.software = _is_software(properties)
        self.description = '%s (Vulkan %s)' % (
            properties.deviceName.decode('utf-8', 'replace'), vk.version_string(properties.apiVersion))
        limits = properties.limits
        self.uniform_alignment = max(16, int(limits.minUniformBufferOffsetAlignment))
        self.storage_limit = int(limits.maxStorageBufferRange)
        self.storage_stage_limit = int(limits.maxPerStageDescriptorStorageBuffers)
        self.texture_stage_limit = int(limits.maxPerStageDescriptorSampledImages)
        self.ray_queries = ray_queries
        self.memory_properties = vk.vkGetPhysicalDeviceMemoryProperties(physical)
        real_layout = MemoryLayout.of(self.memory_properties)
        #: The memory types buffers are placed among: the device's own, or the layout of ``memory`` standing in for them.
        self.memory_layout = real_layout if memory is None else memory
        self._backing = None if memory is None else Backing(memory, real_layout)
        #: Whether the device has memory of its own, in which what a shader reads is placed in device-local memory and written through staging.
        self.discrete = placement == 'discrete' or (placement == 'auto' and (
            memory is not None or int(properties.deviceType) == int(vk.VK_PHYSICAL_DEVICE_TYPE_DISCRETE_GPU)))
        #: The blocks of device memory resources are placed in.
        self.memory = MemoryPool(self._allocate_block, self._free_block)
        self._serials = itertools.count()
        self._live: dict[int, Callable[[], None]] = {}
        self._retired: collections.deque[int] = collections.deque()
        self._lost: Optional[str] = None
        self._closed = False
        self._leaked = False
        #: What was left undestroyed while a submission ran (:meth:`after_settling`).
        self._unsettled: list[Callable[[], None]] = []
        #: What frames collected without being submitted had recorded, put here as they are collected, which may be on any thread.
        self._abandoned: collections.deque[_OpenFrame] = collections.deque()
        #: The record of what the device's resources are and which submissions use them, None unless ``OPENGLCONTEXT_VULKAN_AUDIT`` is on.
        self.audit: Optional[auditing.DeviceAudit] = None
        self._programs: dict[ProgramDescription, _VulkanProgram] = {}
        self._descriptor_pools: list[Any] = []
        #: The positions in :attr:`_descriptor_pools` of the pools that refused the last set asked of them, until a set of theirs is freed.
        self._full_pools: set[int] = set()
        self._set_layouts: dict[tuple[BindingLayout, ...], Any] = {}
        #: Whether the device offers each depth format as an attachment, asked once.
        self._depth_formats: dict[TextureFormat, bool] = {}
        #: The rendering infos of the passes drawn, by what they draw to (:meth:`rendering_info`).
        self._rendering_infos: dict[tuple[Any, ...], Any] = {}
        self.texture_table_size = _texture_table_size(physical, limits)
        #: The most records one multi-draw command takes.
        self.most_draws = max(1, int(limits.maxDrawIndirectCount))
        self.family = self._queue_family(physical)
        # What an environment variable can refuse is read before anything is made.
        #: The names of the rows of :data:`~OpenGLContext.backends.vulkan.quirks.QUIRKS` that hold for this driver, as ``OPENGLCONTEXT_VULKAN_QUIRKS`` leaves them.
        self.quirks = self._driver_quirks(physical, properties)
        mode = auditing.audit_mode(audit)
        self.handle = self._create_device()
        #: None until made, as is :attr:`command_pool`, so that a failure destroys what there is.
        self.pipeline_cache: Any = None
        self.command_pool: Any = None
        try:
            self._make_on_device(mode)
        except BaseException:
            self._destroy_made()
            raise
        # A bounded run ends the process through flush_and_exit, which skips close().  Registered once nothing can fail.
        processexit.at_exit(self.save_pipeline_cache)

    def _make_on_device(self, mode: str) -> None:
        """Make what the device owns once there is a ``VkDevice``; ``mode`` is the audit's (:func:`~OpenGLContext.backends.vulkan.audit.audit_mode`)."""
        physical, properties, limits, ray_queries = self.physical, self.properties, self.properties.limits, self.ray_queries
        self.queue = vk.vkGetDeviceQueue(self.handle, self.family, 0)
        #: What the driver compiled the pipelines it made with, read from the last run's and written back at :meth:`close`.
        self.pipeline_cache, self._cache_baseline = self._create_pipeline_cache()
        self._pipelines_made = 0
        self._pipelines_stored = 0
        self._last_pipeline = time.monotonic()
        self.scratch_alignment = scratch_alignment(self) if ray_queries else 1
        families = vk.vkGetPhysicalDeviceQueueFamilyProperties(physical)
        #: Whether the queue writes the timestamps a GPU timer reads.
        self.timestamps = families[self.family].timestampValidBits > 0
        #: How many of the 64 bits of a timestamp the queue writes; :func:`timestamp_ticks` reads two of them.
        self.timestamp_bits = int(families[self.family].timestampValidBits)
        #: The colour and depth images of the reset pass of :data:`~OpenGLContext.backends.vulkan.quirks.COLOUR_ONLY_AFTER_DEPTH`, made when first needed.
        self._reset_images: Optional[tuple[VulkanTexture, VulkanTexture]] = None
        self.timestamp_period = float(limits.timestampPeriod)
        self.command_pool = vk.vkCreateCommandPool(self.handle, vk.VkCommandPoolCreateInfo(
            queueFamilyIndex=self.family, flags=vk.VK_COMMAND_POOL_CREATE_RESET_COMMAND_BUFFER_BIT))
        # What every command buffer is allocated and begun with, made once.
        self._allocation = vk.VkCommandBufferAllocateInfo(
            commandPool=self.command_pool, level=vk.VK_COMMAND_BUFFER_LEVEL_PRIMARY, commandBufferCount=1)
        self._beginning = vk.VkCommandBufferBeginInfo(flags=vk.VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT)
        self.timeline = Timeline(self)
        #: The passes of the last few frames, played again from their words.
        self.kept_passes = recorders.KeptPasses()
        if mode:
            self.audit = auditing.DeviceAudit(self, serial=mode == 'serial', raising=mode != 'log')
            auditing.install_command_hooks()
        #: Whether frames are recorded as a tape the native recorder plays (:mod:`~OpenGLContext.backends.vulkan.commands`): it is installed,
        #: and no audit watches the calls.
        self.taped = self.audit is None and hasattr(NATIVE, 'record_tape')

    def _destroy_made(self) -> None:
        """Destroy the command pool, the pipeline cache and the ``VkDevice``, those of them that were made."""
        if self.command_pool is not None:
            vk.vkDestroyCommandPool(self.handle, self.command_pool)
        if self.pipeline_cache is not None:
            vk.vkDestroyPipelineCache(self.handle, self.pipeline_cache)
        vk.vkDestroyDevice(self.handle)

    # -- making the device ----------------------------------------------------------

    @classmethod
    def create(cls, prefer: str = '', validation: Optional[bool] = None, ray_tracing: bool = True,
               surface: bool = False, audit: Optional[str] = None, placement: Optional[str] = None,
               memory: Optional[MemoryLayout | str] = None) -> VulkanDevice:
        """A device on the adapter ``prefer`` names; :class:`DeviceUnavailable` where there is none.

        ``validation`` enables the validation layer; None follows :data:`VALIDATION_VARIABLE`.
        ``ray_tracing=False`` leaves ray queries off.  ``surface=True`` makes a device
        that presents to windows (:mod:`~OpenGLContext.backends.vulkan.surface`).  ``audit`` is ``'on'``, ``'serial'`` or
        ``'off'`` for the device's :mod:`audit <OpenGLContext.backends.vulkan.audit>`; None follows ``OPENGLCONTEXT_VULKAN_AUDIT``.
        ``placement`` is ``'auto'``, ``'discrete'`` or ``'unified'``: whether buffers are placed as on a device with memory of its own
        (:mod:`~OpenGLContext.backends.vulkan.placement`); None follows :data:`PLACEMENT_VARIABLE`, and ``auto`` takes it from the device's type.
        ``memory`` is a :class:`~OpenGLContext.backends.vulkan.placement.MemoryLayout` or the name of one of
        :data:`~OpenGLContext.backends.vulkan.placement.LAYOUTS`; the device places its buffers among those memory types in place of its own,
        so that a device that shares its memory with the host makes the placements of a discrete card; ``auto`` placement is then ``discrete``.
        None follows :data:`MEMORY_VARIABLE`.
        """
        placement = (placement or renderoptions.env_text(PLACEMENT_VARIABLE) or 'auto').strip().lower()
        if placement not in PLACEMENTS:
            raise ValueError('the placement is one of %s, not %r' % (', '.join(PLACEMENTS), placement))
        memory = memory or renderoptions.env_text(MEMORY_VARIABLE).strip().lower() or None
        if isinstance(memory, str):
            if memory not in LAYOUTS:
                raise ValueError('the memory layout is one of %s, not %r' % (', '.join(LAYOUTS), memory))
            memory = LAYOUTS[memory]
        if not vk.loader_available():
            raise DeviceUnavailable('no Vulkan loader (libvulkan) can be opened')
        features = [name.strip() for name in renderoptions.env_text(VALIDATION_FEATURES_VARIABLE).lower().split(',') if name.strip()]
        unknown = [name for name in features if name not in VALIDATION_FEATURES]
        if unknown:
            raise ValueError('%s names %s; the checks are %s' % (
                VALIDATION_FEATURES_VARIABLE, ', '.join(unknown), ', '.join(VALIDATION_FEATURES)))
        if validation is None:
            validation = renderoptions.env_flag(VALIDATION_VARIABLE, False) or bool(features)
        if vk.instance_version() < vk.VK_API_VERSION_1_3:
            raise DeviceUnavailable('the Vulkan loader provides %s; 1.3 is needed'
                                    % (vk.version_string(vk.instance_version()),))
        layers: list[str] = []
        extensions: list[str] = []
        if validation:
            if debug.validation_available():
                layers.append(debug.VALIDATION_LAYER)
                extensions.append(vk.VK_EXT_DEBUG_UTILS_EXTENSION_NAME)
                if features:
                    extensions.append(vk.VK_EXT_VALIDATION_FEATURES_EXTENSION_NAME)
            else:
                log.warning('%s is set and the Khronos validation layer is not installed', VALIDATION_VARIABLE)
        platforms: frozenset[str] = frozenset()
        if surface:
            offered_here = {each.extensionName.decode() for each in vk.vkEnumerateInstanceExtensionProperties(None)}
            platforms = frozenset(name for name, extension in SURFACE_EXTENSIONS.items() if extension in offered_here)
            if 'VK_KHR_surface' not in offered_here or not platforms:
                raise DeviceUnavailable('this Vulkan loader makes no window surfaces')
            extensions.append('VK_KHR_surface')
            extensions.extend(SURFACE_EXTENSIONS[name] for name in sorted(platforms))
        try:
            instance = vk.vkCreateInstance(vk.VkInstanceCreateInfo(
                pApplicationInfo=vk.VkApplicationInfo(pEngineName='OpenGLContext', apiVersion=vk.VK_API_VERSION_1_3),
                ppEnabledLayerNames=layers, ppEnabledExtensionNames=extensions,
                pNext=vk.VkValidationFeaturesEXT(
                    pEnabledValidationFeatures=[VALIDATION_FEATURES[name] for name in features]) if layers and features else None))
        except vk.VkError as err:
            raise DeviceUnavailable('no Vulkan instance: %s' % (err,)) from err
        messenger = None
        try:
            if layers:
                messenger = debug.DebugMessenger(
                    instance, severity=vk.VK_DEBUG_UTILS_MESSAGE_SEVERITY_ERROR_BIT_EXT)
            candidates = [(physical, vk.vkGetPhysicalDeviceProperties(physical))
                          for physical in vk.vkEnumeratePhysicalDevices(instance)]
            candidates = [each for each in candidates if each[1].apiVersion >= vk.VK_API_VERSION_1_3]
            physical, properties = choose_adapter(candidates, prefer)
            platforms = served_platforms(platforms, _driver_id(physical))
            offered = {each.extensionName.decode()
                       for each in vk.vkEnumerateDeviceExtensionProperties(physical, None)}
            queries = ray_tracing and set(QUERY_EXTENSIONS) <= offered
            if platforms and 'VK_KHR_swapchain' not in offered:
                raise DeviceUnavailable('%s has no swapchain' % (properties.deviceName.decode('utf-8', 'replace'),))
            return cls(instance, messenger, physical, properties, platforms, queries, audit, placement, memory)
        except BaseException as err:
            if messenger is not None:
                messenger.close()
            vk.vkDestroyInstance(instance)
            if isinstance(err, vk.VkError):
                # Raised as the API being unavailable, which is what a context's apiFallback answers.
                raise DeviceUnavailable('no Vulkan device: %s' % (err,)) from err
            raise

    def _driver_quirks(self, physical: Any, properties: Any) -> frozenset[str]:
        """The quirks of the driver ``physical`` runs on, and of ``OPENGLCONTEXT_VULKAN_QUIRKS``, logged as they are found."""
        driver = vk.VkPhysicalDeviceDriverProperties()
        vk.vkGetPhysicalDeviceProperties2(physical, vk.VkPhysicalDeviceProperties2(pNext=driver))
        identity = driver_quirks.Identity(int(driver.driverID), int(properties.driverVersion))
        found = driver_quirks.override(driver_quirks.quirks_for(identity), renderoptions.env_text(driver_quirks.QUIRKS_VARIABLE))
        for row in driver_quirks.QUIRKS:
            if row.name in found:
                log.info('%s: the %s quirk is on: %s', self.description, row.name, row.reason)
        return found

    def reset_images(self, width: int, height: int) -> tuple[VulkanTexture, VulkanTexture]:
        """The colour image and the depth image of the reset pass, at least ``width`` by ``height`` or :data:`~OpenGLContext.backends.vulkan.quirks.RESET_SIZE`.

        The pair kept is replaced by a larger one when a pass outgrows it.
        """
        wanted = driver_quirks.RESET_SIZE or (width, height)
        held = self._reset_images
        extent = driver_quirks.grown_extent(None if held is None else (held[0].width, held[0].height), wanted)
        if held is None or (held[0].width, held[0].height) != extent:
            held = self._reset_images = (
                self.create_texture(*extent, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER),
                self.create_texture(*extent, TextureFormat.DEPTH32_FLOAT, TextureUsage.RENDER))
        return held

    def _queue_family(self, physical: Any) -> int:
        wanted = vk.VK_QUEUE_GRAPHICS_BIT | vk.VK_QUEUE_COMPUTE_BIT
        for index, family in enumerate(vk.vkGetPhysicalDeviceQueueFamilyProperties(physical)):
            if family.queueFlags & wanted == wanted:
                return index
        raise DeviceUnavailable('%s has no graphics and compute queue' % (self.description,))

    def _create_device(self) -> Any:
        offered = vk.vkGetPhysicalDeviceFeatures(self.physical)
        self.anisotropy = bool(offered.samplerAnisotropy)
        self.multi_draw = bool(offered.multiDrawIndirect and offered.drawIndirectFirstInstance)
        # What the physical device offers is enabled, as the shaders translated from WGSL use it, without
        # the bounds checking of every buffer access, which costs on the GPUs that do it in the shader.
        offered.robustBufferAccess = False
        names = {each.extensionName.decode()
                 for each in vk.vkEnumerateDeviceExtensionProperties(self.physical, None)}
        # shaderDemoteToHelperInvocation, which every Vulkan 1.3 device has, lets a fragment shader ask whether it is a helper lane.
        vulkan13 = vk.VkPhysicalDeviceVulkan13Features(dynamicRendering=True, synchronization2=True, shaderDemoteToHelperInvocation=True)
        vulkan12 = vk.VkPhysicalDeviceVulkan12Features(
            bufferDeviceAddress=True, shaderSampledImageArrayNonUniformIndexing=self.texture_table_size > 0,
            pNext=vulkan13)
        chain: list[Any] = [vulkan13]
        extensions: list[str] = ['VK_KHR_swapchain'] if self.surface_platforms else []
        if 'VK_KHR_maintenance5' in names:
            # A point list's shader need not write the point's size, which is then 1.
            extensions.append('VK_KHR_maintenance5')
            chain.append(vk.VkPhysicalDeviceMaintenance5FeaturesKHR(maintenance5=True))
        if self.ray_queries:
            extensions.extend(QUERY_EXTENSIONS)
            chain.append(vk.VkPhysicalDeviceAccelerationStructureFeaturesKHR(accelerationStructure=True))
            chain.append(vk.VkPhysicalDeviceRayQueryFeaturesKHR(rayQuery=True))
        self.coarse_shading = SHADING_RATE_EXTENSION in names and _shades_coarsely(self.physical)
        if self.coarse_shading:
            extensions.append(SHADING_RATE_EXTENSION)
            chain.append(vk.VkPhysicalDeviceFragmentShadingRateFeaturesKHR(pipelineFragmentShadingRate=True))
        for first, second in zip(chain, chain[1:]):
            first.pNext = second
        return vk.vkCreateDevice(self.physical, vk.VkDeviceCreateInfo(
            pNext=vulkan12, pEnabledFeatures=offered, ppEnabledExtensionNames=extensions,
            pQueueCreateInfos=[vk.VkDeviceQueueCreateInfo(queueFamilyIndex=self.family, pQueuePriorities=[1.0])]))

    # -- lifetime --------------------------------------------------------------------

    @property
    def messages(self) -> list[str]:
        """The validation layer's errors so far; empty without validation."""
        if self._messenger is None:
            return []
        return ['%s: %s' % (message.name, message.text) for message in self._messenger.messages]

    @property
    def leaked(self) -> bool:
        """Whether :meth:`close` left the device and what was made on it undestroyed, because a submission was still running."""
        return self._leaked

    @property
    def lost(self) -> Optional[str]:
        """Why the driver took the device away, or None while it is usable."""
        return self._lost

    @property
    def closing(self) -> bool:
        """Whether :meth:`close` has begun, which destroys everything made on the device after waiting for it."""
        return self._closed

    def alive(self) -> None:
        """Raise :class:`DeviceClosed` where the device is closed or lost."""
        if self._closed:
            raise DeviceClosed('the Vulkan device is closed')
        if self._lost is not None:
            raise DeviceClosed('the Vulkan device was lost: %s' % (self._lost,))

    def own(self, resource: object, destroy: Callable[[], None]) -> int:
        """Call ``destroy`` after ``resource`` is collected and every submission that could use it has run, or at :meth:`close`.

        ``destroy`` must not refer to ``resource``.
        """
        serial = next(self._serials)
        audit = self.audit
        if audit is not None:
            destroy = audit.checked(resource, destroy)
        self._live[serial] = destroy
        weakref.finalize(resource, self._retired.append, serial)
        return serial

    def mark_used(self, resource: object, number: int) -> None:
        """Say that submission ``number`` uses ``resource``: the buffer, or the buffers a bind group shows.

        A write to a buffer goes behind the submission that uses it until that submission has run.
        """
        _mark_used(resource, number)

    def abandon(self, recorded: _OpenFrame) -> None:
        """Give up what a frame that was not submitted had recorded: its command buffer, and the timers and read-backs it was to resolve."""
        commands, recorded.commands = recorded.commands, None
        if commands is None:
            return
        for timer in recorded.timers:
            timer.cancel()
        for readback in recorded.readbacks:
            readback.release()
        if self._closed or self._lost is not None:
            return
        self._free_commands(commands)

    def reap_abandoned(self) -> None:
        """Give up the frames that were collected without being submitted; called on the thread that records."""
        while self._abandoned:
            self.abandon(self._abandoned.popleft())

    def take_retired(self) -> list[Callable[[], None]]:
        """The destructions of what Python has collected since the last submission, for the next to run."""
        taken = []
        while self._retired:
            destroy = self._live.pop(self._retired.popleft(), None)
            if destroy is not None:
                taken.append(destroy)
        return taken

    def note_lost(self, reason: str) -> None:
        """Record that the driver took the device away; every call on it then raises :class:`DeviceClosed`."""
        if self._lost is None:
            self._lost = reason
            if self.audit is not None:
                log.error('%s', self.audit.report(dump=True))

    def after_settling(self, destroy: Callable[[], None]) -> None:
        """Call ``destroy`` at :meth:`close`, once no submission is running; never, where one does not finish."""
        self._unsettled.append(destroy)

    @property
    def frames_pending(self) -> int:
        """How many submitted frames have not been seen to run."""
        return self.timeline.frames_pending

    def wait_idle(self) -> None:
        """Wait for everything submitted and every upload, and destroy what Python has collected."""
        self.alive()
        self.timeline.wait_all()
        for destroy in self.take_retired():
            destroy()

    def _create_pipeline_cache(self) -> tuple[Any, int]:
        """The device's pipeline cache, holding what the last run on this driver stored; and the size the driver reports for it."""
        data = pipelinecache.load(self.properties)
        info = vk.VkPipelineCacheCreateInfo(initialDataSize=len(data), pInitialData=data) if data else vk.VkPipelineCacheCreateInfo()
        cache = vk.vkCreatePipelineCache(self.handle, info)
        return cache, len(bytes(vk.vkGetPipelineCacheData(self.handle, cache)))

    def pipeline_made(self) -> None:
        """Note that a pipeline was made through the cache, which is then stored once no more follow (:attr:`pipeline_quiet`)."""
        self._pipelines_made += 1
        self._last_pipeline = time.monotonic()

    def save_pipeline_cache(self) -> bool:
        """Store what the driver has compiled for the next run; False where the cache has not grown since it was made or last stored, or the write failed.

        It runs when :attr:`pipeline_quiet` seconds pass with no pipeline made, which a submitted frame checks, when
        the process ends through :func:`OpenGLContext.processexit.flush_and_exit`, and at :meth:`close`.
        """
        if self._closed or self._lost is not None:
            return False
        self._pipelines_stored = self._pipelines_made
        data = bytes(vk.vkGetPipelineCacheData(self.handle, self.pipeline_cache))
        if len(data) <= self._cache_baseline:
            return False
        saved = pipelinecache.save(self.properties, data)
        if saved:
            self._cache_baseline = len(data)
        return saved

    def close(self) -> None:
        """Wait for the device, destroy everything made on it, and the instance; calling it again does nothing.

        A device noted lost may only be slow: a wait that ran out is noted as a loss, and the queue goes on with its
        submissions.  Its pending submissions get as long again as a wait for one lasts (30 s) to finish,
        or for the driver to report the device gone.  Where one is still running after that, nothing is destroyed, since
        the driver crashes on the destruction of what a running submission uses, and the device is :attr:`leaked`.
        """
        if self._closed:
            return
        if self._lost is None:
            with contextlib.suppress(vk.VkErrorDeviceLost), noting_loss(self):
                vk.vkDeviceWaitIdle(self.handle)
            self.save_pipeline_cache()
        processexit.forget(self.save_pipeline_cache)
        if self._lost is not None and not self.timeline.settle():
            self._closed = self._leaked = True
            log.error('%s is left undestroyed: a submission is still running after the device was lost (%s)',
                      self.description, self._lost)
            return
        self._closed = True
        for destroy in self._unsettled:
            destroy()
        self._unsettled = []
        self.release_kept()
        self.kept_passes.clear()
        self.timeline.close()
        for serial in sorted(self._live, reverse=True):
            self._live.pop(serial)()
        for pool in self._descriptor_pools:
            vk.vkDestroyDescriptorPool(self.handle, pool)
        self._descriptor_pools = []
        self._full_pools.clear()
        for layout in self._set_layouts.values():
            vk.vkDestroyDescriptorSetLayout(self.handle, layout)
        self._set_layouts.clear()
        self._programs.clear()
        vk.vkDestroyPipelineCache(self.handle, self.pipeline_cache)
        self.memory.close()
        vk.vkDestroyCommandPool(self.handle, self.command_pool)
        forget = getattr(NATIVE, 'forget_device', None)
        if forget is not None:
            # The native loop holds the device's function pointers by its handle, which a device made later may be given again.
            forget(int(self.instance), int(self.handle))
        vk.vkDestroyDevice(self.handle)
        if self._messenger is not None:
            self._messenger.close()
        vk.vkDestroyInstance(self.instance)
        if self.audit is not None:
            auditing.release_command_hooks()

    # -- memory and commands ------------------------------------------------------------

    def reserve(self, requirements: Any, flags: int, content: str, device_address: bool = False,
                kind: Optional[Kind] = None) -> Allocation:
        """Memory meeting ``requirements``, for a ``content`` of ``buffer`` or ``image``: with the property ``flags``, or where ``kind`` says."""
        bits = requirements.memoryTypeBits
        backing = self._backing
        try:
            index = choose(self.memory_layout, bits if backing is None else backing.bits(bits), kind or Kind.HOST, None if kind else flags)
        except LookupError as err:
            raise DeviceUnavailable(str(err)) from err
        made = index if backing is None else backing.type_for(index, bits)
        return self.memory.allocate((index, content, device_address, made), requirements.size, requirements.alignment)

    def _allocate_block(self, key: Any, size: int) -> _Block:
        index, _content, device_address, made = key
        info = vk.VkMemoryAllocateInfo(allocationSize=size, memoryTypeIndex=made)
        audit = self.audit
        if device_address or audit is not None:
            info.pNext = vk.VkMemoryAllocateFlagsInfo(flags=vk.VK_MEMORY_ALLOCATE_DEVICE_ADDRESS_BIT)
        memory = vk.vkAllocateMemory(self.handle, info)
        visible = self.memory_layout.types[index].flags & HOST_VISIBLE
        block = _Block(memory, vk.map_memory(self.handle, memory, 0, size) if visible else None)
        if audit is not None:
            audit.block_made(block, key, size, *self._probe(memory, made))
        return block

    def _probe(self, memory: Any, index: int) -> tuple[Any, int]:
        """``(buffer, address)`` of a small buffer at the start of a block, which says where the driver put the block; ``(None, 0)`` where the memory takes no buffer."""
        probe = vk.vkCreateBuffer(self.handle, vk.VkBufferCreateInfo(
            size=256, usage=vk.VK_BUFFER_USAGE_SHADER_DEVICE_ADDRESS_BIT | vk.VK_BUFFER_USAGE_TRANSFER_SRC_BIT))
        if not vk.vkGetBufferMemoryRequirements(self.handle, probe).memoryTypeBits & (1 << index):
            vk.vkDestroyBuffer(self.handle, probe)
            return None, 0
        vk.vkBindBufferMemory(self.handle, probe, memory, 0)
        return probe, int(vk.vkGetBufferDeviceAddress(self.handle, vk.VkBufferDeviceAddressInfo(buffer=probe)))

    def _free_block(self, block: _Block) -> None:
        if self.audit is not None:
            probe = self.audit.block_freed(block)
            if probe is not None:
                vk.vkDestroyBuffer(self.handle, probe)
        vk.vkFreeMemory(self.handle, block.memory)

    def begin_commands(self) -> Any:
        """A command buffer being recorded."""
        [commands] = vk.vkAllocateCommandBuffers(self.handle, self._allocation)
        vk.vkBeginCommandBuffer(commands, self._beginning)
        if self.audit is not None:
            self.audit.begin(commands)
        return commands

    def execute(self, commands: Any) -> None:
        """End ``commands``, submit them after the uploads and wait until they have run."""
        self.timeline.wait_for(self.timeline.submit([commands], waited=True))

    @contextmanager
    def immediate(self) -> Iterator[Any]:
        """A command buffer recorded in the ``with`` block and run to completion at its end."""
        commands = self.begin_commands()
        try:
            yield commands
        except BaseException:
            self._free_commands(commands)
            raise
        self.execute(commands)

    def _free_commands(self, commands: Any) -> None:
        """Free a command buffer that was recorded and is not to be submitted."""
        if self.audit is not None:
            self.audit.abandon(commands)
        vk.vkFreeCommandBuffers(self.handle, self.command_pool, 1, [commands])

    @staticmethod
    def barrier(commands: Any) -> None:
        """Make every earlier write visible to every later command."""
        vk.vkCmdPipelineBarrier(
            commands, vk.VK_PIPELINE_STAGE_ALL_COMMANDS_BIT, vk.VK_PIPELINE_STAGE_ALL_COMMANDS_BIT, 0,
            1, recorders.memory_barrier(), 0, None, 0, None)

    @staticmethod
    def _image_barrier(texture: VulkanTexture, old: int, new: int, level: Optional[int], layer: Optional[int]) -> Any:
        """The barrier that moves ``texture`` from layout ``old`` to ``new``, made once for each such move."""
        key = (old, new, level, layer)
        barrier = texture.barriers.get(key)
        if barrier is None:
            barrier = texture.barriers[key] = vk.VkImageMemoryBarrier(
                srcAccessMask=vk.VK_ACCESS_MEMORY_WRITE_BIT,
                dstAccessMask=vk.VK_ACCESS_MEMORY_READ_BIT | vk.VK_ACCESS_MEMORY_WRITE_BIT,
                oldLayout=old, newLayout=new,
                srcQueueFamilyIndex=vk.VK_QUEUE_FAMILY_IGNORED, dstQueueFamilyIndex=vk.VK_QUEUE_FAMILY_IGNORED,
                image=texture.image, subresourceRange=vk.VkImageSubresourceRange(
                    aspectMask=texture.aspect,
                    baseMipLevel=level or 0, levelCount=vk.VK_REMAINING_MIP_LEVELS if level is None else 1,
                    baseArrayLayer=layer or 0,
                    layerCount=vk.VK_REMAINING_ARRAY_LAYERS if layer is None else 1))
        return barrier

    @staticmethod
    def transition(commands: Any, texture: VulkanTexture, old: int, new: int,
                   level: Optional[int] = None, layer: Optional[int] = None) -> None:
        """Move ``texture`` from layout ``old`` to ``new``, with every earlier write visible.

        All of it, or mip ``level`` of array layer ``layer`` alone, which leaves the rest readable
        while that subresource is drawn into.
        """
        vk.vkCmdPipelineBarrier(
            commands, vk.VK_PIPELINE_STAGE_ALL_COMMANDS_BIT, vk.VK_PIPELINE_STAGE_ALL_COMMANDS_BIT, 0,
            0, None, 0, None, 1, [VulkanDevice._image_barrier(texture, old, new, level, layer)])

    #: The most rendering infos kept: the passes of a program name a few dozen sets of attachments, and a target made again names new ones.
    RENDERING_INFOS = 512

    def rendering_info(self, key: tuple[Any, ...], width: int, height: int, attachments: list[Any], depth: Any, stencil: bool) -> Any:
        """The ``VkRenderingInfo`` of a pass over ``attachments`` and the ``depth`` attachment (also the stencil's where ``stencil``), made once for each ``key``.

        ``key`` names the targets of the pass by weak references, so that the table does not hold a texture a program has let go of.
        """
        info = self._rendering_infos.get(key)
        if info is None:
            if len(self._rendering_infos) >= self.RENDERING_INFOS:
                self._rendering_infos.clear()
            info = vk.VkRenderingInfo(
                renderArea=vk.VkRect2D(extent=vk.VkExtent2D(width, height)), layerCount=1, pColorAttachments=attachments or None)
            if depth is not None:
                info.pDepthAttachment = depth
                if stencil:
                    info.pStencilAttachment = depth
            self._rendering_infos[key] = info
        return info

    @staticmethod
    def transitions(commands: Any, moves: Sequence[tuple[VulkanTexture, int, int, Optional[int], Optional[int]]],
                    memory: bool = False) -> None:
        """Every ``(texture, old, new, level, layer)`` of ``moves`` as :meth:`transition` makes it, in one call, and the earlier writes visible to the later commands where ``memory``."""
        images = [VulkanDevice._image_barrier(*move) for move in moves]
        vk.vkCmdPipelineBarrier(
            commands, vk.VK_PIPELINE_STAGE_ALL_COMMANDS_BIT, vk.VK_PIPELINE_STAGE_ALL_COMMANDS_BIT, 0,
            1 if memory else 0, recorders.memory_barrier() if memory else None, 0, None, len(images), images or None)

    # -- resources ------------------------------------------------------------------------

    def create_buffer(self, usage: BufferUsage, size: int = 0, data: Any = None,
                      device_address: bool = False, extra_usage: int = 0, clear: bool = True,
                      hint: Optional[BufferHint] = None) -> VulkanBuffer:
        """A buffer of ``size`` bytes, or of ``data``'s size holding ``data``.

        Its memory is placed by ``usage`` and ``hint`` (:mod:`~OpenGLContext.backends.vulkan.placement`): host-visible where the device shares its
        memory with the host, and on a device with memory of its own device-local, written and read through copies, for what a shader reads.
        ``device_address`` makes :attr:`VulkanBuffer.address` readable by shaders, and
        ``extra_usage`` adds ``VkBufferUsageFlags`` the interface has no name for.  The bytes
        after ``data`` are zero unless ``clear`` is false, which leaves them as the memory held,
        for a buffer the device fills before anything reads it.
        """
        self.alive()
        payload = None if data is None else _bytes_of(data)
        if payload is not None:
            size = max(size, len(payload))
        if size <= 0:
            raise ValueError('a buffer needs a size or data')
        return VulkanBuffer(self, size, usage, device_address, extra_usage, payload, clear, hint)

    def enlarge_buffer(self, old: VulkanBuffer, size: int) -> VulkanBuffer:
        """A buffer of ``size`` bytes that begins with what ``old`` holds, copied on the device; the bytes after are not cleared."""
        self.alive()
        if size < old.size:
            raise ValueError('a buffer of %d bytes cannot be enlarged to %d' % (old.size, size))
        made = VulkanBuffer(self, size, old.usage, old.device_address, old.extra_usage, None, clear=False, hint=old.hint)
        made.copy_from(old)
        return made

    def create_texture(self, width: int, height: int, format: TextureFormat, usage: TextureUsage,
                       layers: int = 0, mip_levels: int = 1, cube: bool = False, depth: int = 0,
                       samples: int = 1) -> VulkanTexture:
        self.alive()
        if format in formats.UNSUPPORTED:
            raise DeviceUnavailable('Vulkan has no %s texture format' % (format.value,))
        if format.is_depth and not self._offers_depth(format):
            raise DeviceUnavailable('%s has no %s depth texture format' % (self.description, format.value))
        if cube and (layers < 6 or layers % 6):
            raise ValueError('a texture of cubes has a multiple of 6 layers, not %d' % (layers,))
        if depth and (layers or cube or mip_levels != 1):
            raise ValueError('a 3D texture has one mip level and no layers')
        if not 1 <= mip_levels <= max(width, height).bit_length():
            raise ValueError('%d mip levels do not fit a %dx%d texture' % (mip_levels, width, height))
        return VulkanTexture(self, width, height, format, usage, layers, mip_levels, cube, depth, samples)

    def _offers_depth(self, format: TextureFormat) -> bool:
        """Whether the device uses ``format`` as a depth attachment of an optimally tiled image; the answer is kept by format."""
        known = self._depth_formats.get(format)
        if known is None:
            found = vk.vkGetPhysicalDeviceFormatProperties(self.physical, formats.TEXTURES[format])
            known = self._depth_formats[format] = bool(found.optimalTilingFeatures & vk.VK_FORMAT_FEATURE_DEPTH_STENCIL_ATTACHMENT_BIT)
        return known

    def create_sampler(self, filter: str = 'linear', wrap: str = 'repeat',
                       compare: Optional[str] = None, *, min_filter: Optional[str] = None,
                       mipmap: Optional[str] = None, wrap_t: Optional[str] = None,
                       mip_levels: Optional[int] = None, wrap_r: Optional[str] = None) -> Sampler:
        self.alive()
        for name, value in (('filter', filter), ('min_filter', min_filter or filter), ('mipmap', mipmap or filter)):
            if value not in _FILTER_WORDS:
                raise ValueError("%s %r is not 'nearest' or 'linear'" % (name, value))
        for value in (wrap, wrap_t or wrap, wrap_r or wrap):
            if value not in _WRAP_WORDS:
                raise ValueError('wrap %r is not one of %s' % (value, ', '.join(map(repr, _WRAP_WORDS))))
        if mip_levels is not None and mip_levels < 1:
            raise ValueError('a sampler reads at least one mip level, not %d' % (mip_levels,))
        mip = MipmapMode.NEAREST if (mipmap or filter) == 'nearest' else MipmapMode.LINEAR
        info = vk.VkSamplerCreateInfo(
            magFilter=formats.FILTERS[_FILTER_WORDS[filter]],
            minFilter=formats.FILTERS[_FILTER_WORDS[min_filter or filter]],
            mipmapMode=formats.MIPMAP[mip],
            addressModeU=formats.WRAP[_WRAP_WORDS[wrap]],
            addressModeV=formats.WRAP[_WRAP_WORDS[wrap_t or wrap]],
            addressModeW=formats.WRAP[_WRAP_WORDS[wrap_r or wrap]],
            maxLod=vk.VK_LOD_CLAMP_NONE if mip_levels is None else float(mip_levels - 1),
            compareEnable=compare is not None,
            compareOp=formats.COMPARE[CompareFunction(compare)] if compare is not None else vk.VK_COMPARE_OP_ALWAYS)
        return _VulkanSampler(self, vk.vkCreateSampler(self.handle, info))

    def create_program(self, description: ProgramDescription) -> Program:
        """The program of ``description``, one for each; its shader modules are made as pipelines ask for them."""
        self.alive()
        found = self._programs.get(description)
        if found is None:
            found = self._programs[description] = _VulkanProgram(self, description)
        return found

    def shader_module(self, code: bytes, owner: object) -> Any:
        """A ``VkShaderModule`` of the SPIR-V ``code``, destroyed with ``owner``."""
        module = vk.vkCreateShaderModule(self.handle, vk.VkShaderModuleCreateInfo(pCode=code))
        self.own(owner, _destroyer(vk.vkDestroyShaderModule, self.handle, module))
        return module

    generates_mipmaps = True

    def generate_mipmaps(self, texture: Texture) -> None:
        self.alive()
        assert isinstance(texture, VulkanTexture)
        self.make_levels(self.timeline.uploads(), texture)
        self.timeline.keep(texture)

    def make_levels(self, commands: Any, texture: VulkanTexture) -> None:
        """Record the blits that make each level of ``texture`` below the first from the one above; every level is left at rest."""
        blits = texture.mip_blits
        if blits is None:
            blits = texture.mip_blits = self._mip_blits(texture)
        if not blits:
            return
        reading, writing = int(vk.VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL), int(vk.VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL)
        last = texture.mip_levels - 1
        self.transitions(commands, [(texture, texture.resting, reading if level == 0 else writing, level, None) for level in range(last + 1)])
        for level, blit in enumerate(blits, 1):
            vk.vkCmdBlitImage(commands, texture.image, reading, texture.image, writing, 1, blit, vk.VK_FILTER_LINEAR)
            if level < last:
                self.transition(commands, texture, writing, reading, level=level)
        self.transitions(commands, [(texture, reading if level < last else writing, texture.resting, level, None) for level in range(last + 1)])

    def _mip_blits(self, texture: VulkanTexture) -> list[list[Any]]:
        """The region of the blit that makes each level of ``texture`` below the first."""
        if texture.depth or texture.format.is_depth:
            raise ValueError('a %s texture has no levels to make' % ('3D' if texture.depth else 'depth',))
        needed = (vk.VK_FORMAT_FEATURE_BLIT_SRC_BIT | vk.VK_FORMAT_FEATURE_BLIT_DST_BIT
                  | vk.VK_FORMAT_FEATURE_SAMPLED_IMAGE_FILTER_LINEAR_BIT)
        found = vk.vkGetPhysicalDeviceFormatProperties(self.physical, texture.vk_format)
        if found.optimalTilingFeatures & needed != needed:
            raise ValueError('the device does not filter a %s texture into another' % (texture.format.value,))
        made = []
        for level in range(1, texture.mip_levels):
            sides = [vk.VkOffset3D(*texture.level_size(each), 1) for each in (level - 1, level)]
            regions = [vk.VkImageSubresourceLayers(
                aspectMask=texture.aspect, mipLevel=each, baseArrayLayer=0, layerCount=texture.layers or 1)
                for each in (level - 1, level)]
            made.append([vk.VkImageBlit(srcSubresource=regions[0], srcOffsets=[vk.VkOffset3D(0, 0, 0), sides[0]],
                                        dstSubresource=regions[1], dstOffsets=[vk.VkOffset3D(0, 0, 0), sides[1]])])
        return made

    # -- pipelines and bind groups ---------------------------------------------------------

    def set_layout(self, group: Sequence[BindingLayout]) -> Any:
        """The descriptor set layout of one bind group's slots, one for each list of slots."""
        key = tuple(group)
        found = self._set_layouts.get(key)
        if found is not None:
            return found
        bindings = []
        for slot in key:
            kind = formats.BINDINGS[slot.kind]
            if slot.dynamic:
                dynamic = formats.dynamic_binding(slot.kind)
                if dynamic is None:
                    raise ValueError('only a buffer binding takes a dynamic offset, not %s' % (slot.kind.value,))
                kind = dynamic
            bindings.append(vk.VkDescriptorSetLayoutBinding(
                binding=slot.index, descriptorType=kind, descriptorCount=slot.count,
                stageFlags=formats.stage_flags(slot.visibility)))
        found = self._set_layouts[key] = vk.vkCreateDescriptorSetLayout(
            self.handle, vk.VkDescriptorSetLayoutCreateInfo(pBindings=bindings))
        return found

    def _pipeline_layout(self, pipeline: _VulkanPipeline) -> Any:
        pipeline.set_layouts = [self.set_layout(group) for group in pipeline.bind_groups]
        layout = vk.vkCreatePipelineLayout(
            self.handle, vk.VkPipelineLayoutCreateInfo(pSetLayouts=pipeline.set_layouts))
        self.own(pipeline, _destroyer(vk.vkDestroyPipelineLayout, self.handle, layout))
        return layout

    def _program_of(self, program: Program) -> _VulkanProgram:
        made = self.create_program(program.description)
        assert isinstance(made, _VulkanProgram)
        return made

    def create_compute_pipeline(self, description: ComputePipelineDescription) -> Pipeline:
        self.alive()
        program = self._program_of(description.program)
        pipeline = _VulkanPipeline(description.bind_groups, vk.VK_PIPELINE_BIND_POINT_COMPUTE)
        pipeline.layout = self._pipeline_layout(pipeline)
        [handle] = vk.vkCreateComputePipelines(self.handle, self.pipeline_cache, 1, [vk.VkComputePipelineCreateInfo(
            stage=program.stage(ShaderStage.COMPUTE, description.constants), layout=pipeline.layout)])
        pipeline.handle = handle
        self.own(pipeline, _destroyer(vk.vkDestroyPipeline, self.handle, handle))
        self.pipeline_made()
        if self.audit is not None:
            self.audit.alias(handle, pipeline)
        return pipeline

    def create_pipeline(self, description: PipelineDescription) -> Pipeline:
        self.alive()
        topology = formats.TOPOLOGY.get(description.topology)
        if topology is None:
            raise DeviceUnavailable('a Vulkan device draws no %s' % (description.topology.value,))
        program = self._program_of(description.program)
        pipeline = _VulkanPipeline(description.bind_groups, vk.VK_PIPELINE_BIND_POINT_GRAPHICS)
        pipeline.layout = self._pipeline_layout(pipeline)
        bindings: list[Any] = []
        attributes: list[Any] = []
        for slot, layout in enumerate(description.vertex_layouts):
            bindings.append(vk.VkVertexInputBindingDescription(
                binding=slot, stride=layout.stride,
                inputRate=vk.VK_VERTEX_INPUT_RATE_INSTANCE if layout.step.value == 'instance'
                else vk.VK_VERTEX_INPUT_RATE_VERTEX))
            attributes.extend(vk.VkVertexInputAttributeDescription(
                location=attribute.location, binding=slot, format=formats.VERTEX[attribute.format],
                offset=attribute.offset) for attribute in layout.attributes)
        depth = description.depth
        depth_format = description.depth_format
        blend = vk.VkPipelineColorBlendAttachmentState(colorWriteMask=0xF)
        if description.blend is not None:
            state = description.blend
            blend = vk.VkPipelineColorBlendAttachmentState(
                colorWriteMask=0xF, blendEnable=True,
                srcColorBlendFactor=formats.BLEND_FACTORS[state.source],
                dstColorBlendFactor=formats.BLEND_FACTORS[state.destination],
                colorBlendOp=formats.BLEND_OPERATIONS[state.operation],
                srcAlphaBlendFactor=formats.BLEND_FACTORS[state.alpha_source],
                dstAlphaBlendFactor=formats.BLEND_FACTORS[state.alpha_destination],
                alphaBlendOp=formats.BLEND_OPERATIONS[state.alpha_operation])
        rendering = vk.VkPipelineRenderingCreateInfo(
            pColorAttachmentFormats=[formats.TEXTURES[each] for each in description.color_formats],
            depthAttachmentFormat=formats.TEXTURES[depth_format] if depth_format is not None else 0,
            stencilAttachmentFormat=formats.TEXTURES[depth_format]
            if depth_format is not None and depth_format.has_stencil else 0)
        info = vk.VkGraphicsPipelineCreateInfo(
            pNext=rendering,
            pStages=program.stages(description.constants),
            pVertexInputState=vk.VkPipelineVertexInputStateCreateInfo(
                pVertexBindingDescriptions=bindings, pVertexAttributeDescriptions=attributes),
            pInputAssemblyState=vk.VkPipelineInputAssemblyStateCreateInfo(topology=topology),
            pViewportState=vk.VkPipelineViewportStateCreateInfo(viewportCount=1, scissorCount=1),
            pRasterizationState=vk.VkPipelineRasterizationStateCreateInfo(
                cullMode=formats.CULL[description.cull], frontFace=formats.FRONT_FACE[description.front_face],
                lineWidth=1.0,
                depthBiasEnable=depth is not None and bool(depth.bias or depth.slope_bias),
                depthBiasConstantFactor=float(depth.bias) if depth is not None else 0.0,
                depthBiasSlopeFactor=float(depth.slope_bias) if depth is not None else 0.0),
            pMultisampleState=vk.VkPipelineMultisampleStateCreateInfo(rasterizationSamples=description.samples),
            pDepthStencilState=vk.VkPipelineDepthStencilStateCreateInfo(
                depthTestEnable=depth is not None, depthWriteEnable=depth is not None and depth.write,
                depthCompareOp=formats.COMPARE[depth.compare] if depth is not None else vk.VK_COMPARE_OP_ALWAYS),
            pColorBlendState=vk.VkPipelineColorBlendStateCreateInfo(
                pAttachments=[blend] * len(description.color_formats),
                blendConstants=list(description.blend.constant or (0.0,) * 4) if description.blend is not None else [0.0] * 4),
            # The shading rate is the pass's to set (set_shading_rate), so a change of it makes no pipeline.
            pDynamicState=vk.VkPipelineDynamicStateCreateInfo(
                pDynamicStates=[vk.VK_DYNAMIC_STATE_VIEWPORT, vk.VK_DYNAMIC_STATE_SCISSOR]
                + ([vk.VK_DYNAMIC_STATE_FRAGMENT_SHADING_RATE_KHR] if self.coarse_shading else [])),
            layout=pipeline.layout)
        [handle] = vk.vkCreateGraphicsPipelines(self.handle, self.pipeline_cache, 1, [info])
        pipeline.handle = handle
        self.own(pipeline, _destroyer(vk.vkDestroyPipeline, self.handle, handle))
        self.pipeline_made()
        if self.audit is not None:
            self.audit.alias(handle, pipeline)
        return pipeline

    def descriptor_set(self, layout: Any, owner: object) -> Any:
        """A descriptor set of ``layout``, freed with ``owner``."""
        for position in range(len(self._descriptor_pools) - 1, -1, -1):
            if position in self._full_pools:
                continue
            try:
                return self._descriptor_set(position, layout, owner)
            except (vk.VkErrorOutOfPoolMemory, vk.VkErrorFragmentedPool):
                self._full_pools.add(position)
        kinds = set(formats.BINDINGS.values()) | {
            vk.VK_DESCRIPTOR_TYPE_UNIFORM_BUFFER_DYNAMIC, vk.VK_DESCRIPTOR_TYPE_STORAGE_BUFFER_DYNAMIC,
            vk.VK_DESCRIPTOR_TYPE_STORAGE_IMAGE}
        if not self.ray_queries:
            kinds.discard(vk.VK_DESCRIPTOR_TYPE_ACCELERATION_STRUCTURE_KHR)
        types = sorted(kinds)
        pool = vk.vkCreateDescriptorPool(self.handle, vk.VkDescriptorPoolCreateInfo(
            flags=vk.VK_DESCRIPTOR_POOL_CREATE_FREE_DESCRIPTOR_SET_BIT, maxSets=256,
            pPoolSizes=[vk.VkDescriptorPoolSize(
                type=kind, descriptorCount=2048 + (8 * self.texture_table_size
                                                   if kind == vk.VK_DESCRIPTOR_TYPE_SAMPLED_IMAGE else 0))
                for kind in types]))
        self._descriptor_pools.append(pool)
        return self._descriptor_set(len(self._descriptor_pools) - 1, layout, owner)

    def _descriptor_set(self, position: int, layout: Any, owner: object) -> Any:
        pool = self._descriptor_pools[position]
        [made] = vk.vkAllocateDescriptorSets(self.handle, vk.VkDescriptorSetAllocateInfo(
            descriptorPool=pool, pSetLayouts=[layout]))
        handle, full = self.handle, self._full_pools

        def free() -> None:
            vk.vkFreeDescriptorSets(handle, pool, 1, [made])
            full.discard(position)

        self.own(owner, free)
        return made

    def create_bind_group(self, pipeline: Pipeline, index: int, entries: Sequence[Any]) -> BindGroup:
        self.alive()
        assert isinstance(pipeline, _VulkanPipeline)
        if not 0 <= index < len(pipeline.bind_groups):
            raise ValueError('the pipeline has %d bind groups, not a group %d' % (len(pipeline.bind_groups), index))
        slots = {slot.index: slot for slot in pipeline.bind_groups[index]}
        given = {entry.index: entry for entry in entries}
        if set(slots) != set(given):
            raise ValueError('group %d takes the slots %s and was given %s' % (index, sorted(slots), sorted(given)))
        group = _VulkanBindGroup(list(given.values()))
        group.layout = pipeline.set_layouts[index]
        group.counts = {number: slot.count for number, slot in slots.items()}
        group.set = self.descriptor_set(group.layout, group)
        writes = []
        for number, slot in sorted(slots.items()):
            entry = given[number]
            kind = formats.BINDINGS[slot.kind]
            if slot.dynamic:
                dynamic = formats.dynamic_binding(slot.kind)
                assert dynamic is not None
                kind = dynamic
            write = vk.VkWriteDescriptorSet(dstSet=group.set, dstBinding=number, descriptorCount=1,
                                            descriptorType=kind)
            if isinstance(entry, BufferBinding):
                assert isinstance(entry.buffer, VulkanBuffer)
                write.pBufferInfo = [vk.VkDescriptorBufferInfo(
                    buffer=entry.buffer.handle, range=entry.size or entry.buffer.size)]
            elif isinstance(entry, TextureBinding):
                texture = entry.texture
                assert isinstance(texture, VulkanTexture)
                if slot.kind is BindingKind.STORAGE_TEXTURE and not texture.usage & TextureUsage.STORAGE:
                    raise ValueError('slot %d is written by a shader, and its texture was not made with TextureUsage.STORAGE' % number)
                write.pImageInfo = [vk.VkDescriptorImageInfo(
                    imageView=texture.sampled_view(slot.kind, entry.levels), imageLayout=texture.resting)]
            elif isinstance(entry, TextureTableBinding):
                if slot.kind is not BindingKind.TEXTURE_TABLE or len(entry.textures) > slot.count:
                    raise ValueError('slot %d holds %d textures of a %s, and was given a table of %d'
                                     % (number, slot.count, slot.kind.value, len(entry.textures)))
                shown = []
                for texture in entry.textures:
                    assert isinstance(texture, VulkanTexture)
                    shown.append(texture.table_entry())
                write.descriptorCount = slot.count
                write.pImageInfo = shown + shown[:1] * (slot.count - len(shown))
            elif isinstance(entry, AccelerationBinding):
                scene = entry.scene
                assert isinstance(scene, VulkanRayScene)
                if scene.structure is None:
                    raise ValueError('a ray scene is bound after set has placed it')
                # The set names this structure: it lives as long as the group.
                group.structures.append(scene.structure)
                write.pNext = vk.VkWriteDescriptorSetAccelerationStructureKHR(
                    pAccelerationStructures=[scene.structure.handle])
            elif isinstance(entry, SamplerBinding):
                assert isinstance(entry.sampler, _VulkanSampler)
                write.pImageInfo = [vk.VkDescriptorImageInfo(sampler=entry.sampler.handle)]
            else:
                raise TypeError('a bind group takes buffer, texture and sampler bindings, not %r' % (entry,))
            writes.append(write)
        vk.vkUpdateDescriptorSets(self.handle, len(writes), writes, 0, None)
        self._audit_group(group)
        return group

    def _audit_group(self, group: _VulkanBindGroup) -> None:
        """Tell the audit that the descriptors of ``group`` name the resources of its entries."""
        audit = self.audit
        if audit is None:
            return
        parts: list[object] = list(group.buffers) + list(group.structures)
        for entry in group.entries:
            if isinstance(entry, TextureBinding):
                parts.append(entry.texture)
            elif isinstance(entry, TextureTableBinding):
                parts.extend(entry.textures)
            elif isinstance(entry, SamplerBinding):
                parts.append(entry.sampler)
        audit.alias(group.set, group)
        audit.hold(group, parts)

    def update_texture_table(self, group: BindGroup, index: int, places: Mapping[int, Texture]) -> BindGroup:
        assert isinstance(group, _VulkanBindGroup)
        size = group.counts.get(index)
        at = next((position for position, entry in enumerate(group.entries)
                   if isinstance(entry, TextureTableBinding) and entry.index == index), None)
        if size is None or size < 2 or at is None:
            raise ValueError('slot %d of the group is not a texture table' % index)
        if any(not 0 <= place < size for place in places):
            raise ValueError('a table of %d textures has no place %d' % (size, max(places)))
        held = group.entries[at]
        assert isinstance(held, TextureTableBinding)
        textures = list(held.textures)
        textures += textures[:1] * (size - len(textures))
        for place, texture in places.items():
            textures[place] = texture
        entries = list(group.entries)
        entries[at] = TextureTableBinding(index, tuple(textures))
        writes = []
        if self.timeline.finished(group.used):
            made = group
            made.entries = entries
            target = group.set
        else:
            made = _VulkanBindGroup(entries)
            made.layout, made.counts = group.layout, group.counts
            made.set = target = self.descriptor_set(group.layout, made)
            copies = [vk.VkCopyDescriptorSet(srcSet=group.set, srcBinding=number, dstSet=target, dstBinding=number,
                                             descriptorCount=count)
                      for number, count in sorted(group.counts.items()) if number != index]
            # The table's descriptors that stay are copied in one piece; the places written follow.
            copies.append(vk.VkCopyDescriptorSet(srcSet=group.set, srcBinding=index, dstSet=target, dstBinding=index,
                                                 descriptorCount=size))
            vk.vkUpdateDescriptorSets(self.handle, 0, None, len(copies), copies)
        for place, texture in sorted(places.items()):
            assert isinstance(texture, VulkanTexture)
            writes.append(vk.VkWriteDescriptorSet(
                dstSet=target, dstBinding=index, dstArrayElement=place, descriptorCount=1,
                descriptorType=formats.BINDINGS[BindingKind.TEXTURE_TABLE],
                pImageInfo=[texture.table_entry()]))
        if writes:
            vk.vkUpdateDescriptorSets(self.handle, len(writes), writes, 0, None)
        self._audit_group(made)
        return made

    # -- frames ------------------------------------------------------------------------------

    def begin_frame(self) -> Frame:
        self.alive()
        self.reap_abandoned()
        return _VulkanFrame(self)

    def create_ray_scene(self) -> RayScene:
        self.alive()
        return VulkanRayScene(self)

    def create_timer(self) -> Optional[GpuTimer]:
        self.alive()
        return _VulkanTimer(self) if self.timestamps else None

    def create_occlusion_queries(self, count: int) -> Optional[OcclusionQueries]:
        self.alive()
        return _VulkanOcclusion(self, count)

    def submit(self, frame: Frame, *, counted: bool = True) -> None:
        commands, kept = self._taken(frame)
        assert isinstance(frame, _VulkanFrame)
        number = self.timeline.next_number
        try:
            if self.audit is not None:
                self.audit.label = frame.site
            self.timeline.submit([commands], kept, frame=counted)
        except BaseException:
            for timer in frame.timers:
                timer.cancel()
            raise
        self._numbered(frame, number)
        if counted:
            self.timeline.wait_for_frames(self.frames_in_flight)
        if self._pipelines_made != self._pipelines_stored and time.monotonic() - self._last_pipeline >= self.pipeline_quiet:
            self.save_pipeline_cache()

    def submit_with_next(self, frame: Frame) -> None:
        commands, kept = self._taken(frame)
        assert isinstance(frame, _VulkanFrame)
        # Before the timeline takes it, which may submit at once.
        self._numbered(frame, self.timeline.next_number)
        self.timeline.follow(commands, kept)

    def _taken(self, frame: Frame) -> tuple[Any, list[object]]:
        """``(commands, resources)`` of ``frame``, which records nothing more; its resources are marked as used by the next submission."""
        self.alive()
        assert isinstance(frame, _VulkanFrame)
        if frame.commands is None:
            raise ValueError('the frame has been submitted already')
        frame.finish()
        commands, frame.commands, frame.record = frame.recording(), None, None
        frame.recorded.commands = None
        kept, frame.kept = list(frame.kept), {}
        frame.planned = set()
        number = self.timeline.next_number
        # _mark_used, written out: a frame names hundreds of resources, nearly all buffers.
        for each in kept:
            if type(each) is VulkanBuffer:
                each.used = number
            else:
                _mark_used(each, number)
        return commands, kept

    @staticmethod
    def _numbered(frame: _VulkanFrame, number: int) -> None:
        """Tell the read-backs and timers of ``frame`` that submission ``number`` runs it."""
        for readback in frame.readbacks:
            readback.number = number
        for timer in frame.timers:
            timer.submitted(number)

    def read_texture(self, texture: Texture, layer: int = 0, level: int = 0,
                     region: Optional[tuple[int, int, int, int]] = None) -> np.ndarray:
        self.alive()
        assert isinstance(texture, VulkanTexture)
        kind, channels = formats.texel_layout(texture.format)
        width, height = texture.level_size(level)
        x, y, w, h = region if region is not None else (0, 0, width, height)
        if x < 0 or y < 0 or w <= 0 or h <= 0 or x + w > width or y + h > height:
            raise ValueError('the region %s leaves the %dx%d level' % ((x, y, w, h), width, height))
        size = w * h * channels * np.dtype(kind).itemsize
        staging = self.create_buffer(BufferUsage.COPY_DST, size)
        with self.immediate() as commands:
            self.transition(commands, texture, texture.resting, vk.VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL)
            vk.vkCmdCopyImageToBuffer(
                commands, texture.image, vk.VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, staging.handle, 1,
                [texture.copy_region(level, layer, x, y, w, h)])
            self.transition(commands, texture, vk.VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, texture.resting)
            self.barrier(commands)
        texels: np.ndarray = np.frombuffer(staging.read(size), dtype=kind).reshape(h, w, channels)
        if kind is np.float16:
            return texels.astype(np.float32)
        return texels.copy()


@dataclasses.dataclass(eq=False)
class _Block:
    """A block of device memory, and where it is mapped if the host can see it."""

    memory: Any
    view: Any


def _shades_coarsely(physical: Any) -> bool:
    """Whether ``physical``, which has :data:`SHADING_RATE_EXTENSION`, takes a fragment shading rate set by a pipeline."""
    found = vk.VkPhysicalDeviceFragmentShadingRateFeaturesKHR()
    vk.vkGetPhysicalDeviceFeatures2(physical, vk.VkPhysicalDeviceFeatures2(pNext=found))
    return bool(found.pipelineFragmentShadingRate)


def _texture_table_size(physical: Any, limits: Any) -> int:
    """The most textures one slot of ``physical`` holds for a shader to index freely; 0 where it indexes none so."""
    found = vk.VkPhysicalDeviceVulkan12Features()
    vk.vkGetPhysicalDeviceFeatures2(physical, vk.VkPhysicalDeviceFeatures2(pNext=found))
    if not found.shaderSampledImageArrayNonUniformIndexing:
        return 0
    # Room is left under the stage's limit for the textures a pass binds beside its table.
    room = min(int(limits.maxPerStageDescriptorSampledImages), int(limits.maxDescriptorSetSampledImages)) - 64
    return max(0, min(room, TEXTURE_TABLE_LIMIT))


def _mark_used(resource: object, number: int) -> None:
    """Say that submission ``number`` uses ``resource``: the buffer, or the buffers a bind group shows."""
    if isinstance(resource, VulkanBuffer):
        resource.used = number
    elif isinstance(resource, _VulkanBindGroup):
        resource.used = number
        for buffer in resource.buffers:
            buffer.used = number


def _destroyer(destroy: Callable[..., Any], device: Any, handle: Any) -> Callable[[], None]:
    def run() -> None:
        destroy(device, handle)

    return run


@contextmanager
def _unmade_on_error(destroy: Callable[..., Any], device: Any, handle: Any) -> Iterator[None]:
    """Destroy ``handle`` where the block, which makes it usable, raises."""
    try:
        yield
    except BaseException:
        destroy(device, handle)
        raise


@contextmanager
def _released_on_error(pool: MemoryPool, place: Allocation) -> Iterator[None]:
    """Give ``place`` back to ``pool`` where the block raises."""
    try:
        yield
    except BaseException:
        pool.release(place)
        raise


def _bytes_of(data: Any) -> memoryview:
    if isinstance(data, np.ndarray):
        data = np.ascontiguousarray(data)
    view = memoryview(data)
    if not view.c_contiguous:
        view = memoryview(view.tobytes())
    return view.cast('B')


class VulkanBuffer(Buffer):
    """A buffer in device memory.

    Where :attr:`~OpenGLContext.backends.vulkan.placement.Kind.mapped` its memory is host-visible, coherent and mapped for as long as
    the buffer lives, and the host writes and reads it in place.  A buffer of the :attr:`~OpenGLContext.backends.vulkan.placement.Kind.DEVICE`
    kind is device-local: every write is a copy from staging memory that runs ahead of the next submission, and a read copies it out.
    """

    def __init__(self, device: VulkanDevice, size: int, usage: BufferUsage, device_address: bool,
                 extra_usage: int, data: Optional[memoryview] = None, clear: bool = True, hint: Optional[BufferHint] = None) -> None:
        self.device = device
        self.size = size
        self.usage = usage
        self.hint = hint
        self.kind = kind_of(usage, hint, device.discrete)
        self.device_address, self.extra_usage = device_address, extra_usage
        #: The number of the last submission, or upload, that uses the buffer.
        self.used = 0
        flags = int(vk.VK_BUFFER_USAGE_TRANSFER_SRC_BIT | vk.VK_BUFFER_USAGE_TRANSFER_DST_BIT) | extra_usage
        for named, bit in (
                (BufferUsage.VERTEX, vk.VK_BUFFER_USAGE_VERTEX_BUFFER_BIT),
                (BufferUsage.INDEX, vk.VK_BUFFER_USAGE_INDEX_BUFFER_BIT),
                (BufferUsage.UNIFORM, vk.VK_BUFFER_USAGE_UNIFORM_BUFFER_BIT),
                (BufferUsage.STORAGE, vk.VK_BUFFER_USAGE_STORAGE_BUFFER_BIT),
                (BufferUsage.INDIRECT, vk.VK_BUFFER_USAGE_INDIRECT_BUFFER_BIT)):
            if usage & named:
                flags |= bit
        if device_address:
            flags |= vk.VK_BUFFER_USAGE_SHADER_DEVICE_ADDRESS_BIT
        handle = device.handle
        self.handle = vk.vkCreateBuffer(handle, vk.VkBufferCreateInfo(size=size, usage=flags))
        with _unmade_on_error(vk.vkDestroyBuffer, handle, self.handle):
            requirements = vk.vkGetBufferMemoryRequirements(handle, self.handle)
            place = device.reserve(requirements, 0, 'buffer', device_address, self.kind)
            with _released_on_error(device.memory, place):
                vk.vkBindBufferMemory(handle, self.handle, place.handle.memory, place.offset)
        #: The buffer's bytes where the host reads and writes them in place, None for a buffer reached by copies.
        self._view: Optional[memoryview] = (
            memoryview(place.handle.view)[place.offset:place.offset + size].cast('B')
            if self.kind.mapped and place.handle.view is not None else None)
        # A new buffer holds its data, and zeros where it has none, as the interface's other devices give it.
        given = 0 if data is None else len(data)
        if self._view is not None:
            if data is not None:
                self._view[:given] = data
            if clear:
                np.frombuffer(self._view, np.uint8)[given:] = 0
        self.address = int(vk.vkGetBufferDeviceAddress(
            handle, vk.VkBufferDeviceAddressInfo(buffer=self.handle))) if device_address else 0
        buffer, pool = self.handle, device.memory

        def destroy() -> None:
            vk.vkDestroyBuffer(handle, buffer)
            pool.release(place)

        if device.audit is not None:
            device.audit.track(self, 'buffer', handle=self.handle, size=size, address=self.address,
                               place=(place.handle, place.offset, size))
        device.own(self, destroy)
        if self._view is None:
            if data is not None:
                self._copy_in(data, 0)
            if clear:
                self._zero(given, size)

    def write(self, data: Any, offset: int = 0) -> None:
        device = self.device
        device.alive()
        view = _bytes_of(data)
        if offset < 0 or offset + len(view) > self.size:
            raise ValueError('%d bytes at %d do not fit a buffer of %d' % (len(view), offset, self.size))
        if not len(view):
            return
        if self._view is not None and device.timeline.finished(self.used):
            self.fill(view, offset)
            return
        # A buffer the host cannot reach, or a submission or an upload that has not run reads the buffer: the write goes behind it.
        self._copy_in(view, offset)

    def _copy_in(self, data: memoryview, offset: int) -> None:
        """Record a copy of ``data`` from staging memory to ``offset`` of the buffer, which runs ahead of the next submission."""
        timeline = self.device.timeline
        staging, at = timeline.stage(data)
        uploads = timeline.uploads_for(self)
        vk.vkCmdCopyBuffer(uploads, staging.handle, self.handle, 1, [vk.VkBufferCopy(at, offset, len(data))])
        timeline.written(self)
        timeline.keep(self)
        self.used = timeline.next_number

    def _zero(self, start: int, end: int) -> None:
        """Record the clearing of the bytes from ``start`` to ``end``, which runs ahead of the next submission.

        A fill takes whole words; the bytes of a word that ``start`` or ``end`` cuts are written by copies.
        """
        if end <= start:
            return
        first, last = min(end, -(-start // 4) * 4), max(start, end // 4 * 4)
        if first > start:
            self._copy_in(memoryview(bytes(first - start)), start)
        if last > first:
            timeline = self.device.timeline
            vk.vkCmdFillBuffer(timeline.uploads_for(self), self.handle, first, last - first, 0)
            timeline.written(self)
            timeline.keep(self)
            self.used = timeline.next_number
        if end > max(last, first):
            self._copy_in(memoryview(bytes(end - max(last, first))), max(last, first))

    def copy_from(self, source: VulkanBuffer) -> None:
        """Copy all of ``source`` to the start of this buffer, on the device, behind what has been submitted that uses either."""
        if source.size > self.size:
            raise ValueError('%d bytes do not fit a buffer of %d' % (source.size, self.size))
        device = self.device
        device.alive()
        timeline = device.timeline
        uploads = timeline.uploads()
        vk.vkCmdCopyBuffer(uploads, source.handle, self.handle, 1, [vk.VkBufferCopy(0, 0, source.size)])
        device.barrier(uploads)
        timeline.keep(self)
        timeline.keep(source)
        self.used = source.used = timeline.next_number

    def fill(self, view: memoryview, offset: int) -> None:
        """Put ``view`` in the buffer now; nothing the GPU has yet to run reads it."""
        assert self._view is not None, 'a buffer the host cannot reach is written by a copy'
        if self.device.audit is not None:
            self.device.audit.host_write(self)
        self._view[offset:offset + len(view)] = view

    def read(self, size: int, offset: int = 0) -> bytes:
        """``size`` bytes from ``offset``, once everything submitted that uses the buffer has run."""
        device = self.device
        device.alive()
        if self._view is None:
            if offset < 0 or size < 0 or offset + size > self.size:
                raise ValueError('%d bytes at %d are not in a buffer of %d' % (size, offset, self.size))
            if not size:
                return b''
            staging = device.create_buffer(BufferUsage.COPY_DST, size)
            with device.immediate() as commands:
                device.barrier(commands)
                vk.vkCmdCopyBuffer(commands, self.handle, staging.handle, 1, [vk.VkBufferCopy(offset, 0, size)])
                device.barrier(commands)
            return staging.read(size)
        if not device.timeline.finished(self.used):
            device.timeline.wait_for(self.used)
        return bytes(self._view[offset:offset + size])


class VulkanTexture(Texture):
    """An image in device memory, resting in the layout its usage is read in."""

    def __init__(self, device: VulkanDevice, width: int, height: int, format: TextureFormat, usage: TextureUsage,
                 layers: int, mip_levels: int, cube: bool, depth: int, samples: int) -> None:
        self.device = device
        #: The ``VkImageMemoryBarrier`` and the ``VkRenderingAttachmentInfo`` of this image already made, by what they say.
        self.barriers: dict[tuple[Any, ...], Any] = {}
        self.attachments: dict[tuple[Any, ...], Any] = {}
        self._table_entry: Optional[Any] = None
        #: The regions of the blits that make the mip levels, once they have been made.
        self.mip_blits: Optional[list[list[Any]]] = None
        self.width, self.height, self.format, self.usage = width, height, format, usage
        self.layers, self.mip_levels, self.cube, self.depth = layers, mip_levels, cube, depth
        self.samples = samples
        self.vk_format = formats.TEXTURES[format]
        if format is TextureFormat.DEPTH24_STENCIL8:
            self.aspect = int(vk.VK_IMAGE_ASPECT_DEPTH_BIT | vk.VK_IMAGE_ASPECT_STENCIL_BIT)
        elif format.is_depth:
            self.aspect = int(vk.VK_IMAGE_ASPECT_DEPTH_BIT)
        else:
            self.aspect = int(vk.VK_IMAGE_ASPECT_COLOR_BIT)
        flags = int(vk.VK_IMAGE_USAGE_TRANSFER_SRC_BIT | vk.VK_IMAGE_USAGE_TRANSFER_DST_BIT)
        if usage & TextureUsage.SAMPLED:
            flags |= vk.VK_IMAGE_USAGE_SAMPLED_BIT
        if usage & TextureUsage.STORAGE:
            flags |= vk.VK_IMAGE_USAGE_STORAGE_BIT
        if usage & TextureUsage.RENDER:
            flags |= (vk.VK_IMAGE_USAGE_DEPTH_STENCIL_ATTACHMENT_BIT if format.is_depth
                      else vk.VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT)
        if usage & TextureUsage.STORAGE or not usage & TextureUsage.SAMPLED:
            self.resting = int(vk.VK_IMAGE_LAYOUT_GENERAL)
        elif format.is_depth:
            # The layout a depth buffer is tested against read-only in, and sampled in at the same time.
            self.resting = int(vk.VK_IMAGE_LAYOUT_DEPTH_STENCIL_READ_ONLY_OPTIMAL)
        else:
            self.resting = int(vk.VK_IMAGE_LAYOUT_SHADER_READ_ONLY_OPTIMAL)
        info = vk.VkImageCreateInfo(
            flags=vk.VK_IMAGE_CREATE_CUBE_COMPATIBLE_BIT if cube else 0,
            imageType=vk.VK_IMAGE_TYPE_3D if depth else vk.VK_IMAGE_TYPE_2D,
            format=self.vk_format, extent=vk.VkExtent3D(width, height, depth or 1),
            mipLevels=mip_levels, arrayLayers=layers or 1, samples=samples,
            tiling=vk.VK_IMAGE_TILING_OPTIMAL, usage=flags)
        handle = device.handle
        try:
            self.image = vk.vkCreateImage(handle, info)
        except vk.VkError as err:
            raise DeviceUnavailable('this Vulkan device makes no %s texture of that usage: %s'
                                    % (format.value, err)) from err
        with _unmade_on_error(vk.vkDestroyImage, handle, self.image):
            place = device.reserve(vk.vkGetImageMemoryRequirements(handle, self.image),
                                   vk.VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT, 'image')
            with _released_on_error(device.memory, place):
                vk.vkBindImageMemory(handle, self.image, place.handle.memory, place.offset)
        self._views: dict[tuple[int, int, int, int, int], Any] = {}
        image, views, pool = self.image, self._views, device.memory

        def destroy() -> None:
            for view in views.values():
                vk.vkDestroyImageView(handle, view)
            vk.vkDestroyImage(handle, image)
            pool.release(place)

        if device.audit is not None:
            device.audit.track(self, 'image', handle=self.image, size=place.size, place=(place.handle, place.offset, place.size))
        device.own(self, destroy)
        self._clear(device.timeline.uploads())
        device.timeline.keep(self)

    def _clear(self, commands: Any) -> None:
        """Fill a new image with zeros and leave it in its resting layout."""
        destination = vk.VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL
        self.device.transition(commands, self, vk.VK_IMAGE_LAYOUT_UNDEFINED, destination)
        whole = vk.VkImageSubresourceRange(
            aspectMask=self.aspect, levelCount=vk.VK_REMAINING_MIP_LEVELS, layerCount=vk.VK_REMAINING_ARRAY_LAYERS)
        if self.format.is_depth:
            vk.vkCmdClearDepthStencilImage(
                commands, self.image, destination, vk.VkClearDepthStencilValue(0.0, 0), 1, [whole])
        else:
            vk.vkCmdClearColorImage(commands, self.image, destination, vk.VkClearColorValue(), 1, [whole])
        self.device.transition(commands, self, destination, self.resting)

    def view(self, kind: int, level: int, levels: int, layer: int, layers: int) -> Any:
        """A view of ``levels`` mip levels from ``level`` and ``layers`` layers from ``layer``, made once."""
        key = (kind, level, levels, layer, layers)
        found = self._views.get(key)
        if found is None:
            aspect = self.aspect
            if aspect & vk.VK_IMAGE_ASPECT_STENCIL_BIT and self.usage & TextureUsage.SAMPLED:
                aspect = int(vk.VK_IMAGE_ASPECT_DEPTH_BIT)
            found = self._views[key] = vk.vkCreateImageView(self.device.handle, vk.VkImageViewCreateInfo(
                image=self.image, viewType=kind, format=self.vk_format,
                subresourceRange=vk.VkImageSubresourceRange(
                    aspectMask=aspect, baseMipLevel=level, levelCount=levels,
                    baseArrayLayer=layer, layerCount=layers)))
            if self.device.audit is not None:
                self.device.audit.alias(found, self)
        return found

    def table_entry(self) -> Any:
        """The ``VkDescriptorImageInfo`` of this texture as a place of a texture table, made once and shared by every group that has the texture in a table."""
        if self._table_entry is None:
            self._table_entry = vk.VkDescriptorImageInfo(imageView=self.sampled_view(BindingKind.TEXTURE), imageLayout=self.resting)
        return self._table_entry

    def sampled_view(self, binding: BindingKind, levels: Optional[tuple[int, int]] = None) -> Any:
        """The view a shader reads through a ``binding`` slot: every layer, and ``(first, count)`` of the mips, all where None."""
        first, count = levels if levels is not None else (0, self.mip_levels)
        if first < 0 or count < 1 or first + count > self.mip_levels:
            raise ValueError('mip levels %d to %d are not in a texture of %d levels'
                             % (first, first + count - 1, self.mip_levels))
        kind = formats.VIEWS.get(binding)
        if kind is None:
            kind = vk.VK_IMAGE_VIEW_TYPE_3D if self.depth else (
                vk.VK_IMAGE_VIEW_TYPE_2D_ARRAY if self.layers else vk.VK_IMAGE_VIEW_TYPE_2D)
        arrayed = kind in (vk.VK_IMAGE_VIEW_TYPE_2D_ARRAY, vk.VK_IMAGE_VIEW_TYPE_CUBE_ARRAY)
        layers = (self.layers or 1) if arrayed else (6 if kind == vk.VK_IMAGE_VIEW_TYPE_CUBE else 1)
        return self.view(kind, first, count, 0, layers)

    def level_size(self, level: int) -> tuple[int, int]:
        """The ``(width, height)`` of mip ``level``; ``ValueError`` past the chain."""
        if not 0 <= level < self.mip_levels:
            raise ValueError('mip level %d is not in a texture of %d levels' % (level, self.mip_levels))
        return max(self.width >> level, 1), max(self.height >> level, 1)

    def check_layer(self, level: int, layer: int) -> None:
        """``ValueError`` where mip ``level`` has no ``layer``, or no slice of a 3D texture, of that number."""
        slices = max(self.depth >> level, 1) if self.depth else (self.layers or 1)
        if not 0 <= layer < slices:
            raise ValueError('layer %d is not in a texture of %d layers' % (layer, slices))

    def copy_region(self, level: int, layer: int, x: int, y: int, width: int, height: int) -> Any:
        """The ``VkBufferImageCopy`` of a rectangle of one level of one layer, or one slice of a 3D texture."""
        self.check_layer(level, layer)
        aspect = self.aspect & ~int(vk.VK_IMAGE_ASPECT_STENCIL_BIT)
        return vk.VkBufferImageCopy(
            imageSubresource=vk.VkImageSubresourceLayers(
                aspectMask=aspect, mipLevel=level, baseArrayLayer=0 if self.depth else layer, layerCount=1),
            imageOffset=vk.VkOffset3D(x, y, layer if self.depth else 0),
            imageExtent=vk.VkExtent3D(width, height, 1))

    def write(self, texels: np.ndarray, x: int = 0, y: int = 0, level: int = 0, layer: int = 0) -> None:
        device = self.device
        device.alive()
        kind, channels = formats.texel_layout(self.format)
        width, height = self.level_size(level)
        self.check_layer(level, layer)
        texels = np.asarray(texels)
        if texels.ndim == 2:
            texels = texels[:, :, None]
        if texels.ndim != 3:
            raise ValueError('a texture takes a (height, width, channels) array, not shape %s' % (texels.shape,))
        h, w = texels.shape[:2]
        if texels.shape[2] != channels or x < 0 or y < 0 or x + w > width or y + h > height:
            raise ValueError('an array of shape %s written at (%d, %d) goes past the %dx%d texture '
                             'or does not match its %s texels' % (texels.shape, x, y, width, height, self.format.value))
        region = self.copy_region(level, layer, x, y, w, h)
        timeline = device.timeline
        staging, region.bufferOffset = timeline.stage(_bytes_of(np.ascontiguousarray(texels, dtype=kind)))
        uploads = timeline.uploads()
        device.transition(uploads, self, self.resting, vk.VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL)
        vk.vkCmdCopyBufferToImage(
            uploads, staging.handle, self.image, vk.VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 1, [region])
        device.transition(uploads, self, vk.VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, self.resting)
        timeline.keep(self)


class VulkanSwapImage(VulkanTexture):
    """An image of a swapchain: a colour target the presentation engine owns, resting ready to be presented."""

    def __init__(self, device: VulkanDevice, image: Any, width: int, height: int, format: TextureFormat,
                 vk_format: int) -> None:
        self.device = device
        self.image = image
        self.width, self.height, self.format, self.vk_format = width, height, format, vk_format
        self.usage = TextureUsage.RENDER | TextureUsage.COPY_SRC
        self.layers, self.mip_levels, self.cube, self.depth, self.samples = 0, 1, False, 0, 1
        self.aspect = int(vk.VK_IMAGE_ASPECT_COLOR_BIT)
        self.resting = int(vk.VK_IMAGE_LAYOUT_PRESENT_SRC_KHR)
        self._views = {}
        self.barriers: dict[tuple[Any, ...], Any] = {}
        self.attachments: dict[tuple[Any, ...], Any] = {}
        self._prepared = False

    def prepare(self) -> None:
        """Give an image acquired for the first time its resting layout, in the uploads."""
        if not self._prepared:
            self._prepared = True
            self.device.transition(self.device.timeline.uploads(), self, vk.VK_IMAGE_LAYOUT_UNDEFINED, self.resting)

    def release(self) -> None:
        """Destroy the views of the image, whose swapchain is going; the device is idle."""
        for view in self._views.values():
            vk.vkDestroyImageView(self.device.handle, view)
        self._views.clear()
        self.attachments.clear()


class _VulkanSampler(Sampler):
    def __init__(self, device: VulkanDevice, handle: Any) -> None:
        self.handle = handle
        device.own(self, _destroyer(vk.vkDestroySampler, device.handle, handle))


class _VulkanProgram:
    """The ``VkShaderModule`` of each stage of a description, made as pipelines ask for them.

    A stage is SPIR-V bytes, whose constants a pipeline sets by specialization, or WGSL or GLSL
    text translated here, with WGSL's ``override`` constants set as it is translated.
    """

    def __init__(self, device: VulkanDevice, description: ProgramDescription) -> None:
        self._device = device
        self._description = description
        self._modules: dict[tuple[Any, tuple[tuple[str, float], ...]], Any] = {}

    @property
    def description(self) -> ProgramDescription:
        return self._description

    def stage(self, stage: ShaderStage, constants: Mapping[str, float]) -> Any:
        """The pipeline stage of ``stage``, with ``constants`` set."""
        source = self._description.stage(stage)
        if source is None:
            raise ValueError('the program has no %s stage' % (stage.value,))
        built = bool(source.spirv)
        specialized = _specialization(self._description, constants) if built else None
        translated = () if built else tuple(sorted(constants.items()))
        key = (source.spirv if built else source.text, translated)
        module = self._modules.get(key)
        if module is None:
            if built:
                code = source.spirv
            elif shaders.is_glsl(source.text):
                if constants:
                    raise DeviceUnavailable('a GLSL program takes no shader constants by name')
                code = shaders.compile_glsl(source.text, shaders.STAGE_SUFFIXES[stage])
            else:
                code = shaders.compile_wgsl(source.text, constants, self._description.label)
            module = self._modules[key] = self._device.shader_module(code, self)
        return vk.VkPipelineShaderStageCreateInfo(
            stage=formats.SHADER_STAGES[stage], module=module, pName=source.entry,
            pSpecializationInfo=specialized)

    def stages(self, constants: Mapping[str, float]) -> list[Any]:
        return [self.stage(each.stage, constants) for each in self._description.stages]


def _specialization(description: ProgramDescription, constants: Mapping[str, float]) -> Any:
    """The ``VkSpecializationInfo`` setting ``constants`` of a SPIR-V program, or None where there are none."""
    if not constants:
        return None
    numbered = description.numbered(constants)
    values = np.zeros(len(numbered), np.uint32)
    entries = []
    for index, (number, value, kind) in enumerate(numbered):
        values[index] = (np.array(value, np.float32).view(np.uint32) if kind == 'float'
                         else np.array(int(value), np.int64).astype(np.uint32))
        entries.append(vk.VkSpecializationMapEntry(constantID=number, offset=4 * index, size=4))
    return vk.VkSpecializationInfo(pMapEntries=entries, dataSize=values.nbytes, pData=values.tobytes())


class _VulkanPipeline(Pipeline):
    def __init__(self, bind_groups: Sequence[Sequence[BindingLayout]], point: int) -> None:
        self.bind_groups = tuple(tuple(group) for group in bind_groups)
        self.point = point
        self.set_layouts: list[Any] = []
        self.layout: Any = None
        self.handle: Any = None


class _VulkanBindGroup(BindGroup):
    def __init__(self, entries: list[Any]) -> None:
        #: Held so that what the set names lives as long as the group; the buffers among them are in :attr:`buffers`.
        self.buffers: tuple[Any, ...] = ()
        self.entries = entries
        self.structures: list[Any] = []
        self.set: Any = None
        #: The set layout it was made for, how many descriptors each of its bindings holds, and the number of the last submission that reads it.
        self.layout: Any = None
        self.counts: dict[int, int] = {}
        self.used = 0

    @property
    def entries(self) -> list[Any]:
        return self._entries

    @entries.setter
    def entries(self, entries: list[Any]) -> None:
        self._entries = entries
        self.buffers = tuple(entry.buffer for entry in entries if isinstance(entry, BufferBinding))

    def textures(self) -> tuple[Texture, ...]:
        return tuple(entry.texture for entry in self._entries if isinstance(entry, TextureBinding))


class _Encoder:
    """What a render pass and a compute pass both record.

    A bind group is bound at the draw that uses it, so it can be set before its pipeline and stays
    set across a change of pipeline.
    """

    def __init__(self, frame: _VulkanFrame) -> None:
        self.frame = frame
        self.pipeline: Optional[_VulkanPipeline] = None
        self.groups: dict[int, tuple[_VulkanBindGroup, tuple[int, ...]]] = {}
        self.unbound: set[int] = set()
        #: The buffers bound as vertex buffers by slot and as the index buffer, which a draw of the same mesh page does not bind again.
        self.vertex_buffers: dict[int, VulkanBuffer] = {}
        self.index_buffer: Optional[VulkanBuffer] = None
        self.index_format: Optional[IndexFormat] = None
        #: What the pass records its commands with, the frame's.
        self.record = frame.open_record()

    @property
    def commands(self) -> Any:
        """The command buffer the pass records into, with every command of the pass so far in it."""
        return self.frame.recording()

    def set_pipeline(self, pipeline: Pipeline) -> None:
        assert isinstance(pipeline, _VulkanPipeline)
        if pipeline is self.pipeline:
            return
        self.pipeline = pipeline
        self.unbound = set(self.groups)
        self.frame.kept[pipeline] = None
        self.record.bind_pipeline(pipeline.point, pipeline.handle)

    def set_bind_group(self, index: int, group: BindGroup, offsets: Sequence[int] = ()) -> None:
        assert isinstance(group, _VulkanBindGroup)
        self.frame.hold_group(group)
        self.groups[index] = (group, tuple(offsets))
        self.unbound.add(index)

    def bind(self) -> None:
        """Bind the groups the pipeline reads that are not bound under it yet."""
        pipeline = self.pipeline
        if pipeline is None:
            raise ValueError('a draw is made after a pipeline is set')
        if not self.unbound:
            return
        for index in sorted(self.unbound):
            if index < len(pipeline.bind_groups):
                group, offsets = self.groups[index]
                self.record.bind_group(pipeline.point, pipeline.layout, index, group.set, offsets)
        self.unbound.clear()


#: The native loop (``native/render_core``) that records runs and meshes, None where it is not installed or is built for another interface (:mod:`OpenGLContext.nativecore`) or ``OPENGLCONTEXT_NATIVE`` is ``off``.
NATIVE: Any = nativecore.load()


def _release_plan(number: int) -> None:
    """Give the native recorder back the plan registered as ``number``, as the plan is let go."""
    if NATIVE is not None:
        NATIVE.release_plans([number])


def _registered(plan: MeshPlan) -> int:
    """The number the native recorder keeps ``plan`` under, registered the first time it is asked and given back when the plan is let go."""
    found = plan.registered
    if found is None:
        assert NATIVE is not None
        assert isinstance(plan.pipeline, _VulkanPipeline) and isinstance(plan.group, _VulkanBindGroup) and isinstance(plan.indices, VulkanBuffer)
        buffers = plan.buffers
        handles = [int(each.handle) for each in buffers if isinstance(each, VulkanBuffer)]
        assert len(handles) == len(buffers) <= 4
        found = plan.registered = NATIVE.register_plan(
            int(plan.pipeline.handle), int(plan.pipeline.layout), int(plan.group.set), handles, int(plan.indices.handle))
        weakref.finalize(plan, _release_plan, found).atexit = False
    return found


def _registered_run(plan: RunPlan) -> int:
    """The number the native recorder keeps the run ``plan`` under, registered the first time it is asked and given back when the plan is let go.

    A run binds its vertices, its extras and its joints and weights, each that it has in the next slot.
    """
    found = plan.registered
    if found is None:
        assert NATIVE is not None
        assert isinstance(plan.pipeline, _VulkanPipeline) and isinstance(plan.group, _VulkanBindGroup)
        assert isinstance(plan.vertices, VulkanBuffer) and isinstance(plan.indices, VulkanBuffer)
        handles = [int(plan.vertices.handle)]
        for each in (plan.extras, plan.skin):
            if each is not None:
                assert isinstance(each, VulkanBuffer)
                handles.append(int(each.handle))
        found = plan.registered = NATIVE.register_plan(
            int(plan.pipeline.handle), int(plan.pipeline.layout), int(plan.group.set), handles, int(plan.indices.handle))
        weakref.finalize(plan, _release_plan, found).atexit = False
    return found


def _run_resources(plan: RunPlan) -> dict[Any, None]:
    """What a frame that draws the run ``plan`` keeps until it has run: the pipeline, the group, the buffers."""
    found: dict[Any, None] = plan.resources
    if found is None:
        found = plan.resources = dict.fromkeys(each for each in (plan.pipeline, plan.group, plan.vertices, plan.indices, plan.extras, plan.skin)
                                               if each is not None)
    return found


def _resources_of(plan: MeshPlan) -> dict[Any, None]:
    """What a frame that draws ``plan`` keeps until it has run: the pipeline, the group, the buffers."""
    found: dict[Any, None] = plan.resources
    if found is None:
        found = plan.resources = dict.fromkeys((plan.pipeline, plan.group, plan.indices, *plan.buffers))
    return found


class _VulkanRenderEncoder(_Encoder, RenderPassEncoder):
    def set_area(self, x: int, y: int, width: int, height: int) -> None:
        self.set_viewport(x, y, width, height)
        self.set_scissor(x, y, width, height)

    def set_viewport(self, x: int, y: int, width: int, height: int) -> None:
        self.record.viewport(x, y, width, height)

    def set_scissor(self, x: int, y: int, width: int, height: int) -> None:
        self.record.scissor(x, y, width, height)

    def set_shading_rate(self, width: int, height: int) -> None:
        if not self.frame.device.coarse_shading:
            super().set_shading_rate(width, height)
            return
        # The rate set here is the whole of it: no rate a primitive or an attachment names changes it.
        self.record.shading_rate(width, height)

    def set_vertex_buffer(self, slot: int, buffer: Buffer) -> None:
        assert isinstance(buffer, VulkanBuffer)
        if self.vertex_buffers.get(slot) is buffer:
            return
        self.vertex_buffers[slot] = buffer
        self.frame.kept[buffer] = None
        self.record.vertex_buffer(slot, buffer.handle)

    def set_index_buffer(self, buffer: Buffer, format: IndexFormat = IndexFormat.UINT32) -> None:
        assert isinstance(buffer, VulkanBuffer)
        if self.index_buffer is buffer and self.index_format is format:
            return
        self.index_buffer, self.index_format = buffer, format
        self.frame.kept[buffer] = None
        self.record.index_buffer(buffer.handle, formats.INDEX[IndexFormat(format)])

    def draw(self, vertex_count: int, instance_count: int = 1, first_instance: int = 0, *,
             first_vertex: int = 0) -> None:
        self.bind()
        self.record.draw(vertex_count, instance_count, first_vertex, first_instance)

    def draw_indexed(self, index_count: int, instance_count: int = 1, first_instance: int = 0, *,
                     first_index: int = 0, base_vertex: int = 0) -> None:
        self.bind()
        self.record.draw_indexed(index_count, instance_count, first_index, base_vertex, first_instance)

    def draw_indirect(self, buffer: Buffer, offset: int = 0, indexed: bool = False) -> None:
        assert isinstance(buffer, VulkanBuffer)
        self.frame.kept[buffer] = None
        self.bind()
        self.record.draw_indirect(buffer.handle, offset, 1, indexed)

    def draw_runs(self, shared: Sequence[tuple[int, BindGroup, Sequence[int]]],
                  runs: Sequence[tuple[RunPlan, int, Buffer, int, int]]) -> None:
        device = self.frame.device
        # A native loop that binds two vertex buffers a run records the runs that bind no joints and weights.
        joints = getattr(NATIVE, 'RUN_BUFFERS', 2) >= 3
        if NATIVE is None or not device.multi_draw or not runs or (not joints and any(each[0].skin is not None for each in runs)):
            super().draw_runs(shared, runs)
            return
        kept = self.frame.kept
        made = []
        for plan, mapping_offset, indirect, at, count in runs:
            held = plan.prepared
            if held is None:
                assert isinstance(plan.pipeline, _VulkanPipeline) and isinstance(plan.group, _VulkanBindGroup)
                assert isinstance(plan.vertices, VulkanBuffer) and isinstance(plan.indices, VulkanBuffer)
                extras, skin = plan.extras, plan.skin
                assert extras is None or isinstance(extras, VulkanBuffer)
                assert skin is None or isinstance(skin, VulkanBuffer)
                held = plan.prepared = (
                    (int(plan.pipeline.handle), int(plan.pipeline.layout), int(plan.group.set), int(plan.vertices.handle),
                     0 if extras is None else int(extras.handle), int(plan.indices.handle), 0 if skin is None else int(skin.handle)),
                    dict.fromkeys(each for each in (plan.pipeline, plan.group, plan.vertices, plan.indices, extras, skin) if each is not None))
            assert isinstance(indirect, VulkanBuffer)
            handles = held[0]
            row = (handles[0], handles[1], handles[2], mapping_offset, handles[3], handles[4], handles[5], int(indirect.handle), at, count)
            made.append((*row, handles[6]) if joints else row)
            kept.update(held[1])
            kept[indirect] = None
        common = []
        for index, group, offsets in shared:
            assert isinstance(group, _VulkanBindGroup)
            common.append((index, int(group.set), list(offsets)))
            self.frame.hold_group(group)
        if device.audit is not None:
            device.audit.uses(self.commands, ints_of_native(made, common))
        NATIVE.record_runs(int(device.instance), int(device.handle), int(self.commands), common, made, device.most_draws)
        self.pipeline, self.groups, self.unbound = None, {}, set()
        self.vertex_buffers, self.index_buffer = {}, None

    def draw_run_rows(self, shared: Sequence[Sequence[tuple[int, BindGroup, Sequence[int]]]], plans: Sequence[RunPlan], rows: np.ndarray,
                      indirect: Buffer) -> None:
        record = getattr(NATIVE, 'record_run_rows', None)
        if record is None or not len(rows) or self.frame.device.audit is not None:
            super().draw_run_rows(shared, plans, rows, indirect)
            return
        assert isinstance(indirect, VulkanBuffer)
        frame = self.frame
        device = frame.device
        kept, planned = frame.kept, frame.planned
        numbers = []
        for plan in plans:
            number = plan.registered
            numbers.append(_registered_run(plan) if number is None else number)
            if plan not in planned:
                planned.add(plan)
                kept.update(_run_resources(plan))
        kept[indirect] = None
        common = []
        for each in shared:
            listed = []
            for index, group, offsets in each:
                assert isinstance(group, _VulkanBindGroup)
                listed.append((index, int(group.set), list(offsets)))
                frame.hold_group(group)
            common.append(listed)
        record(int(device.instance), int(device.handle), int(self.commands), common, np.asarray(numbers, dtype=np.uint32),
               np.ascontiguousarray(rows, dtype=np.int64), int(indirect.handle), device.most_draws)
        self.pipeline, self.groups, self.unbound = None, {}, set()
        self.vertex_buffers, self.index_buffer = {}, None

    def draw_meshes(self, shared: Sequence[Sequence[tuple[int, BindGroup, Sequence[int]]]], draws: Sequence[MeshDraw]) -> None:
        record = getattr(NATIVE, 'record_meshes', None)
        if record is None or not draws:
            super().draw_meshes(shared, draws)
            return
        kept = self.frame.kept
        made = []
        for draw in draws:
            plan = draw.plan
            held = plan.prepared
            if held is None:
                assert isinstance(plan.pipeline, _VulkanPipeline) and isinstance(plan.group, _VulkanBindGroup) and isinstance(plan.indices, VulkanBuffer)
                buffers = plan.buffers
                vertex_handles = [int(each.handle) for each in buffers if isinstance(each, VulkanBuffer)]
                assert len(vertex_handles) == len(buffers)
                held = plan.prepared = (
                    (int(plan.pipeline.handle), int(plan.pipeline.layout), int(plan.group.set), vertex_handles, int(plan.indices.handle)),
                    dict.fromkeys((plan.pipeline, plan.group, plan.indices, *buffers)))
            handles = held[0]
            made.append((handles[0], handles[1], handles[2], draw.offsets, handles[3], handles[4], draw.index_count, draw.instances,
                         draw.first_index, draw.base_vertex, draw.first_instance, draw.shared))
            kept.update(held[1])
        common = []
        for each in shared:
            listed = []
            for index, group, offsets in each:
                assert isinstance(group, _VulkanBindGroup)
                listed.append((index, int(group.set), list(offsets)))
                self.frame.hold_group(group)
            common.append(listed)
        if self.frame.device.audit is not None:
            self.frame.device.audit.uses(self.commands, ints_of_native(made, common))
        record(int(self.frame.device.instance), int(self.frame.device.handle), int(self.commands), common, made)
        self.pipeline, self.groups, self.unbound = None, {}, set()
        self.vertex_buffers, self.index_buffer = {}, None

    def _prepared_set(self, meshes: MeshSet) -> tuple[tuple[np.ndarray, np.ndarray, np.ndarray], dict[Any, None]]:
        """What the native recorder is given of ``meshes``: the number of each template's plan, its list of shared groups and its arguments, and what the plans keep alive.

        Made once for the set; the plans' numbers are given back when the set is let go.
        """
        held: Any = meshes.prepared
        if held is not None:
            return cast(tuple[tuple[np.ndarray, np.ndarray, np.ndarray], dict[Any, None]], held)
        numbers = []
        alive: dict[Any, None] = {}
        for plan in meshes.plans:
            numbers.append(_registered(plan))
            alive.update(_resources_of(plan))
        made = ((np.asarray(numbers, dtype=np.uint32), np.ascontiguousarray(meshes.shared, dtype=np.uint32),
                 np.ascontiguousarray(meshes.args, dtype=np.int32)), alive)
        meshes.prepared = made
        return made

    def draw_mesh_rows(self, shared: Sequence[Sequence[tuple[int, BindGroup, Sequence[int]]]], plans: Sequence[MeshPlan], rows: np.ndarray) -> None:
        record = getattr(NATIVE, 'record_mesh_rows', None)
        if record is None or not len(rows) or self.frame.device.audit is not None:
            super().draw_mesh_rows(shared, plans, rows)
            return
        frame = self.frame
        kept, planned = frame.kept, frame.planned
        numbers = []
        for plan in plans:
            numbers.append(_registered(plan))
            if plan not in planned:
                planned.add(plan)
                kept.update(_resources_of(plan))
        common = []
        for each in shared:
            listed = []
            for index, group, offsets in each:
                assert isinstance(group, _VulkanBindGroup)
                listed.append((index, int(group.set), list(offsets)))
                frame.hold_group(group)
            common.append(listed)
        record(int(frame.device.instance), int(frame.device.handle), int(self.commands), common, np.asarray(numbers, dtype=np.uint32),
               np.ascontiguousarray(rows, dtype=np.int64))
        self.pipeline, self.groups, self.unbound = None, {}, set()
        self.vertex_buffers, self.index_buffer = {}, None

    def draw_mesh_set(self, shared: Sequence[Sequence[tuple[int, BindGroup, Sequence[int]]]], meshes: MeshSet, members: np.ndarray,
                      first_offset: int, stride: int) -> None:
        record = getattr(NATIVE, 'record_mesh_set', None)
        if record is None or not len(members):
            super().draw_mesh_set(shared, meshes, members, first_offset, stride)
            return
        (plan, lists, args), alive = self._prepared_set(meshes)
        kept = self.frame.kept
        if meshes.kept_in is None or meshes.kept_in() is not self.frame:
            kept.update(alive)
            meshes.kept_in = weakref.ref(self.frame)
        common = []
        for each in shared:
            listed = []
            for index, group, offsets in each:
                assert isinstance(group, _VulkanBindGroup)
                listed.append((index, int(group.set), list(offsets)))
                self.frame.hold_group(group)
                if self.frame.device.audit is not None:
                    self.frame.device.audit.uses_resources(self.commands, [group])
            common.append(listed)
        if self.frame.device.audit is not None:
            self.frame.device.audit.uses_resources(self.commands, alive)
        record(int(self.frame.device.instance), int(self.frame.device.handle), int(self.commands), common, plan, lists, args,
               np.ascontiguousarray(members, dtype=np.uint32), first_offset, stride)
        self.pipeline, self.groups, self.unbound = None, {}, set()
        self.vertex_buffers, self.index_buffer = {}, None

    def begin_occlusion(self, queries: OcclusionQueries, index: int) -> None:
        assert isinstance(queries, _VulkanOcclusion)
        self.record.begin_query(queries.queries, index)

    def end_occlusion(self, queries: OcclusionQueries, index: int) -> None:
        assert isinstance(queries, _VulkanOcclusion)
        self.record.end_query(queries.queries, index)

    def draw_indexed_indirect_many(self, buffer: Buffer, offset: int, count: int) -> None:
        assert isinstance(buffer, VulkanBuffer)
        if not self.frame.device.multi_draw:
            super().draw_indexed_indirect_many(buffer, offset, count)
            return
        self.frame.kept[buffer] = None
        self.bind()
        most = self.frame.device.most_draws
        for at in range(0, count, most):
            self.record.draw_indirect(buffer.handle, offset + 20 * at, min(most, count - at), True)


class _VulkanComputeEncoder(_Encoder, ComputePassEncoder):
    #: Whether the pass has dispatched.
    dispatched = False

    def dispatch(self, x: int, y: int = 1, z: int = 1) -> None:
        self.bind()
        if self.dispatched:
            # What one dispatch writes, the next of the pass reads.
            self.record.barrier([], True)
        self.dispatched = True
        self.record.dispatch(x, y, z)


class _VulkanReadback(Readback):
    def __init__(self, device: VulkanDevice, parts: list[tuple[VulkanBuffer, int, type, int]]) -> None:
        self.device = device
        self.parts: Optional[list[tuple[VulkanBuffer, int, type, int]]] = parts
        #: The number of the submission that copies the texels, None until the frame is submitted.
        self.number: Optional[int] = None

    def ready(self) -> bool:
        return self.parts is None or (self.number is not None and self.device.timeline.finished(self.number))

    def result(self) -> list[np.ndarray]:
        self.device.alive()
        if self.parts is None or self.number is None:
            raise RuntimeError('the readback has no texels: it was read or released, or its frame was not submitted')
        self.device.timeline.wait_for(self.number)
        found = []
        for buffer, count, kind, channels in self.parts:
            values: np.ndarray = np.frombuffer(buffer.read(count * 4), dtype=kind).reshape(count, channels).copy()
            found.append(values.astype(np.float32) if kind is np.float16 else values)
        self.release()
        return found

    def release(self) -> None:
        self.parts = None


class _VulkanTimer(GpuTimer):
    """Two timestamps in a query pool."""

    def __init__(self, device: VulkanDevice) -> None:
        self.device = device
        self.queries = vk.vkCreateQueryPool(device.handle, vk.VkQueryPoolCreateInfo(
            queryType=vk.VK_QUERY_TYPE_TIMESTAMP, queryCount=2))
        device.own(self, _destroyer(vk.vkDestroyQueryPool, device.handle, self.queries))
        self._outstanding = False
        #: The submission that measures, None while there is none.
        self._number: Optional[int] = None
        self._tag: Any = None

    @property
    def idle(self) -> bool:
        return not self._outstanding

    def record(self, tag: Any) -> None:
        """The frame being recorded measures this timer, with ``tag``."""
        self._outstanding, self._number, self._tag = True, None, tag

    def cancel(self) -> None:
        """The frame that measures this timer was not run."""
        self._outstanding = False

    def submitted(self, number: int) -> None:
        """The frame that measures this timer is submission ``number``."""
        self._number = number

    def poll(self) -> None:
        self.device.alive()
        if self._number is not None and self.device.timeline.finished(self._number):
            self._collect()

    def wait(self) -> None:
        self.device.alive()
        if self._number is not None:
            self.device.timeline.wait_for(self._number)
            self._collect()

    def _collect(self) -> None:
        stamps = np.zeros(2, np.uint64)
        with noting_loss(self.device):
            found = vk.vkGetQueryPoolResults(
                self.device.handle, self.queries, 0, 2, stamps.nbytes, stamps, 8,
                vk.VK_QUERY_RESULT_64_BIT | vk.VK_QUERY_RESULT_WAIT_BIT)
        if found != vk.VK_SUCCESS:
            return
        self._outstanding, self._number = False, None
        ticks = timestamp_ticks(int(stamps[0]), int(stamps[1]), self.device.timestamp_bits)
        if ticks is not None:
            self.milliseconds = float(ticks) * self.device.timestamp_period * 1e-6
            self.reading += 1
            self.tag = self._tag


class _VulkanOcclusion(OcclusionQueries):
    """Occlusion queries in a query pool."""

    def __init__(self, device: VulkanDevice, count: int) -> None:
        self.device = device
        self.count = count
        self.queries = vk.vkCreateQueryPool(device.handle, vk.VkQueryPoolCreateInfo(
            queryType=vk.VK_QUERY_TYPE_OCCLUSION, queryCount=count))
        device.own(self, _destroyer(vk.vkDestroyQueryPool, device.handle, self.queries))
        self._outstanding = False
        self._number: Optional[int] = None
        self._used = 0
        self._tag: Any = None

    @property
    def idle(self) -> bool:
        return not self._outstanding

    def record(self, used: int, tag: Any) -> None:
        """The frame being recorded measures the first ``used`` queries, with ``tag``."""
        if not 0 <= used <= self.count:
            raise ValueError('%d queries of %d were measured' % (used, self.count))
        self._outstanding, self._number, self._used, self._tag = True, None, used, tag

    def cancel(self) -> None:
        self._outstanding = False

    def submitted(self, number: int) -> None:
        self._number = number

    def poll(self) -> None:
        self.device.alive()
        if self._number is not None and self.device.timeline.finished(self._number):
            self._collect()

    def wait(self) -> None:
        self.device.alive()
        if self._number is not None:
            self.device.timeline.wait_for(self._number)
            self._collect()

    def _collect(self) -> None:
        counts = np.zeros(max(self._used, 1), np.uint64)
        if self._used:
            # The submission has run, so every query it began is available.  One it did not begin never is, and is left at the zero it was given.
            with noting_loss(self.device):
                found = vk.vkGetQueryPoolResults(
                    self.device.handle, self.queries, 0, self._used, counts.nbytes, counts, 8, vk.VK_QUERY_RESULT_64_BIT)
            if found not in (vk.VK_SUCCESS, vk.VK_NOT_READY):
                return
        self._outstanding, self._number = False, None
        self.seen = tuple(bool(count) for count in counts[:self._used])
        self.reading += 1
        self.tag = self._tag


class _OpenFrame:
    """What a frame has recorded and not submitted, which the device gives up when the frame is collected without being submitted."""

    __slots__ = ('commands', 'readbacks', 'timers')

    def __init__(self, commands: Any, readbacks: list[Any], timers: list[Any]) -> None:
        self.commands = commands
        self.readbacks = readbacks
        self.timers = timers


class _VulkanFrame(Frame):
    def __init__(self, device: VulkanDevice) -> None:
        self.device = device
        self.commands: Any = device.begin_commands()
        #: What the recorded commands name, each once, held until they have run.
        self.kept: dict[object, None] = {}
        #: The mesh and run plans whose resources are in :attr:`kept`.
        self.planned: set[MeshPlan | RunPlan] = set()
        self.readbacks: list[_VulkanReadback] = []
        self.timers: list[Any] = []
        #: The passes begun in this command buffer, for the quirk that a pass after a certain one is preceded by a reset pass.
        self.passes = driver_quirks.PassTracker(driver_quirks.COLOUR_ONLY_AFTER_DEPTH in device.quirks)
        #: The layout each ``(texture, level, layer)`` drawn into was left in, where that is not the one it rests in.  The next command that may
        #: read one is preceded by a barrier that takes all of them to rest (:meth:`_settle`), so a pass ends with no barrier of its own.
        self.left: dict[tuple[VulkanTexture, int, int], int] = {}
        #: Whether a dispatch has written what no barrier has made visible.
        self.unseen = False
        self.recorded = _OpenFrame(self.commands, self.readbacks, self.timers)
        #: What the frame's commands are recorded with, None once it is submitted.
        self.record: Any = (recorders.TapedCommands(NATIVE, device.instance, device.handle, self.commands) if device.taped
                            else recorders.DirectCommands(self.commands))
        #: Where the pass being recorded begins on the tape (its words, what they name by address and the flushes before it), and its
        #: attachments, area and signature.
        self._began = (0, 0, 0)
        self._about: tuple[Any, ...] = ((), (0, 0), None)
        #: Whether a pass of a list has been played.
        self._replayed = False
        weakref.finalize(self, device._abandoned.append, self.recorded).atexit = False
        #: Where the frame was begun, for the device's audit.
        self.site = auditing.caller() if device.audit is not None else ''

    def abandon(self) -> None:
        self.commands = self.record = None
        self.device.abandon(self.recorded)

    def hold(self, group: BindGroup) -> None:
        assert isinstance(group, _VulkanBindGroup)
        self.hold_group(group)

    def hold_group(self, group: _VulkanBindGroup) -> None:
        """Hold ``group`` until the frame has run, which uses it from here on.

        The commands being recorded name its descriptor set, which a write to the set in place would make invalid, so the group counts as
        in use by the submission this frame is (``used``) from the first time the frame binds it.
        """
        self.kept[group] = None
        group.used = max(group.used, self.device.timeline.next_number)

    def open_record(self) -> Any:
        """What the frame's commands are recorded with; ``ValueError`` once it is submitted."""
        if self.record is None:
            raise ValueError('the frame has been submitted')
        return self.record

    def recording(self) -> Any:
        """The command buffer, holding every command recorded so far, for a caller that records into it itself.

        A command recorded through the frame after this is behind it only where the caller asks again.
        """
        self.open_record().flush()
        return self.commands

    def _settle(self, wanted: Sequence[tuple[VulkanTexture, int, int, int]] = (), memory: bool = True) -> None:
        """One barrier call that takes each ``(texture, layout, level, layer)`` of ``wanted`` to its layout and everything else drawn into to rest.

        Every earlier write is visible to the commands after it where ``memory``; without it, those of the images it moves are.
        """
        left = self.left
        moves: list[tuple[VulkanTexture, int, int, Optional[int], Optional[int]]] = []
        for texture, layout, level, layer in wanted:
            old = left.pop((texture, level, layer), texture.resting)
            if old != layout:
                moves.append((texture, old, layout, level, layer))
        for (texture, level, layer), old in left.items():
            moves.append((texture, old, texture.resting, level, layer))
        left.clear()
        if moves or memory:
            self.open_record().barrier([VulkanDevice._image_barrier(*move) for move in moves], memory)
        if memory:
            self.unseen = False

    def finish(self) -> None:
        """Take everything the frame drew into to rest, and make what it wrote visible to what is submitted after it; the last command recorded."""
        self._settle(memory=self.unseen)

    @contextmanager
    def compute_pass(self, writes: Sequence[Texture] = ()) -> Iterator[ComputePassEncoder]:
        self._settle()
        self.unseen = True
        self._mark()
        yield _VulkanComputeEncoder(self)

    def stamp(self, timer: GpuTimer, index: int) -> None:
        assert isinstance(timer, _VulkanTimer)
        record = self.open_record()
        record.reset_queries(timer.queries, index, 1)
        record.timestamp(timer.queries, index)
        self.kept[timer] = None

    def resolve(self, timer: GpuTimer, tag: Any = None) -> None:
        assert isinstance(timer, _VulkanTimer)
        timer.record(tag)
        self.timers.append(timer)

    def reset_occlusion(self, queries: OcclusionQueries) -> None:
        assert isinstance(queries, _VulkanOcclusion)
        self.open_record().reset_queries(queries.queries, 0, queries.count)
        self.kept[queries] = None

    def resolve_occlusion(self, queries: OcclusionQueries, used: int, tag: Any = None) -> None:
        assert isinstance(queries, _VulkanOcclusion)
        queries.record(used, tag)
        self.timers.append(queries)

    def read_texels(self, reads: Sequence[tuple[Texture, Sequence[tuple[int, int]]]]) -> Readback:
        device = self.device
        self._settle()
        commands = self.recording()
        parts: list[tuple[VulkanBuffer, int, type, int]] = []
        for texture, points in reads:
            assert isinstance(texture, VulkanTexture)
            kind, channels = formats.texel_layout(texture.format)
            if texture.format.texel_bytes != 4:
                raise ValueError('a texel of %s is not 4 bytes, which a readback takes' % (texture.format.value,))
            for x, y in points:
                if not (0 <= x < texture.width and 0 <= y < texture.height):
                    raise ValueError('the texel (%d, %d) is not in a %dx%d texture' % (x, y, texture.width, texture.height))
            staging = device.create_buffer(BufferUsage.COPY_DST, max(4 * len(points), 4))
            device.transition(commands, texture, texture.resting, vk.VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL)
            for number, (x, y) in enumerate(points):
                region = texture.copy_region(0, 0, x, y, 1, 1)
                region.bufferOffset = 4 * number
                vk.vkCmdCopyImageToBuffer(
                    commands, texture.image, vk.VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, staging.handle, 1, [region])
            device.transition(commands, texture, vk.VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, texture.resting)
            self.kept[texture] = self.kept[staging] = None
            parts.append((staging, len(points), kind, channels))
        device.barrier(commands)
        readback = _VulkanReadback(device, parts)
        self.readbacks.append(readback)
        return readback

    def copy_buffer(self, source: Buffer, destination: Buffer, size: int, source_offset: int = 0,
                    destination_offset: int = 0) -> None:
        assert isinstance(source, VulkanBuffer) and isinstance(destination, VulkanBuffer)
        if (size % 4 or source_offset % 4 or destination_offset % 4 or size <= 0
                or source_offset < 0 or destination_offset < 0
                or source_offset + size > source.size or destination_offset + size > destination.size):
            raise ValueError('a copy of %d bytes from %d to %d does not fit the buffers in words'
                             % (size, source_offset, destination_offset))
        self._settle()
        commands = self.recording()
        vk.vkCmdCopyBuffer(commands, source.handle, destination.handle, 1,
                           [vk.VkBufferCopy(source_offset, destination_offset, size)])
        self.device.barrier(commands)
        self.kept[source] = self.kept[destination] = None

    def copy_texture(self, source: Texture, destination: Texture, width: int, height: int,
                     source_origin: tuple[int, int] = (0, 0), destination_origin: tuple[int, int] = (0, 0),
                     source_level: int = 0, destination_level: int = 0) -> None:
        assert isinstance(source, VulkanTexture) and isinstance(destination, VulkanTexture)
        if source.format is not destination.format:
            raise ValueError('a copy is between textures of one format')
        for texture, level, (x, y) in ((source, source_level, source_origin),
                                       (destination, destination_level, destination_origin)):
            level_width, level_height = texture.level_size(level)
            if x < 0 or y < 0 or x + width > level_width or y + height > level_height:
                raise ValueError('the rectangle leaves the %dx%d level' % (level_width, level_height))
        device = self.device
        self._settle()
        commands = self.recording()
        device.transitions(commands, [
            (source, source.resting, vk.VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, None, None),
            (destination, destination.resting, vk.VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, None, None)])
        first = source.copy_region(source_level, 0, source_origin[0], source_origin[1], width, height)
        second = destination.copy_region(
            destination_level, 0, destination_origin[0], destination_origin[1], width, height)
        vk.vkCmdCopyImage(
            commands, source.image, vk.VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL,
            destination.image, vk.VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 1,
            [vk.VkImageCopy(first.imageSubresource, first.imageOffset,
                            second.imageSubresource, second.imageOffset, first.imageExtent)])
        device.transitions(commands, [
            (source, vk.VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, source.resting, None, None),
            (destination, vk.VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, destination.resting, None, None)])
        self.kept[source] = self.kept[destination] = None

    def generate_mipmaps(self, texture: Texture) -> None:
        assert isinstance(texture, VulkanTexture)
        self._settle()
        self.device.make_levels(self.recording(), texture)
        self.kept[texture] = None

    def _reset_pass(self, width: int, height: int) -> None:
        """A pass with no draws, one colour attachment and one depth attachment over a ``width`` by ``height`` area, none loaded or stored.

        The Intel Windows driver faults at a colour-only pass after a pass with depth and other than one colour attachment
        (:data:`~OpenGLContext.backends.vulkan.quirks.COLOUR_ONLY_AFTER_DEPTH`); this pass is the one the driver is given before it.
        """
        colour, depth = self.device.reset_images(width, height)
        drawn = vk.VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL
        deep = int(vk.VK_IMAGE_LAYOUT_DEPTH_STENCIL_ATTACHMENT_OPTIMAL)
        made = colour.attachments.get(('reset',))
        if made is None:
            made = colour.attachments[('reset',)] = vk.VkRenderingAttachmentInfo(
                imageView=colour.view(vk.VK_IMAGE_VIEW_TYPE_2D, 0, 1, 0, 1), imageLayout=drawn,
                loadOp=vk.VK_ATTACHMENT_LOAD_OP_DONT_CARE, storeOp=vk.VK_ATTACHMENT_STORE_OP_DONT_CARE)
        made_depth = depth.attachments.get(('reset',))
        if made_depth is None:
            made_depth = depth.attachments[('reset',)] = vk.VkRenderingAttachmentInfo(
                imageView=depth.view(vk.VK_IMAGE_VIEW_TYPE_2D, 0, 1, 0, 1), imageLayout=deep,
                loadOp=vk.VK_ATTACHMENT_LOAD_OP_DONT_CARE, storeOp=vk.VK_ATTACHMENT_STORE_OP_DONT_CARE)
        if driver_quirks.RESET_SIZE is not None:
            width, height = driver_quirks.RESET_SIZE
        info = vk.VkRenderingInfo(
            renderArea=vk.VkRect2D(extent=vk.VkExtent2D(width, height)), layerCount=1, pColorAttachments=[made])
        info.pDepthAttachment = made_depth
        moved = VulkanDevice._image_barrier
        record = self.open_record()
        record.barrier([moved(colour, colour.resting, drawn, 0, 0), moved(depth, depth.resting, deep, 0, 0)], True)
        record.begin_rendering(info)
        record.end_rendering()
        record.barrier([moved(colour, drawn, colour.resting, 0, 0), moved(depth, deep, depth.resting, 0, 0)], False)
        self.kept[colour] = None
        self.kept[depth] = None

    @contextmanager
    def render_pass(
        self, color: Optional[Texture], depth: Optional[Texture] = None,
        clear: Optional[Sequence[float]] = (0.0, 0.0, 0.0, 1.0), depth_layer: int = 0,
        color_layer: int = 0, color_level: int = 0, keep_depth: bool = False,
        extra_colors: Sequence[Texture] = (), extra_clears: Sequence[Optional[Sequence[float]]] = (),
        depth_clear: float = 1.0, depth_read_only: bool = False,
    ) -> Iterator[RenderPassEncoder]:
        if color is None and depth is None:
            raise ValueError('a render pass has a colour or a depth target')
        record = self.open_record()
        device = self.device
        colours: list[tuple[VulkanTexture, int, int, Optional[Sequence[float]]]] = []
        if color is not None:
            assert isinstance(color, VulkanTexture)
            colours.append((color, color_layer, color_level, clear))
        for number, texture in enumerate(extra_colors):
            assert isinstance(texture, VulkanTexture)
            own = extra_clears[number] if number < len(extra_clears) else clear
            colours.append((texture, 0, 0, own))
        if depth is not None:
            assert isinstance(depth, VulkanTexture)
            width, height = depth.level_size(0)
            depth.check_layer(0, depth_layer)
        if colours:
            width, height = colours[0][0].level_size(colours[0][2])
        drawn = vk.VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL
        attachments = []
        named: list[tuple[Any, ...]] = []
        wanted: list[tuple[VulkanTexture, int, int, int]] = []
        for texture, layer, level, value in colours:
            texture.check_layer(level, layer)
            wanted.append((texture, drawn, level, layer))
            key = (level, layer, None if value is None else tuple(value))
            attached = texture.attachments.get(key)
            if attached is None:
                attached = texture.attachments[key] = vk.VkRenderingAttachmentInfo(
                    imageView=texture.view(vk.VK_IMAGE_VIEW_TYPE_2D, level, 1, layer, 1), imageLayout=drawn,
                    loadOp=vk.VK_ATTACHMENT_LOAD_OP_LOAD if value is None else vk.VK_ATTACHMENT_LOAD_OP_CLEAR,
                    storeOp=vk.VK_ATTACHMENT_STORE_OP_STORE, clearValue=_clear_colour(texture.format, value))
            attachments.append(attached)
            named.append((weakref.ref(texture), key))
        deepest: Any = None
        if depth is not None:
            assert isinstance(depth, VulkanTexture)
            if depth_read_only:
                layout = (depth.resting if depth.resting == vk.VK_IMAGE_LAYOUT_DEPTH_STENCIL_READ_ONLY_OPTIMAL
                          else int(vk.VK_IMAGE_LAYOUT_GENERAL))
                load, store = vk.VK_ATTACHMENT_LOAD_OP_LOAD, vk.VK_ATTACHMENT_STORE_OP_NONE
            else:
                layout = int(vk.VK_IMAGE_LAYOUT_DEPTH_STENCIL_ATTACHMENT_OPTIMAL)
                load = vk.VK_ATTACHMENT_LOAD_OP_LOAD if keep_depth else vk.VK_ATTACHMENT_LOAD_OP_CLEAR
                store = vk.VK_ATTACHMENT_STORE_OP_STORE
            wanted.append((depth, layout, 0, depth_layer))
            depth_key = ('depth', depth_layer, layout, int(load), int(store), depth_clear)
            attached = depth.attachments.get(depth_key)
            if attached is None:
                attached = depth.attachments[depth_key] = vk.VkRenderingAttachmentInfo(
                    imageView=depth.view(vk.VK_IMAGE_VIEW_TYPE_2D, 0, 1, depth_layer, 1), imageLayout=layout,
                    loadOp=load, storeOp=store,
                    clearValue=vk.VkClearValue(depthStencil=vk.VkClearDepthStencilValue(depth_clear, 0)))
            deepest = attached
            named.append((weakref.ref(depth), depth_key))
            self.kept[depth] = None
        info = device.rendering_info((width, height, *named), width, height, attachments, deepest, depth is not None and depth.format.has_stencil)
        if device.audit is not None:
            device.audit.uses_resources(self.recording(), [each[0] for each in colours] + ([depth] if depth is not None else []))
        signature = driver_quirks.PassSignature(len(colours), depth is not None)
        if self.passes.begin(signature):
            self._reset_pass(width, height)
        # Every earlier write is visible, the attachments are in the layouts they are drawn in and what was drawn into before is at rest, with one call.
        self._settle(wanted)
        encoder = _VulkanRenderEncoder(self)
        self._mark(tuple(wanted), (width, height), signature)
        record.begin_rendering(info)
        try:
            encoder.set_area(0, 0, width, height)
            encoder.set_shading_rate(1, 1)
            yield encoder
        finally:
            record.end_rendering()
            for texture, layout, level, layer in wanted:
                self.kept[texture] = None
                if layout != texture.resting:
                    self.left[texture, level, layer] = layout

    # -- the passes of a list ---------------------------------------------------------------

    def _mark(self, wanted: tuple[tuple[VulkanTexture, int, int, int], ...] = (), area: tuple[int, int] = (0, 0), signature: Any = None) -> None:
        """The commands of a pass begin here: what a kept pass needs of it besides its words."""
        record = self.record
        if type(record) is recorders.TapedCommands:
            self._began = (len(record.words), len(record.alive), record.flushes)
            self._about = (wanted, area, signature)

    def replay(self, listed: FramePass) -> None:
        """Record ``listed``, from the words kept of it where one of the last frames had a pass like it."""
        record = self.open_record()
        if self.watched or type(record) is not recorders.TapedCommands:
            super().replay(listed)
            return
        kept_passes = self.device.kept_passes
        if not self._replayed:
            self._replayed = True
            kept_passes.begin_frame()
        key = listed.key()
        if key is None:
            super().replay(listed)
            return
        try:
            found = kept_passes.get(key)
        except TypeError:
            # A command was given a list, so the pass has nothing to be found by.
            super().replay(listed)
            return
        if found is not None:
            self._replay_kept(record, found)
            return
        before, self.kept = self.kept, {}
        try:
            super().replay(listed)
        finally:
            named, self.kept = self.kept, before
            before.update(named)
        words, alive, flushes = self._began
        if record.flushes == flushes:
            wanted, area, signature = self._about
            kept_passes.put(key, recorders.KeptPass(
                record.words[words:], tuple(record.alive[alive:]), tuple([weakref.ref(each) for each in named]),
                tuple([(weakref.ref(texture), layout, level, layer) for texture, layout, level, layer in wanted]), area, signature))

    def _replay_kept(self, record: recorders.TapedCommands, found: recorders.KeptPass) -> None:
        """Record the pass ``found`` was made from, behind the barrier this frame needs ahead of it.

        The pass being played names each resource of ``found``, so each is alive.
        """
        wanted = [(cast(VulkanTexture, texture()), layout, level, layer) for texture, layout, level, layer in found.wanted]
        if wanted:
            if self.passes.begin(found.signature):
                self._reset_pass(*found.area)
            self._settle(wanted)
        else:
            self._settle()
            self.unseen = True
        record.words.extend(found.words)
        record.alive.append(found)
        kept = self.kept
        number = self.device.timeline.next_number
        for each in found.resources:
            resource = each()
            kept[resource] = None
            if type(resource) is _VulkanBindGroup and resource.used < number:
                resource.used = number
        for texture, layout, level, layer in wanted:
            if layout != texture.resting:
                self.left[texture, level, layer] = layout


def _clear_colour(format: TextureFormat, value: Optional[Sequence[float]]) -> Any:
    """The ``VkClearValue`` of a colour target, whole numbers for an integer format."""
    made = vk.VkClearValue()
    if value is not None:
        if format is TextureFormat.R32_UINT:
            made.color = vk.VkClearColorValue(uint32=tuple(int(part) for part in value))
        else:
            made.color = vk.VkClearColorValue(float32=tuple(float(part) for part in value))
    return made
