#! /usr/bin/env python
'''=Vulkan: an Instance and a Device=

OpenGL gives a program a context and then does a great deal on the program's
behalf. The driver decides where a texture lives in memory, works out which earlier
writes a later read has to wait for, turns state changes into hardware commands
when the draw happens, and checks every call for errors. Vulkan leaves each of
those to the program. The driver does less work per call and behaves the same
from one frame to the next, because nothing is decided behind the program's back,
and the program chooses where its memory lives, how its work is ordered and when
its shaders are compiled. The price is that the program has to do that work, and a
program that does it wrongly has undefined behaviour where OpenGL would have
reported a GL error.

That is why a Vulkan program is long. These tutorials go through each piece in
the order a program needs it, and say what each one is for and what goes wrong
without it. This first one makes the chain of objects that every later tutorial
starts from:

* An *instance* is the program's registration with the Vulkan loader, the library
  that finds the drivers installed on the machine and passes calls on to them. The
  instance is made first because nothing can be listed or asked until the
  loader has been told what program is asking, and which layers and instance
  extensions it wants.
* A *physical device* is one GPU the loader found. It is read-only: the program
  can ask what it can do and how much memory it has, and nothing changes in the GPU.
  Asking comes before committing, because a machine may have a discrete GPU, an
  integrated one and a software rasteriser, and only some of them can do what the
  program needs.
* A *device* is the program's own connection to one physical device, made with the
  features and extensions it has chosen. Every other Vulkan object is made from
  a device and belongs to it.
* A *queue* is where the program sends work. The GPU does nothing the program
  has not submitted to a queue.

This tutorial builds that chain with :py:mod:`OpenGL.vk`, PyOpenGL's binding of the
whole Vulkan API.

The tutorials in this path write Vulkan 1.3 as it is written today:

* Everything comes from the core API. Dynamic rendering, synchronization2,
  timeline semaphores and buffer device addresses are optional features of a 1.3
  device. They need switching on and need no extension, so the code has no render
  pass or framebuffer objects, no fences to pair with semaphores, and almost no
  extension lists to keep up to date. Each of them replaces a longer way of doing
  the same job, and the tutorial that uses it says which job.
* A feature is asked for by name, after the device has been asked whether it has it.
  Switching on a feature the GPU lacks makes ``vkCreateDevice`` fail, and leaving
  one off makes the commands that need it invalid. Checking first lets the program
  pass over a GPU that cannot run it and take one that can.
* The validation layer is on whenever it is installed, and a run that produced a
  validation error has failed. A driver is allowed to do anything with a call
  that breaks the rules, including working on the developer's machine and
  failing on another vendor's.
* Every object is destroyed, in the reverse of the order it was made in. A
  Vulkan object holds GPU memory or driver state until it is destroyed, and an
  object that another one was made from cannot be destroyed before it.

This is not the way to put a scene on screen with OpenGLContext. The engine does
everything below on its own, and setting ``OPENGLCONTEXT_API=vulkan`` in the
environment makes any other tutorial draw through Vulkan. The code in this path is
for using Vulkan without a scenegraph, and for seeing what the engine does
underneath.
'''
from __future__ import annotations

import dataclasses
import sys
from typing import Optional

from OpenGL import vk
from OpenGL.vk import debug

