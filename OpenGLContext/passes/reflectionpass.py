"""Planar reflections as the OpenGL pass draws them.

:class:`ReflectionsMixin` gives the pass its
:class:`~OpenGLContext.passes.glmirrors.Mirrors`, and the methods that draw
through it. It is composed into the pass through the effects mixin.
See docs/reflections.rst.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional

from OpenGLContext.passes.disposal import PassResources
from OpenGLContext.passes.glmirrors import Mirrors

if TYPE_CHECKING:
    from OpenGLContext.passes.flateffects import Lighting
    from OpenGLContext.passes.reflectiontiles import Budget

__all__ = ('ReflectionsMixin',)


class ReflectionsMixin(PassResources):
    """A frame's planar reflections, drawn before its views and read by its mirrors."""

    _mirrors: Optional[Mirrors] = None
    #: The lookup the program was last given, so a run of shapes that are not
    #: mirrors sets nothing; and the same for the probe a mirror reads in place
    #: of a view. :class:`~OpenGLContext.passes.variantdraw.VariantSelection`
    #: swaps both with the program.
    _reflection_applied: Any = None
    _probe_applied: Any = None
    #: True while a draw is made in an unmirrored camera's eye space for
    #: views that are mirrored, which turns every triangle's winding over
    #: without the modelview's determinant saying so.
    mirroredDraw = False

    @property
    def mirrors(self) -> Mirrors:
        """The pass's planar reflections, made on first use."""
        found = self._mirrors
        if found is None:
            found = self._mirrors = Mirrors(self)
        return found

    def disposeResources(self) -> None:
        """Release what the reflections hold."""
        if self._mirrors is not None:
            self._mirrors.release()
        super().disposeResources()

    def planarReflectionsEnabled(self) -> bool:
        """Whether mirrors and water reflect the scene this frame (:meth:`Mirrors.planarReflectionsEnabled
        <OpenGLContext.passes.glmirrors.Mirrors.planarReflectionsEnabled>`).
        """
        return self.mirrors.planarReflectionsEnabled()

    def reflectsScene(self) -> bool:
        """Whether this frame may draw reflections (:meth:`Mirrors.reflectsScene
        <OpenGLContext.passes.glmirrors.Mirrors.reflectsScene>`).
        """
        return self.mirrors.reflectsScene()

    def reflectionBudget(self) -> "Budget":
        """The most this frame's reflections may cost (:meth:`Mirrors.reflectionBudget
        <OpenGLContext.passes.glmirrors.Mirrors.reflectionBudget>`).
        """
        return self.mirrors.reflectionBudget()

    def reflectionAtlasSize(self) -> tuple[int, int]:
        """The reflection atlas's size in texels (:meth:`Mirrors.reflectionAtlasSize
        <OpenGLContext.passes.glmirrors.Mirrors.reflectionAtlasSize>`).
        """
        return self.mirrors.reflectionAtlasSize()

    def reflectionShare(self) -> float:
        """The atlas's share of the window's pixels (:meth:`Mirrors.reflectionShare
        <OpenGLContext.passes.glmirrors.Mirrors.reflectionShare>`).
        """
        return self.mirrors.reflectionShare()

    def renderReflections(self, frames: list[Any], lighting: Optional[Lighting] = None) -> None:
        """Draw this frame's reflections into the atlas (:meth:`Mirrors.draw
        <OpenGLContext.passes.glmirrors.Mirrors.draw>`).
        """
        self.mirrors.draw(frames, lighting)

    def sceneMirrors(self) -> Any:
        """Indices into this frame's gather of the shapes that are mirrors (:meth:`Mirrors.sceneMirrors
        <OpenGLContext.passes.glmirrors.Mirrors.sceneMirrors>`).
        """
        return self.mirrors.sceneMirrors()

    def mirrorsIn(self, frame: Any) -> list[Any]:
        """The scene's mirrors inside a mirror view's frustum (:meth:`Mirrors.mirrorsIn
        <OpenGLContext.passes.glmirrors.Mirrors.mirrorsIn>`).
        """
        return self.mirrors.mirrorsIn(frame)

    def mirrorContents(self, frame: Any, texels: float = 0.0) -> list[Any]:
        """What a mirror view's frame draws (:meth:`Mirrors.mirrorContents
        <OpenGLContext.passes.glmirrors.Mirrors.mirrorContents>`).
        """
        return self.mirrors.mirrorContents(frame, texels)

    def mirrorFrames(self, plan: Any) -> list[Any]:
        """A view frame per mirror view of ``plan`` (:meth:`Mirrors.mirrorFrames
        <OpenGLContext.passes.glmirrors.Mirrors.mirrorFrames>`).
        """
        return self.mirrors.mirrorFrames(plan)

    def applyPlanarReflection(self, shader: Any, record: Any, program: Any = None) -> None:
        """Have the shape about to be drawn read its reflection, or none (:meth:`Mirrors.applyPlanarReflection
        <OpenGLContext.passes.glmirrors.Mirrors.applyPlanarReflection>`).
        """
        self.mirrors.applyPlanarReflection(shader, record, program)

    def clearPlanarReflection(self) -> None:
        """Nothing reads a reflection until the next view says what it reads (:meth:`Mirrors.clearPlanarReflection
        <OpenGLContext.passes.glmirrors.Mirrors.clearPlanarReflection>`).
        """
        self.mirrors.clearPlanarReflection()
