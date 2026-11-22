"""SpecularGlossinessMaterial: X_ITE's specular/glossiness material, glTF's legacy workflow

A dielectric described by its diffuse colour, the colour of its reflection
at normal incidence (`specularColor`) and its smoothness (`glossiness`, 1
less the roughness), as glTF's KHR_materials_pbrSpecularGlossiness has it.
The PBR pass draws it through the metallic/roughness program with no metal:
the diffuse colour is the base colour, the specular colour the dielectric
reflectance, and the roughness 1 - `glossiness`. The
`specularGlossinessTexture`'s RGB (sRGB) multiplies the specular colour and
its alpha the glossiness. The glTF loader reads a material with the
extension and no `pbrMetallicRoughness` as one, and the glTF writer writes
one with the extension.
"""
from typing import Any

import numpy as np
from vrml.x3d import xite

from OpenGLContext.render import compat as render_compat
from OpenGLContext.render.compat import Face
from OpenGLContext.scenegraph.physicalmaterial import AMBIENT_SHARE, ChannelMaterial


class SpecularGlossinessMaterial(ChannelMaterial, xite.SpecularGlossinessMaterial):
    """X_ITE's SpecularGlossinessMaterial, drawn by the PBR pass"""

    PROTO = 'SpecularGlossinessMaterial'
    CHANNELS = {
        'baseColor': 'diffuseTexture', 'specularColor': 'specularGlossinessTexture',
        'emissive': 'emissiveTexture', 'occlusion': 'occlusionTexture',
        'normal': 'normalTexture',
    }

    def render(self, mode: Any = None) -> float:
        """Set the fixed-function material from the factors; the alpha it draws with

        The compatibility profile's pass calls this through `Appearance`. The
        diffuse colour is the diffuse and ambient colour, the specular colour
        the highlight's, and glossiness narrows the highlight.
        """
        alpha = 1.0 - float(self.transparency)
        if alpha <= 0.0:
            return 0.0
        diffuse = np.asarray(self.diffuseColor, 'f')[:3]
        specular = np.asarray(self.specularColor, 'f')[:3]
        emission = np.asarray(self.emissiveColor, 'f')[:3]
        gloss = min(max(float(self.glossiness), 0.0), 1.0)
        render_compat.of_mode(mode).set_material(
            Face.FRONT_AND_BACK,
            diffuse=np.append(diffuse, alpha),
            ambient=np.append(diffuse * AMBIENT_SHARE, alpha),
            specular=np.append(specular, alpha),
            emission=np.append(emission, alpha),
            shininess=128.0 * gloss * gloss,
        )
        return alpha
