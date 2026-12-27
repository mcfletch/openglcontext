"""Which physical device a Vulkan device is made on, and what that device offers."""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from OpenGL import vk

from OpenGLContext import renderoptions
from OpenGLContext.render.device import DeviceUnavailable

__all__ = ['ADAPTER_VARIABLE', 'available_adapters', 'choose_adapter', 'served_platforms']


#: Names the physical device: ``software``, ``hardware`` or text in its name, joined by ``:``.
ADAPTER_VARIABLE = 'OPENGLCONTEXT_VULKAN_ADAPTER'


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
