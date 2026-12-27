.. _diskcache:

Caching generated data
======================

``OpenGLContext.diskcache`` keeps what a function generated -- a texture
made with NumPy, a sky, a mesh -- in the user's cache directory, so the next
run of the program reads it back instead of making it again. Reading an entry
is one file read per array and no arithmetic, so a program that generates its
scenery starts in the time it takes to read the files.

Where entries are kept
----------------------

``<cache directory>/OpenGLContext/generated/<namespace>/<key>.oglcgen``. The
cache directory is ``%LOCALAPPDATA%`` on Windows and ``$XDG_CACHE_HOME``, or
``~/.cache``, elsewhere (``OpenGLContext.userpaths.cachedirectory``). Each
namespace is limited to 8 GiB; the least recently read entries are removed
past that, when the first entry of a run is written.

``diskcache.disable()`` makes every cache keep nothing and find nothing, and
``diskcache.enable()`` puts it back. Deleting the directory loses nothing that
cannot be made again.

An entry is written whole or not at all (``OpenGLContext.atomicfiles``), so
two processes writing one key leave one complete entry. A file that is
truncated, damaged or holds another key is removed and counts as a miss; a
directory that cannot be written leaves the program running, uncached.

What a key is made of
---------------------

``key_of(*parts)`` is a digest of numbers, strings, bytes, ``None``, tuples,
lists, dicts, sets, dataclasses and NumPy arrays and scalars, nested. The same
parts give the same key in every process. A part of another type raises
``TypeError``: a key built from an object's address would name a different
entry on every run.

``fingerprint(*sources)`` is a digest of the source of modules, packages
(every ``.py`` under them) or dotted names. Put it in a key and an edit to the
generator, or to a module it calls, names a new entry.

In a zip archive or a frozen application a module has no file of its own. Its
digest is then of the source its loader gives, or of its distribution's version
where the loader has none, so a new release of the application names new
entries. ``fingerprint`` raises ``ValueError`` for code with neither.

Caching a function's array
--------------------------

.. code-block:: python

    from OpenGLContext import diskcache, noise

    @diskcache.cached_array('terrain', noise)
    def hills(size, seed=0):
        ...                      # returns a NumPy array

The key is the function's name, its arguments with their defaults applied, and
the fingerprint of the function's module and of the modules named after the
namespace (``noise`` here). ``worth=`` takes a function of the bound arguments
that returns whether this call is worth keeping; ``dusk_panorama`` keeps only
panoramas 1024 texels wide or more.

The function is called and nothing is kept where the cache is disabled, or where
the code cannot be fingerprinted. No key is made in either case.

Caching several arrays
----------------------

``DiskCache`` is the store itself:

.. code-block:: python

    cache = diskcache.default('my-game')          # shared, under the user's cache directory
    entry = cache.fetch(cache.key('level', 3, diskcache.fingerprint(my_module)),
                        lambda: diskcache.Entry({'heights': heights}, meta={'size': 512}))

``Entry.arrays`` maps names to NumPy arrays of any numeric dtype and shape.
``Entry.meta`` is a structure of dicts, lists, tuples, strings, numbers,
``bool`` and ``None``. ``load`` and ``store`` are ``fetch``'s two halves.

Procedural surfaces
-------------------

A material named by the function that makes its maps is cached as the three
textures ``pbr_material`` builds from them. See :ref:`surfaces-recipes`.

Compiled pipelines
------------------

The Vulkan backend keeps the driver's compiled pipelines in the namespace
``vulkan-pipelines``, one entry per device and driver version. See
:ref:`vulkan-pipeline-cache`.

.. _program-binaries:

Linked programs
---------------

The OpenGL and OpenGL ES backends keep each program they link as the driver's
own binary (``glGetProgramBinary``), and the next run that makes the same
program links it from that binary instead of compiling its stages
(:mod:`OpenGLContext.backends.common.programbinaries`). The PBR program takes
seconds to compile on some drivers, which the first frame to draw with it
waits; from a kept binary it takes milliseconds. The drivers keep a cache of
their own, but NVIDIA's is a file one process holds, so a second process
running at the same time compiles everything again.

An entry's key is the text of each stage as the driver is given it, the
attribute locations and fragment outputs bound before the link, and the
driver's vendor, renderer and version strings, so a changed shader, another GPU
or a new driver finds no entry. A binary the driver refuses is removed and the
program is compiled from its sources.

``OPENGLCONTEXT_PROGRAM_CACHE`` names the directory, or turns the cache off with
``0``, ``off`` or ``false``. By default it is ``OpenGLContext/programs`` in the
user's cache directory, and it holds at most 1 GiB; the entries read least
recently are removed first. The variable says where the machine keeps what it
compiled rather than how a frame is drawn, so a child process inherits it and
the test suite keeps one directory for all its tests, as it does the drivers'
caches.
