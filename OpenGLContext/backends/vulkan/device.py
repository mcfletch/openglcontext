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
import threading
import time
import weakref
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any, Callable, Optional

from OpenGL import vk
from OpenGL.vk import debug

from OpenGLContext import nativecore, processexit, renderoptions
from OpenGLContext.backends.vulkan import audit as auditing, quirks as driver_quirks, pipelinecache, commands as recorders
from OpenGLContext.backends.vulkan.acceleration import VulkanRayScene, scratch_alignment
from OpenGLContext.backends.vulkan.adapters import (
    _driver_id, _is_software, _shades_coarsely, _texture_table_size, choose_adapter, served_platforms,
)
from OpenGLContext.backends.vulkan.frame import _VulkanFrame
from OpenGLContext.backends.vulkan.memory import Allocation, MemoryPool
from OpenGLContext.backends.vulkan.pipelines import VulkanPipelines, _VulkanBindGroup, _VulkanProgram
from OpenGLContext.backends.vulkan.placement import Backing, HOST_VISIBLE, Kind, LAYOUTS, MemoryLayout, PLACEMENTS, choose, system_memory
from OpenGLContext.backends.vulkan.queries import _VulkanOcclusion, _VulkanTimer
from OpenGLContext.backends.vulkan.resources import VulkanBuffer, VulkanResources, VulkanTexture
from OpenGLContext.backends.vulkan.submission import Timeline, noting_loss
from OpenGLContext.render.device import (
    BindingLayout, DeviceClosed, DeviceUnavailable, Frame, GpuTimer, OcclusionQueries, ProgramDescription,
    TextureFormat, TextureUsage,
)
from OpenGLContext.render.rays import RayScene

if TYPE_CHECKING:
    from OpenGLContext.backends.vulkan.frame import _OpenFrame

log = logging.getLogger(__name__)

__all__ = [
    'QUERY_EXTENSIONS', 'SURFACE_EXTENSIONS', 'VALIDATION_FEATURES', 'VALIDATION_FEATURES_VARIABLE', 'VALIDATION_VARIABLE',
    'VulkanDevice',
]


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
#: What says how much of a memory heap a process uses and may use.
BUDGET_EXTENSION = 'VK_EXT_memory_budget'





















