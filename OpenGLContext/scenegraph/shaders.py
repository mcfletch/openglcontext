"""Shader node implementation"""

import numpy as np
import contextlib
import traceback
from functools import reduce
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, Optional

from OpenGLContext.render import backend as render_backend
from OpenGLContext.render import programs, uniforms
from OpenGLContext.render.programs import ProgramError
from OpenGLContext.textconv import as_bytes as as_8_bit, as_str
from OpenGLContext.arrays import array, reshape
from OpenGLContext.render import resources
from OpenGLContext.render.device import BufferHint, BufferUsage, PrimitiveTopology, ShaderStage, TextureFormat, TextureKind, VertexFormat
from OpenGLContext import context
from OpenGLContext.loaders import background
from OpenGLContext.render import draws
from OpenGLContext.render.capabilities import RenderCapabilities
from vrml.vrml97 import shaders
import operator
from vrml import field, node, fieldtypes, protofunctions

from OpenGLContext.scenegraph import (
    polygonsort, boundingvolume, shadergeometry, vertexsemantics,
)

LOCAL_ORIGIN = array([[0, 0, 0, 1.0]], "f")

import logging


log = logging.getLogger(__name__)

#: The format of a row of 1 to 4 floats.
_FLOAT_ROWS = {1: VertexFormat.FLOAT32, 2: VertexFormat.FLOAT32X2, 3: VertexFormat.FLOAT32X3, 4: VertexFormat.FLOAT32X4}