'''==Reading the code==

``from OpenGL import vk`` is PyOpenGL's Vulkan binding. Every command, structure,
handle and constant of the Vulkan API is an attribute of ``vk`` under the name the C
API gives it, so each one has a page in the Vulkan specification's reference
(search for the name, such as ``vkCreateBuffer``) that lists its arguments and says
when it is valid. ``from OpenGL.vk import debug`` is a small module of PyOpenGL's
for the validation layer, described below. ``dataclasses``, ``sys`` and
``typing.Optional`` are Python's own. There are five kinds of name, and the
capitalisation tells them apart:

* *Commands* start with ``vk`` in lower case: ``vkCreateInstance``,
  ``vkGetPhysicalDeviceProperties``. A command takes the arguments of its C
  declaration, except that the trailing ones the C function would fill in are
  returned: ``vkCreateBuffer(device, info)`` returns the new buffer and
  ``vkEnumeratePhysicalDevices(instance)`` returns a list of GPUs. A C command
  reports failure through a ``VkResult`` code that the caller has to check. Here a
  failure raises an exception, a subclass of ``vk.VkError``, so the code has no
  result checks.
* *Structures* start with ``Vk`` and a capital: ``VkBufferCreateInfo``. Vulkan
  passes nearly everything in structures. To make an object the program fills in a
  *create info* that says what to make, and passes it to a ``vkCreate...`` command.
  A structure is made with its fields as keyword arguments, and a field left out is
  zero. Two kinds of field are never written in these tutorials because the binding
  fills them in: ``sType``, which every Vulkan structure carries to say which kind
  of structure it is, and the count that goes with each array (``queueCreateInfoCount``
  and the like), which the binding sets from the length of the list the program
  passes.
* *Field names* tell what a field holds. A name that starts with ``p`` is a pointer
  in C. ``pApplicationInfo`` points to one structure, and ``pQueuePriorities`` points
  to an array, which is a Python list here. ``pp`` is a pointer to pointers, which
  is how C passes a list of strings: ``ppEnabledLayerNames`` is a list of Python
  strings. ``pNext`` is the pointer that links a structure to another one that adds
  to it, which is how a feature that came after a structure was written extends it.
  ``vk.chain(a, b, c)`` links the structures given into one ``pNext`` chain and
  returns the first.
* *Handles* start with ``Vk`` too: ``VkInstance``, ``VkDevice``, ``VkBuffer``. A handle
  stands for an object the driver holds, and the program can do nothing with its
  value except pass it back. Here they are integers. A handle is valid from the
  command that made it until the command that destroys it, and the program destroys
  everything it made: ``vkCreateX`` pairs with ``vkDestroyX``, and ``vkAllocateX``
  with ``vkFreeX``. Nothing is destroyed by Python's garbage collector.
* *Constants* are upper case with a ``VK_`` prefix. A name ending in ``_BIT`` is one
  flag of a set. Flags are combined with ``|`` into a bit mask, as in
  ``VK_QUEUE_GRAPHICS_BIT | VK_QUEUE_COMPUTE_BIT``, and tested with ``&``.

A command whose name has ``Cmd`` in it, such as ``vkCmdDraw``, does not run anything.
It records an instruction into a command buffer, which the GPU runs later. A command
that starts ``vkGet`` or ``vkEnumerate`` asks a question and changes nothing.

Four names in these tutorials are PyOpenGL's own and not part of Vulkan:
``vk.chain`` (above), ``vk.version_string(version)``, which writes a packed version
number as ``1.3.280``, ``vk.instance_version()``, which is the loader's version, and
``vk.map_memory``, which is used in the next tutorial. ``debug`` holds the
validation layer's name (``debug.VALIDATION_LAYER``), a test for whether it is
installed (``debug.validation_available()``) and ``debug.DebugMessenger``, an object
that receives the layer's messages and keeps them in ``messages`` and ``errors``.
'''

'''
The API version is the version the program is written against. It goes into the
instance, and a command from a later version than the one declared is not
available. A GPU reports the version it implements, and a program written for 1.3
cannot use a GPU that stops at 1.2, so the choice of GPU below skips any whose
version is lower.
'''
API_VERSION = vk.VK_API_VERSION_1_3

'''
The features the tutorials use, by the structure that holds them. Vulkan 1.2
and 1.3 each group the features they promoted from extensions into one
structure, and ``vkGetPhysicalDeviceFeatures2`` fills a chain of structures in
one call. The chain is built with ``pNext``, the pointer that most Vulkan
structures have for extending them, and ``vk.chain`` links the structures for the
program.

* ``timelineSemaphore``: one semaphore that counts upward, so a program waits for
  "submission 7 has finished" with one object, where it needed a fence for each
  submission.
* ``bufferDeviceAddress``: a buffer has a 64-bit address that a shader can read
  and write through, which removes the descriptor sets that bind buffers to shaders.
* ``dynamicRendering``: a draw names its attachments when it begins, which removes
  render pass and framebuffer objects.
* ``synchronization2``: barriers and submissions that name the exact pipeline stages
  and memory accesses on each side, in structures that are clearer than the original
  bit masks.
'''
REQUIRED_1_2 = ('timelineSemaphore', 'bufferDeviceAddress')
REQUIRED_1_3 = ('dynamicRendering', 'synchronization2')


