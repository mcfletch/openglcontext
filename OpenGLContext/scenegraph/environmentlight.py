"""X3D's EnvironmentLight as the scene's image-based light

``diffuseCoefficients`` are glTF's ``irradianceCoefficients`` (X3D 4.1,
17.4): nine RGB spherical-harmonic coefficients of the irradiance, up to l=2,
here multiplied by the light's ``color``. :meth:`EnvironmentLight.imageLight`
is the :class:`~OpenGLContext.scenegraph.imagebasedlight.ImageBasedLight` the
render pass lights the scene with, with the light's ``intensity`` and
``rotation``.

``specularTexture``, a ``ComposedCubeMapTexture`` or ``ImageCubeMapTexture``,
is the environment surfaces reflect: its faces decoded from sRGB to linear
light, which the render pass GGX-filters for each roughness as it uploads
them (:attr:`ImageBasedLight.prefiltered` is false), as X_ITE does. ``diffuseTexture`` is the irradiance (over pi, so a white face
lights a white surface fully), read as its spherical-harmonic fit. The
irradiance is the ``diffuseCoefficients`` where there are nine of them, else
the diffuse cube map's, else the specular cube map convolved. Without a
specular cube map the one specular level is the irradiance, so smooth
surfaces reflect a blurred environment. All multiply by ``color``.

A ``GeneratedCubeMapTexture`` as ``specularTexture`` is the scene drawn from
the light's ``origin``, in its own coordinates, as X_ITE draws it: the render
pass draws it as its ``update`` says and convolves each drawing into the
environment (:meth:`IBLProbe.convolve_scene
<OpenGLContext.passes.ibl.IBLProbe.convolve_scene>`), turned by ``rotation``
and scaled by ``color`` times ``intensity``. The light's image-based light
then carries it as :attr:`ImageBasedLight.generated`. Where ``global`` is
false the light lights only its parent group's descendants
(:meth:`ZonesMixin.environmentScopes
<OpenGLContext.passes.zonepass.ZonesMixin.environmentScopes>`).
"""
from __future__ import annotations

import math
from typing import Any, Optional

import numpy as np
from vrml import cache, protofunctions
from vrml.x3d import nodes as x3d

from OpenGLContext import quaternion
from OpenGLContext.scenegraph.imagebasedlight import ImageBasedLight, _rotation_matrix, sh_fit

__all__ = ['EnvironmentLight', 'IMAGE_LIGHT_KEY', 'IRRADIANCE_BANDS']

#: Where an EnvironmentLight keeps its ImageBasedLight, in vrml's cache.
IMAGE_LIGHT_KEY = 'environment-image-light'

#: The width of the specular level made from the coefficients.
SPECULAR_SIZE = 16


