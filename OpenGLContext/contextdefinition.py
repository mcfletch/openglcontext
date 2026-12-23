"""Definition of a Context's visual parameters"""
import warnings
from typing import Any, ClassVar

from vrml import node, field, fieldtypes

from OpenGLContext import renderoptions
from OpenGLContext.audio import settings as audiosettings
from OpenGLContext.render import api as render_api
from OpenGLContext.physics import settings as physicssettings
from OpenGLContext.passes import quality, shading as shadingmodes, tonemapping
from OpenGLContext.passes.lightchoice import MAX_SHADED_LIGHTS
from OpenGLContext.passes.oit import default_enabled as _default_oit


# The three helpers below are passed to ``newField`` **uncalled**, so each is
# evaluated the first time a definition is asked for that field rather than
# when this module is imported.  An import-time read freezes whatever the
# environment happened to hold when the first module to import this one was
# loaded -- which no application, and no test, can reach afterwards.


def _get_default_profile() -> str:
    """The OpenGL profile a context gets when nothing asks for one.

    ``core`` -- OpenGL 3.3 core, rendered through shaders.  It is the default
    because it is what the engine draws with: :class:`PBRMesh`, and so the glTF
    loader and every generator built on it, is shader-only, and the
    fixed-function pipeline a compatibility profile exists for is absent from
    core contexts, from macOS 3.2 and above, from GLES, and from drivers that
    offer core alone.

    ``compatibility`` -- the fixed-function pipeline, for a program that draws
    with ``glBegin``, the matrix stack, display lists, ``glMaterial``/``glLight``
    or GLSL's ``gl_ModelViewProjectionMatrix``.  Fully supported; it is only no
    longer what a caller gets for free.  ``OPENGLCONTEXT_PROFILE`` names it for
    a run, and a program that needs it declares ``profile = 'compatibility'``
    on its context class.  See :meth:`OpenGLContext.context.Context.profile`.
    """
    return renderoptions.env_text('OPENGLCONTEXT_PROFILE', 'core')


def version_for_profile(profile: str) -> tuple[int, int]:
    """The OpenGL version a context of ``profile`` needs, unless told otherwise.

    Core profile requires at least OpenGL 3.2; the shaders here target 3.3.
    (0, 0) means "let the driver choose", which is what a compatibility context
    wants: asking for a version there only narrows what the driver may give.
    """
    return (3, 3) if profile == 'core' else (0, 0)


def _get_default_api() -> str:
    """The graphics API a definition asks for: ``OPENGLCONTEXT_API``, else ``'vulkan'`` on Windows and Linux and ``'gl'`` elsewhere.

    One of :func:`~OpenGLContext.render.api.names`; see
    :func:`~OpenGLContext.render.api.default_api`, the one reader of the variable.
    """
    return render_api.default_api()


def _get_default_version() -> tuple[int, int]:
    """The version field's default, from the profile the environment names."""
    return version_for_profile(_get_default_profile())


def _get_default_navigation() -> Any:
    """The classic navigation in one view, what a context that says nothing has."""
    from OpenGLContext.move.navigationdefinition import defaultNavigation
    return defaultNavigation()


class _UnstoredDefault( field.Field ):
    """A field whose default a read answers without storing it on the node.

    The node then has a value of its own only where one was assigned, to any value, the default included.
    :func:`~OpenGLContext.renderoptions.was_set` reports that, and the settings the quality ladder may change
    (:data:`~OpenGLContext.passes.qualityladder.SETTINGS`) are declared this way.  A read makes the default anew, so the
    default has to be a value nothing changes in place, such as a number or a string.
    """

    def getDefault( self, client: Any = None ) -> Any:
        return self.coerce( super().getDefault() )


class _UnstoredInt32( _UnstoredDefault, fieldtypes.SFInt32 ):
    fieldType = 'SFInt32'


class _UnstoredBool( _UnstoredDefault, fieldtypes.SFBool ):
    fieldType = 'SFBool'


class _UnstoredFloat( _UnstoredDefault, fieldtypes.SFFloat ):
    fieldType = 'SFFloat'


class _UnstoredString( _UnstoredDefault, fieldtypes.SFString ):
    fieldType = 'SFString'


def _deprecated(name: str) -> None:
    warnings.warn(
        'ContextDefinition.%s is ContextDefinition.navigation: use '
        'navigation.%s' % (name, 'current' if name == 'movementMode' else 'modes'),
        DeprecationWarning, stacklevel=3)


#: The fields of a definition that hold a settings node, which the
#: constructor also takes as a mapping of that node's fields.
SETTINGS_NODES = ('physics', 'audio', 'navigation')


def settings_node(name: str, value: Any) -> Any:
    """The node a definition's ``name`` settings field holds for ``value``.

    A mapping is the fields of a new node: ``physics={'tickHz': 240.0}``.
    ``True`` or ``False`` is the ``enabled`` field of a new
    :class:`~OpenGLContext.physics.settings.PhysicsDefinition` or
    :class:`~OpenGLContext.audio.settings.AudioSettings`. A
    :class:`~OpenGLContext.move.navigationdefinition.Navigation` has no
    ``enabled`` field, so ``navigation`` refuses a bool with ValueError;
    ``navigation=None`` is the definition with no navigation. Anything else
    is returned unchanged, for the field to take or refuse.
    """
    from OpenGLContext.move import navigationdefinition
    cls = {
        'physics': physicssettings.PhysicsDefinition,
        'audio': audiosettings.AudioSettings,
        'navigation': navigationdefinition.Navigation,
    }[name]
    if isinstance(value, dict):
        return cls(**value)
    if isinstance(value, bool):
        if name == 'navigation':
            raise ValueError(
                'navigation=%r: navigation takes a Navigation or a mapping of '
                'its fields; navigation=None is the one with no navigation'
                % (value,))
        return cls(enabled=value)
    return value


def _get_default_renderer() -> str:
    """The render passes a definition asks for when its program names none.

    ``OPENGLCONTEXT_RENDERER`` names one of
    :data:`~OpenGLContext.renderoptions.CHOICES` ``['renderer']``; unset or
    blank is ``'pbr'``.
    """
    return renderoptions.env_choice(
        'OPENGLCONTEXT_RENDERER', renderoptions.CHOICES['renderer'], {}, 'pbr',
    )


def _get_default_picking() -> bool:
    """Whether colour-based scenegraph picking is enabled by default.

    Disabled when OPENGLCONTEXT_PICKING is set to a falsey value
    (0/off/false/no/none); unset or blank leaves it on. Turning picking off
    skips the selection render, the MRT id/depth buffer and its readback --
    useful for headless capture or any context that never queries object ids.
    """
    return renderoptions.env_flag('OPENGLCONTEXT_PICKING', True)