def glsl_version() -> list[int]:
    """``GL_SHADING_LANGUAGE_VERSION`` as ``[major, minor]``

    A driver may put its own text around the version, "3.30 NVIDIA via Cg
    compiler" on desktop and "OpenGL ES GLSL ES 3.20" on OpenGL ES, so the
    number is read where it is. The minor is the two digits of ``#version``:
    ``[3, 30]``, ``[3, 20]``.
    """
    number = RenderCapabilities.detect().glsl_version
    return [number // 100, number % 100]


#: The error numbers a lookup in a program that cannot be queried raises: ``GL_INVALID_VALUE`` and
#: ``GL_INVALID_OPERATION``, which desktop GL and OpenGL ES share.
_INVALID_CALL = (0x0501, 0x0502)

_INT = uniforms.foreign_setter('int')


def _set_sampler(location: int, index: int) -> None:
    """Give the sampler at ``location`` its texture unit."""
    _INT(location, index)


#: The GLSL type of each vector uniform class, by its suffix.
_VECTOR_KINDS = {
    '1f': 'float', '2f': 'vec2', '3f': 'vec3', '4f': 'vec4',
    '1i': 'int', '2i': 'ivec2', '3i': 'ivec3', '4i': 'ivec4',
}


def _vector_function(kind: str) -> Any:
    """The ``glUniform*v`` form of a uniform class: ``function(location, count, value)``."""
    setter = uniforms.foreign_setter(kind)

    def set_vector(location: int, size: int, value: Any) -> None:  # noqa: ARG001 the value holds its elements
        setter(location, value)
    return set_vector


def _matrix_function(kind: str) -> Any:
    """The ``glUniformMatrix*fv`` form of a uniform class: ``function(location, count, transpose, value)``."""
    setter = uniforms.foreign_setter(kind)

    def set_matrix(location: int, size: int, transpose: bool, value: Any) -> None:  # noqa: ARG001 the value holds its elements
        setter(location, value, transpose)
    return set_matrix


class _Buffer(object):
    """VBO based buffer implementation for generic geometry"""

    if TYPE_CHECKING:
        # What this mix-in needs of the node beside it, declared for a checker
        # and nothing else: these are VRML97 fields of the buffer nodes, and a
        # real declaration here would register a second copy of each.
        buffer: Any
        type: Any
        usage: Any

    #: How often the contents change, by the field's name for it: the read and copy forms
    #: are hints about who reads the buffer, which a driver is free to ignore.
    USAGE_MAPPING = {
        "STREAM_DRAW": BufferHint.STREAM,
        "STREAM_READ": BufferHint.STREAM,
        "STREAM_COPY": BufferHint.STREAM,
        "STATIC_DRAW": BufferHint.STATIC,
        "STATIC_READ": BufferHint.STATIC,
        "STATIC_COPY": BufferHint.STATIC,
        "DYNAMIC_DRAW": BufferHint.DYNAMIC,
        "DYNAMIC_READ": BufferHint.DYNAMIC,
        "DYNAMIC_COPY": BufferHint.DYNAMIC,
    }
    #: What the buffer is bound as, by the field's name for it.
    TYPE_MAPPING = {
        "ARRAY": BufferUsage.VERTEX,
        "ELEMENT": BufferUsage.INDEX,
        "UNIFORM": BufferUsage.UNIFORM,
        "TEXTURE": BufferUsage.TEXEL,
        "TRANSFORM_FEEDBACK": BufferUsage.TRANSFORM_FEEDBACK,
    }

    def buffer_hint(self) -> BufferHint:
        """How often the buffer's contents change"""
        return self.USAGE_MAPPING[as_str(self.usage)]

    def buffer_usage(self) -> BufferUsage:
        """What the buffer is bound as"""
        return self.TYPE_MAPPING[as_str(self.type)]

    def vbo(self, mode: Any) -> Any:
        """Render this buffer on the mode"""
        uploaded = mode.cache.getData(self, "buffer")
        if uploaded is None:
            uploaded = resources.array_buffer(
                self.buffer, self.buffer_usage(), self.buffer_hint())
            holder = mode.cache.holder(self, uploaded, "buffer")
            holder.depend(self, "buffer")
        return uploaded

    def bind(self, mode: Any) -> Any:
        """Bind this buffer so that we can perform e.g. mappings on it"""
        vbo = self.vbo(mode)
        vbo.bind()
        return vbo

    def unbind(self, mode: Any) -> Any:
        """Unbind the vbo"""
        vbo = self.vbo(mode)
        vbo.unbind()
        return vbo


class ShaderBuffer(_Buffer, shaders.ShaderBuffer):
    """Regular vertex-buffer mechanism"""


class ShaderIndexBuffer(_Buffer, shaders.ShaderIndexBuffer):
    """Index array buffer mechanism"""


class ShaderAttribute(shaders.ShaderAttribute):
    """VBO-based buffer implementation for generic geomtry indices"""

    def render(self, shader: Any, mode: Any) -> Optional[tuple[Any, int]]:
        """Set this uniform value for the given shader

        This is called at render-time to update the value...
        """
        location = shader.getLocation(mode, self.name, uniform=False)
        if location is not None and location != -1:
            vbo = self.buffer.bind(mode)
            resources.point_attribute(location, _FLOAT_ROWS[self.size], self.stride, self.offset)
            return (vbo, location)
        return None

    def renderPost(self, shader: Any, mode: Any,
                   token: Optional[tuple[Any, int]] = None) -> None:
        """Undo what :meth:`render` set up, given the token it returned

        The token is the (buffer, location) pair, or None when the shader had no
        such attribute and nothing was bound.  Callers that record the attribute
        into a vertex array object leave it alone instead: the pointer belongs to
        the object, and unbinding the object is what puts it away.
        """
        if token:
            vbo, location = token
            vbo.unbind()
            resources.disable_attribute(location)

    def bufferView(self) -> Any:
        """Retrieve a view of our buffer that is just this attribute's values"""
        if not self.buffer:
            raise AttributeError("No buffer currently")
        buffer = self.buffer.buffer
        # okay, now slice-and-dice it...
        # TODO: watch for cases where the buffer is something
        # other than the native-size?  Shouldn't be possible given
        # the typed nature of the buffer property.
        if self.bufferKey:
            # pull out just the first items (this property) from the
            # buffer, will *likely* want to collapse with .view() as well...
            return buffer[self.bufferKey][:, 0].view("%sf" % (self.size,))
        shape = buffer.shape
        offset = self.offset // buffer.itemsize
        stride = self.stride // buffer.itemsize
        # okay, are we a multi-dimensional buffer?
        if len(shape) == 2:
            if stride % shape[-1]:
                # is not evenly divisble...
                raise ValueError(
                    """Stride %s is not evenly divisible into matrix shape %s"""
                    % (stride, shape)
                )
            else:
                step = stride // shape[-1]
            # TODO: support higher-order shapes
            if step > 1:
                return buffer[::step, offset : offset + self.size]
            else:
                return buffer[:, offset : offset + self.size]
        elif len(shape) == 1:
            # we're a ravelled array...
            buffer = reshape(buffer, (-1, stride))
            return buffer[:, offset : offset + self.size]
        else:
            raise NotImplementedError(
                """Haven't implemented view support for N dimensional arrays"""
            )

    def boundingVolume(self, mode: Any) -> Any:
        """Calculate bounding volume of this attribute's current values"""
        current = boundingvolume.getCachedVolume(self)
        if current:
            return current
        try:
            buffer = self.bufferView()
        except AttributeError:
            bv = boundingvolume.BoundingVolume()
        else:
            bv = boundingvolume.AABoundingBox.fromPoints(buffer)
        return boundingvolume.cacheVolume(
            self,
            bv,
            (
                (self, None),
                (self, "buffer"),
                (self, "offset"),
                (self, "stride"),
                (self.buffer, "buffer"),
            ),
        )


class _Uniform(object):
    """Uniform common operations"""

    warned = False

    if TYPE_CHECKING:
        # What this mix-in needs of the node beside it, declared for a checker
        # and nothing else: both are VRML97 fields of the uniform nodes.
        name: Any
        value: Any

    def location(self, shader: Any, mode: Any) -> Any:
        """Get our location (-1 if not defined/used)"""
        return shader.getLocation(mode, self.name, uniform=True)

    def currentValue(self, shader: Any, mode: Any) -> Any:
        """Retrieve the current value for this item

        Is a customization point for uniforms that should be calculated on
        demand...
        """
        return self.value


class FloatUniform(_Uniform, shaders.FloatUniform):
    """Uniform (variable) binding for a shader"""

    NEED_TRANSPOSE: Optional[bool] = False

    if TYPE_CHECKING:
        #: The element shape and the ``glUniform*`` entry point, both filled in
        #: by :func:`_uniformCls` when it generates the concrete subclass.
        shape: tuple[int, ...]
        baseFunction: Any

    def render(self, shader: Any, mode: Any, location: Optional[int] = None) -> Any:
        """Set this uniform value for the given shader

        This is called at render-time to update the value...
        """
        if location is None:
            location = self.location(shader, mode)
        if location is not None and location != -1:
            value = self.currentValue(shader, mode)
            shape = value.shape
            shape_length = len(self.shape)
            if shape[-shape_length:] != self.shape:
                # uninitialized at the Python level, do not set...
                return None
            if shape[:-shape_length]:
                size = reduce(operator.mul, shape[:-shape_length])
            else:
                size = 1
            if self.NEED_TRANSPOSE is not None:
                return self.baseFunction(location, size, self.NEED_TRANSPOSE, value)
            else:
                return self.baseFunction(location, size, value)
        return None


class IntUniform(_Uniform, shaders.IntUniform):
    """Uniform (variable) binding for a shader (integer form)"""


class _TextureUniform(_Uniform):
    if TYPE_CHECKING:
        #: The ``glUniform1i`` the concrete sampler uniforms bind through.
        baseFunction: Any

    def bind(self, shader: Any, mode: Any, index: int) -> bool:
        location = shader.getLocation(mode, self.name, uniform=True)
        if location is not None and location != -1:
            value = self.currentValue(shader, mode)
            if value:
                self.baseFunction(location, index)
                return True
        return False


class TextureUniform(_TextureUniform, shaders.TextureUniform):
    """Uniform (variable) binding for a texture sampler"""

    baseFunction = staticmethod(_set_sampler)

    def render(self, shader: Any, mode: Any, index: int) -> bool:
        """Bind the actual uniform value"""
        location = shader.getLocation(mode, self.name, uniform=True)
        if location is not None and location != -1:
            value = self.currentValue(shader, mode)
            if value:
                self.baseFunction(location, index)
                resources.select_texture_unit(index)
                value.render(mode.visible, mode.lighting, mode)
                return True
        return False


class TextureBufferUniform(_TextureUniform, shaders.TextureBufferUniform):
    """Uniform (variable) finding for a VBO-based texture sampler"""

    baseFunction = staticmethod(_set_sampler)

    #: What each of the field's format names stores.
    FORMATS = {
        "R8": TextureFormat.R8_UNORM, "RG8": TextureFormat.RG8_UNORM, "RGBA8": TextureFormat.RGBA8_UNORM,
        "R16F": TextureFormat.R16_FLOAT, "RG16F": TextureFormat.RG16_FLOAT, "RGBA16F": TextureFormat.RGBA16_FLOAT,
        "R32F": TextureFormat.R32_FLOAT, "RG32F": TextureFormat.RG32_FLOAT, "RGBA32F": TextureFormat.RGBA32_FLOAT,
        "R32UI": TextureFormat.R32_UINT,
    }

    def get_format(self) -> TextureFormat:
        """The format the texels are read as"""
        return self.FORMATS[as_str(self.format)]

    def texture(self, mode: Any) -> Any:
        """The texture that views this buffer, made once on the mode"""
        texture = mode.cache.getData(self, "texture")
        if texture is None:
            texture = resources.new_texture(TextureKind.TEXEL_BUFFER)
            mode.cache.holder(self, texture, "texture")
        return texture

    def render(self, shader: Any, mode: Any, index: int = 0) -> bool:
        """Bind the actual uniform value"""
        location = shader.getLocation(mode, self.name, uniform=True)
        if location is not None and location != -1:
            value = self.currentValue(shader, mode)
            if value:
                self.baseFunction(location, index)
                texture = self.texture(mode)
                texture.bind(index)
                texture.attach_buffer(value.vbo(mode), self.get_format())
                return True
        return False


def _uniformCls(suffix: str) -> None:
    def buildCls(name: str, suffix: str, size: tuple[int, ...],
                 function: Any, base: type) -> None:
        if "m" in suffix:
            NEED_TRANSPOSE = False
        else:
            NEED_TRANSPOSE = None
        cls = type(
            name,
            (base,),
            {
                "suffix": suffix,
                "PROTO": name,
                "baseFunction": staticmethod(function),
                "shape": size,
                "NEED_TRANSPOSE": NEED_TRANSPOSE,
            },
        )
        globals()[name] = cls

    if suffix.startswith("m"):
        dimensions = suffix[1:]
        function = _matrix_function('mat' + dimensions)
        extent = [int(x) for x in dimensions.split("x")]
        if len(extent) == 1:
            extent = [extent[0], extent[0]]
        buildCls("FloatUniform" + suffix, suffix, tuple(extent), function,
                 FloatUniform)
    else:
        base: type
        if suffix.endswith("i"):
            base, prefix = IntUniform, "IntUniform"
        else:
            base, prefix = FloatUniform, "FloatUniform"
        function = _vector_function(_VECTOR_KINDS[suffix])
        buildCls(prefix + suffix, suffix, (int(suffix[:1]),), function, base)


FLOAT_UNIFORM_SUFFIXES = (
    "1f",
    "2f",
    "3f",
    "4f",
    "m2",
    "m3",
    "m4",
    "m2x3",
    "m3x2",
    "m2x4",
    "m4x2",
    "m3x4",
    "m4x3",
)
INT_UNIFORM_SUFFIXES = ("1i", "2i", "3i", "4i")
for suffix in FLOAT_UNIFORM_SUFFIXES + INT_UNIFORM_SUFFIXES:
    _uniformCls(suffix)


def prepare_shader_loading() -> None:
    """Make a background shader load's imports, here on the calling thread.

    The fetch runs on a loader thread, and a first-use import taken there is
    one nothing can interrupt -- see :mod:`OpenGLContext.loaders.background`.
    """
    import OpenGLContext.loaders.loader


class ShaderURLField(fieldtypes.MFString):
    """Field for managing interactions with a Shader's URL value"""

    fieldType = "MFString"

    def fset(self, client: Any, value: Any, notify: int = 1) -> Any:
        """Set the client's URL, then try to load the image"""
        value = super(ShaderURLField, self).fset(client, value, notify)
        if value:
            background.load_in_background(
                value, self.loadBackground, client, value,
                context.Context.allContexts,
                prepare=prepare_shader_loading,
            )
        return value

    def loadBackground(self, client: Any, url: Sequence[Any],
                       contexts: Sequence[Any]) -> None:
        """Fetch every fragment of the shader and join them into its source.

        The fragments are read one after another on the one loader thread: a
        shader is a handful of small files, and the pool already runs the
        shaders of a scene alongside each other.
        """
        overall: list[Any] = [self.subLoad(client, value) for value in url]
        result = [x for x in overall if x is not None]
        if len(result) == len(overall):
            client.source = "\n".join([as_str(r) for r in result])
            # TODO: make this an observation that causes the
            # contexts to redraw, *not* something the node does
            # explicitly...
            for c_holder in contexts:
                c = c_holder()
                if c:
                    c.triggerRedraw(1)
            return

    def subLoad(self, client: Any, urlFragment: Any) -> Optional[bytes]:
        """The bytes one of a shader's urls holds, or None where it has none."""
        from OpenGLContext.loaders.loader import Loader

        try:
            baseNode = protofunctions.root(client)
            if baseNode:
                baseURI = getattr(baseNode, "baseURI", None)
            else:
                baseURI = None
            result = Loader(urlFragment, baseURL=baseURI)
        except IOError:
            pass
        else:
            if result:
                baseURL, filename, file, headers = result
                with contextlib.closing(file):
                    return file.read()
        # should set client.image to something here to indicate
        # failure to the user.
        log.warning(
            """Unable to load any shader from the url %s for the node %s""",
            urlFragment,
            str(client),
        )
        return None


class GLSLImport(shaders.GLSLImport):
    """GLSL-based importable code library"""

    url = ShaderURLField("url", 1, list)


class GLSLShader(shaders.GLSLShader):
    """GLSL-based shader node"""

    url = ShaderURLField("url", 1, list)
    version = field.newField("version", "SFString", 1, "")
    compileLog = field.newField(" compileLog", "SFString", 0, "")

    def holderDepend(self, holder: Any) -> None:
        holder.depend(self, "source")
        holder.depend(self, "type")

    #: The stage each ``type`` names.
    STAGES = {"VERTEX": ShaderStage.VERTEX, "FRAGMENT": ShaderStage.FRAGMENT}

    def stage_source(self) -> Optional[tuple[ShaderStage, str]]:
        """The stage this shader is and its text, or None until its source and imports are loaded.

        Logs a ``type`` that is not a stage and answers None for it.
        """
        if not self.source:
            return None
        source = []
        if self.version:
            source.append(b"#version %s\n" % as_8_bit(self.version))
        for import_lib in self.imports:
            if not import_lib.source:
                return None
            source.extend([as_8_bit(x) for x in import_lib.source])
        if isinstance(self.source, (bytes, str)):
            source.append(as_8_bit(self.source))
        else:
            source.extend([as_8_bit(x) for x in self.source])
        stage = self.STAGES.get(self.type)
        if stage is None:
            log.error(
                "Unknown shader type: %s in %s",
                self.type,
                self,
            )
            return None
        return stage, b"".join(source).decode("utf-8", "replace")

    def visible(self, *args: Any, **named: Any) -> bool:
        return True


def engine_attributes() -> dict[str, int]:
    """The engine's vertex input names, each with the location it reads at in a program that links them

    ``aPosition``, ``aNormal`` and the rest, at the locations
    :mod:`OpenGLContext.scenegraph.vertexsemantics` declares, which is where
    every geometry node writes its arrays.
    """
    return {as_str(entry.attribute): entry.location for entry in vertexsemantics.SEMANTICS}


class ShaderInput(node.Node):
    """Which of the engine's vertex arrays one of a shader's inputs reads.

    Declared on a :class:`GLSLObject` when the shader calls an input something
    other than the engine's own name for it::

        GLSLObject(
            shaders = [ ... ],
            attributes = [
                ShaderInput( semantic='POSITION', name='vertexInput' ),
            ],
        )

    ``semantic`` is one of the glTF vertex semantics in
    :mod:`OpenGLContext.scenegraph.vertexsemantics`; ``name`` is what this
    shader declares. Entries apply *over* the engine's own names, so a shader
    that renames only its position still receives normals and texture
    coordinates by naming them ``aNormal`` and ``aTexCoord``.
    """

    PROTO = 'ShaderInput'
    semantic = field.newField('semantic', 'SFString', 1, 'POSITION')
    name = field.newField('name', 'SFString', 1, '')


class _GLSLObjectCache(object):
    shader = None
    locationMap = None


class GLSLObject(shaders.GLSLObject):
    """GLSL-based shader object (compiled set of shaders)"""

    IMPLEMENTATION = "GLSL"
    compileLog = field.newField(" compileLog", "SFString", 0, "")
    attributes = field.newField("attributes", "MFNode", 1, list)

    # we've manually chosen this implementation...
    def render(self, mode: Any, shader: Any = None) -> tuple[Any, ...]:
        """Render our shaders in the current mode"""
        renderer = mode.cache.getData(self)
        if renderer is None:
            renderer = self.compile(mode, shader)
            if renderer is False:
                log.warning(
                    """%s""",
                    self.compileLog,
                )
        if renderer not in (None, False):
            try:
                programs.use_program(renderer)
            except render_backend.current_gl().api_error:
                log.error(
                    """Failure compiling/linking: %s""",
                    "\n".join(
                        [
                            "%s: %s"
                            % (as_str(sh.url or sh.source), as_str(sh.compileLog))
                            for sh in self.shaders
                        ]
                    ),
                )
                raise
            else:
                for uniform in mode.uniforms:
                    uniform.render(self, mode)
                for uniform in self.uniforms:
                    try:
                        uniform.render(self, mode)
                    except Exception as err:
                        err.args += (uniform, self)
                        raise
                # TODO: retrieve maximum texture count and restrict to that...
                i = 0
                for texture in self.textures:
                    if texture.render(self, mode, i):
                        i += 1
        else:
            log.info(
                "Renderer for %s was null (likely loading): %s", self, self.compileLog
            )
            return True, True, True, None
        return True, True, True, renderer

    def holderDepend(self, holder: Any) -> Any:
        """Make this holder depend on our compilation vars"""
        for shader in self.shaders:
            # TODO: cache links...
            shader.holderDepend(holder)
        holder.depend(self, "shaders")
        return holder

    def compile(self, mode: Any, shader: Any = None) -> Any:
        """Compile into GLSL linked object

        The program's name; None while a shader's source is not loaded or a shader would not
        compile, False where the program would not link or validate.  The compiler's and
        linker's logs are in :attr:`compileLog` and the shader's own ``compileLog``.
        """
        holder = self.holderDepend(mode.cache.holder(self, None))
        # TODO: depend on shader.material as well...
        # TODO: the compiled shader needs to depend on *everything*
        # down the set of objects...
        stages = []
        for member in self.shaders:
            # TODO: cache links...
            found = member.stage_source()
            if found is not None:
                stages.append(found)
            elif member.source:
                log.warning(
                    "Failure compiling: %s\n%s",
                    as_str(member.compileLog),
                    member.url or "".join([as_str(s) for s in member.source]),
                )
                holder.data = None
                return None
        if len(stages) != len(self.shaders):
            log.debug("Not done loading shader source yet")
            holder.data = 0
            return None
        try:
            program = programs.create_program(
                programs.stage_description(*stages), self.attributeLocations())
        except ProgramError as err:
            if err.stage in ("link", "validate"):
                self.compileLog += """Link failure: %s""" % (err,)
                holder.data = False
                return False
            for member in self.shaders:
                if member.STAGES.get(member.type, ShaderStage.VERTEX).value == err.stage:
                    member.compileLog = str(err)
            log.warning("Failure compiling: %s", err)
            holder.data = None
            return None
        except ValueError as err:
            self.compileLog += """Shader set refused: %s""" % (err,)
            holder.data = None
            return None
        # A texture's binding asks the cache for this program's name.
        holder.data = program.id
        programs.use_program(program.id)
        # TODO: retrieve maximum texture count and restrict to that...
        i = 0
        for texture in self.textures:
            if texture.bind(self, mode, i):
                i += 1
        try:
            program.validate()
        except ProgramError as err:
            self.compileLog += """Validation failure: %s""" % (err,)
            program.delete()
            holder.data = False
            return False
        holder.data = program.id
        return program.id

    def attributeLocations(self) -> dict[str, int]:
        """Say where each vertex input arrives, before the program is linked.

        Every geometry node in the engine writes its arrays to the locations
        :mod:`OpenGLContext.scenegraph.vertexsemantics` declares, so a shader
        that spells its inputs with the engine's own names -- ``aPosition``,
        ``aNormal``, ``aTexCoord`` and the rest -- needs to declare nothing and
        receives them. ``self.attributes`` names the inputs this shader calls
        something else.

        A ``layout(location = ...)`` qualifier in the source outranks this
        (GLSL 3.30 4.3.8.2), so a shader that states its own locations keeps
        them.
        """
        found = engine_attributes()
        for declared in self.attributes:
            name = as_str(declared.name)
            if name:
                found[name] = vertexsemantics.location(as_str(declared.semantic))
        return found

    def program(self, mode: Any) -> Any:
        """Retrieve our program ID"""
        renderer = mode.cache.getData(self)
        if renderer is None:
            renderer = self.compile(mode)
        return renderer

    def renderPost(self, token: Any, mode: Any) -> None:
        """Post-render cleanup..."""
        if token:
            programs.use_program(0)
            # TODO: unbind our attributes...

    def getVariable(self, name: Any) -> Any:
        """Retrieve uniform/attribute by name"""
        name = as_str(name)
        for uniform in self.uniforms:
            if uniform.name == name:
                return uniform
        return None

    def getLocation(self, mode: Any, name: Any, uniform: bool = True) -> Any:
        """Retrieve attribute/uniform location"""
        name = as_str(name)
        locationMap = mode.cache.getData(self, "locationMap")
        if locationMap is None:
            locationMap = {}
            mode.cache.holder(self, locationMap, "locationMap")
            self.holderDepend(mode.cache.holder(self, locationMap, "locationMap"))
        try:
            return locationMap[name]
        except KeyError:
            program = self.program(mode)
            if program:
                try:
                    if uniform:
                        location = programs.uniform_location(program, name)
                    else:
                        location = programs.attribute_location(program, name)
                except render_backend.current_gl().api_error as err:
                    if getattr(err, 'err', None) in _INVALID_CALL:
                        self.compileLog += """Attribute access failure (%s): %s""" % (
                            name,
                            programs.info_log(program) if program else 'No program',
                        )
                        raise RuntimeError(self.compileLog) from err
                    raise
                locationMap[name] = location
                if location == -1:
                    log.info("Unable to resolve uniform name %s", as_str(name))
                return location
            else:
                raise RuntimeError(
                    "Attempting to get attribute/uniform from failed compile"
                ) from None

    def sortKey(self, mode: Any, matrix: Any) -> tuple[Any, ...]:
        """Produce the sorting key for this shape's appearance/shaders/etc"""
        # TODO: figure out how to handle
        return False, [], None


class Shader(shaders.Shader):
    """Shader is a programmable substitute for an Appearance node"""

    #: An appearance that draws its shape with a GLSL program of its own
    #: rather than the pass's; ``Appearance`` does not say so, and is False.
    bringsProgram = True

    current = field.newField(" current", "SFNode", 1, node.NULL)
    uniformIDs = None
    attributeIDs = None

    def render(self, mode: Any = None) -> tuple[Any, ...]:
        """Render the shader"""
        current = self.currentImplementation()
        if current:
            return tuple(current.render(mode, self))
        else:
            return True, True, True, None

    def currentImplementation(self) -> Any:
        current = self.current
        if not current:
            for object in self.objects:
                if object.IMPLEMENTATION == "GLSL":
                    self.current = current = object
        return self.current

    def renderPost(self, textureToken: Any = None, mode: Any = None) -> Any:
        """Cleanup after rendering of this node has completed"""
        if self.current:
            return self.current.renderPost(textureToken, mode)
        return None

    def drawProgram(self, mode: Any, shape: Any) -> Any:
        """The program a shape is drawn with, bound and given its uniforms

        A :class:`~OpenGLContext.passes.shaderpass.ShaderAppearanceProgram`
        the geometry draws into, or None while the program is not linked.
        """
        from OpenGLContext.passes.shaderpass import ShaderAppearanceProgram
        _lit, _textured, _alpha, token = self.render(mode)
        if not token:
            return None
        return ShaderAppearanceProgram(token)

    def releaseProgram(self, drawn: Any, mode: Any) -> None:
        """Undo what :meth:`drawProgram` bound for its shape"""
        self.renderPost(drawn.program, mode)

    def sortKey(self, mode: Any, matrix: Any) -> tuple[Any, ...]:
        """Produce the sorting key for this shape's appearance/shaders/etc"""
        current = self.currentImplementation()
        if current:
            return tuple(current.sortKey(mode, matrix))
        else:
            return (False, [], None)


class ShaderGeometry(shaders.ShaderGeometry):
    """Renderable geometry type using shaders"""

    def Render(self, mode: Any = None) -> Any:
        """Do run-time rendering of the Shape for the given mode"""
        if not self.attributes or not self.appearance:
            return None
        # What the pass expects bound for whatever it draws after this node;
        # our appearance's program replaces it for one draw and is put back.
        previous = mode.current_program() if hasattr(mode, 'current_program') else 0
        _, _, _, token = self.appearance.render(mode)
        if token is not None:
            try:
                current = self.appearance.current
                if not current:
                    return False
                self._renderAttributes(current, mode)
            finally:
                self.appearance.renderPost(token, mode)
                resources.unbind_buffer(BufferUsage.VERTEX)
                if previous:
                    programs.use_program(previous)

    def _renderAttributes(self, current: Any, mode: Any) -> Any:
        """Draw the slices with this shape's attributes bound.

        The attribute pointers are recorded into a vertex array object, which is
        where a core profile keeps them: there is no array state outside one, so
        ``glVertexAttribPointer`` with nothing bound is an invalid operation and
        the shape draws nothing.  Recording them once and re-binding the object
        also saves re-specifying every attribute on every frame.
        """
        program = current.program(mode)
        if not program:
            return False

        def build(_vao: Any) -> None:
            for attribute in self.attributes:
                attribute.render(current, mode)

        cached = shadergeometry.get_or_build_vao(
            self, program,
            tuple(attribute.buffer.vbo(mode) for attribute in self.attributes),
            build)
        transient = cached is None
        if cached is None:
            # Nowhere to keep one, so this VAO lives for this draw and is
            # deleted below; the attributes have to be specified again.
            vao = resources.create_vertex_array()
            vao.bind()
            build(vao)
        else:
            vao = cached
            vao.bind()
        try:
            if self.uniforms:
                for uniform in self.uniforms:
                    uniform.render(current, mode)
            if self.slices:
                # now iterate over our slices...
                for slice in self.slices:
                    for uniform in slice.uniforms:
                        uniform.render(current, mode)
                    draws.draw_arrays(PrimitiveTopology.TRIANGLE_LIST, slice.count, slice.offset)
            else:
                # TODO: don't currently have a good way to get
                # the proper dimension for the arrays...
                draws.draw_arrays(PrimitiveTopology.TRIANGLE_LIST, len(self.indices))
        finally:
            vao.unbind()
            if transient:
                vao.delete()

    def sortKey(self, mode: Any, matrix: Any) -> tuple[Any, ...]:
        """Produce the sorting key for this shape's appearance/shaders/etc"""
        # distance calculation...
        distance = polygonsort.distances(
            LOCAL_ORIGIN,
            modelView=matrix,
            projection=mode.getProjection(),
            viewport=mode.getViewport(),
        )[0]
        if self.appearance:
            key = self.appearance.sortKey(mode, matrix)
        else:
            key = (False, [], None)
        if key[0]:
            distance = -distance
        return tuple(key[0:2]) + (distance,) + tuple(key[1:])

    def boundingVolume(self, mode: Any) -> Any:
        """Create a bounding-volume object for this node

        This is our geometry's boundingVolume, with the
        addition that any dependent volume must be dependent
        on our geometry field.
        """
        bb = None
        for attrib in self.attributes:
            if attrib.isCoord:
                bv = attrib.boundingVolume(mode)
                if bv and bb:
                    bb = boundingvolume.AABoundingBox.union((bb, bv))
                elif bv:
                    bb = bv
        if not bb:
            # can't determine bounding box, so have to go with the
            # always-visible version...
            return boundingvolume.UnboundedVolume()
        return bb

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
            log.warning("""Failure during ShaderGeometry.inFrustum check for %r:\n%s""", self, tb)
            return None


class ShaderSlice(shaders.ShaderSlice):
    """Slice of a shader to render"""
