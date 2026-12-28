"""The prefiltered environment probe."""

from OpenGLContext.scenegraph import basenodes
from tests.helpers.scenes.backgrounds import panorama
from tests.helpers.scenes.basic import DEFINITIONS, SCENES, sun


def probe_spheres(*lights):
    """A rough dielectric, a smooth metal and a rough metal side by side, lit by ``lights`` alone."""
    def at(x, colour, **material):
        shape = basenodes.Shape(
            appearance=basenodes.Appearance(material=basenodes.PhysicalMaterial(baseColor=colour, **material)),
            geometry=basenodes.Sphere(radius=0.9))
        return basenodes.Transform(translation=(x, 0, 0), children=[shape])

    return [basenodes.Viewpoint(position=(0, 0, 6.5), fieldOfView=1.0), *lights,
            at(-2.0, (0.8, 0.3, 0.2), metallic=0.0, roughness=0.6),
            at(0.0, (0.95, 0.8, 0.5), metallic=1.0, roughness=0.15),
            at(2.0, (0.7, 0.75, 0.85), metallic=1.0, roughness=0.6)]


def probe_of_a_panorama(*lights):
    from OpenGLContext.scenegraph.hdrbackground import HDRBackground

    spheres = probe_spheres(*lights)
    return [spheres[0], HDRBackground(image=panorama(32, 64)), *spheres[1:]]


def probe_of_the_studio(*lights):
    return probe_spheres(*lights)


def probe_of_a_panorama_and_a_sun():
    return probe_of_a_panorama(sun())


def probe_of_the_studio_and_a_sun():
    return probe_of_the_studio(sun())


def smooth_faces(size, level=0, tint=(1.0, 1.0, 1.0)):
    """The six faces of a smooth environment, a bright sky and a warm side, blurred more at each level."""
    import numpy as np

    from OpenGLContext.scenegraph.imagebasedlight import face_directions

    faces = []
    blur = 0.5 ** level
    for face in range(6):
        d = face_directions(face, size)
        sky = 0.6 + 0.4 * blur * d[..., 1]
        warm = 0.5 * blur * np.maximum(d[..., 0], 0.0) ** 2
        faces.append(np.stack([sky + warm, sky + 0.4 * warm, 0.7 * sky], -1).astype('f4') * np.asarray(tint, 'f4'))
    return faces


def image_light(**named):
    """An image-based light of a five-level chain and the coefficients of a bright top and a warm right."""
    from OpenGLContext.scenegraph.imagebasedlight import ImageBasedLight

    chain = [smooth_faces(16 >> level, level) for level in range(5)]
    coefficients = [(0.9, 0.85, 0.8), (0.0, 0.0, 0.0), (0.35, 0.3, 0.3), (0.0, 0.0, 0.0)] + [(0.0, 0.0, 0.0)] * 5
    return ImageBasedLight(specular=chain, irradianceCoefficients=coefficients, **named)


def probe_of_an_image_light():
    return probe_spheres(image_light())


def probe_of_a_turned_image_light():
    return probe_spheres(image_light(rotation=(0.0, 0.5, 0.0, 0.866), intensity=1.5))


def probe_of_an_image_light_and_a_sun():
    return probe_spheres(image_light(), sun())


def probe_of_one_level_of_an_image_light():
    from OpenGLContext.scenegraph.imagebasedlight import ImageBasedLight

    light = image_light()
    return probe_spheres(ImageBasedLight(specular=[light.specular[0]], irradianceCoefficients=light.irradianceCoefficients))


def probe_of_an_environment_light():
    from OpenGLContext.scenegraph.environmentlight import EnvironmentLight

    coefficients = [0.9, 0.85, 0.8, 0, 0, 0, 0.35, 0.3, 0.3] + [0.0] * 18
    return probe_spheres(EnvironmentLight(diffuseCoefficients=coefficients, color=(1.0, 0.9, 0.8), intensity=1.2))


PROBE_SCENES = {
    'probe of a panorama': probe_of_a_panorama,
    'probe of a panorama and a sun': probe_of_a_panorama_and_a_sun,
    'probe of a panorama at half strength': probe_of_a_panorama,
    'probe of a panorama at a stronger exposure': probe_of_a_panorama,
    'probe of the studio': probe_of_the_studio,
    'probe of the studio and a sun': probe_of_the_studio_and_a_sun,
    'probe of an image light': probe_of_an_image_light,
    'probe of a turned image light': probe_of_a_turned_image_light,
    'probe of an image light and a sun': probe_of_an_image_light_and_a_sun,
    'probe of one level of an image light': probe_of_one_level_of_an_image_light,
    'probe of an environment light': probe_of_an_environment_light,
}
for _name in PROBE_SCENES:
    DEFINITIONS[_name] = {'ibl': 'full'}
DEFINITIONS['probe of a panorama at half strength'] = {'ibl': 'full', 'iblIntensity': 0.5}
DEFINITIONS['probe of a panorama at a stronger exposure'] = {'ibl': 'full', 'exposure': 2.0}
SCENES.update(PROBE_SCENES)
