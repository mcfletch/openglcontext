"""Definition of a Context's visual parameters"""
import warnings
from typing import Any, ClassVar

from vrml import node, field

from OpenGLContext import renderoptions, rendersettings
from OpenGLContext.audio import settings as audiosettings
from OpenGLContext.render import api as render_api
from OpenGLContext.physics import settings as physicssettings
from OpenGLContext.passes import quality as qualitymodes, shading as shadingmodes, tonemapping
from OpenGLContext.passes.lightchoice import MAX_SHADED_LIGHTS
from OpenGLContext.rendersettings import UnstoredString, option_field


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


def _deprecated(name: str) -> None:
    warnings.warn(
        'ContextDefinition.%s is ContextDefinition.navigation: use '
        'navigation.%s' % (name, 'current' if name == 'movementMode' else 'modes'),
        DeprecationWarning, stacklevel=3)


#: The fields of a definition that hold a settings node, which the
#: constructor also takes as a mapping of that node's fields.
SETTINGS_NODES = ('physics', 'audio', 'navigation', *rendersettings.GROUPS)


def settings_node(name: str, value: Any) -> Any:
    """The node a definition's ``name`` settings field holds for ``value``.

    A mapping is the fields of a new node: ``physics={'tickHz': 240.0}``.
    ``True`` or ``False`` is the ``enabled`` field of a new
    :class:`~OpenGLContext.physics.settings.PhysicsDefinition` or
    :class:`~OpenGLContext.audio.settings.AudioSettings`. A rendering group
    (:data:`~OpenGLContext.rendersettings.GROUPS`) and a
    :class:`~OpenGLContext.move.navigationdefinition.Navigation` has no
    ``enabled`` field, so ``navigation`` refuses a bool with ValueError;
    ``navigation=None`` is the definition with no navigation. Anything else
    is returned unchanged, for the field to take or refuse.
    """
    from OpenGLContext.move import navigationdefinition
    cls = {
        **rendersettings.GROUPS,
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
        if name in rendersettings.GROUPS:
            raise ValueError('%s=%r: %s takes a settings node or a mapping of its fields' % (name, value, name))
        return cls(enabled=value)
    return value


class ContextDefinition( node.Node ):
    """Node which defines required parameters for creating a visual context

    The rendering options are the fields :data:`~OpenGLContext.renderoptions.OPTIONS`
    lists, on the definition and on the settings nodes it holds
    (:mod:`OpenGLContext.rendersettings`): their variables, types and defaults are
    stated there.

    Values of -1 generally indicate "choose the default", while
    values > -1 will explicitly request the value be set.

    The profile and version fields control OpenGL context creation:

    profile -- "core" or "compatibility"
        - "core": Use OpenGL 3.3+ core profile with shader-based rendering (default)
        - "compatibility": Use legacy fixed-function pipeline

        Can be overridden by OPENGLCONTEXT_PROFILE environment variable.

    version -- (major, minor) OpenGL version tuple
        - (0, 0): Let the driver choose (what a compatibility context gets)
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
    fullscreen = option_field('fullscreen')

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
    multisampleSamples = option_field('multisampleSamples')
    stereo = field.newField( "stereo", "SFInt32", 1, -1)

    debugBBox = field.newField( "debugBBox", "SFBool", 1, False )
    debugSelection = field.newField( "debugSelection", "SFBool", 1, False )
    debug = field.newField( 'debug', 'SFBool', 1, False )

    # Colour-based scenegraph picking. When false the selection render, MRT
    # object-id buffer and its readback are all skipped (env: OPENGLCONTEXT_PICKING).
    pickEnabled = option_field('pickEnabled')

    # 'pbr', the core-profile renderer; 'vrml97' is accepted and draws with it
    # (env: OPENGLCONTEXT_RENDERER).
    renderer = option_field('renderer')

    # Which rules light a scene: X3D's, the engine's, or 'auto' -- a scene read
    # from a VRML97 or X3D document by X3D's (env: OPENGLCONTEXT_LIGHTING).
    # See OpenGLContext.lighting.
    lighting = option_field('lighting')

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
    api = field.newField( "api", UnstoredString, 1, _get_default_api )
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
    #: Draw the scene's ``Weather`` node (api='vulkan' and api='webgpu'): wet
    #: surfaces and puddles, which the traced reflections share, and falling
    #: rain lit by the scene's lights.  A scene with no Weather draws as
    #: without the option.
    #: env: OPENGLCONTEXT_WEATHER
    weather = option_field('weather')
    #: Shadow maps (env: OPENGLCONTEXT_SHADOWS). The single most expensive
    #: feature, and the first thing to turn off on a weak GPU.
    shadows = option_field('shadows')
    #: PCSS contact-hardening shadows: softer and dearer than the default
    #: filter (env: OPENGLCONTEXT_SHADOWS_SOFT).
    shadowsSoft = option_field('shadowsSoft')
    #: Cascades rendered for a directional light: more is crisper at distance.
    #: 0 lets the pass choose from VRAM and frame rate; a fixed value makes
    #: shadow output reproducible (env: OPENGLCONTEXT_SHADOW_CASCADES).
    shadowCascades = option_field('shadowCascades')
    #: How far from the camera, in scene units, a directional light's shadows are made.
    #: The cascades are fitted to that distance and the shadows fade out over its last
    #: fifth, so a caster entering the set drawn that far away arrives without a
    #: shadow popping in. 0 fits them to the farthest caster
    #: (env: OPENGLCONTEXT_SHADOW_DISTANCE).
    shadowDistance = option_field('shadowDistance')
    #: Frames between draws of each cascade beyond the nearest. 1 draws every cascade every
    #: frame. Above 1, those cascades are fitted with room to spare, drawn in turn, and used
    #: again while the slice of the view each serves stays inside it, which saves their depth
    #: draws at the cost of a shadow that lags the camera by a frame or two at distance
    #: (env: OPENGLCONTEXT_SHADOW_FAR_INTERVAL).
    shadowFarInterval = option_field('shadowFarInterval')
    #: The headlight, a white directional light along the view, where the scene
    #: binds no NavigationInfo: ``auto`` gives a VRML97 or X3D document one (X3D's
    #: default NavigationInfo) and a scene built in code one where it has no
    #: lights; ``on`` and ``off`` decide for every scene. A bound
    #: NavigationInfo's ``headlight`` decides for its own scene.
    headlight = option_field('headlight')
    #: The most lights a frame is shaded by, the headlight among them. The PBR
    #: pass lists the point and spot lights of a scene with more than 8 by cell,
    #: so each surface is shaded by the lights that reach it; at 8 or fewer, and
    #: in a pass that cannot list them, the lights nearest the camera are bound.
    #: Lower is faster in a scene with many lights.
    #: (env: OPENGLCONTEXT_MAXIMUM_LIGHTS)
    maximumLights = option_field('maximumLights')

    #: HDR bloom post-process (env: OPENGLCONTEXT_BLOOM).
    bloom = option_field('bloom')
    #: The tone curve: "auto", "none", "aces_narkowicz", "aces_hill",
    #: "aces_hill_exposure_boost" or "khr_pbr_neutral"
    #: (env: OPENGLCONTEXT_TONE_MAPPING). "auto" draws a VRML97 or X3D
    #: document with none, as X_ITE does, and other scenes with
    #: aces_narkowicz. See OpenGLContext.passes.tonemapping.
    toneMapping = option_field('toneMapping')
    #: Multiplier on a lit colour before the tone curve; it multiplies a glTF
    #: scene's metered exposure (env: OPENGLCONTEXT_EXPOSURE).
    exposure = option_field('exposure')
    #: Which materials are lit in linear light: "auto", "srgb",
    #: "linear_when_physical_material" or "linear"
    #: (env: OPENGLCONTEXT_COLOR_SPACE). "auto" is
    #: linear_when_physical_material.
    colorSpace = option_field('colorSpace')
    #: How surfaces are shaded: "auto", "point", "wireframe", "flat",
    #: "gouraud" or "phong" (env: OPENGLCONTEXT_SHADING). "auto" is gouraud
    #: for a VRML97 or X3D document, as X_ITE draws one, and phong elsewhere.
    #: See OpenGLContext.passes.shading.
    shading = option_field('shading')
    #: Transparent surfaces drawn by weighted blending, in no order, as X_ITE's
    #: OrderIndependentTransparency (env:
    #: OPENGLCONTEXT_ORDER_INDEPENDENT_TRANSPARENCY). See OpenGLContext.passes.oit.
    orderIndependentTransparency = option_field('orderIndependentTransparency')
    #: Sides and rings of a Sphere, Cone and Cylinder: "auto", "low", "medium"
    #: or "high", X_ITE's counts (env: OPENGLCONTEXT_PRIMITIVE_QUALITY). "auto"
    #: is medium for a document and the engine's own elsewhere.
    #: See OpenGLContext.passes.quality.
    primitiveQuality = option_field('primitiveQuality')
    #: The filters of a texture that names none: "auto", "low", "medium" or
    #: "high" (env: OPENGLCONTEXT_TEXTURE_QUALITY). "auto" is medium for a
    #: document's texture and high elsewhere.
    textureQuality = option_field('textureQuality')
    #: Image-based lighting: "auto", "full", "analytic" or "off"
    #: (env: OPENGLCONTEXT_IBL). "auto" degrades itself on a software
    #: rasteriser, where the prefilter precompute is too slow.
    ibl = option_field('ibl')
    #: Scales the un-shadowed ambient/environment term; below 1.0 lets a
    #: shadow-casting key light read clearly (env: OPENGLCONTEXT_IBL_INTENSITY).
    iblIntensity = option_field('iblIntensity')
    #: What the built-in studio environment gives a non-metal in a scene that has
    #: lights of its own, as a fraction of the studio's strength; 1.0 lights it at
    #: the studio's own brightness (env: OPENGLCONTEXT_IBL_STUDIO_FILL).
    iblStudioFill = option_field('iblStudioFill')
    #: Refraction through glass: "auto", "full", "blend" or "off"
    #: (env: OPENGLCONTEXT_TRANSMISSION).
    transmission = option_field('transmission')
    #: Mirrors and water reflect the scene around them, each through a view
    #: of its own drawn into the reflection atlas (env:
    #: OPENGLCONTEXT_PLANAR_REFLECTIONS). Off, every reflector reflects the
    #: environment probe. See OpenGLContext.passes.reflection.
    planarReflections = option_field('planarReflections')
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
    shaderFeatures = option_field('shaderFeatures')
    #: The most mirror views drawn in one frame. 0 takes the strategy's own:
    #: 16 where one submission reaches several views, 2 where each costs a
    #: draw of the scene (env: OPENGLCONTEXT_REFLECTION_VIEWS).
    reflectionViews = option_field('reflectionViews')
    #: How many reflections deep a chain of mirrors is followed: 1 is a mirror
    #: in view, 2 a mirror seen in it, each drawn from its own camera
    #: (env: OPENGLCONTEXT_REFLECTION_BOUNCES).
    reflectionBounces = option_field('reflectionBounces')
    #: Of those, the most that also draw the shapes a shared draw refuses --
    #: particles, text -- each of which costs a draw per mirror view
    #: (env: OPENGLCONTEXT_REFLECTION_SEPARATE_VIEWS).
    reflectionSeparateViews = option_field('reflectionSeparateViews')
    #: The reflection atlas's size as a share of the window's pixels, which
    #: bounds the texels reflections draw in a frame
    #: (env: OPENGLCONTEXT_REFLECTION_ATLAS).
    reflectionAtlas = option_field('reflectionAtlas')
    #: A GPU time in milliseconds the reflections aim to stay under, measured
    #: on the GPU; 0 sets no target (env: OPENGLCONTEXT_REFLECTION_MS). Off by
    #: default: what it draws depends on the machine.
    reflectionMilliseconds = option_field('reflectionMilliseconds')
    #: How many faces of a zone's environment probe are drawn in one frame, of
    #: the one zone being captured: 6 captures a zone in a frame, fewer spreads
    #: a capture over frames (env: OPENGLCONTEXT_ZONE_CAPTURE_FACES). See
    #: docs/zones.rst.
    zoneCaptureFaces = option_field('zoneCaptureFaces')
    #: Collapse shapes sharing one geometry into a single instanced draw
    #: (env: OPENGLCONTEXT_INSTANCING).
    instancing = option_field('instancing')
    #: Skin a rigged figure in the vertex shader rather than on the CPU
    #: (env: OPENGLCONTEXT_GPU_SKINNING). Off puts the deform back on the CPU,
    #: which is the reference the shader path is measured against.
    gpuSkinning = option_field('gpuSkinning')
    #: Distance level-of-detail for procedurally tessellated geometry --
    #: teapots, quadrics, NURBS (env: OPENGLCONTEXT_LOD).
    tessellationLOD = option_field('tessellationLOD')
    #: How several views on one window are drawn: "auto", "vertex",
    #: "geometry" or "sequential" (env: OPENGLCONTEXT_MULTIVIEW). "auto" takes
    #: the fastest the driver offers; naming one pins it, for comparing them.
    #: See OpenGLContext.multiview.strategy.
    multiview = option_field('multiview')
    #: Wait for the display's refresh before presenting a frame. Off uncaps the
    #: frame rate and lets a benchmark measure it (env: OPENGLCONTEXT_NO_VSYNC).
    vsync = option_field('vsync')
    #: Sound, as the player controls it: whether it plays, how loud, and how
    #: many voices.  A sub-node rather than loose fields because sound has more
    #: than one knob and they belong together -- the same reasoning as
    #: ``movementModes``.  See :mod:`OpenGLContext.audio.settings`.
    audio = field.newField( "audio", "SFNode", 1, audiosettings.AudioSettings )
    #: The world a context simulates and how it steps it: whether it runs,
    #: where, the step, gravity and which scenery collides. A sub-node for the
    #: same reason as ``audio``. See :mod:`OpenGLContext.physics.settings`.
    physics = field.newField( "physics", "SFNode", 1, physicssettings.PhysicsDefinition )

    #: How shadows, lights, reflections, occlusion, bounce light, water, fog, the resolution and the draws are done, one settings
    #: node each (:mod:`OpenGLContext.rendersettings`).
    shadowing = field.newField( "shadowing", "SFNode", 1, rendersettings.ShadowSettings )
    lights = field.newField( "lights", "SFNode", 1, rendersettings.LightSettings )
    reflections = field.newField( "reflections", "SFNode", 1, rendersettings.ReflectionSettings )
    occlusion = field.newField( "occlusion", "SFNode", 1, rendersettings.OcclusionSettings )
    gi = field.newField( "gi", "SFNode", 1, rendersettings.GlobalIlluminationSettings )
    water = field.newField( "water", "SFNode", 1, rendersettings.WaterSettings )
    fog = field.newField( "fog", "SFNode", 1, rendersettings.FogSettings )
    quality = field.newField( "quality", "SFNode", 1, rendersettings.QualitySettings )
    drawing = field.newField( "drawing", "SFNode", 1, rendersettings.DrawingSettings )

    #: How large the overlay interface is drawn, on top of the size the window's
    #: height already asks for: 1 leaves it alone, 2 doubles it.  A player with
    #: a 4K display already gets a larger interface without touching this; this
    #: is for eyesight and viewing distance rather than for resolution
    #: (env: OPENGLCONTEXT_UI_SCALE).  See :mod:`OpenGLContext.ui.metrics`.
    uiScale = option_field('uiScale')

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
        'shadowing.method': {'label': 'Shadow method',
            'options': renderoptions.CHOICES['shadowing.method'],
            'optionLabels': renderoptions.LABELS['shadowing.method']},
        'shadowing.layeredCubes': {'label': 'Point shadows in one pass'},
        'shadowing.sourceReads': {'label': 'Area light shadow reads', 'minimum': 4,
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
                             'options': qualitymodes.CHOICES,
                             'optionLabels': qualitymodes.LABELS},
        'textureQuality': {'label': 'Texture filtering',
                           'options': qualitymodes.CHOICES,
                           'optionLabels': qualitymodes.LABELS},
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
        'lighting': {'label': 'Lighting rules',
                     'options': renderoptions.CHOICES['lighting'],
                     'optionLabels': renderoptions.LABELS['lighting']},
        'planarReflections': {'label': 'Reflections'},
        'reflectionViews': {'label': 'Reflections per frame', 'minimum': 0,
                            'maximum': 16, 'step': 1},
        'reflectionBounces': {'label': 'Mirrors seen in mirrors', 'minimum': 1,
                              'maximum': 3, 'step': 1},
        'instancing': {'label': 'Instanced batching'},
        'drawing.depthPrepass': {'label': 'Depth pre-pass',
            'options': renderoptions.CHOICES['drawing.depthPrepass'],
            'optionLabels': renderoptions.LABELS['drawing.depthPrepass']},
        'drawing.opaqueDepthBlit': {'label': 'Blit the opaque depth'},
        'quality.temporalAA': {'label': 'Temporal anti-aliasing',
                       'options': renderoptions.CHOICES['quality.temporalAA'],
                       'optionLabels': renderoptions.LABELS['quality.temporalAA']},
        'quality.renderScale': {'label': 'Render scale', 'minimum': 0.25, 'maximum': 1.0, 'step': 0.05},
        'quality.adapt': {'label': 'Follow the frame time',
            'options': renderoptions.CHOICES['quality.adapt'],
            'optionLabels': renderoptions.LABELS['quality.adapt']},
        'shadowing.mapReads': {'label': 'Shadow map reads',
                        'options': renderoptions.CHOICES['shadowing.mapReads'],
                        'optionLabels': renderoptions.LABELS['shadowing.mapReads']},
        'drawing.vertexLighting': {'label': 'Diffuse light at the vertices',
                           'options': renderoptions.CHOICES['drawing.vertexLighting'],
                           'optionLabels': renderoptions.LABELS['drawing.vertexLighting']},
        'quality.shadingRate': {'label': 'Shading rate',
                           'options': renderoptions.CHOICES['quality.shadingRate'],
                           'optionLabels': renderoptions.LABELS['quality.shadingRate']},
        'quality.textureLodBias': {'label': 'Texture sharpening', 'minimum': -2.0, 'maximum': 1.0, 'step': 0.25},
        'occlusion.method': {'label': 'Ambient occlusion',
            'options': renderoptions.CHOICES['occlusion.method'],
            'optionLabels': renderoptions.LABELS['occlusion.method']},
        'occlusion.radius': {'label': 'Occlusion radius', 'minimum': 0.05, 'maximum': 5.0, 'step': 0.05},
        'gi.method': {'label': 'Bounce light',
            'options': renderoptions.CHOICES['gi.method'],
            'optionLabels': renderoptions.LABELS['gi.method']},
        'gi.range': {'label': 'Traced bounce light range', 'minimum': 1.0, 'maximum': 200.0, 'step': 1.0, 'suffix': ' m'},
        'gi.rays': {'label': 'Traced bounce rays', 'minimum': 1, 'maximum': 16, 'step': 1},
        'gi.intensity': {'label': 'Traced bounce intensity', 'minimum': 0.0, 'maximum': 4.0, 'step': 0.05},
        'gi.cell': {'label': 'Traced bounce cache cell', 'minimum': 0.25, 'maximum': 16.0, 'step': 0.25, 'suffix': ' m'},
        'gi.far': {'label': 'Traced bounce cache distance', 'minimum': 0.0, 'maximum': 100.0, 'step': 1.0, 'suffix': ' m'},
        'reflections.method': {'label': 'Reflections of the scene',
            'options': renderoptions.CHOICES['reflections.method'],
            'optionLabels': renderoptions.LABELS['reflections.method']},
        'quality.target': {'label': 'Quality target (ms of GPU time)', 'minimum': 1.0, 'maximum': 100.0, 'step': 0.5},
        'quality.levelDetail': {'label': 'Level of detail', 'minimum': 0.05, 'maximum': 1.0, 'step': 0.05},
        'reflections.maxRoughness': {'label': 'Reflection roughness limit', 'minimum': 0.0, 'maximum': 1.0, 'step': 0.05},
        'gi.probeGrid': {'label': 'Light-probe grid'},
        'gi.sceneProbeGrid': {'label': 'Probe grid over the scene'},
        'fog.enabled': {'label': 'Volumetric fog'},
        'fog.range': {'label': 'Fog grid range (m)', 'minimum': 10.0, 'maximum': 1000.0, 'step': 10.0},
        'fog.density': {'label': 'Fog density scale', 'minimum': 0.0, 'maximum': 10.0, 'step': 0.1},
        'fog.haloLights': {'label': 'Sharp fog halos', 'minimum': 0, 'maximum': 8, 'step': 1},
        'drawing.debugView': {'label': 'Debug view',
                      'options': renderoptions.CHOICES['drawing.debugView'],
                      'optionLabels': renderoptions.LABELS['drawing.debugView']},
        'drawing.meshPool': {'label': 'Pooled static meshes'},
        'drawing.temporalVisibility': {'label': 'Skip shapes seen nowhere'},
        'drawing.temporalVisibilityFrames': {'label': 'Frames a hidden shape is skipped', 'minimum': 2, 'maximum': 16, 'step': 1},
        'drawing.shapeRecords': {'label': 'Draw shapes from records'},
        'drawing.drawRuns': {'label': 'Draw neighbouring pooled meshes in one call'},
        'drawing.materialPool': {'label': 'Pool material blocks'},
        'drawing.uploadMilliseconds': {'label': 'Upload time per frame', 'minimum': 0.0, 'maximum': 33.0, 'step': 1.0, 'suffix': ' ms'},
        'drawing.backgroundUploads': {'label': 'Uploads on a thread of their own'},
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
        'shadows', 'shadowsSoft', 'shadowCascades', 'shadowDistance', 'shadowFarInterval', 'shadowing.method',
        'shadowing.layeredCubes', 'shadowing.sourceReads', 'maximumLights', 'bloom', 'toneMapping', 'exposure', 'colorSpace',
        'shading', 'orderIndependentTransparency', 'primitiveQuality', 'textureQuality', 'ibl', 'iblIntensity',
        'iblStudioFill', 'transmission', 'planarReflections', 'reflectionViews', 'reflectionBounces', 'zoneCaptureFaces',
        'instancing', 'drawing.depthPrepass', 'drawing.opaqueDepthBlit', 'quality.temporalAA', 'quality.renderScale',
        'quality.adapt', 'quality.target', 'quality.levelDetail', 'quality.shadingRate', 'drawing.vertexLighting',
        'shadowing.mapReads', 'quality.textureLodBias', 'occlusion.method', 'occlusion.radius', 'gi.method', 'gi.range',
        'gi.rays', 'gi.intensity', 'gi.cell', 'gi.far', 'gi.reference', 'reflections.method', 'reflections.maxRoughness',
        'gi.probeGrid', 'gi.sceneProbeGrid', 'fog.enabled', 'fog.range', 'fog.density', 'fog.haloLights', 'drawing.debugView',
        'drawing.meshPool', 'drawing.shapeRecords', 'drawing.drawRuns', 'drawing.materialPool', 'drawing.temporalVisibility',
        'drawing.temporalVisibilityFrames', 'drawing.uploadMilliseconds', 'drawing.backgroundUploads', 'gpuSkinning',
        'tessellationLOD', 'multisampleSamples', 'vsync', 'lighting',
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
        """Generate a ContextDefinition from a ConfigParser instance

        The fields of a rendering group are read from a section of its own, ``[contextdefinition.fog]`` for ``fog``.
        """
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
        for group in rendersettings.GROUPS:
            held = '%s.%s' % ( section, group )
            if not cfg.has_section( held ):
                continue
            settings = getattr( instance, group )
            for definition in protofunctions.getFields( settings ):
                if cfg.has_option( held, definition.name ):
                    setattr( settings, definition.name, cfg.get( held, definition.name ) )
        return instance

