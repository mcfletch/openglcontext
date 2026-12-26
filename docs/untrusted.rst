Loading content you did not write
=================================

.. rst-class:: introduction

An application built on this engine opens files that other people wrote: a
model a player chose, a world a server sent, a texture from a marketplace.
Everything inside such a file is a *claim* the file makes: a path, a URL, a
length, a pixel count. This page describes what the engine does with those
claims, so you know what the engine protects against and what your
application has to decide itself.

.. _core:

The resolver
------------

``OpenGLContext.loaders.resolver`` defines the rules. Every loader that
follows a reference from a document goes through it, so there is one set of
rules to check rather than one per loader. It is a public API: a loader in
another package, or one you write for a new format, applies the same rules by
importing the same names.

.. code-block:: python

   from OpenGLContext.loaders.resolver import Resolver

   resolver = Resolver(base_dir='/where/the/document/is')   # or base_url=...
   path = resolver.resolve(uri_from_the_document)           # policy, no I/O
   data = resolver.fetch(uri_from_the_document)             # policy, then bytes

.. list-table::
   :widths: auto
   :header-rows: 1

   * - What a document does
     - What the resolver enforces
   * - References a file beside it
     - The reference must resolve under the document's own directory. An absolute
       path, a ``../`` climb, a percent-encoded climb and a URL scheme are all
       refused. The check uses the *real path*, so a symbolic link out of the
       directory is refused too.
   * - References a URL, having been loaded from a URL
     - The reference must have the same origin: scheme, host and port. Every
       redirect is checked again, so a ``302`` redirect to ``169.254.169.254`` is
       refused just as a direct request to it would be.
   * - Is large
     - Every fetched or decoded resource is size-capped (``max_resource_bytes``,
       256 MiB by default). A local file's size is checked on disk before it is
       read, so a large file beside the document is refused without being read
       into memory.
   * - Carries its own bytes
     - A ``data:`` URI is decoded under the same cap.
   * - Is fetched more than once
     - Remote resources are cached on disk under the per-user app-data directory,
       not in a system temporary directory that every account can write to, so
       another account cannot plant a cache entry that this user then loads.

.. _untrusted-content-roots:

Content roots
~~~~~~~~~~~~~

An application whose own content is one tree -- levels beside a shared
``textures`` folder -- declares the tree a content root, and a document read
from a file inside it may then reference any file under the root, not only
those under its own directory:

.. code-block:: python

   from OpenGLContext.loaders import resolver
   from OpenGLContext.loaders.loader import Loader

   resolver.add_content_root('/opt/mygame/content')
   scene = Loader.load('/opt/mygame/content/levels/one.x3d')   # may name ../textures/brick.png

A reference is held to the outermost declared root that holds the
document's directory; a document outside every root is held to its own
directory, and a URL-loaded document is unaffected. A root applies to the
whole process, to every reference the resolver contains, so declare only a
tree whose every file the application would read: one that also holds
downloaded, untrusted documents gives them the whole tree. ``remove_content_root``
withdraws one and ``content_roots()`` lists them. Declare only a tree any of
whose files a document in it may read.

.. _checked-types:

The checked types
~~~~~~~~~~~~~~~~~

