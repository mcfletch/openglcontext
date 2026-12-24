"""What a core-profile flat pass reads from the context: shadows, lights and instancing

:class:`FlatPass` is the base of :class:`~OpenGLContext.passes.pbrpass.PBRPass`,
which draws every core-profile context;
:mod:`OpenGLContext.passes.flatcompat` is the compatibility profile's.
"""
from typing import Any, Optional

from OpenGLContext import renderoptions
from OpenGLContext.passes.lightchoice import MAX_SHADED_LIGHTS
from . import _flat
from .shadowmixin import ShadowMapMixin
import logging
log = logging.getLogger(__name__)


class FlatPass(ShadowMapMixin, _flat.FlatPass):
    """A flat rendering pass drawing with shaders, with shadow maps.

    Rendering Attributes:
        use_shaders -- Set True to enable shader-based rendering
        shader_mode -- True during shader render passes
        shader_program -- the SceneShaderProgram a subclass's pass draws with

        visible -- whether we are currently rendering a visible pass
        transparent -- whether we are currently doing a transparent pass
        lighting -- whether we currently are rendering a lit pass
        context -- context for which we are rendering
        cache -- cache of the context for which we are rendering
        projection -- projection matrix of current view platform
        modelView -- model-view matrix of current view platform
        viewport -- 4-component viewport definition for current context
        frustum -- viewing-frustum definition for current view platform
    """
    # Enable shader-based rendering by default for core profile compatibility
    # Set to False to use legacy fixed-function rendering (not recommended for core profile)
    use_shaders: bool = True

    # Per-instance overrides. None means "ask the context definition", which is
    # what lets a settings screen turn shadows off mid-session; an assignment
    # (pass.use_shadows = False) pins this pass and outranks the field.
    _use_shadows: Optional[bool] = None
    _shadow_soft: Optional[bool] = None

    @property
    def use_shadows(self) -> bool:
        """Whether this pass renders shadow maps (ContextDefinition.shadows)."""
        if self._use_shadows is not None:
            return self._use_shadows
        return bool(self.frameAnswer('shadows', lambda: renderoptions.flag(self, 'shadows', renderoptions.env_flag_once(
            'OPENGLCONTEXT_SHADOWS', True))))

    @use_shadows.setter
    def use_shadows(self, value: bool) -> None:
        self._use_shadows = bool(value)

    @property
    def shadow_soft(self) -> bool:
        """PCSS contact-hardening shadows (ContextDefinition.shadowsSoft)."""
        if self._shadow_soft is not None:
            return self._shadow_soft
        return renderoptions.flag(
            self, 'shadowsSoft',
            renderoptions.env_flag_once('OPENGLCONTEXT_SHADOWS_SOFT', False))

    @shadow_soft.setter
    def shadow_soft(self, value: bool) -> None:
        self._shadow_soft = bool(value)

    def maxLights(self, ceiling: int) -> int:
        """Lights to shade this frame: `ceiling`, or fewer if asked.

        ``maximumLights`` asks, and ``OPENGLCONTEXT_MAXIMUM_LIGHTS`` where the
        field was never set. A scene can carry more lights than a weak GPU
        should shade, and lighting with fewer of them buys back the frame.
        """
        def asked() -> int:
            default = renderoptions.env_number_once('OPENGLCONTEXT_MAXIMUM_LIGHTS', MAX_SHADED_LIGHTS, integer=True)
            return int(renderoptions.number(self, 'maximumLights', default))
        return max(0, min(int(ceiling), int(self.frameAnswer('maximumLights', asked))))

    def instanceMinimum(self) -> int:
        """Smallest group worth collapsing into one instanced draw.

        A method rather than a class attribute assigned at import: read at
        import the variable is settled before a test -- or an application --
        has had a chance to set it, and nothing can reach it afterwards.
        """
        return int(renderoptions.env_number_once(
            'OPENGLCONTEXT_INSTANCE_MIN', 4, integer=True))
