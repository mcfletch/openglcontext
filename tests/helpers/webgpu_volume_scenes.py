"""Scenes of X3D volume rendering (``VolumeData``, ``SegmentedVolumeData``, ``IsoSurfaceVolumeData``) for the WebGPU parity tests.

Each scene stands volumes made in code in front of the default view, so that desktop GL (``volume.frag``) and WebGPU
(``volume.wgsl``, generated from the same :class:`~OpenGLContext.scenegraph.volumestyles.Plan`) draw the same marched rays.
The voxel data are a ball with a soft edge, a ring and a gradient ramp, made once.
"""
import numpy as np
from vrml.x3d import nodes as x3d

from OpenGLContext.scenegraph import basenodes, texture3d
from OpenGLContext.scenegraph.volumedata import IsoSurfaceVolumeData, SegmentedVolumeData, VolumeData

SIZE = (96, 96)
DIMENSIONS = (4, 4, 4)


def voxels(values):
    """A PixelTexture3D of ``values``, a ``(depth, height, width[, channels])`` uint8 array."""
    values = np.asarray(values, np.uint8)
    if values.ndim == 3:
        values = values[..., None]
    depth, height, width, channels = values.shape
    shifts = np.arange(channels - 1, -1, -1) * 8
    packed = (values.reshape(-1, channels).astype(np.int64) << shifts).sum(-1)
    signed = packed.astype(np.uint32).view(np.int32)
    return texture3d.PixelTexture3D(image=[channels, width, height, depth] + signed.tolist())


def axes(size):
    axis = (np.arange(size) + 0.5) / size - 0.5
    return np.meshgrid(axis, axis, axis, indexing='ij')[::-1]


def ball(size=24, radius=0.38):
    """A sphere of full density with an edge blurred over a voxel and a dimmer core, ``(size, size, size)`` uint8."""
    x, y, z = axes(size)
    distance = np.sqrt(x * x + y * y + z * z)
    share = np.clip((radius - distance) * size + 0.5, 0.0, 1.0)
    core = np.clip(1.0 - distance / radius, 0.0, 1.0)
    return np.round(255 * share * (0.45 + 0.55 * core)).astype(np.uint8)


def ring(size=24):
    """A torus around the z axis."""
    x, y, z = axes(size)
    distance = np.sqrt((np.sqrt(x * x + y * y) - 0.28) ** 2 + z * z)
    return np.round(255 * np.clip((0.12 - distance) * size * 0.8, 0.0, 1.0)).astype(np.uint8)


def colours(size=20):
    """Four channels: red grows along x, green along y, blue along z and the alpha is a ball."""
    x, y, z = axes(size)
    alpha = np.clip((0.4 - np.sqrt(x * x + y * y + z * z)) * size + 0.5, 0.0, 1.0)
    return np.stack([(x + 0.5) * 255, (y + 0.5) * 255, (z + 0.5) * 255, alpha * 255], -1).astype(np.uint8)


def radial_colours(size=20):
    """Four channels that are each a distance from the middle, the alpha a ball."""
    x, y, z = axes(size)
    distance = np.sqrt(x * x + y * y + z * z)
    alpha = np.clip((0.42 - distance) * size + 0.5, 0.0, 1.0)
    return np.stack([np.clip(255 * (1.0 - distance * 2.2), 0, 255), np.clip(255 * distance * 2.0, 0, 255),
                     np.clip(255 * (0.5 + 0.5 * np.sin(distance * 20.0)), 0, 255), alpha * 255], -1).astype(np.uint8)


def luminance_alpha(size=20):
    x, y, z = axes(size)
    distance = np.sqrt(x * x + y * y + z * z)
    return np.stack([np.clip(255 * (1.0 - distance * 2.0), 0, 255), np.clip((0.42 - distance) * size * 255, 0, 255)], -1).astype(np.uint8)


def segments(size=24):
    """Segment identifiers: 0 left of the middle, 1 right of it and 2 in a block at the front."""
    x, y, z = axes(size)
    found = (x > 0).astype(np.uint8)
    found[(z > 0.15) & (np.abs(y) < 0.2)] = 2
    return found


def normals(size=24):
    """Surface normals of the ball, as the three channels a ``surfaceNormals`` texture holds."""
    x, y, z = axes(size)
    length = np.maximum(np.sqrt(x * x + y * y + z * z), 1e-6)
    return np.round((np.stack([x, y, z], -1) / length[..., None] * 0.5 + 0.5) * 255).astype(np.uint8)


