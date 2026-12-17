#! /usr/bin/env python
'''=Vulkan: an Instance and a Device=

A program that talks to Vulkan directly makes a chain of objects before it can
draw or compute anything: an *instance* (the program's connection to the
loader), a *physical device* (a GPU the loader found), a *device* (the
program's own handle to it, made with the features it asked for) and a
*queue* (where its work is submitted). This tutorial builds that chain with
:py:mod:`OpenGL.vk` and the rest of the Vulkan tutorials start from it.

The tutorials in this path write Vulkan 1.3 as it is written today:

* Everything comes from the core API. Dynamic rendering, synchronization2,
  timeline semaphores and buffer device addresses are features of a 1.3 device
  that the program switches on, with no extension to enable, so the code has no
  render pass or framebuffer objects, no fences to pair with semaphores, and
  almost no extension lists to keep.
* A feature is asked for by name, after the device has been asked whether it has
  it. The program says what it needs and a device that lacks it is not chosen.
* The validation layer is on whenever it is installed, and a run that produced a
  validation error has failed.
* Every object is destroyed, in the reverse of the order it was made in.

This is not the way to put a scene on screen with OpenGLContext. For that, the
first tutorials of this path make a :py:class:`~OpenGLContext.context.Context`
with ``api='vulkan'``, and the engine does everything below on its own.
'''
from __future__ import annotations

import dataclasses
import sys
from typing import Optional

from OpenGL import vk
from OpenGL.vk import debug

'''
The API version is the version the program is written against. Asking for 1.3
means a driver that cannot do 1.3 refuses the instance, rather than failing
later in some command it does not have.
'''
API_VERSION = vk.VK_API_VERSION_1_3

'''
The features the tutorials use, by the structure that holds them. Vulkan 1.2
and 1.3 each group the features they promoted from extensions into one
structure, and ``vkGetPhysicalDeviceFeatures2`` fills a chain of them in one
call.
'''
REQUIRED_1_2 = ('timelineSemaphore', 'bufferDeviceAddress')
REQUIRED_1_3 = ('dynamicRendering', 'synchronization2')


def supported_features(physical):
    """The 1.2 and 1.3 feature structures ``physical`` fills in"""
    features12 = vk.VkPhysicalDeviceVulkan12Features()
    features13 = vk.VkPhysicalDeviceVulkan13Features()
    vk.vkGetPhysicalDeviceFeatures2(
        physical, vk.chain(vk.VkPhysicalDeviceFeatures2(), features12, features13))
    return features12, features13


def lacks(physical):
    """The names of the required features ``physical`` does not have"""
    features12, features13 = supported_features(physical)
    return [name for name in REQUIRED_1_2 if not getattr(features12, name)] + [
        name for name in REQUIRED_1_3 if not getattr(features13, name)]


'''==The instance==

A layer sits between the program and the driver. The Khronos validation layer
checks every call against the specification and reports what it finds through
``VK_EXT_debug_utils``, which is the one extension the instance enables here. A
driver does none of that checking itself: a wrong call that the validation layer
would have named is undefined behaviour without it.
'''


def create_instance(name, extensions=()):
    """An instance for API 1.3, with the validation layer where it is installed

    ``extensions`` are more instance extensions: the ones a window system needs
    to make a surface.
    """
    validation = debug.validation_available()
    return vk.vkCreateInstance(vk.VkInstanceCreateInfo(
        pApplicationInfo=vk.VkApplicationInfo(
            pApplicationName=name, apiVersion=API_VERSION),
        ppEnabledLayerNames=[debug.VALIDATION_LAYER] if validation else [],
        ppEnabledExtensionNames=(
            [vk.VK_EXT_DEBUG_UTILS_EXTENSION_NAME] if validation else []) + list(extensions),
    ))