def supported_features(physical):
    """The 1.2 and 1.3 feature structures ``physical`` fills in"""
    features12 = vk.VkPhysicalDeviceVulkan12Features()
    features13 = vk.VkPhysicalDeviceVulkan13Features()
    '''These two structures start empty, with every feature false. Each holds the
    features that one version of Vulkan added to the core.'''
    vk.vkGetPhysicalDeviceFeatures2(
        physical, vk.chain(vk.VkPhysicalDeviceFeatures2(), features12, features13))
    '''``vkGetPhysicalDeviceFeatures2`` asks ``physical`` what it can do. The ``2`` at
    the end of a command's name marks the form that takes a ``pNext`` chain, and this
    one fills in every structure on the chain it is given. ``VkPhysicalDeviceFeatures2``
    is the head of the chain, and the two structures above hang from it. After the call
    each feature in them is true or false.'''
    return features12, features13


def lacks(physical):
    """The names of the required features ``physical`` does not have"""
    features12, features13 = supported_features(physical)
    '''A structure's fields are attributes, so ``getattr(features12, 'timelineSemaphore')``
    reads the feature of that name, and the return value lists the names of
    the required features that came back false.'''
    return [name for name in REQUIRED_1_2 if not getattr(features12, name)] + [
        name for name in REQUIRED_1_3 if not getattr(features13, name)]


'''==The instance==

A *layer* sits between the program and the driver and sees every call. The
Khronos validation layer checks each call against the specification and reports
what it finds through ``VK_EXT_debug_utils``, which is the one instance extension
enabled here. The driver does none of that checking itself, because checking costs
time on every call and Vulkan is designed for programs that cannot spare it. A call
that breaks a rule is undefined behaviour in the driver: the picture may come out
right or wrong, or the machine may hang, and the result can differ between vendors.
The layer turns each of those into a message that names the call and the rule,
which makes it the first tool to reach for when a Vulkan program misbehaves.

The layer slows every call, so a released program leaves it off, and it is a
separate package (``vulkan-validationlayers`` on Debian). The code asks
whether it is installed and carries on without it when it is not.

``pApplicationInfo`` names the program and the API version it is written against.
The loader and the driver can use the name to apply a fix for a known program, and
the version says which commands the program may call.
'''


def create_instance(name, extensions=()):
    """An instance for API 1.3, with the validation layer where it is installed

    ``extensions`` are more instance extensions: the ones a window system needs
    to make a surface.
    """
    validation = debug.validation_available()
    '''The create info has three parts:

    * ``pApplicationInfo`` is a ``VkApplicationInfo`` with the program's name and the
      API version.
    * ``ppEnabledLayerNames`` is the list of layers to load, here the validation layer
      when it is installed.
    * ``ppEnabledExtensionNames`` is the list of instance extensions to enable: the
      debug extension, so the validation layer can send messages, and whatever the
      caller adds.

    ``vkCreateInstance`` returns the new ``VkInstance``.'''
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
first one it is handed uses whichever the loader happened to list first, which can
be the slow one. This ranks them by kind (discrete, then integrated, then virtual,
then CPU), passes over any that lack a required feature, and lets the user name one
on the command line, which is how a program is run on a particular GPU to compare
them or to reproduce a driver's bug.