def view(distance=9.0):
    return basenodes.Viewpoint(position=(0, 0, distance), fieldOfView=0.7)


def lit(*nodes):
    return [view(), basenodes.DirectionalLight(direction=(-0.4, -0.5, -1.0), intensity=1.0), *nodes]


def table(*texels):
    """A one-row transfer table, RGBA texels as ``0xRRGGBBAA`` numbers."""
    return x3d.PixelTexture(image=[len(texels), 1, 4, *texels])


def volume(data=None, style=None, dimensions=DIMENSIONS, **named):
    data = ball() if data is None else data
    if style is not None:
        named['renderStyle'] = style
    return VolumeData(dimensions=dimensions, voxels=data if hasattr(data, 'cached') else voxels(data), **named)


def opaque(colour, z, size=(1.6, 1.6, 0.3)):
    material = basenodes.Material(diffuseColor=colour, emissiveColor=colour)
    return basenodes.Transform(translation=(0, 0, z), children=[basenodes.Shape(
        appearance=basenodes.Appearance(material=material), geometry=basenodes.Box(size=size))])


def default_style():
    return [view(), volume()]


def a_ring():
    return [view(), volume(ring())]


def rgba_voxels():
    return [view(), volume(colours())]


def luminance_alpha_voxels():
    return [view(), volume(luminance_alpha())]


def a_transfer_function():
    ramp = table(0x00000000, 0x2040FF40, 0x40FF4090, 0xFFC020D0, 0xFFFFFFFF)
    return [view(), volume(style=x3d.OpacityMapVolumeStyle(transferFunction=ramp))]


def a_three_dimensional_transfer_function():
    cells = np.zeros((2, 2, 4, 4), np.uint8)
    cells[..., 0] = np.linspace(0, 255, 4)
    cells[..., 1] = 120
    cells[..., 3] = np.linspace(0, 255, 4)
    return [view(), volume(style=x3d.OpacityMapVolumeStyle(transferFunction=voxels(cells)))]


def boundary_enhancement():
    return [view(), volume(style=x3d.BoundaryEnhancementVolumeStyle(retainedOpacity=0.2, boundaryOpacity=0.9, opacityFactor=1.5))]


def cartoon():
    return lit(volume(style=x3d.CartoonVolumeStyle(colorSteps=4, orthogonalColor=(0.1, 0.2, 0.8, 1), parallelColor=(1.0, 0.7, 0.1, 1))))


def cartoon_of_one_step():
    return lit(volume(style=x3d.CartoonVolumeStyle(colorSteps=1)))


def cartoon_with_surface_normals():
    return lit(volume(style=x3d.CartoonVolumeStyle(colorSteps=3, surfaceNormals=voxels(normals()))))


def edge_enhancement():
    return lit(volume(style=x3d.EdgeEnhancementVolumeStyle(edgeColor=(1.0, 0.2, 0.0, 1.0), gradientThreshold=0.5)))


def silhouette_enhancement():
    return lit(volume(style=x3d.SilhouetteEnhancementVolumeStyle(
        silhouetteRetainedOpacity=0.1, silhouetteBoundaryOpacity=0.9, silhouetteSharpness=1.5)))


def tone_mapped():
    return lit(volume(style=x3d.ToneMappedVolumeStyle(warmColor=(1.0, 0.8, 0.2, 1), coolColor=(0.1, 0.1, 0.8, 1))))


def shaded():
    material = x3d.Material(diffuseColor=(0.2, 0.7, 1.0), specularColor=(1, 1, 1), shininess=0.6, ambientIntensity=0.2)
    return lit(volume(style=x3d.ShadedVolumeStyle(lighting=True, material=material)))


def shaded_without_lighting():
    return lit(volume(style=x3d.ShadedVolumeStyle(lighting=False, material=x3d.Material(diffuseColor=(0.9, 0.4, 0.2), transparency=0.3))))


def shaded_by_a_point_light():
    material = x3d.Material(diffuseColor=(0.9, 0.9, 0.9), specularColor=(1, 1, 1), shininess=0.4)
    return [view(), basenodes.PointLight(location=(2.5, 2.0, 4.0), intensity=1.2, radius=40),
            volume(style=x3d.ShadedVolumeStyle(lighting=True, material=material))]