What passed a check is said by its type, so a function that needs a checked
value cannot be handed an unchecked one:

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Type
     - Made by
     - Taken by
   * - ``ContainedPath``: a local path held to a directory, with no ``..``
       and no link leading out
     - ``contain(base, name)``, ``Resolver.resolve`` and ``Resolver.contain``
       for a document read from a file, ``contained_source(path)`` for a path
       your code names, the download cache
     - ``read_contained``, ``open_contained``, ``tiles3d.fetch.read_bytes``,
       the loaders' own openers
   * - ``CheckedURL``: an http(s) URL put to the check its source needs
     - ``checked_url`` (the scheme), ``require_host`` and
       ``AllowedHosts.check`` (a service's hosts), ``Resolver.resolve`` for a
       served document (its origin)
     - ``open_url``, ``fetch_url``, ``fetch_to_cache``,
       ``tiles3d.fetch.local_copy``
   * - ``Located``
     - either of the above: ``checked_source(source)`` for a path or URL your
       code names, ``tiles3d.fetch.resolve_uri`` and ``beside``
     - ``tiles3d.fetch.read_bytes`` and ``local_copy``

Both are ``str`` subclasses, so a checked value goes anywhere a string does.
A path built from one (joined, concatenated) is a plain ``str`` again, and
one read back from a pickle is a plain ``str``. Their constructor takes a key
the resolver module holds, so ``ContainedPath('/etc/passwd')`` raises
``TypeError``; the mypy plugin in ``openglcontext-checks`` reports such a
construction where it is written (see :doc:`checks`).

The load operations you call -- ``load``, ``load_gltf``, ``Resolver.fetch``,
``TilesTerrain``, a node's ``url`` field, ``oglc-view``'s argument -- take a
string and pass it through ``checked_source`` or
``contained_source`` once. A path your code names is contained by its own
directory; a URL must be http(s). Only the functions below them take the
checked types, and a loader of your own built on the resolver does the same:
take the string at the top, check it once, and hand the checked value down.

A document's values are typed as well. Every reader of a JSON document here
answers a ``JSONObject`` (``Mapping[str, object]``), so a value taken out of
one is an ``object`` that mypy refuses to use as a number, a string or a table
until it is narrowed. ``OpenGLContext.loaders.documentvalues`` narrows:
``DocumentValues.number``, ``integer``, ``flag``, ``choice``, ``vector``,
``mapping``, ``array``, ``text`` and ``texts`` report a value they cannot use
once and answer the default; ``vectors`` reads an array of them, reporting and
leaving out an entry that is not one, since a default among the others would
be a point the document never named; ``require_object``, ``require_array``,
``require_number``, ``require_numbers``, ``require_text``, ``require_whole``,
``require_index`` and ``require_item`` refuse a part the document cannot be
read without with ``DocumentError``, a ``ValueError`` naming the part.

.. _answers:

A URL returned by a service
~~~~~~~~~~~~~~~~~~~~~~~~~~~

Some loaders ask an online catalogue, such as ambientCG or Poly Haven, where
an asset is, and the service replies with a link. Treat that reply as
untrusted data too. A compromised, misconfigured or faulty service can reply
with a local address, an unencrypted ``http`` link, or a ``file://`` path.
Check the link with ``resolver.require_host(url, hosts)``, where ``hosts`` are
the host names the provider serves files from; it answers a ``CheckedURL``. List them in your code in
advance: they are a fact about the provider, not about the reply.
``require_host`` requires ``https`` and compares the parsed host name exactly.
It refuses a host that only *ends* in an allowed name, a host hidden in the
user-info part of the URL, and a non-default port.

A service's link may answer with a redirect. Open it with
``resolver.open_url(url, redirects=resolver.AllowedHosts(hosts))`` so that
every hop is given the same test before it is followed; ``urllib`` on its own
follows a redirect to any host.

.. _loaders:

Rules for each loader
---------------------

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Loader
     - How its references are restricted
   * - :doc:`glTF / GLB <gltf>` (``loaders/gltf/``)
     - Buffers, images and audio resolve through a ``Resolver`` built from the
       document's own location. ``MSFT_lod``'s coarser levels are ordinary glTF
       buffers and follow the same rules.
   * - :doc:`VRML97 <vrml97>` (``loaders/vrml97.py``) and every ``url`` field
     - ``loaders.loader.Loader`` resolves each reference against the document's
       ``baseURI`` through the ``Resolver``. The *top-level* document a user chose
       is not restricted in where it comes from, because the user asked for it,
       but it is still size-capped.
   * - :doc:`X3D <x3d>` (``loaders/x3d.py``) ``EXTERNPROTO``
     - Each URL an ``ExternProtoDeclare`` names is resolved and read through a
       ``Resolver`` built from the document's own location
       (``loaders.x3d.ContainedPrototypes``, the engine's policy on pyvrml97's
       ``vrml.x3d.files.ExternPrototypes``), and so is each file those name,
       eight files deep at most. A URL's ``#name`` says which of the file's
       prototypes it is; with none, it is the file's first ``PROTO``. A
       document with no location reads no prototype files. A URL
       the resolver refuses is logged and the next one tried; the
       prototype's instances are then empty.
   * - :doc:`X3D <x3d>` and VRML97 ``Anchor``
     - A url the document's Anchor follows is resolved through a ``Resolver``
       built from the document's own location
       (``scenegraph.anchor.anchor_targets``). A world it may reach is loaded
       in place of the scene; a page, a url the resolver refuses, and any url
       with a ``target=`` parameter other than ``_self`` go to
       ``Context.OnAnchorElsewhere``, which opens nothing. An application that
       opens web pages overrides it and decides which of the document's urls
       it trusts.
   * - STL, PLY, OFF (``loaders/meshfiles.py``)
     - Reference nothing. A count in a header is checked against the bytes
       that follow before anything is allocated for it, and a gzip document is
       decompressed no further than the size limit.
   * - :ref:`MovieTexture <x3d-movies>` ``url``
     - Each entry is resolved by ``Loader.local_copy`` under the document's
       ``Resolver``: a file in the document's directory is read in place, a
       sample at a time, and a same-origin http(s) entry is downloaded into
       the asset cache, size-capped as any reference is. A refused entry is
       logged and the next one tried.
   * - Archives (``loaders/archives.py``)
     - Unpacked by the extraction content packs use: the unpacked size is
       limited, a member that is absolute or climbs out of the directory is
       refused before anything is written, and the model inside is read from
       the unpacked directory under that directory's containment rules. A URL
       is size-capped and cached like any download.
   * - Wavefront OBJ (``loaders/obj.py``)
     - ``mtllib`` and texture references go through the same ``Loader``, so they
       are restricted to the model's directory. A path from another machine
       (``C:\\textures\\brick.png``, ``../../brick.png``) is tried by its file
       name inside that directory and refused otherwise. A picture is checked
       against the pixel limit before it is decoded, and a gzip document is
       decompressed no further than the size limit.
   * - :doc:`3D Tiles <tiles3d>` (``loaders/tiles3d/``)
     - Tile content and nested tilesets resolve through the ``Resolver``, with a
       separate cap for each tile. The files a world names in its extras
       (terrain maps, trees, ground cover, zones) are held to the same rules by
       ``tiles3d.fetch.beside``. See :ref:`What a tileset may reach
       <tiles3d-reach>`.
   * - ambientCG materials (``loaders/cc0.py``)
     - The service's reply is size-capped, the download link is checked against
       the hosts ambientCG serves files from, the archive is size-capped, and each
       member's declared size is checked *before* it is written. Texture maps are
       written to paths the loader chooses, never to a name taken from the archive.
   * - :doc:`Content packs <contentpacks>` (``contentpacks/``)
     - The download is size-capped, its ``sha256`` is checked against the registry,
       and extraction is limited by an unpacked size. Every member name, in a tar or
       a zip, is refused if it is absolute or would be written outside the pack's
       directory. A tar is also extracted with ``filter='data'``, which refuses
       links that point out of the directory, device files, and permission bits
       the archive sets. See :ref:`Size limits <bombs>`.
   * - Baked LOD chains (``OpenGLContext_editor.meshlod``)
     - A level's sidecar file must be in the directory of its ``.glb``, and the
       number of bytes an accessor may request is limited. The engine reads a chain
       through the glTF loader above.

.. _asks:

What a glTF file may ask the engine to do
-----------------------------------------

Beyond geometry and materials, a glTF file can ask the engine for behaviour
through three extensions. Each selects among things the running program
provides; none names code, a module or a command.

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Extension
     - What a file can ask for, and the limits on it
   * - :ref:`OGLC_hook <hooks>`
     - A kind from the registry: whatever the application registered, and the
       engine's own ``water``, ``mirror``, ``fire``, ``smoke`` and ``sparks``.
       A ``water`` surface moves and bounds a volume; its ``depth`` is at least
       0 and its ``medium`` one the engine has. A ``mirror`` is drawn within
       the frame's :doc:`reflection budget <reflections>`, at a ``scale`` from
       0.05 to 1 of its rectangle on screen. A ``fire``, ``smoke`` or
       ``sparks`` emitter holds at most 20000 particles and emits at most 2000
       a second, and a ``texture`` it names is resolved through the
       ``Resolver``, so it is read only from inside the directory of a
       document loaded from a file. ``externalURL`` cannot be set.
   * - :doc:`OGLC_zone <extensions/OGLC_zone>`
     - A region of space whose lighting, sound, reverb, visibility, mirrors
       and gravity differ inside it. Each extension inside a zone is read by a
       reader the program registered. A zone that captures its own environment
       probe renders the scene into a cube map; the engine captures at most
       one zone a frame.
   * - ``EXT_lights_image_based``
     - Environment lighting shipped as images. The images are read through
       the ``Resolver`` like any other, and decoded under :ref:`Pillow's
       pixel limit <images>`, and only for a light a scene or a zone names.
       A light with an image that cannot be read, faces that are not square
       and alike with each mip half the one before, or coefficients that are
       not nine rows of three numbers, is left out.

Every value these extensions read is checked before it is used
(``loaders.documentvalues.DocumentValues``). A value that is not a finite
number of the right kind is logged once for the document and replaced by its
default, and a value outside its range is logged and taken as the nearer end
of it. A hook that raises is logged, and the material or node that carried it
loads as an ordinary one. None of these ends a load.

The number of tagged objects and zones in a file is not limited: a file with
a thousand ``fire`` objects makes a thousand emitters. Setting
``OPENGLCONTEXT_GLTF_HOOKS=0`` leaves every ``OGLC_hook`` tag in every file
unread, which an application that shows models from sources it does not trust,
and has no use for the tags, can set for its process.

.. _images:

Images
------

An image file states its size in a header, and a decoder allocates memory from
that size before reading any pixels. A sixty-six-byte file can ask for forty
gigabytes. Pillow refuses such images for the formats it decodes. The engine's
own Radiance HDR decoder calls ``resolver.check_pixels``, which uses Pillow's
pixel limit, so both decoders apply the same limit.

A texture that fails to decode, for this or any other reason, affects only
that texture, not the scene. The failure is logged and the node is left
without an image. If the node's ``url`` field lists alternatives, the next one
is tried.

.. _yours:

What your application decides
-----------------------------

The engine limits what a document can reach and how much data can arrive. The
following depend on what you are building, so your application decides them:

- Whether to open the file at all. The engine fetches the top-level document a
  user names. If your application accepts a URL from a source less trusted
  than its own user, check the URL before passing it to the loader.

- How much is too much. The caps are defaults. If your application has its own
  memory budget, pass ``max_resource_bytes``. A server-side renderer should set
  it much lower than a desktop viewer.

- Time. A document can be built so that parsing it is slow even though it is
  small. The engine does not limit how long a load takes.

- The licence. Whether content may be opened, redistributed or baked into
  something else depends on its licence, not its format; see :ref:`Licensing
  <licensing>` in Content packs.

A way past any of the engine's limits above is a defect in the engine. Please
report it on the `issue tracker
<https://github.com/mcfletch/openglcontext/issues>`__.