'''==Choosing a GPU==

A machine can have several: a discrete card, the integrated GPU beside the CPU
and a software rasteriser such as Mesa's lavapipe. A program that takes the
first one it is handed uses whichever the loader listed first. This ranks them by
kind, passes over any that lack a required feature, and lets the user name one
on the command line.
'''
DEVICE_RANK = {
    vk.VK_PHYSICAL_DEVICE_TYPE_DISCRETE_GPU: 0,
    vk.VK_PHYSICAL_DEVICE_TYPE_INTEGRATED_GPU: 1,
    vk.VK_PHYSICAL_DEVICE_TYPE_VIRTUAL_GPU: 2,
    vk.VK_PHYSICAL_DEVICE_TYPE_CPU: 3,
}


def device_name(physical):
    return vk.vkGetPhysicalDeviceProperties(physical).deviceName.decode()


def choose_physical_device(instance, prefer='', surface=None):
    """The best physical device that has what the tutorials need

    ``prefer`` is part of a device's name; a device whose name contains it
    comes first, whatever kind it is. With a ``surface``, only a device that can
    present to it is considered.
    """
    candidates = []
    for physical in vk.vkEnumeratePhysicalDevices(instance):
        properties = vk.vkGetPhysicalDeviceProperties(physical)
        if properties.apiVersion < API_VERSION or lacks(physical):
            continue
        if surface is not None and graphics_family(physical, surface) is None:
            continue
        named = prefer.lower() in properties.deviceName.decode().lower() if prefer else False
        candidates.append((not named, DEVICE_RANK.get(properties.deviceType, 4), physical))
    if not candidates:
        raise RuntimeError('no Vulkan device offers 1.3 with %s'
                           % ', '.join(REQUIRED_1_2 + REQUIRED_1_3))
    return min(candidates, key=lambda candidate: candidate[:2])[2]


'''==Queues==

A device's queues belong to *families*, and a family says what its queues do:
graphics, compute, transfer. The specification promises that a family which can
draw can also compute and transfer, so a single graphics family is enough for
everything in these tutorials. A program that wants to upload while it draws
looks for a family with ``TRANSFER`` alone; one queue from one family keeps this
first program short.
'''


def graphics_family(physical, surface=None):
    """The index of a queue family that does graphics, compute and transfer, or None

    With a ``surface``, the family must also be able to present to it.
    """
    wanted = vk.VK_QUEUE_GRAPHICS_BIT | vk.VK_QUEUE_COMPUTE_BIT
    for index, family in enumerate(vk.vkGetPhysicalDeviceQueueFamilyProperties(physical)):
        if family.queueFlags & wanted != wanted:
            continue
        if surface is None or vk.vkGetPhysicalDeviceSurfaceSupportKHR(physical, index, surface):
            return index
    return None


'''==The device==

The device is made with the features switched on. A feature the structure leaves
false is off even where the GPU has it, and a command that needs it is then
invalid. The two structures chain into the create info through ``pNext``, which
is what ``vk.chain`` builds.
'''


def create_device(physical, family, extensions=()):
    """A device with the required features enabled, and one queue of ``family``

    ``extensions`` are device extensions: ``VK_KHR_swapchain`` for a program
    that presents.
    """
    features12 = vk.VkPhysicalDeviceVulkan12Features(**dict.fromkeys(REQUIRED_1_2, True))
    features13 = vk.VkPhysicalDeviceVulkan13Features(**dict.fromkeys(REQUIRED_1_3, True))
    return vk.vkCreateDevice(physical, vk.VkDeviceCreateInfo(
        pNext=vk.chain(features12, features13),
        ppEnabledExtensionNames=list(extensions),
        pQueueCreateInfos=[vk.VkDeviceQueueCreateInfo(
            queueFamilyIndex=family, pQueuePriorities=[1.0])],
    ))


'''==Keeping them together==

Every later tutorial opens a device the same way, and closes it. A small object
holds the chain and destroys it back to front. Its ``messages`` are what the
validation layer said, and leaving the ``with`` block raises if any of it was an
error, so a program that misused Vulkan does not finish quietly.
'''


