"""What more than one test module takes from ``tests/unit/backends/vulkan/test_vulkan_stored_figures.py``."""

from OpenGLContext import renderoptions
from OpenGLContext.character.animationlod import AnimationLOD, PoseSchedule, ViewCone
from OpenGLContext.character.population import Population
from OpenGLContext.passes.renderpass import device_pass
from OpenGLContext.rendersettings import merged
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.helpers.rigged_figure import IDLE
from tests.helpers.population_render import EYE, SIZE, two_figures


def drawn(stored, steps=(0.0,) * 6, **definition):
    """The pictures of two posed figures drawn with the store holding figures or not, one after each of ``steps`` seconds, and the pass."""
    renderoptions.set_env('OPENGLCONTEXT_STORED_FIGURES', '1' if stored else '0')
    children, nodes, models = two_figures()
    population = Population(lod=AnimationLOD(bands=((40.0, 0.0),), margin=0.0), schedule=PoseSchedule(seed=1))
    for model, node in zip(models, nodes, strict=True):
        population.add_idle(model, node, IDLE)
    view = ViewCone.from_camera(EYE, (0.0, 0.0, -1.0), (0.0, 1.0, 0.0), 0.9, SIZE[0] / SIZE[1])
    pictures = []
    definition = merged({'quality': {'temporalAA': 'off'}}, definition)
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', **definition) as context:
        for step in steps:
            population.update(step, EYE, view, mode=context)
            pictures.append(drawn_image(context).astype(int))
        passed = device_pass(context)
        planned = passed.prepare(context)
        assert not context.windowsystem.device.messages
        return pictures, planned, passed
