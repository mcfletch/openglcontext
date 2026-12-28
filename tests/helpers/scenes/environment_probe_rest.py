"""The rest of the environment probe."""

from OpenGLContext.scenegraph import basenodes
from tests.helpers.scenes.basic import DEFINITIONS, SCENES
from tests.helpers.scenes.environment_probe import probe_spheres


def scoped_environment_light():
    """An EnvironmentLight whose ``global`` is false lights the shapes of its group: the last sphere is outside it."""
    from OpenGLContext.scenegraph.environmentlight import EnvironmentLight

    coefficients = [0.9, 0.85, 0.8, 0, 0, 0, 0.35, 0.3, 0.3] + [0.0] * 18
    light = EnvironmentLight(diffuseCoefficients=coefficients, color=(1.0, 0.9, 0.8), intensity=1.2, **{'global': False})
    spheres = probe_spheres()
    return [spheres[0], basenodes.Group(children=[light, spheres[1], spheres[2]]), spheres[3]]


def global_environment_light():
    """The same light with ``global`` true lights all three."""
    from OpenGLContext.scenegraph.environmentlight import EnvironmentLight

    coefficients = [0.9, 0.85, 0.8, 0, 0, 0, 0.35, 0.3, 0.3] + [0.0] * 18
    light = EnvironmentLight(diffuseCoefficients=coefficients, color=(1.0, 0.9, 0.8), intensity=1.2, **{'global': True})
    spheres = probe_spheres()
    return [spheres[0], basenodes.Group(children=[light, spheres[1], spheres[2]]), spheres[3]]


PROBE_EXTRA_SCENES = {
    'a scoped environment light': scoped_environment_light,
    'a global environment light in a group': global_environment_light,
}
for _name in PROBE_EXTRA_SCENES:
    DEFINITIONS[_name] = {'ibl': 'full'}
DEFINITIONS['a scoped environment light under the analytic sky'] = {'ibl': 'analytic'}
PROBE_EXTRA_SCENES['a scoped environment light under the analytic sky'] = scoped_environment_light
SCENES.update(PROBE_EXTRA_SCENES)
