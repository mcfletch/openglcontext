"""Shader-based bitmap fonts using texture atlas.

This module provides a font provider that uses pre-rendered texture atlases
for text rendering, compatible with OpenGL core profile where GLUT bitmap
fonts and display lists are not available.

This serves as a fallback when glutfont is not available (non-GLUT contexts).
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from OpenGLContext import contextresources
from OpenGLContext.passes.drawingsize import output_viewport
from OpenGLContext.render import compat as render_compat
from OpenGLContext.render import resources
from OpenGLContext.render.compat import Feature, Primitive, TextureFunction
from OpenGLContext.render.device import DeviceUnavailable, TextureFormat, TextureKind
from OpenGLContext.scenegraph.text import fontprovider, font
from OpenGLContext.scenegraph.text.shadertext import ATLAS_SAMPLING
import numpy as np
import logging
import io

log = logging.getLogger(__name__)


def _delete_atlas(atlas: resources.TextureObject) -> None:
    atlas.delete()


#: Each font's atlas texture in each context, deleted with its font or its context.
_ATLASES = contextresources.ContextNames('_shaderfont_atlas', _delete_atlas)


class ShaderBitmapFont(font.NoDepthBufferMixIn, font.Font):
    """Shader-based bitmap font using texture atlas.

    This font renders text using textured quads with a pre-rendered
    font atlas, compatible with OpenGL core profile. The glyph metrics are
    read once; the atlas texture is made in each context that draws the font.
    """

    def __init__(self, fontStyle: Any = None, size: int = 16) -> None:
        """Initialize the shader bitmap font.

        Args:
            fontStyle: VRML FontStyle node (optional)
            size: Font size in pixels
        """
        self.fontStyle = fontStyle
        self._size = size
        self._initialized = False
        #: Set once the atlas could not be read, which is reported once and not tried again.
        self._failed = False
        self._atlas_module: Any = None
        self._atlas_image: Any = None

        # Atlas parameters (will be set from module)
        self._char_width = 0
        self._char_height = 0
        self._atlas_width = 0
        self._atlas_height = 0
        self._first_char = 32
        self._last_char = 126
        self._chars_per_row = 16

    def _ensure_initialized(self) -> bool:
        """Read the atlas's metrics and picture, once; False where there is no atlas."""
        if self._initialized:
            return True
        if self._failed:
            return False

        try:
            from OpenGLContext.scenegraph.text import fonts
            actual_size, module = fonts.get_closest_atlas(self._size)
            if module is None:
                log.error("No font atlas available")
                self._failed = True
                return False

            from PIL import Image
            image = np.array(Image.open(io.BytesIO(module.get_png_data())).convert('RGBA'), dtype=np.uint8)
        except Exception as e:
            log.error("Failed to initialize shader font: %s", e)
            self._failed = True
            return False
        self._atlas_module = module
        self._char_width = module.char_width
        self._char_height = module.char_height
        self._atlas_width = module.atlas_width
        self._atlas_height = module.atlas_height
        self._first_char = module.first_char
        self._last_char = module.last_char
        self._chars_per_row = module.chars_per_row
        self._atlas_image = image
        self._initialized = True
        return True

    def _texture(self) -> resources.TextureObject | None:
        """The atlas's texture in the current context, made on first use; None where the backend makes none."""
        entries = _ATLASES.entries(self)
        if entries is None:
            return None
        found: resources.TextureObject | None = entries.get('atlas')
        if found is None:
            try:
                found = resources.new_texture()
            except DeviceUnavailable:
                # A backend that is not driven by calls on a context measures the font and draws
                # it by other means; the glyph metrics are all it asks.
                return None
            found.specify(self._atlas_width, self._atlas_height, TextureFormat.RGBA8_UNORM, self._atlas_image)
            found.set_sampling(ATLAS_SAMPLING)
            found.unbind()
            entries['atlas'] = found
        return found

    @property
    def cell(self) -> tuple[int, int]:
        """The size of a character's cell in the atlas, in pixels; ``(0, 0)`` where the atlas is not available"""
        self._ensure_initialized()
        return self._char_width, self._char_height

    def createChar(self, char: str, mode: Any = None) -> tuple[None, font.CharacterMetrics]:
        """Create metrics for a character.

        Note: Unlike GLUT fonts, we don't use display lists.
        We just store the metrics for width calculation.
        """
        self._ensure_initialized()
        metrics = font.CharacterMetrics(
            char,
            self._char_width,
            self._char_height
        )
        # Return None for display list (we don't use them) and metrics
        return None, metrics

    def lists(self, value: str, mode: Any = None) -> list[int]:
        """Get display lists for value.

        For shader fonts, we don't use display lists.
        Return empty list - actual rendering is done differently.
        """
        return []

    def lineHeight(self, mode: Any = None) -> float:
        """Get the line height for this font."""
        self._ensure_initialized()
        return int(self._char_height * 1.2)

    def render(self, lines: Any, fontStyle: Any = None, mode: Any = None) -> None:
        """Render text lines.

        For shader-based rendering, we need to use the shader pipeline.
        """
        if not self._ensure_initialized():
            return

        if isinstance(lines, (bytes, str)):
            lines = self.toLines(lines, mode=mode)

        if fontStyle is None:
            fontStyle = self.fontStyle

        # Check if we're in shader mode
        shader_mode = getattr(mode, 'shader_mode', False)
        shader_program = getattr(mode, 'shader_program', None)

        if shader_mode and shader_program:
            self._render_shader(lines, fontStyle, mode, shader_program)
        else:
            # Legacy fallback - try to use glRasterPos/glBitmap style
            self._render_legacy(lines, fontStyle, mode)

    def _render_shader(self, lines: Any, fontStyle: Any, mode: Any,
                       shader_program: Any) -> None:
        """Render using shader pipeline."""
        from OpenGLContext.scenegraph.text.shadertext import get_text_renderer

        # Get viewport for coordinate conversion
        viewport = output_viewport(mode) if getattr(mode, 'viewport', None) is not None else None
        if viewport is None:
            return

        viewport_width = viewport[2]
        viewport_height = viewport[3]
        anchor = self.anchor(mode, viewport_width, viewport_height)
        if anchor is None:
            return

        text = '\n'.join(line.base for line in lines)
        renderer = get_text_renderer(self._char_height)
        renderer.render_text(
            text, anchor[0], anchor[1], shader_program,
            viewport_width, viewport_height,
            color=(1.0, 1.0, 1.0, 1.0)
        )

    @staticmethod
    def anchor(mode: Any, width: float, height: float) -> tuple[float, float] | None:
        """Where the node's origin falls in the viewport, in pixels from its bottom left.

        The glyphs are drawn upright from there, as ``glRasterPos`` and
        ``glBitmap`` draw a bitmap font: the origin moves with the node's
        transform, the glyphs face the viewer at their own size. None where
        the origin is behind the eye.
        """
        matrix = getattr(mode, 'matrix', None)
        projection = getattr(mode, 'projection', None)
        if matrix is None or projection is None:
            return None
        clip = np.array((0.0, 0.0, 0.0, 1.0)) @ np.asarray(matrix, 'd') @ np.asarray(
            projection, 'd')
        if clip[3] <= 1e-9:
            return None
        return ((clip[0] / clip[3] + 1.0) * 0.5 * float(width),
                (clip[1] / clip[3] + 1.0) * 0.5 * float(height))

    def _render_legacy(self, lines: Any, fontStyle: Any, mode: Any) -> None:
        """Render using legacy OpenGL (compatibility mode).

        This uses glRasterPos and textured quads for each character.
        """
        atlas = self._texture()
        if atlas is None:
            return

        compat = render_compat.of_mode(mode)
        compat.enable(Feature.BLEND)
        compat.set_blend_function('src-alpha', 'one-minus-src-alpha')
        resources.set_fixed_function_texturing(TextureKind.TEXTURE_2D, True)
        atlas.bind()
        # Modulate so the glyph alpha drives blending. Scene geometry (e.g.
        # textured Shapes) may leave the texture function as decal, which discards
        # the texture alpha and renders solid opaque cells instead of glyphs.
        compat.set_texture_function(TextureFunction.MODULATE)

        try:
            spacing = self.getSpacing(fontStyle=fontStyle, mode=mode)
            adjust = self.verticalAdjust(spacing, lines, fontStyle=fontStyle, mode=mode)

            compat.push_matrix()
            compat.translate(0, adjust, 0)

            for line in lines:
                height = line.height * spacing if fontStyle else line.height

                compat.push_matrix()
                for char in line.base:
                    self._draw_char_quad(char, compat)
                compat.pop_matrix()

                compat.translate(0, -height, 0)

            compat.pop_matrix()
        finally:
            atlas.unbind()
            resources.set_fixed_function_texturing(TextureKind.TEXTURE_2D, False)
            compat.disable(Feature.BLEND)

    def _draw_char_quad(self, char: str, compat: Any) -> None:
        """Draw a single character as a textured quad."""
        char_code = ord(char)
        if char_code < self._first_char or char_code > self._last_char:
            char_code = ord('?')

        char_idx = char_code - self._first_char
        col = char_idx % self._chars_per_row
        row = char_idx // self._chars_per_row

        # Texture coordinates
        u0 = col * self._char_width / self._atlas_width
        u1 = (col + 1) * self._char_width / self._atlas_width
        v0 = row * self._char_height / self._atlas_height
        v1 = (row + 1) * self._char_height / self._atlas_height

        # Draw quad
        w = self._char_width
        h = self._char_height

        compat.draw_immediate(
            Primitive.QUADS, ((0, 0), (w, 0), (w, h), (0, h)),
            texcoords=((u0, v1), (u1, v1), (u1, v0), (u0, v0)))

        compat.translate(w, 0, 0)

    def leftJustify(self, lines: Any, fontStyle: Any, mode: Any = None) -> None:
        """Left-justify text."""
        self.render(lines, fontStyle, mode)

    def centerJustify(self, lines: Any, fontStyle: Any, mode: Any = None) -> None:
        """Center-justify text."""
        # TODO: proper center justification
        self.render(lines, fontStyle, mode)

    def rightJustify(self, lines: Any, fontStyle: Any, mode: Any = None) -> None:
        """Right-justify text."""
        # TODO: proper right justification
        self.render(lines, fontStyle, mode)