def shaded_by_a_spot_light():
    material = x3d.Material(diffuseColor=(0.9, 0.5, 0.3), specularColor=(0.6, 0.6, 0.6), shininess=0.3)
    return [view(), basenodes.SpotLight(location=(0, 3.0, 5.0), direction=(0, -0.5, -1), beamWidth=0.3, cutOffAngle=0.6, intensity=1.2, radius=40),
            volume(style=x3d.ShadedVolumeStyle(lighting=True, material=material))]


def composed():
    return lit(volume(style=x3d.ComposedVolumeStyle(renderStyle=[
        x3d.BoundaryEnhancementVolumeStyle(retainedOpacity=0.3, boundaryOpacity=0.8),
        x3d.ToneMappedVolumeStyle(),
        x3d.EdgeEnhancementVolumeStyle(edgeColor=(0, 0, 0, 1), gradientThreshold=0.6)])))


def blended_with_a_constant():
    second = voxels(ring())
    return lit(volume(style=x3d.BlendedVolumeStyle(
        voxels=second, weightConstant1=0.6, weightConstant2=0.8, weightFunction1='CONSTANT', weightFunction2='CONSTANT',
        renderStyle=x3d.ToneMappedVolumeStyle())))


def blended_by_alpha():
    second = voxels(colours())
    return lit(volume(style=x3d.BlendedVolumeStyle(
        voxels=second, weightFunction1='ALPHA1', weightFunction2='ONE_MINUS_ALPHA1', renderStyle=x3d.OpacityMapVolumeStyle())))


def blended_by_a_table():
    weights = x3d.PixelTexture(image=[2, 2, 1, 0x20, 0x80, 0xC0, 0xFF])
    return lit(volume(style=x3d.BlendedVolumeStyle(
        voxels=voxels(ring()), weightFunction1='TABLE', weightTransferFunction1=weights, weightFunction2='ALPHA2',
        renderStyle=x3d.CartoonVolumeStyle(colorSteps=3))))


def a_maximum_projection():
    return [view(), volume(style=x3d.ProjectionVolumeStyle(type='MAX'))]


def a_minimum_projection():
    return [view(), volume(np.maximum(ball(), 90), style=x3d.ProjectionVolumeStyle(type='MIN'))]


def an_average_projection():
    return [view(), volume(style=x3d.ProjectionVolumeStyle(type='AVERAGE'))]


def a_local_maximum_projection():
    return [view(), volume(style=x3d.ProjectionVolumeStyle(type='MAX', intensityThreshold=0.5))]


def a_segmented_volume():
    return lit(SegmentedVolumeData(
        dimensions=DIMENSIONS, voxels=voxels(np.full((24, 24, 24), 200, np.uint8)), segmentIdentifiers=voxels(segments()),
        renderStyle=[x3d.CartoonVolumeStyle(colorSteps=3), x3d.ToneMappedVolumeStyle(), x3d.OpacityMapVolumeStyle()]))


def a_segment_that_is_not_drawn():
    return lit(SegmentedVolumeData(
        dimensions=DIMENSIONS, voxels=voxels(ball()), segmentIdentifiers=voxels(segments()), segmentEnabled=[True, False, True],
        renderStyle=[x3d.ToneMappedVolumeStyle(), x3d.CartoonVolumeStyle(), x3d.BoundaryEnhancementVolumeStyle()]))


def an_isosurface():
    return lit(IsoSurfaceVolumeData(dimensions=DIMENSIONS, voxels=voxels(ball()), surfaceValues=[0.5],
                                    renderStyle=[x3d.ShadedVolumeStyle(lighting=True, material=x3d.Material(diffuseColor=(0.8, 0.6, 0.2), specularColor=(1, 1, 1), shininess=0.5))]))


def an_isosurface_without_a_style():
    return [view(), IsoSurfaceVolumeData(dimensions=DIMENSIONS, voxels=voxels(radial_colours()), surfaceValues=[0.5])]


def isosurfaces_of_several_values():
    return lit(IsoSurfaceVolumeData(dimensions=DIMENSIONS, voxels=voxels(ball()), surfaceValues=[0.2, 0.45, 0.7],
                                    renderStyle=[x3d.ToneMappedVolumeStyle(), x3d.CartoonVolumeStyle(colorSteps=2), x3d.EdgeEnhancementVolumeStyle()]))


def contours():
    return lit(IsoSurfaceVolumeData(dimensions=DIMENSIONS, voxels=voxels(ball()), surfaceValues=[0.25], contourStepSize=0.25,
                                    renderStyle=[x3d.ToneMappedVolumeStyle(), x3d.CartoonVolumeStyle(colorSteps=2)]))


