"""VRML97's and X3D's ``Fog`` node

Bound, it fades the scene into :attr:`Fog.color` over
:attr:`Fog.visibilityRange`.

**Why a node rather than a number on the context.** Fog is a property of the
place the camera is standing in, and a place is a thing a scene *contains* --
so it binds, stacks and travels with a transform exactly as ``Background`` and
``Viewpoint`` do.  Being under water, inside a smoke-filled room and out in
clear air are three fogs in one scene, and only one applies at a time.

**Two curves that are not approximations of each other.** ``LINEAR`` fades in
proportion to distance; ``EXPONENTIAL`` hangs back and then closes in.  Both
reach total obscurity at ``visibilityRange``, so an author choosing between them
is choosing the shape of the fade and not its extent.  A single density number
could express only one of them, which is why the mode reaches the shader.

Reference:
    ISO/IEC 14772-1:1997 (VRML97) 6.19 ``Fog``
    https://www.web3d.org/documents/specifications/14772/V2.0/part1/nodesRef.html#Fog
"""

from __future__ import annotations

from typing import Any, NamedTuple, Optional

import numpy as np
from vrml import field
from vrml.vrml97 import basenodes
from vrml.x3d import nodes as x3d
from vrml.x3d import binding

from OpenGLContext.scenegraph import bindable

#: No fog: what a node with no ``visibilityRange`` produces, and the value the
#: shader is left at for a scene that has none.
FOG_NONE = 0

#: Exponential fog by *density* rather than by range -- ``1 - exp(-density d)``.
#: Not one of VRML97's, and kept because it is the aerial-perspective curve the
#: terrain and vegetation shaders already use, where the parameter that means
#: something is a density per unit rather than a distance to nothing.
FOG_DENSITY = 1

#: VRML97 ``LINEAR``: fades in proportion to distance, gone at the range.
FOG_LINEAR = 2

#: VRML97 ``EXPONENTIAL``: hangs back, then closes in, gone at the range.
FOG_EXPONENTIAL = 3

#: The optical depth ``extinction * visibilityRange`` volumetric fog takes where a Fog has no extinction of its own:
#: a surface at the visibility range keeps ``exp(-4)``, 2 per cent, of its light.
EXTINCTION_AT_RANGE = 4.0

#: ``fogType`` as the specification spells it, to the code the shader takes.
FOG_TYPES = {'LINEAR': FOG_LINEAR, 'EXPONENTIAL': FOG_EXPONENTIAL}


class FogCurve(object):
    """The fade a Fog or LocalFog gives the shader, from its fields"""

    color: Any
    fogType: Any
    visibilityRange: Any

    def fogParameters(self, matrix: Any) -> tuple[int, float, tuple[float, float, float]]:
        """``(mode, density, colour)`` for the shader, from a world matrix.

        ``density`` is the **reciprocal of the visible range**, which is one
        number that serves both curves: the shader multiplies it by a
        fragment's eye distance to get how far through the fog that fragment
        lies, and each curve reads that fraction its own way.

        The scale is taken from the accumulated matrix, because the range is in
        local coordinates.  A uniform scale is what a fog is placed under in
        practice; a non-uniform one has no single answer and its longest axis is
        used, which errs toward *less* fog rather than toward a scene that
        vanishes.
        """
        visibility = float(self.visibilityRange) * _scale_of(matrix)
        if visibility <= 0.0:
            return (FOG_NONE, 0.0, self._color())
        mode = FOG_TYPES.get(str(self.fogType).upper(), FOG_LINEAR)
        return (mode, 1.0 / visibility, self._color())

    def _color(self) -> tuple[float, float, float]:
        red, green, blue = (float(value) for value in self.color[:3])
        return (red, green, blue)


class Aerial(NamedTuple):
    """How the medium looks beyond the froxel grid (:mod:`OpenGLContext.passes.atmosphere`): the fields of a Fog that set aerial perspective."""

    #: The share of the haze's radiance, from the sky or from the medium's own colour, that the medium beyond the grid scatters
    #: toward the eye; 0 continues the last slice of the grid instead.
    strength: float = 1.0
    #: A multiple of the extinction beyond the grid.
    distance_scale: float = 1.0
    #: Whether the haze takes its colour from the sky's radiance in the direction of the ray, and not from the medium.
    from_sky: bool = True
    #: A multiple of the light of the brightest directional light scattered toward the eye beyond the grid.
    sun_glow: float = 1.0
    #: The Henyey-Greenstein anisotropy of the sun's glow, 0 to 0.99.
    sun_anisotropy: float = 0.8