class _ShaderFontProvider(fontprovider.FontProvider):
    """Font provider using shader-based texture atlas fonts.

    This provider creates ShaderBitmapFont instances as a fallback
    when GLUT fonts are not available, and is required for core profile
    contexts where legacy GL functions are not available.
    """
    format = "bitmap"
    shader_compatible = True  # Mark as compatible with core profile/shader mode
    scale = 12  # Points to pixels

    # Available sizes from font atlas
    available_sizes = [12, 16, 24, 32, 48]

    def create(self, fontStyle: Any, mode: Any = None) -> ShaderBitmapFont:
        """Create a new font for the given fontStyle and mode."""
        size = self._get_size(fontStyle)

        # Check for existing font
        fontHash = ('shader', size)
        if fontHash in self.fonts:
            current: ShaderBitmapFont = self.fonts[fontHash]
            self.addFont(fontStyle, current)
            return current

        # Create new font
        shaderFont = ShaderBitmapFont(fontStyle, size=size)
        self.addFont(fontStyle, shaderFont)
        self.fonts[fontHash] = shaderFont
        return shaderFont

    def _get_size(self, fontStyle: Any) -> int:
        """Get appropriate font size for fontStyle."""
        if fontStyle and hasattr(fontStyle, 'size'):
            target = int(fontStyle.size * self.scale)
        else:
            target = 12

        # Find closest available size
        diffs = [abs(target - s) for s in self.available_sizes]
        best_idx = diffs.index(min(diffs))
        return self.available_sizes[best_idx]

    def key(self, fontStyle: Any = None) -> Any:
        """Calculate font key for caching."""
        if not fontStyle:
            return None
        return (
            tuple(fontStyle.family) if fontStyle.family else (),
            fontStyle.size,
        )

    def enumerate(self, mode: Any = None) -> Iterable[str]:
        """Enumerate available fonts."""
        return ['SANS', 'SERIF', 'TYPEWRITER']


# Create singleton provider
ShaderFontProvider = _ShaderFontProvider()


def register() -> None:
    """Register the shader font provider.

    Call this to make shader fonts available as a bitmap font provider.
    """
    ShaderFontProvider.registerProvider(ShaderFontProvider)


def is_available() -> bool:
    """Check if shader fonts are available (font atlas exists)."""
    try:
        from OpenGLContext.scenegraph.text import fonts
        _, module = fonts.get_closest_atlas(16)
        return module is not None
    except ImportError:
        return False


# Auto-register if font atlases are available
if is_available():
    register()
