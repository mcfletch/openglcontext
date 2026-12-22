"""Renderable geometry composed of a geometry object with applied appearance"""

import contextlib
from collections.abc import Iterator
from typing import Any, Optional

from OpenGLContext.render import compat as render_compat
from OpenGLContext.render import programs, resources
from OpenGLContext.render.compat import Face, Feature, StateGroup, TextureGeneration
from OpenGLContext.render.device import CullMode, TextureKind
from vrml.vrml97 import basenodes
from vrml import field, node, protofunctions
from OpenGLContext import lighting
from OpenGLContext.passes import shapestate
from OpenGLContext.scenegraph import boundingvolume, drawproperties, polygonsort, rendermodes, texgen
from OpenGLContext.scenegraph.physicalmaterial import two_sided
from OpenGLContext.scenegraph.texturelayers import is_layered, texture_layers
from OpenGLContext.arrays import array
import traceback
import logging

log = logging.getLogger(__name__)
LOCAL_ORIGIN = array([[0, 0, 0, 1.0]], "f")


class Shape(basenodes.Shape):
    """Defines renderable objects by binding Appearance to a geometry node

    The Shape node defines a renderable geometric object. Basically
    it is a binding of a particular geometry node to a particular
    appearance node.  The Shape node coordinates the rendering of
    the appearance and geometry such that the appearance is applied
    only to the appropriate geometry.

    Attributes of note within the Shape object:

        geometry -- pointer to the geometry object, often an
            arraygeometry object, although potentially a Nurb object,
            or similar geometric primitive.

        appearance -- pointer to the appearance object.  This must
            be an actual Appearance object or None to the default
            appearance.

    Reference:
        http://www.web3d.org/x3d/specifications/vrml/ISO-IEC-14772-IS-VRML97WithAmendment1/part1/nodesRef.html#Shape
    """

    # "Transparent to clicking": when False, the shape writes nothing to the MRT
    # object-id attachment, so a pick reads through to whatever is behind it (an
    # axis gizmo, an annotation, a water surface). It still renders normally to
    # the colour buffer. Default True keeps every existing shape pickable.
    pickable = field.newField('pickable', 'SFBool', 1, True)

    # X3D's `castShadow`: whether this shape is drawn into the shadow maps.
    # Clear it for geometry that costs more to rasterise into every cascade
    # than its shadow is worth -- dense alpha foliage -- and for geometry that
    # stands in for something that is not there, like a sky drawn as a
    # backdrop. The shape rather than the geometry, because a shadow caster is
    # a renderable and the geometry under one may be shared with a shape that
    # does cast. The field is the X3D declaration's.
    #: Another name for `castShadow`, which engine code uses
    castsShadow = field.AliasField('castsShadow', 'castShadow')

    # A shape drawn into the shadow maps and not into the frame: a stand-in for
    # shapes that are drawn but cast nothing of their own. A tile of a town is a
    # draw for each of its several dozen materials; its shadow is one silhouette,
    # which one shadow-only shape of all its triangles draws in one call. OGLC
    # extension, not X3D's.
    shadowOnly = field.newField('shadowOnly', 'SFBool', 1, False)

    # Whether the shape is in the ray scene of a pass with ray queries (traced
    # shadows, reflections, occlusion and bounce light). Clear it for a shape
    # drawn at a level of detail chosen from the camera, whose ray-scene stand-in
    # is a ``RayProxy``: the scene then does not change with the level. A pass
    # without ray queries ignores it. OGLC extension, not X3D's.
    visibleToRays = field.newField('visibleToRays', 'SFBool', 1, True)

    # Whether a ``RayProxy`` casts the shape's shadow where the frame traces its
    # shadows, so that the shape is left out of the shadow maps of such a frame.
    # A frame whose shadows are maps draws it into them as any shape that casts.
    # Set it with ``visibleToRays`` clear, for a shape drawn at a level of detail
    # that a proxy stands for. OGLC extension, not X3D's.
    shadowByProxy = field.newField('shadowByProxy', 'SFBool', 1, False)

    # Whether the shape is solid to physics. A shape that is drawn and walked
    # through -- the cards of grass and weeds, a banner -- leaves a scene's
    # collision mesh without it. OGLC extension, not X3D's.
    collides = field.newField('collides', 'SFBool', 1, True)

    #: Whether the shape has been drawn in the frame's colour pass with the GL objects it needs made: the depth
    #: pre-pass draws only such shapes, since the colour pass leaves out one whose objects wait for the next frame
    #: (:mod:`OpenGLContext.passes.uploadbudget`).
    objectsReady: bool = False

    def publishProperties(self, mode: Any) -> None:
        """Give `mode` the appearance's X3D line, point and fill properties

        Read by the geometry that draws lines, points or polygons, which does
        not see the appearance (:mod:`~OpenGLContext.scenegraph.drawproperties`).
        """
        mode._lineProperties = getattr(self.drawnAppearance, 'lineProperties', None)
        mode._pointProperties = getattr(self.drawnAppearance, 'pointProperties', None)
        mode._fillProperties = getattr(self.drawnAppearance, 'fillProperties', None)
        # The geometry a 3D texture spans in the compatibility profile
        mode._texturedGeometry = self.geometry

    def fillStyle(self) -> drawproperties.FillStyle:
        """The appearance's FillProperties as drawn; the default for a
        geometry of lines or points, which it does not apply to"""
        if getattr(type(self.geometry), 'meshArrays', None) is None:
            return drawproperties.FillStyle()
        return drawproperties.fill_style(getattr(self.drawnAppearance, 'fillProperties', None))

    def _renderFilledFixed(self, lit: Any, textured: Any, mode: Any) -> None:
        """Draw the geometry by the fixed-function state, or by the X3D shader that reads it

        In the compatibility profile an appearance's X3D shader of GLSL 1.x
        runs as written, its built-ins reading the material, lights,
        matrices and arrays this pass has set (:mod:`~OpenGLContext.scenegraph.x3dshaders`).
        """
        drawn = None
        if getattr(self.drawnAppearance, 'shaders', None):
            drawn = self.drawnAppearance.drawProgram(mode, self)
        try:
            self.geometry.render(lit=lit, textured=textured, mode=mode)
        finally:
            if drawn is not None:
                self.drawnAppearance.releaseProgram(drawn, mode)
                programs.use_program(0)

    def _renderHatchFixed(self, fill: drawproperties.FillStyle, mode: Any) -> None:
        """Draw the geometry again through `fill`'s hatch, as a polygon stipple"""
        compat = render_compat.of_mode(mode)
        compat.push_attributes(StateGroup.ENABLE | StateGroup.POLYGON_STIPPLE | StateGroup.CURRENT
                               | StateGroup.DEPTH)
        try:
            compat.disable(Feature.LIGHTING)
            resources.set_fixed_function_texturing(TextureKind.TEXTURE_2D, False)
            compat.enable(Feature.POLYGON_STIPPLE)
            compat.set_polygon_stipple(drawproperties.hatch_stipple(fill))
            compat.set_depth_function('lequal')
            compat.set_color(*fill.color)
            self.geometry.render(lit=0, textured=0, mode=mode)
        finally:
            compat.pop_attributes()

    def Render(self, mode: Any = None) -> Any:
        """Do run-time rendering of the Shape for the given mode"""
        if not self.geometry:
            return
        if self.shadowOnly and not getattr(mode, 'shadow_pass', False):
            return
        if self.waitsForObjects(mode):
            return
        self.publishProperties(mode)

        # Use shader-based rendering if mode is in shader mode
        if getattr(mode, 'shader_mode', False):
            if self.repeatsDrawState(mode):
                geometry = self.geometry
                queue = getattr(geometry, 'queueDraw', None)
                if queue is not None and queue(mode):
                    return None
                return geometry.render(textured=True, mode=mode)
            drawn = self._render_shader(mode)
            if not self.objectsReady and not getattr(mode, 'shadow_pass', False):
                self.objectsReady = True
            return drawn

        # Legacy rendering path
        if mode.visible:  # anything else...
            compat = render_compat.of_mode(mode)
            compat.push_attributes(StateGroup.LIGHTING)
            try:
                if self.drawnAppearance:
                    lit, textured, alpha, textureToken = self.drawnAppearance.render(
                        mode=mode
                    )
                    if alpha < 1.0:  # is currently somewhat transparent
                        if not mode.transparent:
                            mode.addTransparent(self)
                        if textured:
                            # undo the texture setup (since we won't render anything just now)
                            self.drawnAppearance.renderPost(textureToken, mode=mode)
                        return
                else:
                    lit = 0
                    textured = 0
                    compat.set_color(1, 1, 1)
                if lit and mode.lighting:
                    compat.enable(Feature.LIGHTING)
                else:
                    compat.disable(Feature.LIGHTING)
                fill = self.fillStyle()
                generated = texgen.fixed_function(getattr(self.geometry, 'texGen', None)) \
                    if textured else None
                if fill.filled:
                    with _fixed_texgen(compat, generated):
                        self._renderFilledFixed(lit, textured, mode)
                if textured:
                    self.drawnAppearance.renderPost(textureToken, mode=mode)
                if fill.hatch:
                    self._renderHatchFixed(fill, mode)
            finally:
                compat.pop_attributes()
        else:
            # by default, just render using the mode's settings
            # (this is only called if visible false, BTW)
            self.geometry.render(
                lit=mode.lighting,
                textured=mode.visible,
                visible=mode.visible,
                mode=mode,
            )

    def waitsForObjects(self, mode: Any) -> bool:
        """Whether the frame has spent its time making GL objects and this shape needs more, so it is left for the next

        See :mod:`OpenGLContext.passes.uploadbudget`.
        """
        uploads = getattr(mode, 'uploads', None)
        if uploads is None or not uploads.over or not getattr(mode, 'shader_mode', False):
            return False
        from OpenGLContext.passes.uploadbudget import needs_objects
        if needs_objects(self, mode):
            uploads.deferred += 1
            return True
        return False

    def repeatsDrawState(self, mode: Any) -> bool:
        """Whether the shape before this one left the PBR program set for this one

        The preamble of a draw -- the material and its maps, the texture mapping,
        the fill style and the colour, texture-generation and wave switches --
        reads the appearance and a few traits of the geometry
        (:meth:`~OpenGLContext.scenegraph.pbrmesh.PBRMesh.drawSignature`). A
        shape drawn right after one that read the same, in the same frame,
        needs none of it again. A pass sorts its opaque shapes by material, so
        most of its shapes qualify.
        """
        held = getattr(getattr(mode, 'shader_program', None), 'repeatState', None)
        if held is None or getattr(mode, 'shadow_pass', False) or not getattr(mode, 'visible', True):
            return False
        signature = getattr(self.geometry, 'drawSignature', None)
        return (signature is not None and held[0] is self.drawnAppearance
                and held[1] == signature())

    def _rememberDrawState(self, mode: Any, shader_program: Any) -> None:
        """Leave what the draw just made of the program for the next shape to rely on, or nothing"""
        if not hasattr(shader_program, 'repeatState'):
            return
        shader_program.repeatState = None
        geometry, appearance = self.geometry, self.drawnAppearance
        signature = getattr(geometry, 'drawSignature', None)
        if (signature is None or not getattr(mode, 'visible', True)
                or getattr(geometry, 'drawsOwnProgram', False)
                or (two_sided(appearance) and not getattr(geometry, 'solid', True))):
            return
        found = signature()
        if found is not None:
            shader_program.repeatState = (appearance, found)

    def _render_shader(self, mode: Any) -> Any:
        """Render using shader-based pipeline.

        Sets up material and texture uniforms on the shader, then
        calls geometry's render method (which will use shader path).
        """
        from OpenGLContext.passes.shaderpass import appearance_solid_color

        shader_program = getattr(mode, 'shader_program', None)
        if shader_program is None:
            return
        if hasattr(shader_program, 'repeatState'):
            shader_program.repeatState = None
        forget = getattr(shader_program, 'forget_draw_state', None)
        if forget is not None:
            forget()
        flush = getattr(shader_program, 'flushDraws', None)
        if flush is not None:
            flush()

        # Shadow depth pass: only positions matter, skip appearance/material/texture.
        # Matrices and program are configured by the shadow pass itself.
        if getattr(mode, 'shadow_pass', False):
            # The depth program moves water as the lit one does, and every caster says whether it is water: the uniform outlives the draw.
            if hasattr(shader_program, 'set_wave'):
                shader_program.set_wave(
                    getattr(self.geometry, 'waveStyle', None) or None,
                    float(getattr(self.geometry, 'wave_time', 0.0) or 0.0),
                    spacing=float(getattr(self.geometry, 'wave_spacing', 0.0) or 0.0))
            depth = getattr(self.geometry, 'depthDraw', None)
            if depth is None or not depth(mode):
                self.geometry.render(textured=False, mode=mode)
            return

        # A layer that makes its own GL objects draws with its own program, which reads
        # none of the pass's material, textures or fill style.
        if (getattr(self.geometry, 'drawsOwnProgram', False)
                and not getattr(self.drawnAppearance, 'bringsProgram', False)
                and not rendermodes.has_modes(self.drawnAppearance)):
            return self.geometry.render(textured=getattr(mode, 'visible', True), mode=mode)

        # The one colour geometry with no material of its own is drawn in --
        # a line, a point cloud. Published here because the appearance belongs
        # to the shape and the geometry node does not see it.
        mode._solid_color = appearance_solid_color(self.drawnAppearance,
                                                   lighting.x3d_lit(self.geometry))
        if hasattr(shader_program, 'set_fill_style'):
            shader_program.set_fill_style(self.fillStyle())

        if self.drawnAppearance and getattr(self.drawnAppearance, 'bringsProgram', False):
            if not getattr(mode, 'visible', True):
                # Selection paints every shape in its own id colour with the
                # pass's own program; the appearance's would paint its own.
                return self.geometry.render(textured=False, mode=mode)
            if self._render_shader_appearance(mode):
                return None
            # No program of its own runs: drawn with its material and texture.

        if getattr(mode, 'visible', True) and rendermodes.has_modes(self.drawnAppearance):
            # X_ITE's BlendMode and DepthMode: the appearance's own state
            # around the draw.
            with rendermodes.applied(self.drawnAppearance):
                return self._render_shader_drawn(mode, shader_program)
        drawn = self._render_shader_drawn(mode, shader_program)
        self._rememberDrawState(mode, shader_program)
        return drawn

    def _render_shader_drawn(self, mode: Any, shader_program: Any) -> Any:
        """Draw the geometry with the appearance's material through `shader_program`"""
        from OpenGLContext.passes.shaderpass import (  # noqa: PLC0415 shaderpass imports the scenegraph
            configure_material_from_node,
        )
        # PBR program: it configures its own material + texture maps (and
        # up-converts VRML97 Material), then we just render the geometry.
        if getattr(mode, 'visible', True) and hasattr(shader_program, 'configure_appearance'):
            if two_sided(self.drawnAppearance) and not getattr(self.geometry, 'solid', True):
                # The front faces with the material, then the back faces with
                # the back material, each side culling the other.
                try:
                    mode.culledFaces = CullMode.BACK
                    self._render_pbr(mode, shader_program, back=False)
                    mode.culledFaces = CullMode.FRONT
                    self._render_pbr(mode, shader_program, back=True)
                finally:
                    mode.culledFaces = None
                return
            self._render_pbr(mode, shader_program, back=False)
            return

        # Skip material/texture setup during selection rendering (mode.visible=False)
        # Selection uses solid colors with unlit shader, not materials
        textured = False
        if getattr(mode, 'visible', True):
            # Set up material properties
            if self.drawnAppearance and self.drawnAppearance.material:
                configure_material_from_node(shader_program, self.drawnAppearance.material)
            elif lighting.x3d_lit(self.geometry):
                shader_program.set_unlit_material()
            else:
                shader_program.set_default_material()

            # A MultiTexture, a cube map or a 3D texture is a chain of layers
            # in place of the texture.
            layered = self.drawnAppearance and is_layered(self.drawnAppearance.texture)
            if hasattr(shader_program, 'set_texture_layers'):
                shader_program.set_texture_layers(
                    texture_layers(self.drawnAppearance, self.geometry) if layered else None,
                    mode, self.geometry)
            # Set up texture if present
            if self.drawnAppearance and self.drawnAppearance.texture and not layered:
                tex = self.drawnAppearance.texture.cached(mode)
                if tex is not None:
                    shader_program.bind_texture(tex)
                    textured = True
                    # Store texture ID in mode for geometry nodes that need direct access
                    mode._bound_texture_id = tex.texture
                    # Apply texture transform if present
                    if self.drawnAppearance.textureTransform:
                        shader_program.set_texture_transform(self.drawnAppearance.textureTransform)
                    else:
                        shader_program.set_default_texture_transform()

            if not textured:
                shader_program.set_texture_enabled(False)
                mode._bound_texture_id = None
            # One uniform for the pass: a mesh with colours sets it for its own
            # draw, and every other shape is drawn with its material's colour.
            if hasattr(shader_program, 'set_vertex_color'):
                shader_program.set_vertex_color(False)

        # Render the geometry (it will detect shader_mode and use shader path)
        self.geometry.render(textured=textured, mode=mode)

        # Cleanup texture
        if textured:
            shader_program.unbind_texture()

    def _render_pbr(self, mode: Any, shader_program: Any, back: bool) -> None:
        """Draw through the PBR program with the front or back faces' material"""
        configure = getattr(shader_program, 'configure_look', None)
        if not back and configure is not None and configure(self, mode):
            self.geometry.render(textured=True, mode=mode)
            return
        if back:
            shader_program.configure_appearance(self.drawnAppearance, mode, self.geometry, back=True)
        else:
            shader_program.configure_appearance(self.drawnAppearance, mode, self.geometry)
        # Whether the base colour is modulated by a per-vertex colour is one
        # uniform for the whole pass, so it is answered for every shape
        # rather than only by the geometry that has colours: a box drawn
        # after a vertex-coloured terrain would otherwise be modulated by
        # the colour attribute it does not supply, which reads as black.
        if hasattr(shader_program, 'set_vertex_color'):
            shader_program.set_vertex_color(
                getattr(self.geometry, 'colors', None) is not None)
        # The same for texture coordinates a generator makes.
        if hasattr(shader_program, 'set_texgen'):
            shader_program.set_texgen(getattr(self.geometry, 'texGen', None),
                                      getattr(mode, 'matrix', None))
        # Water moves on the card: the mesh is uploaded once and the wave
        # is a handful of uniforms. Answered for every shape rather than
        # only by water, or the hillside after a lake would ripple too.
        if hasattr(shader_program, 'set_wave'):
            shader_program.set_wave(
                getattr(self.geometry, 'waveStyle', None) or None,
                float(getattr(self.geometry, 'wave_time', 0.0) or 0.0),
                spacing=float(getattr(self.geometry, 'wave_spacing', 0.0) or 0.0))
        self.geometry.render(textured=True, mode=mode)

    def _render_shader_appearance(self, mode: Any) -> bool:
        """Draw the geometry through the GLSL program the appearance brings; whether it did

        A `Shader` appearance carries a program instead of a material and a
        texture; an X3D `Appearance` lists shaders, the first that runs
        drawing in place of its material. The appearance's `drawProgram` binds
        the program and gives it its uniforms, and answers what the geometry
        draws into in place of the pass's programs, or None where no program
        of its own runs. The vertex arrays go to the locations
        `OpenGLContext.scenegraph.vertexsemantics` declares, which the
        program's inputs are bound to.
        """
        # What the pass expects bound for the shapes that follow this one; the
        # appearance's program replaces it for one draw and is put back after,
        # the same discipline the raw-GL layers follow.
        previous = mode.current_program() if hasattr(mode, 'current_program') else 0
        pass_program = mode.shader_program
        drawn = self.drawnAppearance.drawProgram(mode, self)
        if drawn is None:
            return False
        mode.shader_program = drawn
        try:
            self.geometry.render(textured=True, mode=mode)
        finally:
            mode.shader_program = pass_program
            self.drawnAppearance.releaseProgram(drawn, mode)
            if previous:
                programs.use_program(previous)
            # The program may have replaced the textures on the pass's units;
            # the next shape binds its material's again.
            forget = getattr(pass_program, 'release_coverage', None)
            if forget is not None:
                forget()
            elif hasattr(pass_program, '_boundTextures'):
                pass_program._boundTextures = None
        return True

    def RenderTransparent(self, mode: Any) -> Any:
        if not self.geometry or self.shadowOnly:
            return False                   # a shadow-only shape is in the shadow maps and never in the frame, blended or not
        if self.waitsForObjects(mode):
            return False
        self.publishProperties(mode)

        # Use shader-based rendering if mode is in shader mode
        if getattr(mode, 'shader_mode', False):
            return self._render_shader(mode)

        # Legacy rendering path
        compat = render_compat.of_mode(mode)
        compat.push_attributes(StateGroup.LIGHTING)
        try:
            textureToken = None
            if self.drawnAppearance:
                lit, textured, alpha, textureToken = self.drawnAppearance.render(mode=mode)
            else:
                lit = 0
                textured = 0
                compat.set_color(1, 1, 1)
            if lit and mode.lighting:
                compat.enable(Feature.LIGHTING)
            else:
                compat.disable(Feature.LIGHTING)
            ## do the actual work of rendering it transparently...
            self.geometry.render(lit=lit, textured=textured, transparent=1, mode=mode)
            if self.drawnAppearance:
                self.drawnAppearance.renderPost(textureToken, mode=mode)
        finally:
            compat.pop_attributes()

    @property
    def drawnAppearance(self) -> Any:
        """The appearance this shape is drawn with: its ``appearance``, or
        None where that is an instance of a prototype not read, which stands
        for no node"""
        # _standing, inline: asked several times for each shape of a frame
        value = self.appearance
        if isinstance(value, node.PrototypedNode) and protofunctions.stands_for(value) is value:
            return None
        return value

    def drawsNothing(self) -> bool:
        """Whether this shape would put nothing on screen this frame.

        A shape that says so is left out of the render set entirely, so it
        costs no world matrix, no frustum test, no sort key and no draw. It is
        asked once per frame per path, so the answer has to be cheap to give.

        This is *not* the same question as an empty bounding volume. A shape may
        have no extent the frustum test can use and still have something to
        draw, and a volume of unknown extent must always be drawn; only the node
        knows which of those it is.

        A shape with no geometry, or with an instance of a prototype not read
        as its geometry, draws nothing.
        """
        value = self.geometry
        if isinstance(value, node.PrototypedNode) and protofunctions.stands_for(value) is value:
            return True
        return not value

    def drawsWeighted(self) -> bool:
        """Whether the pass's own programs draw this shape

        Order-independent transparency weights only what they draw, with the
        blending it chooses: an appearance bringing a program of its own writes
        its own colours, one naming a BlendMode or DepthMode sets the state it
        is drawn in, and a geometry with ``blendsInOrder`` set draws with
        blend state of its own.
        """
        appearance = self.drawnAppearance
        return not (getattr(appearance, 'bringsProgram', False)
                    or rendermodes.has_modes(appearance)
                    or getattr(self.geometry, 'blendsInOrder', False))

    def sortKey(self, mode: Any, matrix: Any) -> tuple[Any, ...]:
        """Produce the sorting key for this shape's appearance/shaders/etc

        An opaque shape that draws no texture of its own has the same key every
        frame, which its state (:mod:`OpenGLContext.passes.shapestate`) holds.
        """
        fixed = shapestate.state_of(self).sort_fixed
        if fixed is not None:
            return fixed
        if self.drawnAppearance:
            key = self.drawnAppearance.sortKey(mode, matrix)
        else:
            key = (False, [], None)
        if not key[0] and getattr(self.geometry, 'softEdges', False):
            # Drawn with anti-aliased edges, as text is: blended with the
            # transparent shapes
            key = (True,) + tuple(key[1:])
        # Only transparent shapes need a real back-to-front distance. Opaque
        # geometry is depth-buffer-correct in any order and every render pass
        # re-sorts by eye-space z anyway, so skip the per-shape projection for
        # opaque -- it dominated frame time on high-part-count scenes.
        if key[0]:
            distance = -float(polygonsort.distances(
                LOCAL_ORIGIN,
                modelView=matrix,
                projection=mode.getProjection(),
                viewport=mode.getViewport(),
            )[0])
        else:
            distance = 0.0
        return tuple(key[0:2]) + (distance,) + tuple(key[1:])

    def meshOrigin(self) -> Any:
        """The point the geometry is drawn relative to, double precision; None for none

        The geometry's `meshOrigin()`: geometry made from double-precision
        coordinates is drawn from the centre of its points
        (:mod:`OpenGLContext.scenegraph.meshgeometry`), and the render pass
        places it by this point in double precision.
        """
        answer = getattr(self.geometry, 'meshOrigin', None) if self.geometry else None
        return answer() if answer is not None else None

    def meshVolume(self, mode: Any) -> Any:
        """The geometry's bounds relative to :meth:`meshOrigin`, where it has one"""
        return self.geometry.meshVolume(mode)

    def boundingVolume(self, mode: Any) -> Any:
        """Create a bounding-volume object for this node

        This is our geometry's boundingVolume, with the
        addition that any dependent volume must be dependent
        on our geometry field.
        """
        current = boundingvolume.getCachedVolume(self)
        if current:
            return current
        if self.geometry:
            if hasattr(self.geometry, "boundingVolume"):
                volume = self.geometry.boundingVolume(mode)
            else:
                # is considered always visible
                volume = boundingvolume.UnboundedVolume()
        else:
            # is never visible
            volume = boundingvolume.BoundingVolume()
        return boundingvolume.cacheVolume(
            self,
            volume,
            ((self, "geometry"), (volume, None)),
        )

    def inFrustum(self, frustum: Any = None, matrix: Any = None,
                  occlusion: int = 0, mode: Any = None) -> Any:
        """Check whether this renderable node intersects frustum

        frustum -- the bounding volume frustum with a planes
            attribute which defines the plane equations for
            each active clipping plane
        matrix -- the active OpenGL transformation matrix for
            this node, used to determine the transforms for
            the grouping-node's bounding volumes.  Is calculated
            from current OpenGL state if not provided.
        """
        try:
            return self.boundingVolume(mode).visible(
                frustum, matrix, occlusion=occlusion, mode=mode
            )
        except Exception:
            tb = traceback.format_exc()
            log.warning("""Failure during Shape.inFrustum check for %r:\n%s""", self, tb)


@contextlib.contextmanager
def _fixed_texgen(compat: Any, generation: Optional[TextureGeneration]) -> Iterator[None]:
    """Generate the first texture unit's s and t by `generation`
    (:func:`OpenGLContext.scenegraph.texgen.fixed_function`) in the block;
    nothing for None"""
    if generation is None:
        yield
        return
    for axis, feature in _AXES:
        compat.set_texture_generation(axis, generation)
        compat.enable(feature)
    try:
        yield
    finally:
        for _axis, feature in _AXES:
            compat.disable(feature)


#: The texture coordinates the fixed-function generators make, with the switch of each.
_AXES = (('s', Feature.TEXTURE_GEN_S), ('t', Feature.TEXTURE_GEN_T))


def _standing(value: Any) -> Any:
    """`value`, or None where it is a prototype instance that stands for no
    node: an EXTERNPROTO whose file was not read"""
    if isinstance(value, node.PrototypedNode) and protofunctions.stands_for(value) is value:
        return None
    return value