def an_isosurface_with_gradients():
    return lit(IsoSurfaceVolumeData(dimensions=DIMENSIONS, voxels=voxels(ball()), surfaceValues=[0.5], gradients=voxels(normals()),
                                    renderStyle=[x3d.CartoonVolumeStyle(colorSteps=4)]))


def an_opaque_box_in_front():
    return [view(), volume(uniform(), x3d.OpacityMapVolumeStyle()), opaque((1, 0, 0), 3.0)]


def an_opaque_box_inside():
    return [view(), volume(), opaque((1, 0, 0), 0.0, (1.2, 1.2, 0.4))]


def an_opaque_box_behind():
    return [view(), volume(), opaque((0, 0.6, 1), -3.0)]


def a_camera_inside():
    return [basenodes.Viewpoint(position=(0, 0, 0), fieldOfView=0.7), volume(dimensions=(30, 30, 30))]


def uniform(size=8, value=48):
    return np.full((size, size, size), value, np.uint8)


def a_plane():
    return [view(), volume(colours(), dimensions=(4, 4, 0))]


def a_moved_and_turned_volume():
    return lit(basenodes.Transform(translation=(0.6, -0.3, 0.5), rotation=(0, 1, 0.3, 0.9), scale=(1.0, 0.6, 1.2),
                                   children=[volume(style=x3d.ToneMappedVolumeStyle())]))


def two_volumes():
    return lit(basenodes.Transform(translation=(-1.2, 0, 0), children=[volume(style=x3d.ToneMappedVolumeStyle(), dimensions=(3, 3, 3))]),
               basenodes.Transform(translation=(1.2, 0, -1), children=[volume(ring(), style=x3d.CartoonVolumeStyle(), dimensions=(3, 3, 3))]))


def a_volume_among_blended_shapes():
    glass = basenodes.Material(diffuseColor=(0.2, 0.9, 0.3), transparency=0.5)
    veil = basenodes.Transform(translation=(0, 0, 1.6), children=[basenodes.Shape(
        appearance=basenodes.Appearance(material=glass), geometry=basenodes.Box(size=(2.4, 2.4, 0.1)))])
    return lit(volume(style=x3d.ToneMappedVolumeStyle()), veil)


def a_light_that_lights_one_volume():
    """A light whose ``global`` is false lights the volume in its group and not the one beside it."""
    material = x3d.Material(diffuseColor=(0.9, 0.8, 0.6), specularColor=(1, 1, 1), shininess=0.4)
    style = x3d.ShadedVolumeStyle(lighting=True, material=material)
    light = basenodes.DirectionalLight(direction=(-0.4, -0.5, -1.0), intensity=1.2, **{'global': False})
    lit_one = basenodes.Transform(translation=(-1.2, 0, 0), children=[light, volume(style=style, dimensions=(3, 3, 3))])
    dark_one = basenodes.Transform(translation=(1.2, 0, 0), children=[volume(style=style, dimensions=(3, 3, 3))])
    return [view(), lit_one, dark_one]


def a_volume_in_a_rendered_texture():
    """A volume drawn into a RenderedTexture, where the pass holds no depth to read: the sheet shows it."""
    inner = basenodes.Group(children=[basenodes.Viewpoint(position=(0, 0, 7), fieldOfView=0.7), volume(style=x3d.ToneMappedVolumeStyle())])
    texture = basenodes.RenderedTexture(width=64, height=64, update='ALWAYS', scene=inner)
    sheet = basenodes.Shape(appearance=basenodes.Appearance(material=basenodes.UnlitMaterial(emissiveColor=(1, 1, 1)), texture=texture),
                            geometry=basenodes.Box(size=(2.4, 2.4, 0.1)))
    return lit(sheet)


def far_away():
    """2 km from the camera, where the engine's aerial haze would be a third of the colour if a volume took it: GL fogs a volume by the scene's Fog alone."""
    return [basenodes.Viewpoint(position=(0, 0, 2000.0), fieldOfView=0.2), basenodes.Background(skyColor=[(0, 0, 0)]),
            volume(dimensions=(300, 300, 300), style=x3d.ToneMappedVolumeStyle()), basenodes.DirectionalLight(direction=(-0.4, -0.5, -1.0))]