class VulkanDevice(VulkanPipelines, VulkanResources):
    """A Vulkan device with one graphics and compute queue."""

    api = 'vulkan'
    shader_language = 'spirv'
    #: How many submitted frames may be running or waiting to when :meth:`submit` returns.
    frames_in_flight = 2
    #: Seconds without a new pipeline after which a submitted frame has the pipeline cache stored (:meth:`store_pipelines_beside`).
    pipeline_quiet = 2.0
    #: How many times the seconds a store of the pipeline cache took pass before a frame starts the next.  Each writes the
    #: whole cache, which may be hundreds of megabytes.
    store_rest = 30.0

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
        #: Whether the log has said that a resource was placed in system memory for want of room.
        self._spilled = False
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
        physical, limits, ray_queries = self.physical, self.properties.limits, self.ray_queries
        self.queue = vk.vkGetDeviceQueue(self.handle, self.family, 0)
        #: What the driver compiled the pipelines it made with, read from the last run's and written back at :meth:`close`.
        self.pipeline_cache, self._cache_baseline = self._create_pipeline_cache()
        self._pipelines_made = 0
        self._pipelines_stored = 0
        self._last_pipeline = time.monotonic()
        #: Held while the pipeline cache is read and written, by whichever thread does it.
        self._storing = threading.Lock()
        self._store_thread: Optional[threading.Thread] = None
        #: The earliest a frame starts another store.
        self._next_store = 0.0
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
        if mode:
            self.audit = auditing.DeviceAudit(self, serial=mode == 'serial', raising=mode != 'log')
            auditing.install_command_hooks()
        #: The native recorder this device was made with (:func:`~OpenGLContext.nativecore.load`), None where there is none: its plans and
        #: function pointers are held by one module, so a device keeps it for its life.
        self.native: Any = nativecore.load()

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
        return cache, pipelinecache.compiled_size(self.handle, cache)

    def pipeline_made(self) -> None:
        """Note that a pipeline was made through the cache, which is then stored once no more follow (:attr:`pipeline_quiet`)."""
        self._pipelines_made += 1
        self._last_pipeline = time.monotonic()

    def save_pipeline_cache(self) -> bool:
        """Store what the driver has compiled for the next run; False where the cache has not grown since it was made or last stored, or the write failed.

        It runs on the calling thread, after a store that is running: when the process ends through
        :func:`OpenGLContext.processexit.flush_and_exit`, and at :meth:`close`.  While frames are drawn,
        :meth:`store_pipelines_beside` runs it on a thread of its own.
        """
        if self._closed or self._lost is not None:
            return False
        with self._storing:
            self._pipelines_stored = self._pipelines_made
            data = pipelinecache.compiled(self.handle, self.pipeline_cache)
            if len(data) <= self._cache_baseline:
                return False
            saved = pipelinecache.save(self.properties, data)
            if saved:
                self._cache_baseline = len(data)
            return saved

    def store_pipelines_beside(self) -> None:
        """Start :meth:`save_pipeline_cache` on a thread of its own, where a store is due.

        One is due when a pipeline was made since the last, none for :attr:`pipeline_quiet` seconds, no store is
        running, and :attr:`store_rest` times what the last one took has passed.  :meth:`submit` asks after each frame.
        """
        now = time.monotonic()
        if (
            self._pipelines_made == self._pipelines_stored
            or now - self._last_pipeline < self.pipeline_quiet
            or now < self._next_store
            or (self._store_thread is not None and self._store_thread.is_alive())
        ):
            return
        # Not a daemon: a program that ends waits for it, where killing it would leave its unfinished file behind.
        self._store_thread = threading.Thread(target=self._store_beside, name='pipeline-cache')
        self._store_thread.start()

    def _store_beside(self) -> None:
        """The body of the thread :meth:`store_pipelines_beside` starts; the pipelines of one that fails wait for the next pipeline made."""
        began = time.monotonic()
        self._store_or_log()
        ended = time.monotonic()
        self._next_store = ended + (ended - began) * self.store_rest

    def _store_or_log(self) -> None:
        """:meth:`save_pipeline_cache`, whose errors are logged: a program goes on without a stored cache."""
        try:
            self.save_pipeline_cache()
        except Exception:
            log.exception('the pipeline cache was not stored')

    def wait_for_store(self) -> None:
        """Wait for the store a frame started, where one is running."""
        if self._store_thread is not None:
            self._store_thread.join()
            self._store_thread = None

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
            self._store_or_log()
        processexit.forget(self.save_pipeline_cache)
        # What it reads is destroyed below.
        self.wait_for_store()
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
        if self.native is not None:
            # The native loop holds the device's function pointers by its handle, which a device made later may be given again.
            self.native.forget_device(int(self.instance), int(self.handle))
        vk.vkDestroyDevice(self.handle)
        if self._messenger is not None:
            self._messenger.close()
        vk.vkDestroyInstance(self.instance)
        if self.audit is not None:
            auditing.release_command_hooks()

    # -- memory and commands ------------------------------------------------------------

    def reserve(self, requirements: Any, flags: int, content: str, device_address: bool = False,
                kind: Optional[Kind] = None) -> Allocation:
        """Memory meeting ``requirements``, for a ``content`` of ``buffer`` or ``image``: with the property ``flags``, or where ``kind`` says.

        Where the driver has none left, what is no longer used is freed first (:meth:`reclaim`), and then system memory is used.
        """
        bits = requirements.memoryTypeBits
        backing = self._backing
        try:
            index = choose(self.memory_layout, bits if backing is None else backing.bits(bits), kind or Kind.HOST, None if kind else flags)
        except LookupError as err:
            raise DeviceUnavailable(str(err)) from err
        made = index if backing is None else backing.type_for(index, bits)
        assert made is not None, 'a type of the layout that the bits allow has one of the device behind it'
        try:
            return self._take(index, requirements, content, device_address)
        except vk.VkErrorOutOfDeviceMemory:
            self.reclaim()
        try:
            return self._take(index, requirements, content, device_address)
        except vk.VkErrorOutOfDeviceMemory:
            report = self.memory_report(made, requirements.size)
            other = system_memory(self.memory_layout, bits if backing is None else backing.bits(bits), mapped=kind is not None and kind.mapped)
            if other is None or other == index:
                log.error('%s', report)
                raise
        try:
            place = self._take(other, requirements, content, device_address)
        except vk.VkErrorOutOfDeviceMemory:
            log.error('%s', report)
            raise
        if not self._spilled:
            self._spilled = True
            log.warning('%s. What does not fit is placed in system memory, which the GPU reads more slowly', report)
        return place

    def _take(self, index: int, requirements: Any, content: str, device_address: bool) -> Allocation:
        """Memory meeting ``requirements`` of the type ``index`` of the layout."""
        backing = self._backing
        made = index if backing is None else backing.type_for(index, requirements.memoryTypeBits)
        return self.memory.allocate((index, content, device_address, made), requirements.size, requirements.alignment)

    def reclaim(self) -> None:
        """Wait for everything submitted, and destroy what Python has collected; nothing being recorded is submitted.

        A frame and the uploads hold what they use while they are recorded, so what has been collected is in neither.
        """
        self.timeline.wait_for(self.timeline.submitted)
        for destroy in self.take_retired():
            destroy()
        self.memory.trim()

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

    def memory_report(self, index: int, size: int) -> str:
        """What a request for ``size`` bytes of the memory type ``index`` met: what this device holds, and what the driver
        says of the heap where it has ``VK_EXT_memory_budget``.

        The driver's use is this process's, and its budget what the process may use with the other programs on the GPU as
        they are.
        """
        megabyte = 1024.0 * 1024.0
        heap = int(self.memory_properties.memoryTypes[index].heapIndex)
        held, free = self.memory.held()
        report = '%s has no memory for %.0f MB: the device holds %.0f MB in %d blocks, %.0f MB of them free; heap %d has %.0f MB' % (
            self.description, size / megabyte, held / megabyte, self.memory.blocks, free / megabyte, heap,
            self.memory_properties.memoryHeaps[heap].size / megabyte)
        if BUDGET_EXTENSION not in {each.extensionName.decode()
                                    for each in vk.vkEnumerateDeviceExtensionProperties(self.physical, None)}:
            return report
        budget = vk.VkPhysicalDeviceMemoryBudgetPropertiesEXT()
        vk.vkGetPhysicalDeviceMemoryProperties2(self.physical, vk.VkPhysicalDeviceMemoryProperties2(pNext=budget))
        return '%s, of which this process uses %.0f MB and may use %.0f MB' % (
            report, budget.heapUsage[heap] / megabyte, budget.heapBudget[heap] / megabyte)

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
        self.store_pipelines_beside()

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



@dataclasses.dataclass(eq=False)
class _Block:
    """A block of device memory, and where it is mapped if the host can see it."""

    memory: Any
    view: Any






def _mark_used(resource: object, number: int) -> None:
    """Say that submission ``number`` uses ``resource``: the buffer, or the buffers a bind group shows."""
    if isinstance(resource, VulkanBuffer):
        resource.used = number
    elif isinstance(resource, _VulkanBindGroup):
        resource.used = number
        for buffer in resource.buffers:
            buffer.used = number






















































