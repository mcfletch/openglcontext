"""Material extensions: factors."""

from OpenGLContext.scenegraph import basenodes
from tests.helpers.scenes.basic import DEFINITIONS, SCENES, sun
from tests.helpers.scenes.material_maps import mapped


def lamps(**fields):
    """A sun and a bluish point light over a PhysicalMaterial sphere of ``fields``, a dielectric unless they say."""
    return [sun(), basenodes.PointLight(location=(2, 2, 3), intensity=1.0, color=(0.4, 0.5, 1.0)),
            mapped(**{'metallic': 0.0, **fields})]


def clearcoated():
    return lamps(colour=(0.7, 0.1, 0.1), roughness=0.6, clearcoat=1.0, clearcoatRoughness=0.05)


def clearcoated_metal():
    return lamps(colour=(0.9, 0.7, 0.3), metallic=1.0, roughness=0.3, clearcoat=0.6, clearcoatRoughness=0.4)


def sheened():
    return lamps(colour=(0.2, 0.1, 0.4), roughness=0.8, sheenColor=(0.9, 0.5, 0.8), sheenRoughness=0.35)


def sheened_and_rough():
    return lamps(colour=(0.1, 0.3, 0.2), roughness=0.9, sheenColor=(0.6, 0.9, 0.5), sheenRoughness=0.9)


def specular_dimmed():
    """A light at the sphere's edge reflects at grazing angles, which the specular factor dims."""
    return [basenodes.DirectionalLight(direction=(-1.0, -0.1, 0.5), intensity=4.0),
            mapped(colour=(0.6, 0.2, 0.2), metallic=0.0, roughness=0.3, specular=0.1)]


def specular_tinted():
    return lamps(colour=(0.2, 0.2, 0.6), roughness=0.25, ior=2.0, specularColor=(1.0, 0.4, 0.1))


def low_index():
    return lamps(colour=(0.5, 0.5, 0.5), roughness=0.2, ior=1.1)


def high_index():
    return lamps(colour=(0.5, 0.5, 0.5), roughness=0.2, ior=2.0)


def iridescent():
    return lamps(colour=(0.5, 0.5, 0.5), roughness=0.15, iridescence=1.0, iridescenceIor=1.3,
                 iridescenceThicknessMin=150.0, iridescenceThicknessMax=500.0)


def iridescent_metal():
    return lamps(colour=(0.9, 0.9, 0.9), metallic=1.0, roughness=0.2, iridescence=0.8,
                 iridescenceThicknessMin=100.0, iridescenceThicknessMax=400.0)


def anisotropic():
    return lamps(colour=(0.9, 0.8, 0.7), metallic=1.0, roughness=0.4, anisotropyStrength=0.8, anisotropyRotation=0.5)


def anisotropic_box():
    return [sun(), mapped(basenodes.Box(size=(2.5, 2.5, 2.5)), colour=(0.8, 0.8, 0.9), metallic=0.0, roughness=0.35,
                          anisotropyStrength=0.9)]


def emissive_stronger():
    return lamps(colour=(0.3, 0.3, 0.3), emissiveColor=(0.8, 0.3, 0.1), emissiveStrength=3.0)


def translucent():
    """Light from behind goes through the sphere's shell."""
    return [basenodes.DirectionalLight(direction=(0.3, -0.2, -1), intensity=2.0),
            mapped(colour=(0.9, 0.9, 0.9), metallic=0.0, roughness=0.8, diffuseTransmission=0.7,
                   diffuseTransmissionColor=(0.3, 0.9, 0.3))]


def translucent_and_absorbing():
    return [basenodes.DirectionalLight(direction=(-0.4, -0.3, -1), intensity=2.0),
            mapped(colour=(0.8, 0.8, 0.8), metallic=0.0, roughness=0.7, diffuseTransmission=1.0, thickness=1.0,
                   attenuationColor=(0.2, 0.6, 0.8), attenuationDistance=1.5)]


def retroreflective():
    return lamps(colour=(0.6, 0.6, 0.6), roughness=0.3, retroreflection=0.8)


def everything_at_once():
    return lamps(colour=(0.5, 0.2, 0.2), metallic=0.3, roughness=0.4, clearcoat=0.7, clearcoatRoughness=0.1,
                 sheenColor=(0.4, 0.4, 0.9), sheenRoughness=0.5, specular=0.8, ior=1.8, iridescence=0.5,
                 emissiveColor=(0.1, 0.0, 0.0))


EXTENSION_SCENES = {
    'clearcoat': clearcoated,
    'clearcoat on a metal': clearcoated_metal,
    'sheen': sheened,
    'rough sheen': sheened_and_rough,
    'dimmed specular': specular_dimmed,
    'tinted specular': specular_tinted,
    'low index of refraction': low_index,
    'high index of refraction': high_index,
    'iridescence': iridescent,
    'iridescent metal': iridescent_metal,
    'anisotropy': anisotropic,
    'anisotropic box': anisotropic_box,
    'stronger emissive': emissive_stronger,
    'diffuse transmission': translucent,
    'diffuse transmission with absorption': translucent_and_absorbing,
    'retroreflection': retroreflective,
    'every extension': everything_at_once,
    'clearcoat under the analytic sky': clearcoated,
    'sheen under the analytic sky': sheened,
    'diffuse transmission under the analytic sky': translucent,
    'clearcoat under the probe': clearcoated_metal,
    'sheen under the probe': sheened,
    'iridescence under the probe': iridescent_metal,
    'diffuse transmission under the probe': translucent,
}
DEFINITIONS['clearcoat under the analytic sky'] = {'ibl': 'analytic'}
DEFINITIONS['sheen under the analytic sky'] = {'ibl': 'analytic'}
DEFINITIONS['diffuse transmission under the analytic sky'] = {'ibl': 'analytic'}
DEFINITIONS['clearcoat under the probe'] = {'ibl': 'full'}
DEFINITIONS['sheen under the probe'] = {'ibl': 'full'}
DEFINITIONS['iridescence under the probe'] = {'ibl': 'full'}
DEFINITIONS['diffuse transmission under the probe'] = {'ibl': 'full'}
SCENES.update(EXTENSION_SCENES)