@dataclasses.dataclass
class Gpu:
    instance: int
    physical: int
    device: int
    family: int
    queue: int
    messenger: Optional[debug.DebugMessenger]
    surface: Optional[int] = None

    @property
    def name(self):
        return device_name(self.physical)

    @property
    def messages(self):
        return self.messenger.messages if self.messenger else []

    def destroy(self):
        """Wait for the queue to finish, then destroy the device, the messenger and the instance"""
        vk.vkDeviceWaitIdle(self.device)
        vk.vkDestroyDevice(self.device)
        if self.surface is not None:
            vk.vkDestroySurfaceKHR(self.instance, self.surface)
        if self.messenger:
            self.messenger.close()
        vk.vkDestroyInstance(self.instance)

    def __enter__(self):
        return self

    def __exit__(self, kind, error, traceback):
        errors = self.messenger.errors if self.messenger else []
        self.destroy()
        if errors and error is None:
            raise RuntimeError('the validation layer reported errors:\n%s'
                               % '\n'.join(message.text for message in errors))


def open_gpu(name='vulkan tutorial', prefer='', instance_extensions=(), device_extensions=(),
             make_surface=None):
    """An instance, a device and a queue, with the validation layer's messages collected

    A program that presents to a window names the extensions its window system
    needs and a ``make_surface(instance)`` that makes the window's surface.
    """
    instance = create_instance(name, instance_extensions)
    surface = messenger = None
    try:
        messenger = debug.DebugMessenger(instance) if debug.validation_available() else None
        surface = make_surface(instance) if make_surface else None
        physical = choose_physical_device(instance, prefer, surface)
        family = graphics_family(physical, surface)
        device = create_device(physical, family, device_extensions)
    except BaseException:
        if surface is not None:
            vk.vkDestroySurfaceKHR(instance, surface)
        if messenger:
            messenger.close()
        vk.vkDestroyInstance(instance)
        raise
    return Gpu(instance, physical, device, family, vk.vkGetDeviceQueue(device, family, 0), messenger, surface)


'''==Looking at what is there==

The remaining code reports what the loader found, and opens the device with
:py:func:`open_gpu`. Run it with part of a device's name as an argument to open
that one: ``python vulkan_instance_and_device.py llvmpipe``.
'''
HEAP_FLAGS = {vk.VK_MEMORY_HEAP_DEVICE_LOCAL_BIT: 'device local'}
QUEUE_FLAGS = {
    vk.VK_QUEUE_GRAPHICS_BIT: 'graphics', vk.VK_QUEUE_COMPUTE_BIT: 'compute',
    vk.VK_QUEUE_TRANSFER_BIT: 'transfer', vk.VK_QUEUE_SPARSE_BINDING_BIT: 'sparse',
}


def named_bits(value, names):
    return ', '.join(name for bit, name in names.items() if value & bit) or 'none'


def describe(gpu):
    print('Vulkan loader: %s' % vk.version_string(vk.instance_version()))
    print('validation layer: %s' % ('on' if gpu.messenger else 'not installed'))
    for physical in vk.vkEnumeratePhysicalDevices(gpu.instance):
        properties = vk.vkGetPhysicalDeviceProperties(physical)
        missing = lacks(physical)
        print('  %s: Vulkan %s%s' % (
            device_name(physical), vk.version_string(properties.apiVersion),
            ', missing ' + ', '.join(missing) if missing else ''))
    print('using %s' % gpu.name)
    families = vk.vkGetPhysicalDeviceQueueFamilyProperties(gpu.physical)
    for index, family in enumerate(families):
        print('  queue family %d%s: %d x %s' % (
            index, ' (used)' if index == gpu.family else '', family.queueCount,
            named_bits(family.queueFlags, QUEUE_FLAGS)))
    memory = vk.vkGetPhysicalDeviceMemoryProperties(gpu.physical)
    for index in range(memory.memoryHeapCount):
        heap = memory.memoryHeaps[index]
        print('  memory heap %d: %d MiB, %s' % (
            index, heap.size // (1 << 20), named_bits(heap.flags, HEAP_FLAGS)))


if __name__ == '__main__':
    with open_gpu(prefer=' '.join(sys.argv[1:])) as gpu:
        describe(gpu)

'''Everything the program made is destroyed when the ``with`` block ends. The
next tutorial gives this device something to do.
'''
