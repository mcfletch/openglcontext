OGLC_materials_lightmap
=======================

.. rst-class:: introduction

A glTF material extension that gives a material baked light: one image of
irradiance per texel, or a directional pair that keeps the direction of the
strongest light, read through a texture coordinate set that no two points of
the surface share.

This page is the specification. :doc:`../lightmaps` is the guide to the
node the extension is read into and to the images' coding.

Status
------

Vendor extension, implemented by OpenGLContext.

Properties
----------

.. list-table::
   :header-rows: 1

   * - Property
     - Type
     - Description
   * - ``lightmapTexture``
     - textureInfo
     - Required. The image of irradiance, or the ambient image of a directional lightmap.
   * - ``directionTexture``
     - textureInfo
     - The direction image of a directional lightmap, the size of ``lightmapTexture`` or
       resampled to it.
   * - ``intensity``
     - number
     - Multiplier on the baked light. Default 1, at least 0.

``texCoord`` of ``lightmapTexture`` names the coordinate set both images are read through
(0 or 1, and 0 as in glTF where it is absent). A ``KHR_texture_transform`` on either is not read.

Images
------

Images are RGBA8 in linear light, sampled bilinearly with no mip maps, and their alpha channels
carry data. A directional pair holds the values of :mod:`OpenGLContext.passes.lightmapcoding`;
``lightmapTexture`` alone holds irradiance in linear light, a texel of 255 being 1.

Example
-------

.. code-block:: json

   {
     "materials": [{
       "pbrMetallicRoughness": {"baseColorFactor": [0.8, 0.8, 0.8, 1], "metallicFactor": 0},
       "extensions": {"OGLC_materials_lightmap": {
         "lightmapTexture": {"index": 1, "texCoord": 1},
         "directionTexture": {"index": 2, "texCoord": 1},
         "intensity": 1.0}}
     }],
     "extensionsUsed": ["OGLC_materials_lightmap"]
   }