When the program will present to a window, a GPU is also passed over if it cannot
present to that window's surface. On a machine with two GPUs the display can be
wired to only one of them.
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
        '''``vkEnumeratePhysicalDevices`` returns one ``VkPhysicalDevice`` handle for
        each GPU the loader found, which includes software rasterisers.'''
        properties = vk.vkGetPhysicalDeviceProperties(physical)
        '''``VkPhysicalDeviceProperties`` describes a GPU: ``deviceName`` (as bytes),
        ``apiVersion`` (the highest Vulkan version it implements), ``deviceType`` (one
        of the ``VK_PHYSICAL_DEVICE_TYPE_`` constants in the table above) and its limits.'''
        if properties.apiVersion < API_VERSION or lacks(physical):
            continue
        if surface is not None and graphics_family(physical, surface) is None:
            continue
        '''A GPU is a candidate if it implements 1.3, has the required features and, when
        there is a window, has a queue family that can present to it.'''
        named = prefer.lower() in properties.deviceName.decode().lower() if prefer else False
        candidates.append((not named, DEVICE_RANK.get(properties.deviceType, 4), physical))
        '''Each candidate is a tuple whose first two entries sort the list: the GPUs the
        user named come first (``not named`` is ``False``, which sorts before ``True``),
        and then by the kind of GPU. ``min`` takes the best.'''
    if not candidates:
        raise RuntimeError('no Vulkan device offers 1.3 with %s'
                           % ', '.join(REQUIRED_1_2 + REQUIRED_1_3))
    return min(candidates, key=lambda candidate: candidate[:2])[2]


'''==Queues==

A GPU runs commands from queues, and its queues belong to *families*. A family
says what its queues can do: graphics, compute, transfer (copies), and so on. A GPU
may have one family that does everything, or separate families so that copies and
compute run beside the drawing without waiting for it.

The specification promises that a family which can draw can also compute and
transfer, so one graphics family is enough for everything in these tutorials. A
program that wants to upload data while it draws would look for a family with
``TRANSFER`` alone and use a second queue. That brings a new problem, which is
handing an object from one family to another, so one queue from one family keeps
these programs short.

For a window the family also has to be able to present to the surface, which is a
separate question from whether it can draw.
'''


def graphics_family(physical, surface=None):
    """The index of a queue family that does graphics, compute and transfer, or None

    With a ``surface``, the family must also be able to present to it.
    """
    wanted = vk.VK_QUEUE_GRAPHICS_BIT | vk.VK_QUEUE_COMPUTE_BIT
    for index, family in enumerate(vk.vkGetPhysicalDeviceQueueFamilyProperties(physical)):
        '''``vkGetPhysicalDeviceQueueFamilyProperties`` returns a list with one entry for
        each family. The position in the list is the family's *index*, which is what the
        other commands take to name a family. ``queueFlags`` holds the bits for what its
        queues can do, and ``queueCount`` is how many it has.'''
        if family.queueFlags & wanted != wanted:
            continue
        '''``flags & wanted != wanted`` is true when any wanted bit is missing.'''
        if surface is None or vk.vkGetPhysicalDeviceSurfaceSupportKHR(physical, index, surface):
            return index
        '''``vkGetPhysicalDeviceSurfaceSupportKHR`` answers whether the queues of this
        family can present images to the surface. ``KHR`` in a name marks a command from
        an extension that Khronos maintains, here the one that connects Vulkan to windows.'''
    return None


'''==The device==

The device is made with the features switched on. A feature the structure leaves
false is off even where the GPU has it, and a command that needs it is then
invalid. Features default to off so that a driver can skip the work that only some
features need, and so that a program cannot depend on a capability it never
asked for. The two feature structures go into the create info through ``pNext``,
which is what ``vk.chain`` builds.

The create info also says which queues to make. One queue of the chosen family
is enough here, and ``pQueuePriorities`` is a number from 0 to 1 that the driver
may use to share the GPU between the queues of one device. With a single queue the
value has nothing to be compared with, but the field has to be there.

Device extensions are listed here too. A program that presents to a window adds
``VK_KHR_swapchain``, because showing images on a display is something the
GPU's driver offers on top of the core API and not part of it.
'''


