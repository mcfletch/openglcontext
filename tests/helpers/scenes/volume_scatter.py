"""KHR_materials_volume_scatter."""

from OpenGLContext.scenegraph import basenodes
from tests.helpers.scenes.basic import DEFINITIONS, SCENES
from tests.helpers.scenes.x3d_documents import SPHERE, document, shape


def scattering_sphere(extension=b"<VolumeScatterMaterialExtension multiscatterColor='0.8 0.4 0.3'/>", transmission=0.0,
                      geometry=SPHERE, light=b"<DirectionalLight direction='-1 0 -0.3' intensity='2' global='true'/>", **material):
    """A sphere of diffuse transmission, with the volume of attenuation distance 0.3, scattering light under ``extension``."""
    fields = {'baseColor': '0.9 0.8 0.7', 'metallic': '0', 'roughness': '0.5', **{k: str(v) for k, v in material.items()}}
    named = b''.join(b" %s='%s'" % (k.encode(), v.encode()) for k, v in fields.items())
    return document(
        shape(b"<PhysicalMaterial" + named + b">"
              b"<DiffuseTransmissionMaterialExtension diffuseTransmission='0.8'/>"
              b"<VolumeMaterialExtension thickness='1' attenuationDistance='0.3' attenuationColor='0.9 0.3 0.2'/>"
              + extension + b"</PhysicalMaterial>", geometry), light,
        head=b"<head><component name='X_ITE' level='1'/></head>")


def sphere_without_scatter():
    return scattering_sphere(extension=b'')


def sphere_that_scatters():
    return scattering_sphere()


def sphere_that_scatters_a_long_way():
    return scattering_sphere(b"<VolumeScatterMaterialExtension multiscatterColor='0.9 0.7 0.5'/>",
                             light=b"<PointLight location='3 2 -2' intensity='6' global='true'/>")


def two_scattering_spheres():
    inner = (b"<PhysicalMaterial baseColor='0.7 0.9 0.8' metallic='0' roughness='0.4'>"
             b"<DiffuseTransmissionMaterialExtension diffuseTransmission='0.9'/>"
             b"<VolumeMaterialExtension thickness='1' attenuationDistance='0.4' attenuationColor='0.4 0.9 0.5'/>"
             b"<VolumeScatterMaterialExtension multiscatterColor='0.3 0.8 0.6'/></PhysicalMaterial>")
    spheres = (b"<Transform translation='-1.3 0 0'>" + shape(inner, b"<Sphere radius='1.1'/>") + b"</Transform>"
               b"<Transform translation='1.3 0 0'>" + shape(inner, b"<Sphere radius='1.1'/>") + b"</Transform>")
    return document(spheres, b"<DirectionalLight direction='-1 0 -0.5' intensity='2' global='true'/>",
                    head=b"<head><component name='X_ITE' level='1'/></head>")


def scattering_sphere_under_the_sky():
    """Built in code, so that the engine's lighting rules give it the studio sky."""
    material = basenodes.PhysicalMaterial(
        baseColor=(0.9, 0.8, 0.7), metallic=0.0, roughness=0.5, diffuseTransmission=0.8, thickness=1.0,
        attenuationDistance=0.3, attenuationColor=(0.9, 0.3, 0.2), multiscatterColor=(0.8, 0.4, 0.3))
    return [basenodes.Shape(appearance=basenodes.Appearance(material=material), geometry=basenodes.Sphere(radius=1.8))]


def scattering_sphere_behind_glass():
    scene = b"<Transform translation='0 0 2'>" + shape(
        b"<PhysicalMaterial baseColor='1 1 1' metallic='0' roughness='0.1'><TransmissionMaterialExtension transmission='0.9'/>"
        b"</PhysicalMaterial>", b"<Sphere radius='0.8'/>") + b"</Transform>"
    return document(scene + shape(
        b"<PhysicalMaterial baseColor='0.9 0.8 0.7' metallic='0' roughness='0.5'>"
        b"<DiffuseTransmissionMaterialExtension diffuseTransmission='0.8'/>"
        b"<VolumeMaterialExtension thickness='1' attenuationDistance='0.3' attenuationColor='0.9 0.3 0.2'/>"
        b"<VolumeScatterMaterialExtension multiscatterColor='0.8 0.4 0.3'/></PhysicalMaterial>", SPHERE),
        b"<DirectionalLight direction='-1 0 -0.3' intensity='2' global='true'/>",
        head=b"<head><component name='X_ITE' level='1'/></head>")


VOLUME_SCATTER_SCENES = {
    'a volume with no scatter': sphere_without_scatter,
    'volume scatter': sphere_that_scatters,
    'volume scatter far': sphere_that_scatters_a_long_way,
    'two spheres that scatter': two_scattering_spheres,
    'volume scatter in the sky': scattering_sphere_under_the_sky,
    'volume scatter behind glass': scattering_sphere_behind_glass,
}
DEFINITIONS['volume scatter in the sky'] = {'ibl': 'analytic'}
SCENES.update(VOLUME_SCATTER_SCENES)