def in_fog():
    return lit(basenodes.Fog(color=(0.6, 0.65, 0.8), fogType='EXPONENTIAL', visibilityRange=12), volume(style=x3d.ToneMappedVolumeStyle()))


def in_linear_fog():
    return lit(basenodes.Fog(color=(0.8, 0.5, 0.4), fogType='LINEAR', visibilityRange=14), volume(style=x3d.ToneMappedVolumeStyle()))


def an_orthographic_view():
    return [basenodes.OrthoViewpoint(position=(0, 0, 9), fieldOfView=(-3, -3, 3, 3)), *lit(volume(style=x3d.ToneMappedVolumeStyle()))[1:]]


def a_tilted_view():
    return [basenodes.Viewpoint(position=(3.5, 2.5, 6.5), orientation=(-0.4, 0.9, 0.1, 0.55), fieldOfView=0.7),
            basenodes.DirectionalLight(direction=(-0.4, -0.5, -1.0)), volume(style=x3d.ToneMappedVolumeStyle())]


def a_small_volume_filtered_nearest():
    values = np.zeros((4, 4, 4), np.uint8)
    values[1:3, 1:3, 1:3] = 220
    values[0, 0, 0] = 255
    return [view(), volume(values, dimensions=(3, 3, 3))]


def a_volume_that_is_off():
    return [view(), volume(visible=False), opaque((0, 1, 0), 0.0)]


SCENES = {
    'volume with the default style': default_style,
    'volume of a ring': a_ring,
    'volume of colours': rgba_voxels,
    'volume of luminance and alpha': luminance_alpha_voxels,
    'volume with a transfer function': a_transfer_function,
    'volume with a three dimensional transfer function': a_three_dimensional_transfer_function,
    'volume with boundary enhancement': boundary_enhancement,
    'volume with a cartoon style': cartoon,
    'volume with a cartoon of one step': cartoon_of_one_step,
    'volume with a cartoon of surface normals': cartoon_with_surface_normals,
    'volume with edge enhancement': edge_enhancement,
    'volume with silhouette enhancement': silhouette_enhancement,
    'volume with tone mapping': tone_mapped,
    'volume shaded': shaded,
    'volume shaded without lighting': shaded_without_lighting,
    'volume shaded by a point light': shaded_by_a_point_light,
    'volume shaded by a spot light': shaded_by_a_spot_light,
    'volume with composed styles': composed,
    'volume blended with constants': blended_with_a_constant,
    'volume blended by alpha': blended_by_alpha,
    'volume blended by a table': blended_by_a_table,
    'volume with a maximum projection': a_maximum_projection,
    'volume with a minimum projection': a_minimum_projection,
    'volume with an average projection': an_average_projection,
    'volume with a local maximum projection': a_local_maximum_projection,
    'segmented volume': a_segmented_volume,
    'segmented volume with a segment off': a_segment_that_is_not_drawn,
    'isosurface': an_isosurface,
    'isosurface without a style': an_isosurface_without_a_style,
    'isosurfaces of several values': isosurfaces_of_several_values,
    'isosurface contours': contours,
    'isosurface with gradients': an_isosurface_with_gradients,
    'volume behind an opaque box': an_opaque_box_in_front,
    'volume around an opaque box': an_opaque_box_inside,
    'volume in front of an opaque box': an_opaque_box_behind,
    'camera inside a volume': a_camera_inside,
    'volume of zero depth': a_plane,
    'volume moved and turned': a_moved_and_turned_volume,
    'two volumes': two_volumes,
    'volume among blended shapes': a_volume_among_blended_shapes,
    'volume lit by a scoped light': a_light_that_lights_one_volume,
    'volume in a rendered texture': a_volume_in_a_rendered_texture,
    'volume far from the camera': far_away,
    'volume in fog': in_fog,
    'volume in linear fog': in_linear_fog,
    'volume in an orthographic view': an_orthographic_view,
    'volume in a tilted view': a_tilted_view,
    'volume of four voxels a side': a_small_volume_filtered_nearest,
    'volume that is not visible': a_volume_that_is_off,
}
#: Scenes drawn with bloom on, whose colours the bloom composite tone-maps.
BLOOM = {
    'volume in bloom': default_style,
    'volume with tone mapping in bloom': tone_mapped,
}
SCENES.update(BLOOM)
DEFINITIONS = {name: {'ibl': 'off'} for name in SCENES}
DEFINITIONS.update({name: {'ibl': 'off', 'bloom': True} for name in BLOOM})