def create_device(physical, family, extensions=()):
    """A device with the required features enabled, and one queue of ``family``

    ``extensions`` are device extensions: ``VK_KHR_swapchain`` for a program
    that presents.
    """
    features12 = vk.VkPhysicalDeviceVulkan12Features(**dict.fromkeys(REQUIRED_1_2, True))
    features13 = vk.VkPhysicalDeviceVulkan13Features(**dict.fromkeys(REQUIRED_1_3, True))
    '''``dict.fromkeys(REQUIRED_1_2, True)`` is ``{'timelineSemaphore': True,
    'bufferDeviceAddress': True}``, so each structure is made with exactly the required
    features true and everything else false.

    The create info has:

    * ``pNext``: the two feature structures, chained. A device made with this chain has
      those features and no others.
    * ``ppEnabledExtensionNames``: the device extensions to enable.
    * ``pQueueCreateInfos``: a list with one ``VkDeviceQueueCreateInfo`` for each family
      to take queues from. ``queueFamilyIndex`` is the family, and the count of queues
      is the length of ``pQueuePriorities``, so one priority makes one queue.

    ``vkCreateDevice`` returns the ``VkDevice``.'''
    return vk.vkCreateDevice(physical, vk.VkDeviceCreateInfo(
        pNext=vk.chain(features12, features13),
        ppEnabledExtensionNames=list(extensions),
        pQueueCreateInfos=[vk.VkDeviceQueueCreateInfo(
            queueFamilyIndex=family, pQueuePriorities=[1.0])],
    ))


'''==Keeping them together==

Every later tutorial opens a device the same way, and closes it. A small object
holds the chain and destroys it back to front.

* ``destroy`` waits for the device to be idle first. Destroying a device while the
  GPU is still running commands that use it is invalid, and the wait is the one
  call that makes sure there are none.
* The surface is destroyed before the instance, and the instance last. An object
  cannot outlive the object it was made from.
* The messenger is closed before the instance as well. It belongs to the instance,
  and it is what receives the validation layer's messages until then.
* ``messages`` are what the validation layer said while the program ran. Leaving
  the ``with`` block raises if any of it was an error, so a program that misused
  Vulkan does not finish quietly. A warning is kept for the program to look at and
  does not fail the run.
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


'''``open_gpu`` runs the steps in the order their dependencies set. The messenger
needs the instance. The surface, when there is one, needs the instance and comes
before the choice of GPU, because the choice depends on what can present to it. The
queue family depends on the GPU, and the device on the family.

If any step fails, what the earlier steps made is destroyed before the error
goes on. Nothing else would destroy it, since the caller never receives the
``Gpu`` that owns it.
'''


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
    '''A queue is not created. It exists once the device does, and ``vkGetDeviceQueue``
    returns the handle of queue number 0 of the family, the only one that was asked for.'''
    return Gpu(instance, physical, device, family, vk.vkGetDeviceQueue(device, family, 0), messenger, surface)


'''==Looking at what is there==

The remaining code reports what the loader found, and opens the device with
:py:func:`open_gpu`. Run it with part of a device's name as an argument to open
that one: ``python vulkan_instance_and_device.py llvmpipe``.

The report shows three things that the later tutorials rely on:

* Each GPU's name and the Vulkan version it implements, and which of the required
  features it lacks.
* The queue families, with how many queues each has and what they do.
* The memory heaps. A GPU with its own memory lists a ``device local`` heap, which
  is the memory the GPU reads fast, and a second heap of the computer's ordinary
  memory. An integrated GPU or a software rasteriser often lists a single heap
  marked device local, because it uses the computer's memory for everything. The
  next tutorial chooses where each buffer goes among them.
'''
HEAP_FLAGS = {vk.VK_MEMORY_HEAP_DEVICE_LOCAL_BIT: 'device local'}
QUEUE_FLAGS = {
    vk.VK_QUEUE_GRAPHICS_BIT: 'graphics', vk.VK_QUEUE_COMPUTE_BIT: 'compute',
    vk.VK_QUEUE_TRANSFER_BIT: 'transfer', vk.VK_QUEUE_SPARSE_BINDING_BIT: 'sparse',
}


def named_bits(value, names):
    return ', '.join(name for bit, name in names.items() if value & bit) or 'none'


def describe(gpu):
    '''Each query below returns a structure, and its fields are read as attributes:
    ``VkPhysicalDeviceProperties.deviceName`` and ``.apiVersion``, a queue family's
    ``queueFlags`` and ``queueCount``, and the memory properties' ``memoryHeaps`` with each heap's
    ``size`` in bytes and ``flags``.'''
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

'''Everything the program made is destroyed when the ``with`` block ends, and the
``with`` block raises if the validation layer reported an error. The next tutorial
gives this device something to do.
'''
