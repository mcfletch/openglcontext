"""The bits of the flags word of a surface's material block.

A shader reads them from the block, and whatever packs a block sets them: the PBR pass, and a node that gives its own
block to a device pass (:meth:`~OpenGLContext.scenegraph.nurbs.NurbsSurface.drawnFactors`).  The low bits are not
listed here: the pass that packs a block sets them from the maps it samples.
"""

#: The vertex colours are baked light rather than a tint; the fragment shader reads it as ``bakedLightMode``.
BAKED_LIGHT_BIT = 64
#: The block is an X3D Material drawn by X3D's Phong equation; the fragment shader reads it as ``phongMode``.
PHONG_BIT = 128
#: The material scatters light beneath its surface (:mod:`~OpenGLContext.passes.scatter`); the shader reads
#: ``volumeScatterMode``.
VOLUME_SCATTER_BIT = 256
#: The block is a SpecularGlossinessMaterial: its roughness word is the glossiness, its specular colour the
#: dielectric reflectance, and the specular-colour map's alpha scales the glossiness; the shader reads ``specGlossMode``.
SPECULAR_GLOSSINESS_BIT = 512
#: An unlit block's colours are display values, as an X3D document gives them, rather than linear light; the fragment
#: shader reads it as ``displayedMode``.
DISPLAYED_BIT = 1024
#: The scene's ``Weather`` does not wet the material (``PhysicalMaterial.wettable`` false); ``_lit_weather.slang`` reads it.
DRY_BIT = 2048
#: A Phong draw of a device pass adds a flat fill of a fifth of its ambient term (``_lit_shade.slang``).
FLAT_FILL_BIT = 4096