#: The values ``hazeSource`` takes: the sky's radiance, or the medium's own colour and ambient radiance.
HAZE_SOURCES = ('sky', 'color')


class VolumetricMedium(NamedTuple):
    """What volumetric fog scatters in: extinction in 1/m, scattering colour, anisotropy, ambient radiance, falloff in 1/m above a height in m."""

    extinction: float
    color: tuple[float, float, float]
    anisotropy: float
    ambient: float
    height_falloff: float
    base_height: float
    #: The medium beyond the grid.
    aerial: Aerial = Aerial()


class Fog(FogCurve, basenodes.Fog):
    """A volume of coloured haze the camera is standing in.

    ``visibilityRange`` is the distance at which an object is completely
    obscured, **in this node's own coordinate system** -- so a transform above
    it scales the range, which is what lets one authored fog serve a model
    placed at two sizes.  0, the default, is no fog at all.
    """

    PROTO = 'Fog'
    bound = bindable.bound_field()
    #: The metadata set an X3D document carries the fields X3D's node lacks in
    #: (`vrml.x3d.extension`).
    x3dExtension = 'OpenGLContext'

    #: The medium of volumetric fog (``volumetricFog`` on the context's definition), in this node's own coordinates:
    #: the extinction at ``baseHeight`` in 1/m, where 0 takes it from ``visibilityRange`` as ``4 / visibilityRange``,
    #: so that a surface at the visibility range keeps 2 per cent of its light.
    extinction = field.newField('extinction', 'SFFloat', 1, 0.0)
    #: The Henyey-Greenstein anisotropy of the medium's scattering, -1 to 1: 0 scatters evenly, positive scatters
    #: toward where the light is going, which makes the shafts of a light seen against its glare.
    anisotropy = field.newField('anisotropy', 'SFFloat', 1, 0.4)
    #: The radiance, in the units of a light's intensity, that the medium scatters evenly from every direction,
    #: tinted by ``color``.
    ambientIntensity = field.newField('ambientIntensity', 'SFFloat', 1, 0.1)
    #: How fast the extinction falls above ``baseHeight``, in 1/m: it is multiplied by ``exp(-heightFalloff * h)``
    #: for h metres above it. 0 is a medium of one density at every height.
    heightFalloff = field.newField('heightFalloff', 'SFFloat', 1, 0.0)
    #: The height the medium has its full extinction at and below, along the up axis (y).
    baseHeight = field.newField('baseHeight', 'SFFloat', 1, 0.0)
    #: Aerial perspective, 0 and up: how much of the haze's radiance the medium scatters toward the eye beyond the volumetric
    #: grid, and in the last half of its range, where the grid hands over to it. Distant surfaces take on the haze's colour as the
    #: medium's optical depth to them grows. 0 continues the grid's last slice to the surface.
    aerialPerspective = field.newField('aerialPerspective', 'SFFloat', 1, 1.0)
    #: A multiple of the medium's extinction beyond the grid, 0 and up: above 1 hazes the distance faster than the near air.
    aerialDistanceScale = field.newField('aerialDistanceScale', 'SFFloat', 1, 1.0)
    #: Where the haze's radiance comes from: ``sky`` takes the radiance of the environment in the direction of the ray, blurred and
    #: held at or above the horizon, and ``color`` takes ``color`` times ``ambientIntensity``, as the grid's cells are lit.
    hazeSource = field.newField('hazeSource', 'SFString', 1, 'sky')
    #: A multiple of the light the brightest directional light scatters toward the eye through the medium beyond the grid, 0 and up.
    sunGlow = field.newField('sunGlow', 'SFFloat', 1, 1.0)
    #: The Henyey-Greenstein anisotropy of the sun's glow, 0 to 0.99: the nearer 1, the tighter the glow about the sun.
    sunGlowAnisotropy = field.newField('sunGlowAnisotropy', 'SFFloat', 1, 0.8)

    UI_HINTS = {
        'color': {'label': 'Colour'},
        'visibilityRange': {'label': 'Visible to (m)', 'minimum': 0.0,
                            'maximum': 1000.0, 'step': 1.0},
        'fogType': {'label': 'Fade', 'options': ('LINEAR', 'EXPONENTIAL'),
                    'optionLabels': ('Steady', 'Closing in')},
        'extinction': {'label': 'Extinction (1/m)', 'minimum': 0.0, 'maximum': 1.0, 'step': 0.001},
        'anisotropy': {'label': 'Anisotropy', 'minimum': -0.99, 'maximum': 0.99, 'step': 0.05},
        'ambientIntensity': {'label': 'Ambient light', 'minimum': 0.0, 'maximum': 10.0, 'step': 0.05},
        'heightFalloff': {'label': 'Height falloff (1/m)', 'minimum': 0.0, 'maximum': 1.0, 'step': 0.005},
        'baseHeight': {'label': 'Base height (m)', 'step': 1.0},
        'aerialPerspective': {'label': 'Aerial perspective', 'minimum': 0.0, 'maximum': 2.0, 'step': 0.05},
        'aerialDistanceScale': {'label': 'Distance haze scale', 'minimum': 0.0, 'maximum': 8.0, 'step': 0.1},
        'hazeSource': {'label': 'Haze colour from', 'options': HAZE_SOURCES, 'optionLabels': ('The sky', 'The fog colour')},
        'sunGlow': {'label': 'Sun glow', 'minimum': 0.0, 'maximum': 4.0, 'step': 0.05},
        'sunGlowAnisotropy': {'label': 'Sun glow tightness', 'minimum': 0.0, 'maximum': 0.99, 'step': 0.05},
    }

    def volumetricMedium(self, matrix: Any) -> Optional[VolumetricMedium]:
        """The medium volumetric fog scatters in, from a world matrix.

        Extinction and falloff are per metre of the world and the base height is a world height, so a transform above
        the node scales them as it scales ``visibilityRange``. None where the node has neither an extinction nor a
        visibility range.
        """
        scale = _scale_of(matrix)
        extinction = float(self.extinction)
        if extinction <= 0.0:
            visibility = float(self.visibilityRange) * scale
            if visibility <= 0.0:
                return None
            extinction = EXTINCTION_AT_RANGE / visibility
        else:
            extinction = extinction / max(scale, 1e-9)
        base = float(np.asarray(matrix, dtype='d')[3, 1]) + float(self.baseHeight) * scale
        return VolumetricMedium(
            extinction, self._color(), min(max(float(self.anisotropy), -0.99), 0.99), max(float(self.ambientIntensity), 0.0),
            max(float(self.heightFalloff), 0.0) / max(scale, 1e-9), base, self.aerial())

    def aerial(self) -> Aerial:
        """The fields of the medium beyond the grid, each held to the range it is defined over; a non-finite value is the field's default."""
        defaults = Aerial()
        return Aerial(
            _finite(self.aerialPerspective, defaults.strength, 0.0, 8.0),
            _finite(self.aerialDistanceScale, defaults.distance_scale, 0.0, 64.0),
            str(self.hazeSource).lower() != 'color',
            _finite(self.sunGlow, defaults.sun_glow, 0.0, 16.0),
            _finite(self.sunGlowAnisotropy, defaults.sun_anisotropy, 0.0, 0.99))


class LocalFog(FogCurve, x3d.LocalFog):
    """X3D's LocalFog: fog for its parent group's children alone

    Enabled, it fogs the siblings in its parent group and their descendants
    in place of the scene's bound Fog (:mod:`OpenGLContext.passes.localfog`),
    with the same fields and curves as a :class:`Fog`.
    """

    PROTO = 'LocalFog'


def _finite(value: Any, fallback: float, low: float, high: float) -> float:
    """``value`` held between ``low`` and ``high``, or ``fallback`` where it is not a finite number."""
    number = float(value)
    return min(max(number, low), high) if np.isfinite(number) else fallback


def _scale_of(matrix: Any) -> float:
    """The longest axis scale of a row-vector world matrix."""
    rows = np.asarray(matrix, dtype='d')[:3, :3]
    return float(max(np.linalg.norm(row) for row in rows))


def bound_fog(paths: Any) -> Optional[Any]:
    """The bound ``Fog`` path among ``paths``, or None.

    The fog on top of the scene's stack that a path reaches; with none, the
    first whose ``bound`` is set, else the first path's
    (:func:`OpenGLContext.scenegraph.bindable.current_path`).
    """
    return bindable.current_path(list(paths or ()))