class ContextDefinition( node.Node ):
    """Node which defines required parameters for creating a visual context

    Values of -1 generally indicate "choose the default", while
    values > -1 will explicitly request the value be set.

    The profile and version fields control OpenGL context creation:

    profile -- "core" or "compatibility"
        - "core": Use OpenGL 3.3+ core profile with shader-based rendering
        - "compatibility": Use legacy fixed-function pipeline (default)

        Can be overridden by OPENGLCONTEXT_PROFILE environment variable.

    version -- (major, minor) OpenGL version tuple
        - (0, 0): Let the driver choose (default for compatibility)
        - (3, 3): Minimum for core profile

        Automatically set to (3, 3) when profile is "core" and version is (0, 0).
    """
    PROTO = 'ContextDefinition'
    size = field.newField( "size", "SFVec2f", 1, (300,300))
    title = field.newField( "title", "SFString", 1, "")
    #: The window system the context opens on: a registered name (``glfw``,
    #: ``glut``, ``pygame``, ``tk``, ``wx``, ``qt``, ``egl``, ``wgl``),
    #: ``offscreen`` for whichever renders with no window on this platform, or
    #: empty for the default -- ``OPENGLCONTEXT_BACKEND``, then the user's
    #: preference, then the first that imports, GLFW first.  Read once, as the
    #: context is built, so it is not offered on a settings screen.  See
    #: :mod:`OpenGLContext.windowsystem`.
    windowsystem = field.newField( "windowsystem", "SFString", 1, "")
    profileFile = field.newField( "profileFile", 'SFString',1,"")

    #: Fill the screen rather than open a window of ``size``
    #: (env: ``OPENGLCONTEXT_FULLSCREEN``).  A game normally wants this and a
    #: tool normally does not, so it is the application's choice rather than
    #: the launcher's.  ``OPENGLCONTEXT_HIDDEN`` outranks it: a window that is
    #: not meant to appear cannot fill the screen, and a capture subprocess
    #: that tried would take the display from whoever started it.
    #: See :meth:`OpenGLContext.context.Context.setFullscreen`.
    fullscreen = field.newField( "fullscreen", "SFBool", 1,
                                 lambda: renderoptions.env_flag('OPENGLCONTEXT_FULLSCREEN', False))

    #: ``size`` counts framebuffer pixels rather than the toolkit's units.  On a display scaled by 2 a window of
    #: 1920x1080 units draws 3840x2160 pixels; with this set the window is made the size whose framebuffer is
    #: ``size``, which is what a benchmark or a picture of a stated resolution wants.  It applies to a windowed
    #: GLFW context; a full-screen window has the screen's size.  See :mod:`OpenGLContext.windowsystem.pixelsize`.
    sizeInPixels = field.newField( "sizeInPixels", "SFBool", 1, False)

    #: How the context is moved through and looked at: a
    #: :class:`~OpenGLContext.move.navigationdefinition.Navigation` naming the
    #: movement modes in use, the views and their arrangements, and whether
    #: the user may switch each (see :mod:`OpenGLContext.move.modes`).  The
    #: default is the classic arrow-key and drag navigation in one view; NULL
    #: is no navigation at all -- no navigation keys, and no view platform.
    #: See docs/navigation.rst.
    navigation = field.newField( 'navigation', 'SFNode', 1, _get_default_navigation )


    # optional buffers...
    doubleBuffer = field.newField( "doubleBuffer", "SFBool", 1, True)

    depthBuffer = field.newField( "depthBuffer", "SFInt32", 1, -1)
    accumulationBuffer = field.newField( "accumulationBuffer", "SFInt32", 1, -1)
    stencilBuffer = field.newField( "stencilBuffer", "SFInt32", 1, 8)

    # together these define the  colour format for the buffer
    rgb = field.newField( "rgb", "SFBool", 1, True)
    alpha = field.newField( "alpha", "SFBool", 1, False)

    multisampleBuffer = field.newField( "multisampleBuffer", "SFInt32", 1, -1)
    #: Samples a pixel for antialiasing, X_ITE's Antialiased and Multisampling
    #: (env: OPENGLCONTEXT_MULTISAMPLING); 0 or less is none. A window-creation
    #: setting: it takes effect on the next window.
    multisampleSamples = field.newField(
        "multisampleSamples", "SFInt32", 1,
        lambda: int(renderoptions.env_number('OPENGLCONTEXT_MULTISAMPLING', -1, integer=True)))
    stereo = field.newField( "stereo", "SFInt32", 1, -1)

    debugBBox = field.newField( "debugBBox", "SFBool", 1, False )
    debugSelection = field.newField( "debugSelection", "SFBool", 1, False )
    debug = field.newField( 'debug', 'SFBool', 1, False )

    # Colour-based scenegraph picking. When false the selection render, MRT
    # object-id buffer and its readback are all skipped (env: OPENGLCONTEXT_PICKING).
    pickEnabled = field.newField( "pickEnabled", "SFBool", 1, _get_default_picking )

    # Use the PBR render passes or the older VRML97 render passes
    # (env: OPENGLCONTEXT_RENDERER).
    renderer = field.newField("renderer", "SFString", 1, _get_default_renderer)

    # Which rules light a scene: X3D's, the engine's, or 'auto' -- a scene read
    # from a VRML97 or X3D document by X3D's (env: OPENGLCONTEXT_LIGHTING).
    # See OpenGLContext.lighting.
    lighting = field.newField("lighting", "SFString", 1, renderoptions.default_lighting)

    # Non-blocking pick readback: read the MRT object-id/depth under each pick
    # sample into a PBO with a fence instead of a synchronous glReadPixels, and
    # dispatch the resolved events a frame later. Avoids the GPU->CPU stall so
    # picking can run every frame (on-move painting). False = synchronous readback.
    pickAsync = field.newField( "pickAsync", "SFBool", 1, True )

    # OpenGL profile selection - can be overridden by OPENGLCONTEXT_PROFILE env var
    # "core" requires GLFW or another backend that supports core profile contexts
    profile = field.newField( "profile", "SFString", 1, _get_default_profile )
    # The graphics API the context is made for, by the name it is registered
    # under: 'gl' (desktop OpenGL), 'gles' (OpenGL ES 3, shader path only),
    # 'webgpu', 'vulkan', or one a package registers. env: OPENGLCONTEXT_API.
    # Unset, it reads as the platform's default, and a context may replace that
    # with 'gl'; a read stores nothing, so an assigned value is told apart. See
    # OpenGLContext.render.api and OpenGLContext.renderapi.contexts.
    api = field.newField( "api", _UnstoredString, 1, _get_default_api )
    # The APIs to try, in order, where `api` cannot run on this machine: a
    # context prefers `api` and accepts these. Empty requires `api`. See
    # OpenGLContext.render.device.APIUnavailable.
    apiFallback = field.newField( "apiFallback", "MFString", 1, list )
    # The WebGPU adapter an api='webgpu' context draws on: 'software' or 'hardware',
    # a backend ('vulkan', 'opengl', 'metal', 'd3d12') or a part of a device name,
    # joined by ':' as in 'hardware:vulkan'. Empty takes the first hardware adapter.
    # env OPENGLCONTEXT_WEBGPU_ADAPTER outranks it. See
    # OpenGLContext.renderapi.webgpu.device.choose_adapter.
    webgpuAdapter = field.newField( "webgpuAdapter", "SFString", 1, '' )
    version = field.newField( "version", "SFVec2f", 1, _get_default_version )

    # -- rendering features -------------------------------------------------
    # Everything below was reachable only through an environment variable read
    # deep inside a render pass, which meant it could be set before the process
    # started and shown to a player never. They are fields so a settings screen
    # can offer them; the environment variable is still the field's *default*,
    # so a script or a CI run pins one exactly as before. Read through
    # :mod:`OpenGLContext.renderoptions`, which is where the passes ask.

    #: Draw by ray tracing, on an API that has it (api='vulkan' on a device
    #: with VK_KHR_ray_tracing_pipeline), in place of the raster passes
    #: (env: OPENGLCONTEXT_RAY_TRACING).
    rayTracing = field.newField( "rayTracing", "SFBool", 1,
                                 lambda: renderoptions.env_flag('OPENGLCONTEXT_RAY_TRACING', False))
    #: Trace each light's shadow in place of its map, in the raster pass, on a
    #: device with ray queries (api='vulkan'); elsewhere the maps are drawn.
    #: What rays do not meet (casters posed or waved in their vertex stage,
    #: lines, layer nodes) casts into shadow maps read beside the rays.
    #: env: OPENGLCONTEXT_RAY_SHADOWS
    rayTracedShadows = field.newField( "rayTracedShadows", "SFBool", 1,
                                       lambda: renderoptions.env_flag('OPENGLCONTEXT_RAY_SHADOWS', False))
    #: Trace reflections by ray query, in the raster pass, on a device with ray
    #: queries (api='vulkan'): a surface reflects what is out of view as well as
    #: what is on screen, up to ssrMaxRoughness. Elsewhere screenSpaceReflections
    #: decides. Meshes posed or waved in their vertex stage are not reflected.
    #: env: OPENGLCONTEXT_RAY_REFLECTIONS
    rayTracedReflections = field.newField( "rayTracedReflections", "SFBool", 1,
                                           lambda: renderoptions.env_flag('OPENGLCONTEXT_RAY_REFLECTIONS', False))
    #: How many pixels of the traced reflections share a frame's rays (``rayTracedReflections``): 1 traces each pixel of the half-size target
    #: every frame, 2 half of them, in a checkerboard that swaps each frame, which the filter fills in. See docs/vulkan.rst#vulkan-ray-reflections
    #: env: OPENGLCONTEXT_RAY_REFLECTION_SHARE
    rayTracedReflectionShare = field.newField( "rayTracedReflectionShare", _UnstoredInt32, 1,
                                               lambda: int(renderoptions.env_number('OPENGLCONTEXT_RAY_REFLECTION_SHARE', 1)))
    #: The lights with a ray of their own (rayTracedShadows) whose shadows the shadow pass traces from the depth alone, 4 or 8.  It traces
    #: the others from the vertex normals the depth prepass writes into an attachment of their own.  8 leaves that attachment out, and shadows
    #: the lights five to eight a little differently, since their surface's normal is then found from the depth about it.
    #: See docs/vulkan.rst#vulkan-ray-shadows
    #: env: OPENGLCONTEXT_RAY_MASK_LIGHTS
    rayTracedMaskLights = field.newField( "rayTracedMaskLights", "SFInt32", 1,
                                          lambda: int(renderoptions.env_number('OPENGLCONTEXT_RAY_MASK_LIGHTS', 4)))
    #: Where shadows are traced (rayTracedShadows), put the skinned figures the static store holds in the ray scene, posed each frame by a
    #: compute pass, so that rays meet them as they stand and no shadow map draws them. See docs/vulkan.rst#vulkan-ray-figures
    #: env: OPENGLCONTEXT_RAY_FIGURES
    rayTracedFigures = field.newField( "rayTracedFigures", "SFBool", 1,
                                       lambda: renderoptions.env_flag('OPENGLCONTEXT_RAY_FIGURES', True))
    #: Trace ambient occlusion by ray query, in the raster pass, on a device
    #: with ray queries (api='vulkan'): what is out of view occludes as what is
    #: on screen does, out to ambientOcclusionRadius. Elsewhere ambientOcclusion
    #: decides. Meshes posed or waved in their vertex stage occlude nothing.
    #: env: OPENGLCONTEXT_RAY_OCCLUSION
    rayTracedOcclusion = field.newField( "rayTracedOcclusion", "SFBool", 1,
                                         lambda: renderoptions.env_flag('OPENGLCONTEXT_RAY_OCCLUSION', False))
    #: How many pixels of the traced occlusion share a frame's rays (``rayTracedOcclusion``): 1 traces each pixel of the half-size target
    #: every frame, 2 half of them, in a checkerboard that swaps each frame, which the filter fills in. See docs/vulkan.rst#vulkan-ray-occlusion
    #: env: OPENGLCONTEXT_RAY_OCCLUSION_SHARE
    rayTracedOcclusionShare = field.newField( "rayTracedOcclusionShare", _UnstoredInt32, 1,
                                              lambda: int(renderoptions.env_number('OPENGLCONTEXT_RAY_OCCLUSION_SHARE', 1)))
    #: Light the surroundings of the shapes whose material glows: a shape with
    #: an emissive colour (the factor times its strength, in linear radiance)
    #: of at least emissiveLightThreshold in a channel is given lights over its
    #: bounding box. On api='vulkan' and api='webgpu' they cast soft traced
    #: shadows where rayTracedShadows is on and none otherwise; on desktop GL
    #: they are light nodes (passes/glowlights.py) with shadow maps. The shape is
    #: drawn as it is without the option.
    #: env: OPENGLCONTEXT_EMISSIVE_LIGHTS
    emissiveLights = field.newField( "emissiveLights", "SFBool", 1,
                                     lambda: renderoptions.env_flag('OPENGLCONTEXT_EMISSIVE_LIGHTS', False))
    #: The emissive colour, in linear radiance, at which a shape lights its
    #: surroundings (emissiveLights).
    #: env: OPENGLCONTEXT_EMISSIVE_THRESHOLD
    emissiveLightThreshold = field.newField( "emissiveLightThreshold", "SFFloat", 1,
                                             lambda: float(renderoptions.env_number('OPENGLCONTEXT_EMISSIVE_THRESHOLD', 1.0)))
    #: The distance from the camera, in metres, beyond which the lights of glowing shapes (emissiveLights) that are close together are shaded
    #: as one light, which reaches no farther than they did. 0 shades each one. The last rung of qualityLadder sets it in a frame whose shadows
    #: are not traced. See docs/vulkan.rst#vulkan-distant-lights.
    #: env: OPENGLCONTEXT_EMISSIVE_MERGE_DISTANCE
    emissiveMergeDistance = field.newField( "emissiveMergeDistance", _UnstoredFloat, 1,
                                            lambda: float(renderoptions.env_number('OPENGLCONTEXT_EMISSIVE_MERGE_DISTANCE', 0.0)))
    #: Past this many lights reaching a pixel, on api='vulkan' and api='webgpu', the pixel is shaded by the lights that have a shadow
    #: of their own, the strongest few of the others and a few chosen among the rest by their strength, each chosen light standing for
    #: its share of the rest; the temporal resolve averages the choice from frame to frame. 0 shades every light that reaches a pixel.
    #: See docs/vulkan.rst
    #: env: OPENGLCONTEXT_SAMPLE_LIGHTS_FROM
    sampleLightsFrom = field.newField( "sampleLightsFrom", "SFInt32", 1,
                                       lambda: int(renderoptions.env_number('OPENGLCONTEXT_SAMPLE_LIGHTS_FROM', 24)))
    #: How many frames the lights of a block of 2 by 2 pixels are chosen once in: 1 chooses for every block every frame, 2 for half of
    #: them, in a checkerboard that swaps each frame, the others keeping the choice of the frame before.
    #: See docs/vulkan.rst#vulkan-light-selection
    #: env: OPENGLCONTEXT_SAMPLE_LIGHTS_SHARE
    sampleLightsShare = field.newField( "sampleLightsShare", _UnstoredInt32, 1,
                                        lambda: int(renderoptions.env_number('OPENGLCONTEXT_SAMPLE_LIGHTS_SHARE', 1)))
    #: With sampleLightsFrom, the pixels that no block of the selection shows: a pixel is shaded from the records of the four blocks nearest it, weighed by how
    #: near their surface is to its own, and one whose four blocks all lie on surfaces a quarter of its distance or more nearer or farther (the line of a wire,
    #: the edge of a leaf, a lattice against the sky) has no block that shows its surface. True shades such a pixel by the lights of the nearest block in place
    #: of every light of its tile, which costs the pixel a full evaluation of the material for each light, so a scene with thin structure in front of
    #: lights is drawn faster; the pixel is then lit by lights chosen for another surface. See docs/vulkan.rst#vulkan-light-selection
    #: env: OPENGLCONTEXT_SAMPLE_LIGHTS_NEAREST
    sampleLightsNearest = field.newField( "sampleLightsNearest", _UnstoredBool, 1,
                                          lambda: renderoptions.env_flag('OPENGLCONTEXT_SAMPLE_LIGHTS_NEAREST', False))
    #: Volumetric fog and light shafts, on a device with compute (api='vulkan'): the scene's bound Fog is a medium
    #: in a camera-aligned grid that the sun and the local lights are scattered in, with the visibility the shadow
    #: maps or the traced shadows give. It replaces the Fog's fade by distance. See docs/vulkan.rst
    #: (env: OPENGLCONTEXT_VOLUMETRIC_FOG).
    volumetricFog = field.newField( "volumetricFog", "SFBool", 1,
                                    lambda: renderoptions.env_flag('OPENGLCONTEXT_VOLUMETRIC_FOG', False))
    #: How far from the eye, in metres, the volumetric fog's grid reaches; the medium beyond it is the grid's last
    #: slice, continued to the surface or to eight times the range for the sky.
    volumetricFogRange = field.newField( "volumetricFogRange", "SFFloat", 1, 160.0)
    #: The volumetric fog's grid in cells across the view, up it and in depth. Each cell is a light and an
    #: extinction kept between frames, so the cost is that of the cells (901,120 by default).
    volumetricFogGrid = field.newField( "volumetricFogGrid", "MFInt32", 1, lambda: [160, 88, 64])
    #: A scale on the extinction of the Fog node's medium, 1 for the node as authored.
    volumetricFogDensity = field.newField( "volumetricFogDensity", "SFFloat", 1, 1.0)
    #: The most lights of the volumetric fog whose glow is integrated along each view ray at the pixel's own resolution, 0 to 8. The others
    #: scatter in the grid, whose cells make a softer, blockier halo and cost less. See docs/vulkan.rst#vulkan-fog-halos
    #: env: OPENGLCONTEXT_FOG_HALO_LIGHTS
    volumetricFogHaloLights = field.newField( "volumetricFogHaloLights", _UnstoredInt32, 1,
                                              lambda: int(renderoptions.env_number('OPENGLCONTEXT_FOG_HALO_LIGHTS', 8)))
    #: Draw the scene's ``Weather`` node (api='vulkan' and api='webgpu'): wet
    #: surfaces and puddles, which the traced reflections share, and falling
    #: rain lit by the scene's lights.  A scene with no Weather draws as
    #: without the option.
    #: env: OPENGLCONTEXT_WEATHER
    weather = field.newField( "weather", "SFBool", 1,
                              lambda: renderoptions.env_flag('OPENGLCONTEXT_WEATHER', False))
    #: Draw water by tracing its reflection and refraction, after the opaque
    #: surfaces are lit, on a device with ray queries over a table of textures
    #: (api='vulkan'): the sheet is shaded from the lit picture behind it and the
    #: ray scene in front of it, and needs no planar reflection. Elsewhere water
    #: is the blended, planar-mirrored surface. env: OPENGLCONTEXT_RAY_WATER
    rayTracedWater = field.newField( "rayTracedWater", "SFBool", 1,
                                     lambda: renderoptions.env_flag('OPENGLCONTEXT_RAY_WATER', False))
    #: How many pixels of a sheet of traced water share one reflection ray (``rayTracedWater``): 1 traces a ray for each pixel, 4 one for each 2 by 2
    #: pixels, the pixel the frame's number names, which the other three take the colour of. See docs/water.rst#water-traced
    #: env: OPENGLCONTEXT_WATER_REFLECTION_SHARE
    waterReflectionShare = field.newField( "waterReflectionShare", "SFInt32", 1,
                                           lambda: int(renderoptions.env_number('OPENGLCONTEXT_WATER_REFLECTION_SHARE', 1)))
    #: How far a reflection ray of a sheet of traced water reaches, in metres; what lies further is not met, and the ray reads the
    #: environment.  0 is the reach of the frame's other rays, 10 km.  See docs/water.rst#water-traced
    #: env: OPENGLCONTEXT_WATER_REFLECTION_REACH
    waterReflectionReach = field.newField( "waterReflectionReach", "SFFloat", 1,
                                           lambda: renderoptions.env_number('OPENGLCONTEXT_WATER_REFLECTION_REACH', 0.0))
    #: The normal a reflection ray of a sheet of traced water follows: "traced", the normal the ripple gives each pixel, or "shaded", the swell's,
    #: which neighbouring pixels share, with the ripple applied where the hit is read from the frame before and where the ray meets nothing.
    #: See docs/water.rst#water-traced. env: OPENGLCONTEXT_WATER_REFLECTION_RIPPLE
    waterReflectionRipple = field.newField( "waterReflectionRipple", "SFString", 1,
                                            lambda: renderoptions.env_choice('OPENGLCONTEXT_WATER_REFLECTION_RIPPLE', ('traced', 'shaded'), {}, 'traced'))
    #: The size a sheet of traced water's reflection is traced at, as a share of the water pass's width and height: 1, a ray for each pixel, or
    #: 0.5, a ray for each 2 by 2 pixels in a pass of its own, read by each pixel from the four nearest it covers. See docs/water.rst#water-traced
    #: env: OPENGLCONTEXT_WATER_REFLECTION_SCALE
    waterReflectionScale = field.newField( "waterReflectionScale", "SFFloat", 1,
                                           lambda: renderoptions.env_number('OPENGLCONTEXT_WATER_REFLECTION_SCALE', 1.0))
    #: Shadow maps (env: OPENGLCONTEXT_SHADOWS). The single most expensive
    #: feature, and the first thing to turn off on a weak GPU.
    shadows = field.newField( "shadows", "SFBool", 1,
                              lambda: renderoptions.env_flag('OPENGLCONTEXT_SHADOWS', True))
    #: PCSS contact-hardening shadows: softer and dearer than the default
    #: filter (env: OPENGLCONTEXT_SHADOWS_SOFT).
    shadowsSoft = field.newField( "shadowsSoft", "SFBool", 1,
                                  lambda: renderoptions.env_flag('OPENGLCONTEXT_SHADOWS_SOFT', False))
    #: Cascades rendered for a directional light: more is crisper at distance.
    #: 0 lets the pass choose from VRAM and frame rate; a fixed value makes
    #: shadow output reproducible (env: OPENGLCONTEXT_SHADOW_CASCADES).
    shadowCascades = field.newField( "shadowCascades", "SFInt32", 1,
                                     lambda: int(renderoptions.env_number('OPENGLCONTEXT_SHADOW_CASCADES', 0, integer=True)))
    #: How far from the camera, in scene units, a directional light's shadows are made.
    #: The cascades are fitted to that distance and the shadows fade out over its last
    #: fifth, so a caster entering the set drawn that far away arrives without a
    #: shadow popping in. 0 fits them to the farthest caster
    #: (env: OPENGLCONTEXT_SHADOW_DISTANCE).
    shadowDistance = field.newField( "shadowDistance", "SFFloat", 1,
                                     lambda: float(renderoptions.env_number('OPENGLCONTEXT_SHADOW_DISTANCE', 0.0)))
    #: Frames between draws of each cascade beyond the nearest. 1 draws every cascade every
    #: frame. Above 1, those cascades are fitted with room to spare, drawn in turn, and used
    #: again while the slice of the view each serves stays inside it, which saves their depth
    #: draws at the cost of a shadow that lags the camera by a frame or two at distance
    #: (env: OPENGLCONTEXT_SHADOW_FAR_INTERVAL).
    shadowFarInterval = field.newField( "shadowFarInterval", "SFInt32", 1,
                                        lambda: int(renderoptions.env_number('OPENGLCONTEXT_SHADOW_FAR_INTERVAL', 1, integer=True)))
    #: Draw the instanced casters of a point light with a radius into all six faces of its cube map by one instanced draw
    #: that writes each copy's layer from the vertex stage, instead of one draw of them per face
    #: (env: OPENGLCONTEXT_LAYERED_CUBE_SHADOWS). Takes effect for a driver with ``GL_ARB_shader_viewport_layer_array``
    #: or OpenGL 4.6. See docs/shadows.rst.
    layeredCubeShadows = field.newField(
        "layeredCubeShadows", "SFBool", 1,
        lambda: renderoptions.env_flag('OPENGLCONTEXT_LAYERED_CUBE_SHADOWS', True))
    #: How many times a point light's shadow map is read, per surface point, across the
    #: source of a light that has a size (the lights made from glowing surfaces,
    #: ``emissiveLights``): 4 to 32, in fours. Fewer is faster and grainier
    #: (env: OPENGLCONTEXT_SHADOW_SOURCE_READS).
    shadowSourceReads = field.newField( "shadowSourceReads", "SFInt32", 1,
                                        lambda: int(renderoptions.env_number('OPENGLCONTEXT_SHADOW_SOURCE_READS', 32, integer=True)))
    #: The headlight, a white directional light along the view, where the scene
    #: binds no NavigationInfo: ``auto`` gives a VRML97 or X3D document one (X3D's
    #: default NavigationInfo) and a scene built in code one where it has no
    #: lights; ``on`` and ``off`` decide for every scene. A bound
    #: NavigationInfo's ``headlight`` decides for its own scene.
    headlight = field.newField( "headlight", "SFString", 1, 'auto' )
    #: The most lights a frame is shaded by, the headlight among them. The PBR
    #: pass lists the point and spot lights of a scene with more than 8 by cell,
    #: so each surface is shaded by the lights that reach it; at 8 or fewer, and
    #: in a pass that cannot list them, the lights nearest the camera are bound.
    #: Lower is faster in a scene with many lights.
    #: (env: OPENGLCONTEXT_MAXIMUM_LIGHTS)
    maximumLights = field.newField( "maximumLights", "SFInt32", 1,
                                    lambda: int(renderoptions.env_number('OPENGLCONTEXT_MAXIMUM_LIGHTS', MAX_SHADED_LIGHTS, integer=True)) )

    #: HDR bloom post-process (env: OPENGLCONTEXT_BLOOM).
    bloom = field.newField( "bloom", "SFBool", 1,
                            lambda: renderoptions.env_flag('OPENGLCONTEXT_BLOOM', False))
    #: The tone curve: "auto", "none", "aces_narkowicz", "aces_hill",
    #: "aces_hill_exposure_boost" or "khr_pbr_neutral"
    #: (env: OPENGLCONTEXT_TONE_MAPPING). "auto" draws a VRML97 or X3D
    #: document with none, as X_ITE does, and other scenes with
    #: aces_narkowicz. See OpenGLContext.passes.tonemapping.
    toneMapping = field.newField( "toneMapping", "SFString", 1,
                                  tonemapping.default_tone_mapping )
    #: Multiplier on a lit colour before the tone curve; it multiplies a glTF
    #: scene's metered exposure (env: OPENGLCONTEXT_EXPOSURE).
    exposure = field.newField( "exposure", "SFFloat", 1, tonemapping.default_exposure )
    #: Which materials are lit in linear light: "auto", "srgb",
    #: "linear_when_physical_material" or "linear"
    #: (env: OPENGLCONTEXT_COLOR_SPACE). "auto" is
    #: linear_when_physical_material.
    colorSpace = field.newField( "colorSpace", "SFString", 1,
                                 tonemapping.default_color_space )
    #: How surfaces are shaded: "auto", "point", "wireframe", "flat",
    #: "gouraud" or "phong" (env: OPENGLCONTEXT_SHADING). "auto" is gouraud
    #: for a VRML97 or X3D document, as X_ITE draws one, and phong elsewhere.
    #: See OpenGLContext.passes.shading.
    shading = field.newField( "shading", "SFString", 1, shadingmodes.default_shading )
    #: Sides and rings of a Sphere, Cone and Cylinder: "auto", "low", "medium"
    #: or "high", X_ITE's counts (env: OPENGLCONTEXT_PRIMITIVE_QUALITY). "auto"
    #: is medium for a document and the engine's own elsewhere.
    #: See OpenGLContext.passes.quality.
    #: Transparent surfaces drawn by weighted blending, in no order, as X_ITE's
    #: OrderIndependentTransparency (env:
    #: OPENGLCONTEXT_ORDER_INDEPENDENT_TRANSPARENCY). See OpenGLContext.passes.oit.
    orderIndependentTransparency = field.newField(
        "orderIndependentTransparency", "SFBool", 1, _default_oit )
    primitiveQuality = field.newField( "primitiveQuality", "SFString", 1,
                                       quality.default_primitive_quality )
    #: The filters of a texture that names none: "auto", "low", "medium" or
    #: "high" (env: OPENGLCONTEXT_TEXTURE_QUALITY). "auto" is medium for a
    #: document's texture and high elsewhere.
    textureQuality = field.newField( "textureQuality", "SFString", 1,
                                     quality.default_texture_quality )
    #: Image-based lighting: "auto", "full", "analytic" or "off"
    #: (env: OPENGLCONTEXT_IBL). "auto" degrades itself on a software
    #: rasteriser, where the prefilter precompute is too slow.
    ibl = field.newField( "ibl", "SFString", 1,
                          lambda: renderoptions.env_choice(
                              'OPENGLCONTEXT_IBL', renderoptions.CHOICES['ibl'],
                              {'on': 'full', '1': 'full', 'approx': 'analytic',
                               'analytical': 'analytic', 'none': 'off', '0': 'off'}))
    #: Scales the un-shadowed ambient/environment term; below 1.0 lets a
    #: shadow-casting key light read clearly (env: OPENGLCONTEXT_IBL_INTENSITY).
    iblIntensity = field.newField( "iblIntensity", "SFFloat", 1,
                                   lambda: renderoptions.env_number('OPENGLCONTEXT_IBL_INTENSITY', 1.0))
    #: What the built-in studio environment gives a non-metal in a scene that has
    #: lights of its own, as a fraction of the studio's strength; 1.0 lights it at
    #: the studio's own brightness (env: OPENGLCONTEXT_IBL_STUDIO_FILL).
    iblStudioFill = field.newField( "iblStudioFill", "SFFloat", 1,
                                    lambda: renderoptions.env_number('OPENGLCONTEXT_IBL_STUDIO_FILL', 0.15))
    #: Refraction through glass: "auto", "full", "blend" or "off"
    #: (env: OPENGLCONTEXT_TRANSMISSION).
    transmission = field.newField( "transmission", "SFString", 1,
                                   lambda: renderoptions.env_choice(
                                       'OPENGLCONTEXT_TRANSMISSION',
                                       renderoptions.CHOICES['transmission'],
                                       {'on': 'full', '1': 'full', 'fake': 'blend',
                                        'none': 'off', '0': 'off'}))
    #: Mirrors and water reflect the scene around them, each through a view
    #: of its own drawn into the reflection atlas (env:
    #: OPENGLCONTEXT_PLANAR_REFLECTIONS). Off, every reflector reflects the
    #: environment probe. See OpenGLContext.passes.reflection.
    planarReflections = field.newField( "planarReflections", "SFBool", 1,
                                        lambda: renderoptions.env_flag(
                                            'OPENGLCONTEXT_PLANAR_REFLECTIONS', True))
    #: The optional parts the PBR program is compiled with: "auto" (the default), "all",
    #: "none", or a comma-separated list of clearcoat, sheen, transmission,
    #: extension-textures, texture-layers, planar-reflection, zone-probes,
    #: volume-scatter, probe-grid, alpha-test and lightmap (env: OPENGLCONTEXT_SHADER_FEATURES). "auto" draws each
    #: opaque shape with a program holding the parts its material needs and no
    #: others, compiled the first time a shape needs it. "all" is one program with
    #: every part the driver has units for; "none" and a list are one program
    #: with those parts, and a scene that draws one it left out draws without it.
    #: A window-creation setting: it takes effect when the program is compiled,
    #: at the first frame. See OpenGLContext.passes.shaderfeatures.
    shaderFeatures = field.newField( "shaderFeatures", "SFString", 1,
                                     lambda: renderoptions.env_text(
                                         'OPENGLCONTEXT_SHADER_FEATURES', 'auto'))
    #: The most mirror views drawn in one frame. 0 takes the strategy's own:
    #: 16 where one submission reaches several views, 2 where each costs a
    #: draw of the scene (env: OPENGLCONTEXT_REFLECTION_VIEWS).
    reflectionViews = field.newField( "reflectionViews", "SFInt32", 1,
                                      lambda: int(renderoptions.env_number(
                                          'OPENGLCONTEXT_REFLECTION_VIEWS', 0,
                                          integer=True)))
    #: How many reflections deep a chain of mirrors is followed: 1 is a mirror
    #: in view, 2 a mirror seen in it, each drawn from its own camera
    #: (env: OPENGLCONTEXT_REFLECTION_BOUNCES).
    reflectionBounces = field.newField( "reflectionBounces", "SFInt32", 1,
                                        lambda: int(renderoptions.env_number(
                                            'OPENGLCONTEXT_REFLECTION_BOUNCES', 2,
                                            integer=True)))
    #: Of those, the most that also draw the shapes a shared draw refuses --
    #: particles, text -- each of which costs a draw per mirror view
    #: (env: OPENGLCONTEXT_REFLECTION_SEPARATE_VIEWS).
    reflectionSeparateViews = field.newField(
        "reflectionSeparateViews", "SFInt32", 1,
        lambda: int(renderoptions.env_number(
            'OPENGLCONTEXT_REFLECTION_SEPARATE_VIEWS', 4, integer=True)))
    #: The reflection atlas's size as a share of the window's pixels, which
    #: bounds the texels reflections draw in a frame
    #: (env: OPENGLCONTEXT_REFLECTION_ATLAS).
    reflectionAtlas = field.newField( "reflectionAtlas", "SFFloat", 1,
                                      lambda: renderoptions.env_number(
                                          'OPENGLCONTEXT_REFLECTION_ATLAS', 0.5))
    #: A GPU time in milliseconds the reflections aim to stay under, measured
    #: on the GPU; 0 sets no target (env: OPENGLCONTEXT_REFLECTION_MS). Off by
    #: default: what it draws depends on the machine.
    reflectionMilliseconds = field.newField(
        "reflectionMilliseconds", "SFFloat", 1,
        lambda: renderoptions.env_number('OPENGLCONTEXT_REFLECTION_MS', 0.0))
    #: How many faces of a zone's environment probe are drawn in one frame, of
    #: the one zone being captured: 6 captures a zone in a frame, fewer spreads
    #: a capture over frames (env: OPENGLCONTEXT_ZONE_CAPTURE_FACES). See
    #: docs/zones.rst.
    zoneCaptureFaces = field.newField(
        "zoneCaptureFaces", "SFInt32", 1,
        lambda: int(renderoptions.env_number(
            'OPENGLCONTEXT_ZONE_CAPTURE_FACES', 6, integer=True)))
    #: Collapse shapes sharing one geometry into a single instanced draw
    #: (env: OPENGLCONTEXT_INSTANCING).
    instancing = field.newField( "instancing", "SFBool", 1,
                                 lambda: renderoptions.env_flag('OPENGLCONTEXT_INSTANCING', True))
    #: Draw each shape that is one mesh from the record of what it sets and draws, which holds while
    #: nothing it was made from changes (env: OPENGLCONTEXT_SHAPE_RECORDS). See docs/renderpasses.rst.
    shapeRecords = field.newField(
        "shapeRecords", "SFBool", 1,
        lambda: renderoptions.env_flag('OPENGLCONTEXT_SHAPE_RECORDS', True))
    #: Keep the factors of every material in the pages of one uniform buffer, which a draw binds and indexes, in place of a
    #: buffer for each material (env: OPENGLCONTEXT_MATERIAL_POOL). See docs/renderpasses.rst.
    materialPool = field.newField(
        "materialPool", "SFBool", 1,
        lambda: renderoptions.env_flag('OPENGLCONTEXT_MATERIAL_POOL', False))
    #: Keep a streamed world's static meshes in shared buffers and draw runs of them in one call (env:
    #: OPENGLCONTEXT_MESH_POOL). See docs/renderpasses.rst.
    meshPool = field.newField(
        "meshPool", "SFBool", 1,
        lambda: renderoptions.env_flag('OPENGLCONTEXT_MESH_POOL', False))
    #: Draw neighbouring meshes of a pool that the lit program is set up for alike with one multi-draw call, each reading its
    #: matrices from a record (env: OPENGLCONTEXT_DRAW_RUNS). Takes effect with ``meshPool``, for a driver that has
    #: ``gl_DrawID``. See docs/renderpasses.rst.
    drawRuns = field.newField(
        "drawRuns", "SFBool", 1,
        lambda: renderoptions.env_flag('OPENGLCONTEXT_DRAW_RUNS', True))
    #: Leave undrawn the static shapes that put no pixel on screen in the frames before, drawing each again every
    #: ``temporalVisibilityFrames`` frames to see whether it is now seen (env: OPENGLCONTEXT_TEMPORAL_VISIBILITY).
    #: Applies to the graphics APIs that have occlusion queries (desktop OpenGL and OpenGL ES); WebGPU draws every
    #: shape. See docs/renderpasses.rst.
    temporalVisibility = field.newField(
        "temporalVisibility", "SFBool", 1,
        lambda: renderoptions.env_flag('OPENGLCONTEXT_TEMPORAL_VISIBILITY', False))
    #: How many frames a shape that was seen nowhere is left undrawn between the frames it is drawn in again
    #: (env: OPENGLCONTEXT_TEMPORAL_FRAMES).
    temporalVisibilityFrames = field.newField(
        "temporalVisibilityFrames", "SFInt32", 1,
        lambda: int(renderoptions.env_number('OPENGLCONTEXT_TEMPORAL_FRAMES', 6, integer=True)))
    #: Milliseconds of each frame that may go to making GL buffers and textures for what has just arrived; the
    #: shapes left over are drawn in a later frame (env: OPENGLCONTEXT_UPLOAD_MS). 0 has no limit. See
    #: docs/renderpasses.rst.
    uploadMilliseconds = field.newField(
        "uploadMilliseconds", "SFFloat", 1,
        lambda: renderoptions.env_number('OPENGLCONTEXT_UPLOAD_MS', 0.0))
    #: Make a streamed world's GL buffers on a thread of its own, through a context that shares the
    #: window's, so the frame a tile arrives in does not wait for the driver (env:
    #: OPENGLCONTEXT_BACKGROUND_UPLOADS). See docs/loading.rst.
    backgroundUploads = field.newField(
        "backgroundUploads", "SFBool", 1,
        lambda: renderoptions.env_flag('OPENGLCONTEXT_BACKGROUND_UPLOADS', False))
    #: Write the opaque surfaces' depth before lighting them, so a covered
    #: fragment never reaches the lit fragment shader (env:
    #: OPENGLCONTEXT_DEPTH_PREPASS). Off by default on the OpenGL APIs; api='vulkan'
    #: on a device with no ray queries draws it, unless this is set, for a frame
    #: whose screen-space options want the G-buffer. See docs/renderpasses.rst#depth-prepass
    depthPrepass = field.newField( "depthPrepass", "SFBool", 1,
                                   lambda: renderoptions.env_flag('OPENGLCONTEXT_DEPTH_PREPASS', False))
    #: With ``depthPrepass``, write the depth of the alpha-masked surfaces too, by a
    #: program that ends after the alpha test, so a covered leaf or card never runs
    #: the lit fragment shader (env: OPENGLCONTEXT_DEPTH_PREPASS_CUTOUTS). On by default
    #: where ``depthPrepass`` is on. See docs/renderpasses.rst#depth-prepass
    depthPrepassCutouts = field.newField( "depthPrepassCutouts", "SFBool", 1,
                                          lambda: renderoptions.env_flag('OPENGLCONTEXT_DEPTH_PREPASS_CUTOUTS', True))
    #: Choose among no pre-pass, the opaque pre-pass and the opaque and cutout pre-pass by drawing the frame
    #: with each in turn and keeping the one that costs least on this machine, trying them again every
    #: few hundred frames (env: OPENGLCONTEXT_DEPTH_PREPASS_AUTO). Where on, it takes the place of
    #: ``depthPrepass`` and ``depthPrepassCutouts``. Off by default. See docs/renderpasses.rst#depth-prepass-auto
    depthPrepassAuto = field.newField( "depthPrepassAuto", "SFBool", 1,
                                       lambda: renderoptions.env_flag('OPENGLCONTEXT_DEPTH_PREPASS_AUTO', False))
    #: Copy the opaque depth the volumes and the order-independent transparency read by a depth blit
    #: into a texture of the depth's own format, in place of ``glCopyTexSubImage2D``
    #: (env: OPENGLCONTEXT_OPAQUE_DEPTH_BLIT). A depth whose format no texture has is copied.
    opaqueDepthBlit = field.newField( "opaqueDepthBlit", "SFBool", 1,
                                      lambda: renderoptions.env_flag('OPENGLCONTEXT_OPAQUE_DEPTH_BLIT', True))
    #: Skin a rigged figure in the vertex shader rather than on the CPU
    #: (env: OPENGLCONTEXT_GPU_SKINNING). Off puts the deform back on the CPU,
    #: which is the reference the shader path is measured against.
    gpuSkinning = field.newField( "gpuSkinning", "SFBool", 1,
                                  lambda: renderoptions.env_flag('OPENGLCONTEXT_GPU_SKINNING', True))
    #: Distance level-of-detail for procedurally tessellated geometry --
    #: teapots, quadrics, NURBS (env: OPENGLCONTEXT_LOD).
    tessellationLOD = field.newField( "tessellationLOD", "SFBool", 1,
                                      lambda: renderoptions.env_flag('OPENGLCONTEXT_LOD', True))
    #: How several views on one window are drawn: "auto", "vertex",
    #: "geometry" or "sequential" (env: OPENGLCONTEXT_MULTIVIEW). "auto" takes
    #: the fastest the driver offers; naming one pins it, for comparing them.
    #: See OpenGLContext.multiview.strategy.
    multiview = field.newField( "multiview", "SFString", 1,
                                lambda: renderoptions.env_choice(
                                    'OPENGLCONTEXT_MULTIVIEW',
                                    renderoptions.CHOICES['multiview'],
                                    renderoptions.SYNONYMS['multiview']))
    #: Temporal anti-aliasing: "off", "taa" (a resolve at the rendered size) or "taau" (a resolve
    #: that also upsamples from ``renderScale``) (env: OPENGLCONTEXT_TAA). See
    #: docs/lighting-pipeline.rst.
    temporalAA = field.newField( "temporalAA", "SFString", 1,
                                 lambda: renderoptions.option_default('temporalAA'))
    #: The fraction of the window's width and height the scene is rendered at before a "taau" resolve
    #: brings it to the window's size, from 0.25 to 1.0 (env: OPENGLCONTEXT_RENDER_SCALE). 0.667,
    #: 0.588 and 0.5 are the quality, balanced and performance presets; 0.35 and 0.25 are the steps below them that
    #: a frame time that cannot be held at 0.5 moves to.
    renderScale = field.newField( "renderScale", "SFFloat", 1,
                                  lambda: renderoptions.option_default('renderScale'))
    #: Move ``renderScale`` among its presets by the GPU's frame time, so a ``taau`` frame is drawn as large
    #: as the frame budget allows; ``renderScale`` is then the largest scale it uses (env:
    #: OPENGLCONTEXT_DYNAMIC_RESOLUTION). Where it is not assigned and ``qualityLadder`` runs, the scale is the ladder's last step.
    #: See docs/lighting-pipeline.rst.
    dynamicResolution = field.newField( "dynamicResolution", _UnstoredBool, 1,
                                        lambda: renderoptions.option_default('dynamicResolution'))
    #: Draw at full quality while the GPU holds the frame time, and give way a step at a time while it does not: first
    #: sampleLightsShare 2, sampleLightsNearest, rayTracedReflectionShare 2, rayTracedOcclusionShare 2 and volumetricFogHaloLights 4, then litShadingRate 2x1 as well, then
    #: emissiveMergeDistance in a frame with glowing shapes' lights and no traced shadows, on
    #: api='vulkan' (env: OPENGLCONTEXT_QUALITY_LADDER). A setting the application assigns or the shell names is left as
    #: it is, and a run whose frames are read back is drawn at full quality. See docs/vulkan.rst#vulkan-quality-ladder.
    qualityLadder = field.newField( "qualityLadder", "SFBool", 1,
                                    lambda: renderoptions.option_default('qualityLadder'))
    #: The milliseconds of GPU time a frame is to take while ``qualityLadder`` runs: the ladder gives way a step at a time while a frame takes
    #: longer, and ``dynamicResolution`` aims at the same time (env: OPENGLCONTEXT_QUALITY_TARGET_MS). Where it is not assigned and the
    #: shell names none, the target is 15. See docs/vulkan.rst#vulkan-quality-ladder.
    qualityTarget = field.newField( "qualityTarget", "SFFloat", 1,
                                    lambda: renderoptions.option_default('qualityTarget'))
    #: The share of the detail a level of detail node is drawn with: 1 chooses each level of a ``ScreenCoverageLOD`` by the screen coverage
    #: the frame gives it, and a smaller share chooses by that share of the coverage, so a node switches to its coarser levels sooner
    #: (0.5 at twice the distance). The nodes chosen by distance (``LOD``) are not affected (env: OPENGLCONTEXT_LEVEL_DETAIL, 0.05 to 1).
    #: See docs/lod.rst.
    levelDetail = field.newField( "levelDetail", _UnstoredFloat, 1,
                                  lambda: renderoptions.option_default('levelDetail'))
    #: The pixels one run of the lit surfaces' fragment shader covers: "1x1" every pixel, "2x1" a pair side by side or
    #: "2x2" four, with depth and edges still at every pixel. It acts on the opaque surfaces of a frame that traces its
    #: shadows, on a Vulkan device with pipeline fragment shading rates (env: OPENGLCONTEXT_LIT_SHADING_RATE).
    #: See docs/vulkan.rst#vulkan-shading-rate.
    litShadingRate = field.newField( "litShadingRate", _UnstoredString, 1,
                                     lambda: renderoptions.option_default('litShadingRate'))
    #: Where the diffuse light of the lit surfaces is worked out (env: OPENGLCONTEXT_VERTEX_LIGHTING): ``off`` at each pixel,
    #: ``cutouts`` at the vertices for the alpha-masked surfaces whose material says ``auto`` (foliage cards, fences), ``all``
    #: for every surface the class can light, and the interpolation of the vertices' light is what the surface has. Off by default.
    #: A material's ``lighting`` outranks it. See docs/renderpasses.rst#vertex-lit
    vertexLighting = field.newField( "vertexLighting", _UnstoredString, 1,
                                     lambda: renderoptions.option_default('vertexLighting'))
    #: When the lit programs read a light's shadow map (env: OPENGLCONTEXT_SHADOW_READS): ``lazy`` where the light reaches the fragment,
    #: ``eager`` for every slot before the light walk, ``auto`` by the driver (eager on NVIDIA and Intel). The frame is the same.
    #: See docs/renderpasses.rst#shadow-reads
    shadowReads = field.newField( "shadowReads", _UnstoredString, 1,
                                  lambda: renderoptions.option_default('shadowReads'))
    #: Added to the mip bias a resolve from a lower resolution applies to material textures,
    #: log2(renderScale); negative sharpens (env: OPENGLCONTEXT_TEXTURE_LOD_BIAS).
    textureLodBias = field.newField( "textureLodBias", "SFFloat", 1,
                                     lambda: renderoptions.option_default('textureLodBias'))
    #: Ambient occlusion computed from the frame's depth and normals: "off" or "gtao" (env:
    #: OPENGLCONTEXT_AO). It darkens indirect light only.
    ambientOcclusion = field.newField( "ambientOcclusion", "SFString", 1,
                                       lambda: renderoptions.option_default('ambientOcclusion'))
    #: The distance in metres within which a surface occludes another for ambient occlusion
    #: (env: OPENGLCONTEXT_AO_RADIUS).
    ambientOcclusionRadius = field.newField( "ambientOcclusionRadius", "SFFloat", 1,
                                             lambda: renderoptions.option_default('ambientOcclusionRadius'))
    #: Diffuse bounce light gathered from what is on screen, in place of part of the environment's (env:
    #: OPENGLCONTEXT_SSGI). See docs/lighting-pipeline.rst.
    screenSpaceGI = field.newField( "screenSpaceGI", "SFBool", 1,
                                    lambda: renderoptions.option_default('screenSpaceGI'))
    #: Diffuse global illumination traced by ray query, in the raster pass, on a device with ray queries
    #: (api='vulkan'): rays from each surface gather the light of what is on screen and of what is out of
    #: view, in place of the environment's diffuse light, screenSpaceGI and the diffuse part of ambient
    #: occlusion (env: OPENGLCONTEXT_RAY_GI). See docs/lighting-pipeline.rst.
    rayTracedGI = field.newField( "rayTracedGI", "SFBool", 1,
                                  lambda: renderoptions.option_default('rayTracedGI'))
    #: How far in metres a ray of rayTracedGI looks for a surface; one that finds none brings the
    #: environment's light (env: OPENGLCONTEXT_RAY_GI_RANGE).
    rayTracedGIRange = field.newField( "rayTracedGIRange", "SFFloat", 1,
                                       lambda: renderoptions.option_default('rayTracedGIRange'))
    #: Rays a traced pixel sends each frame, from 1 to 16. A traced pixel stands for 2 x 2 pixels of the frame, so 1 is
    #: a ray for a quarter of them (env: OPENGLCONTEXT_RAY_GI_RAYS).
    rayTracedGIRays = field.newField( "rayTracedGIRays", "SFInt32", 1,
                                      lambda: int(renderoptions.option_default('rayTracedGIRays')))
    #: Multiplies the light rayTracedGI gathers, 1 being the light as it arrives (env: OPENGLCONTEXT_RAY_GI_INTENSITY).
    rayTracedGIIntensity = field.newField( "rayTracedGIIntensity", "SFFloat", 1,
                                           lambda: renderoptions.option_default('rayTracedGIIntensity'))
    #: The side in metres of a cell of the irradiance cache of rayTracedGI, a grid of 32 x 16 x 32 cells about the camera
    #: (env: OPENGLCONTEXT_RAY_GI_CELL).
    rayTracedGICell = field.newField( "rayTracedGICell", "SFFloat", 1,
                                      lambda: renderoptions.option_default('rayTracedGICell'))
    #: The distance in metres from the eye beyond which a pixel takes the light of rayTracedGI's irradiance cache where it is and sends no
    #: ray, 0 for rays at every distance (env: OPENGLCONTEXT_RAY_GI_FAR).
    rayTracedGIFar = field.newField( "rayTracedGIFar", "SFFloat", 1,
                                     lambda: renderoptions.option_default('rayTracedGIFar'))
    #: Path length of rayTracedGI's reference trace, 0 for the traced bounce light as it is drawn: from 1 to 16 each ray of a pixel
    #: follows that many surface hits, lit by the frame's lights and the surfaces' emission, with no cache and no frame before,
    #: which is what the bounce light is measured against (env: OPENGLCONTEXT_RAY_GI_REFERENCE).
    rayTracedGIReference = field.newField( "rayTracedGIReference", "SFInt32", 1,
                                           lambda: int(renderoptions.option_default('rayTracedGIReference')))
    #: Reflections traced in the depth buffer, falling back to probes where the trace finds nothing
    #: (env: OPENGLCONTEXT_SSR).
    screenSpaceReflections = field.newField( "screenSpaceReflections", "SFBool", 1,
                                             lambda: renderoptions.option_default('screenSpaceReflections'))
    #: Surfaces rougher than this take no screen-space reflection, from 0 to 1 (env:
    #: OPENGLCONTEXT_SSR_MAX_ROUGHNESS).
    ssrMaxRoughness = field.newField( "ssrMaxRoughness", "SFFloat", 1,
                                      lambda: renderoptions.option_default('ssrMaxRoughness'))
    #: Light what moves from the scene's LightProbeGrid, where it has one (env:
    #: OPENGLCONTEXT_PROBE_GRID). Off draws the environment's own diffuse light. See docs/probegrid.rst.
    probeGrid = field.newField( "probeGrid", "SFBool", 1,
                                lambda: renderoptions.option_default('probeGrid'))
    #: Light a scene that has no LightProbeGrid of its own from one the pass lays over the scene's box and
    #: captures a few probes a frame, so glowing surfaces and the bounces between surfaces light it (env:
    #: OPENGLCONTEXT_SCENE_PROBE_GRID). Read where ``probeGrid`` is on. See docs/probegrid.rst.
    sceneProbeGrid = field.newField( "sceneProbeGrid", "SFBool", 1,
                                     lambda: renderoptions.option_default('sceneProbeGrid'))
    #: Draws one input or term of the PBR lighting in place of the lit colour, to see what shades a surface:
    #: "off", or one of ``renderoptions.DEBUG_VIEWS`` (env: OPENGLCONTEXT_DEBUG_VIEW). See docs/lighting-pipeline.rst.
    debugView = field.newField( "debugView", "SFString", 1,
                                lambda: renderoptions.option_default('debugView'))
    #: Wait for the display's refresh before presenting a frame. Off uncaps the
    #: frame rate and lets a benchmark measure it (env: OPENGLCONTEXT_NO_VSYNC).
    vsync = field.newField( "vsync", "SFBool", 1,
                            lambda: not renderoptions.env_flag('OPENGLCONTEXT_NO_VSYNC', False))
    #: Sound, as the player controls it: whether it plays, how loud, and how
    #: many voices.  A sub-node rather than loose fields because sound has more
    #: than one knob and they belong together -- the same reasoning as
    #: ``movementModes``.  See :mod:`OpenGLContext.audio.settings`.
    audio = field.newField( "audio", "SFNode", 1, audiosettings.AudioSettings )
    #: The world a context simulates and how it steps it: whether it runs,
    #: where, the step, gravity and which scenery collides. A sub-node for the
    #: same reason as ``audio``. See :mod:`OpenGLContext.physics.settings`.
    physics = field.newField( "physics", "SFNode", 1, physicssettings.PhysicsDefinition )

    #: How large the overlay interface is drawn, on top of the size the window's
    #: height already asks for: 1 leaves it alone, 2 doubles it.  A player with
    #: a 4K display already gets a larger interface without touching this; this
    #: is for eyesight and viewing distance rather than for resolution
    #: (env: OPENGLCONTEXT_UI_SCALE).  See :mod:`OpenGLContext.ui.metrics`.
    uiScale = field.newField( "uiScale", "SFFloat", 1,
                              lambda: renderoptions.env_number('OPENGLCONTEXT_UI_SCALE', 1.0))

    #: Fields that are *published* rather than chosen, and so are never carried
    #: in a settings dialog's draft; the navigation's own ``current`` is one,
    #: declared on :class:`~OpenGLContext.move.navigationdefinition.Navigation`.
    #: See :mod:`OpenGLContext.ui.session`.
    TRANSIENT_FIELDS: ClassVar[tuple[str, ...]] = ()

    # -- movementModes and movementMode: navigation's parts under the names
    # -- they are also read by, forwarding to it for one release

    @property
    def movementModes( self ) -> list[Any]:
        """The declared modes that move a body: ``navigation.movingModes()``"""
        _deprecated( 'movementModes' )
        navigation = self.navigation
        return navigation.movingModes() if navigation else []

    @movementModes.setter
    def movementModes( self, modes: Any ) -> None:
        """Declare these modes, keeping the classic navigation where it was"""
        _deprecated( 'movementModes' )
        from OpenGLContext.move.navigationdefinition import Navigation
        navigation = self.navigation
        if not navigation:
            self.navigation = Navigation( modes=list( modes or () ) )
            return
        navigation.setMovingModes( modes or () )

    @property
    def movementMode( self ) -> Any:
        """The mode in force: ``navigation.current``"""
        _deprecated( 'movementMode' )
        navigation = self.navigation
        return navigation.current if navigation else None

    @movementMode.setter
    def movementMode( self, mode: Any ) -> None:
        _deprecated( 'movementMode' )
        if self.navigation:
            self.navigation.current = mode

    #: How a generated settings page presents these fields: what to call each
    #: one, and what range or set of values it accepts.  Declared beside the
    #: fields so a new setting appears on the screen with no UI work.
    #:
    #: Every name here appears in one of the section lists below, and a test
    #: holds them to it -- a hint for a field no section shows is presentation
    #: for a control nobody can reach.  ``profile`` and ``title`` are settled
    #: when the window is made and cannot be changed for a running one, so
    #: neither is offered.
    #: See :mod:`OpenGLContext.ui.generate`.
    UI_HINTS: ClassVar[dict[str, dict[str, Any]]] = {
        'shadows': {'label': 'Shadows'},
        'shadowsSoft': {'label': 'Soft shadows'},
        'shadowCascades': {'label': 'Shadow cascades', 'minimum': 0,
                           'maximum': 4, 'step': 1},
        'shadowDistance': {'label': 'Shadow distance', 'minimum': 0.0,
                           'maximum': 1000.0, 'step': 10.0},
        'shadowFarInterval': {'label': 'Far shadow interval', 'minimum': 1,
                              'maximum': 4, 'step': 1},
        'layeredCubeShadows': {'label': 'Point shadows in one pass'},
        'shadowSourceReads': {'label': 'Area light shadow reads', 'minimum': 4,
                              'maximum': 32, 'step': 4},
        'maximumLights': {'label': 'Lights', 'minimum': 0, 'maximum': MAX_SHADED_LIGHTS,
                          'step': 4},
        'bloom': {'label': 'Bloom'},
        'toneMapping': {'label': 'Tone mapping',
                        'options': tonemapping.TONE_MAPPING_CHOICES,
                        'optionLabels': tonemapping.TONE_MAPPING_LABELS},
        'exposure': {'label': 'Exposure', 'minimum': 0.0, 'maximum': 4.0,
                     'step': 0.05},
        'colorSpace': {'label': 'Lit in linear light',
                       'options': tonemapping.COLOR_SPACE_CHOICES,
                       'optionLabels': tonemapping.COLOR_SPACE_LABELS},
        'shading': {'label': 'Shading',
                    'options': shadingmodes.CHOICES,
                    'optionLabels': shadingmodes.LABELS},
        'orderIndependentTransparency': {'label': 'Order-independent transparency'},
        'primitiveQuality': {'label': 'Primitive detail',
                             'options': quality.CHOICES,
                             'optionLabels': quality.LABELS},
        'textureQuality': {'label': 'Texture filtering',
                           'options': quality.CHOICES,
                           'optionLabels': quality.LABELS},
        'ibl': {'label': 'Environment lighting',
                'options': renderoptions.CHOICES['ibl'],
                'optionLabels': renderoptions.LABELS['ibl']},
        'iblIntensity': {'label': 'Environment intensity', 'minimum': 0.0,
                         'maximum': 2.0, 'step': 0.05},
        'iblStudioFill': {'label': 'Studio fill under lights', 'minimum': 0.0,
                          'maximum': 1.0, 'step': 0.05},
        'zoneCaptureFaces': {'label': 'Zone capture faces per frame', 'minimum': 1,
                             'maximum': 6, 'step': 1},
        'transmission': {'label': 'Glass refraction',
                         'options': renderoptions.CHOICES['transmission'],
                         'optionLabels': renderoptions.LABELS['transmission']},
        'renderer': {'label': 'Render Engine',
                     'options': renderoptions.CHOICES['renderer'],
                     'optionLabels':renderoptions.LABELS['renderer']},
        'lighting': {'label': 'Lighting rules',
                     'options': renderoptions.CHOICES['lighting'],
                     'optionLabels': renderoptions.LABELS['lighting']},
        'planarReflections': {'label': 'Reflections'},
        'reflectionViews': {'label': 'Reflections per frame', 'minimum': 0,
                            'maximum': 16, 'step': 1},
        'reflectionBounces': {'label': 'Mirrors seen in mirrors', 'minimum': 1,
                              'maximum': 3, 'step': 1},
        'instancing': {'label': 'Instanced batching'},
        'depthPrepass': {'label': 'Depth pre-pass'},
        'depthPrepassCutouts': {'label': 'Depth pre-pass of cutouts'},
        'depthPrepassAuto': {'label': 'Choose the depth pre-pass by timing'},
        'opaqueDepthBlit': {'label': 'Blit the opaque depth'},
        'temporalAA': {'label': 'Temporal anti-aliasing',
                       'options': renderoptions.CHOICES['temporalAA'],
                       'optionLabels': renderoptions.LABELS['temporalAA']},
        'renderScale': {'label': 'Render scale', 'minimum': 0.25, 'maximum': 1.0, 'step': 0.05},
        'dynamicResolution': {'label': 'Render scale follows the frame time'},
        'qualityLadder': {'label': 'Quality follows the frame time'},
        'shadowReads': {'label': 'Shadow map reads',
                        'options': renderoptions.CHOICES['shadowReads'],
                        'optionLabels': renderoptions.LABELS['shadowReads']},
        'vertexLighting': {'label': 'Diffuse light at the vertices',
                           'options': renderoptions.CHOICES['vertexLighting'],
                           'optionLabels': renderoptions.LABELS['vertexLighting']},
        'litShadingRate': {'label': 'Shading rate',
                           'options': renderoptions.CHOICES['litShadingRate'],
                           'optionLabels': renderoptions.LABELS['litShadingRate']},
        'textureLodBias': {'label': 'Texture sharpening', 'minimum': -2.0, 'maximum': 1.0, 'step': 0.25},
        'ambientOcclusion': {'label': 'Ambient occlusion',
                             'options': renderoptions.CHOICES['ambientOcclusion'],
                             'optionLabels': renderoptions.LABELS['ambientOcclusion']},
        'ambientOcclusionRadius': {'label': 'Occlusion radius', 'minimum': 0.05, 'maximum': 5.0, 'step': 0.05},
        'screenSpaceGI': {'label': 'Screen-space bounce light'},
        'rayTracedGI': {'label': 'Traced global illumination'},
        'rayTracedGIRange': {'label': 'Traced bounce light range', 'minimum': 1.0, 'maximum': 200.0, 'step': 1.0, 'suffix': ' m'},
        'rayTracedGIRays': {'label': 'Traced bounce rays', 'minimum': 1, 'maximum': 16, 'step': 1},
        'rayTracedGIIntensity': {'label': 'Traced bounce intensity', 'minimum': 0.0, 'maximum': 4.0, 'step': 0.05},
        'rayTracedGICell': {'label': 'Traced bounce cache cell', 'minimum': 0.25, 'maximum': 16.0, 'step': 0.25, 'suffix': ' m'},
        'rayTracedGIFar': {'label': 'Traced bounce cache distance', 'minimum': 0.0, 'maximum': 100.0, 'step': 1.0, 'suffix': ' m'},
        'screenSpaceReflections': {'label': 'Screen-space reflections'},
        'qualityTarget': {'label': 'Quality target (ms of GPU time)', 'minimum': 1.0, 'maximum': 100.0, 'step': 0.5},
        'levelDetail': {'label': 'Level of detail', 'minimum': 0.05, 'maximum': 1.0, 'step': 0.05},
        'ssrMaxRoughness': {'label': 'Reflection roughness limit', 'minimum': 0.0, 'maximum': 1.0, 'step': 0.05},
        'probeGrid': {'label': 'Light-probe grid'},
        'sceneProbeGrid': {'label': 'Probe grid over the scene'},
        'volumetricFog': {'label': 'Volumetric fog'},
        'volumetricFogRange': {'label': 'Fog grid range (m)', 'minimum': 10.0, 'maximum': 1000.0, 'step': 10.0},
        'volumetricFogDensity': {'label': 'Fog density scale', 'minimum': 0.0, 'maximum': 10.0, 'step': 0.1},
        'volumetricFogHaloLights': {'label': 'Sharp fog halos', 'minimum': 0, 'maximum': 8, 'step': 1},
        'debugView': {'label': 'Debug view',
                      'options': renderoptions.CHOICES['debugView'],
                      'optionLabels': renderoptions.LABELS['debugView']},
        'meshPool': {'label': 'Pooled static meshes'},
        'temporalVisibility': {'label': 'Skip shapes seen nowhere'},
        'temporalVisibilityFrames': {'label': 'Frames a hidden shape is skipped', 'minimum': 2, 'maximum': 16, 'step': 1},
        'shapeRecords': {'label': 'Draw shapes from records'},
        'drawRuns': {'label': 'Draw neighbouring pooled meshes in one call'},
        'materialPool': {'label': 'Pool material blocks'},
        'uploadMilliseconds': {'label': 'Upload time per frame', 'minimum': 0.0, 'maximum': 33.0, 'step': 1.0, 'suffix': ' ms'},
        'backgroundUploads': {'label': 'Uploads on a thread of their own'},
        'gpuSkinning': {'label': 'Skinning on the GPU'},
        'tessellationLOD': {'label': 'Distance detail'},
        'vsync': {'label': 'Wait for refresh (vsync)'},
        'uiScale': {'label': 'Interface size', 'minimum': 0.75, 'maximum': 2.0,
                    'step': 0.25, 'suffix': 'x'},
        'fullscreen': {'label': 'Full screen'},
        'multisampleSamples': {'label': 'Anti-aliasing samples', 'minimum': -1,
                               'maximum': 16, 'step': 1},
        'pickEnabled': {'label': 'Mouse picking'},
        'pickAsync': {'label': 'Non-blocking picking'},
        'debugBBox': {'label': 'Show bounding boxes'},
        'debugSelection': {'label': 'Show the selection buffer'},
        'debug': {'label': 'Debug output'},
        'multiview': {'label': 'Multi-view drawing',
                      'options': renderoptions.CHOICES['multiview'],
                      'optionLabels': renderoptions.LABELS['multiview']},
    }

    #: Fields a settings screen shows under "Rendering", in the order they
    #: should read: the expensive things first, the diagnostics last.
    RENDERING_FIELDS = (
        'shadows', 'shadowsSoft', 'shadowCascades', 'shadowDistance', 'shadowFarInterval', 'layeredCubeShadows',
        'shadowSourceReads', 'maximumLights',
        'bloom', 'toneMapping', 'exposure', 'colorSpace', 'shading',
        'orderIndependentTransparency', 'primitiveQuality', 'textureQuality', 'ibl', 'iblIntensity', 'iblStudioFill', 'transmission', 'planarReflections',
        'reflectionViews', 'reflectionBounces', 'zoneCaptureFaces', 'instancing',
        'depthPrepass', 'depthPrepassCutouts', 'depthPrepassAuto', 'opaqueDepthBlit', 'temporalAA', 'renderScale', 'dynamicResolution', 'qualityLadder', 'qualityTarget', 'levelDetail', 'litShadingRate', 'vertexLighting', 'shadowReads', 'textureLodBias', 'ambientOcclusion', 'ambientOcclusionRadius', 'screenSpaceGI', 'rayTracedGI', 'rayTracedGIRange', 'rayTracedGIRays', 'rayTracedGIIntensity', 'rayTracedGICell', 'rayTracedGIFar', 'rayTracedGIReference', 'screenSpaceReflections', 'ssrMaxRoughness', 'probeGrid', 'sceneProbeGrid', 'volumetricFog', 'volumetricFogRange', 'volumetricFogDensity', 'volumetricFogHaloLights', 'debugView', 'meshPool', 'shapeRecords', 'drawRuns', 'materialPool', 'temporalVisibility', 'temporalVisibilityFrames', 'uploadMilliseconds', 'backgroundUploads', 'gpuSkinning', 'tessellationLOD', 'multisampleSamples', 'vsync',
        'renderer', 'lighting',
    )
    #: Fields a settings screen shows under "Interface": how the overlay itself
    #: is drawn and how much of the display the window takes, as opposed to what
    #: is in the world.
    INTERFACE_FIELDS = (
        'uiScale', 'fullscreen',
    )
    #: Fields of the ``audio`` sub-node a settings screen shows under "Sound".
    #: Its own section rather than a corner of "Rendering": a player looking for
    #: the volume looks for a heading that says sound.
    AUDIO_FIELDS = audiosettings.AudioSettings.FIELDS
    #: Fields a settings screen shows under "Diagnostics".
    DIAGNOSTIC_FIELDS = (
        'pickEnabled', 'pickAsync', 'debugBBox', 'debugSelection', 'debug',
        'multiview',
    )

    def __init__( self, **named: Any ) -> None:
        forwarded = {name: named.pop( name ) for name in
                     ('movementModes', 'movementMode') if name in named}
        for name, value in named.items():
            if name in SETTINGS_NODES:
                named[name] = settings_node( name, value )
        # Zero-argument super, so an instance of this class still finds its own
        # base after the module has been reloaded: the two-argument form looks
        # the class up as a module global, which a reload has rebound to a
        # different class object by then.
        super().__init__( **named )
        for name, value in forwarded.items():
            setattr( self, name, value )
        if 'profile' in named and 'version' not in named:
            # ``version``'s default is chosen from the profile, and a field
            # default cannot see the node it belongs to -- so left unset it
            # reads the profile the *environment* names.  A definition that
            # states its profile settles its version from that one instead,
            # since a backend turns ``version >= 3`` into a context hint and
            # would otherwise open a 3.3 window for a compatibility request.
            self.version = version_for_profile( self.profile )

    @classmethod
    def fromConfig( cls, cfg: Any, section: str = 'contextdefinition' ) -> 'ContextDefinition':
        """Generate a ContextDefinition from a ConfigParser instance"""
        from vrml import protofunctions
        from OpenGLContext.move.navigationdefinition import navigationFromNames
        instance = cls()
        for definition in protofunctions.getFields( cls ):
            if cfg.has_option( section, definition.name ):
                value = cfg.get( section, definition.name )
                if definition.name == 'navigation':
                    # Mode names, comma-separated: ``navigation = fps, fly``.
                    instance.navigation = navigationFromNames( value )
                    continue
                setattr( instance, definition.name, value )
        return instance