class EnvironmentLight(x3d.EnvironmentLight):
    """X3D's EnvironmentLight, lighting the scene from its coefficients"""

    def imageLight(self) -> Optional[ImageBasedLight]:
        """The image-based light this is drawn as; None where it is off or has
        neither coefficients nor a cube map with faces

        Kept in vrml's cache until a field of this light, or a face of one of
        its cube maps, is set.
        """
        held = cache.CACHE.getData(self, IMAGE_LIGHT_KEY)
        if held is None:
            held = (self._build(),)
            holder = cache.CACHE.holder(self, held, IMAGE_LIGHT_KEY)
            for declared in protofunctions.getFields(self):
                if not declared.name.startswith(' '):
                    holder.depend(self, declared)
            for texture in (self.diffuseTexture, self.specularTexture):
                depend = getattr(texture, 'dependFaces', None)
                if depend is not None:
                    depend(holder)
        found: Optional[ImageBasedLight] = held[0]
        return found

    def placed(self, path: Any) -> Optional[ImageBasedLight]:
        """:meth:`imageLight`, turned by the rotation of the transforms above this light on ``path``

        The environment is in the light's own coordinates, so a ``Transform``
        above it turns it: its ``rotation`` is applied first and the path's
        after. The light's rotation is set only where the turn differs from
        the one it has, so a still scene sets nothing and the probe is
        not asked to take the light again. A light with a generated cube map
        is returned as it is, and so is one whose ``path`` has no transforms
        to read.
        """
        light = self.imageLight()
        matrix_of = getattr(path, 'transformMatrix', None)
        if light is None or light.generated is not None or matrix_of is None:
            return light
        parents = np.asarray(matrix_of(translate=False, scale=False, rotate=True), np.float64)[:3, :3]
        own = _rotation_matrix(_quaternion(self.rotation)).T
        w, x, y, z = quaternion.fromMatrix(own @ parents).internal
        wanted = np.array([x, y, z, w])
        held = np.asarray(light.rotation, np.float64)
        if not (np.allclose(held, wanted, atol=1e-9) or np.allclose(held, -wanted, atol=1e-9)):
            light.rotation = tuple(float(value) for value in wanted)
        return light

    def generatedSource(self) -> Any:
        """The ``GeneratedCubeMapTexture`` that is ``specularTexture``, or None"""
        texture = self.specularTexture
        return texture if isinstance(texture, x3d.GeneratedCubeMapTexture) else None

    def _build(self) -> Optional[ImageBasedLight]:
        if not self.on:
            return None
        if self.generatedSource() is not None:
            return self._generated()
        colour = np.asarray(self.color, np.float64)[:3]
        values = np.asarray(self.diffuseCoefficients, dtype=np.float64).ravel()
        specular = _linear_faces(self.specularTexture)
        diffuse = _linear_faces(self.diffuseTexture)
        if len(values) >= 27:
            coefficients = values[:27].reshape(9, 3)
        elif diffuse is not None:
            coefficients = sh_fit(diffuse) * math.pi
        elif specular is not None:
            coefficients = sh_fit(specular) * IRRADIANCE_BANDS[:, None]
        else:
            return None
        coefficients = coefficients * colour
        light = ImageBasedLight(intensity=float(self.intensity),
                                rotation=_quaternion(self.rotation),
                                irradianceCoefficients=[tuple(row) for row in coefficients],
                                specularImageSize=SPECULAR_SIZE)
        if specular is not None:
            light.specular = [[face * colour for face in specular]]
            light.specularImageSize = int(specular[0].shape[0])
            light.prefiltered = False
        else:
            # The specular level is the irradiance unturned and at unit
            # intensity: specular_faces turns and scales it as
            # irradiance_faces does.
            unturned = ImageBasedLight(irradianceCoefficients=light.irradianceCoefficients)
            light.specular = [unturned.irradiance_faces(SPECULAR_SIZE)]
        return light


    def _generated(self) -> ImageBasedLight:
        """The image-based light of a generated cube map: its turn and scale,
        the cube itself convolved by the pass"""
        light = ImageBasedLight(intensity=float(self.intensity),
                                rotation=_quaternion(self.rotation))
        light.generated = self.generatedSource()
        light.tint = tuple(float(value) for value in self.color)[:3]
        return light


def _quaternion(rotation: Any) -> tuple[float, float, float, float]:
    """An X3D axis and angle as the quaternion ``(x, y, z, w)`` an ImageBasedLight turns by"""
    x, y, z, angle = (float(value) for value in rotation)
    length = math.sqrt(x * x + y * y + z * z) or 1.0
    half = math.sin(angle / 2.0) / length
    return (x * half, y * half, z * half, math.cos(angle / 2.0))


#: What each band of a radiance's spherical-harmonic coefficients is
#: multiplied by to give the irradiance's: the cosine lobe's pi, 2 pi / 3
#: and pi / 4.
IRRADIANCE_BANDS = np.array([math.pi] + [2.0 * math.pi / 3.0] * 3 + [math.pi / 4.0] * 5)


def _linear_faces(texture: Any) -> Optional[list[np.ndarray]]:
    """A cube map node's six faces as linear float RGB, or None"""
    faces_of = getattr(texture, 'faceImages', None)
    faces = faces_of() if faces_of is not None else None
    if not faces:
        return None
    values = [np.asarray(face, np.float64)[..., :3] / 255.0 for face in faces]
    return [np.where(face <= 0.04045, face / 12.92, ((face + 0.055) / 1.055) ** 2.4)
            for face in values]

