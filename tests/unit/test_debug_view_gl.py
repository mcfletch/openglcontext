"""``drawing.debugView`` draws one input or term of the PBR lighting in place of the lit colour (GL)."""
import numpy as np
import pytest

from OpenGLContext import renderoptions
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import drawn_image, scene_context

SIZE = (96, 96)
ROUGHNESS = 0.3
METALLIC = 0.7


def ball():
    """A ball facing the camera, lit from its +x side by one directional light travelling toward -x."""
    material = PhysicalMaterial(baseColor=(1.0, 0.0, 0.0), metallic=METALLIC, roughness=ROUGHNESS)
    return [basenodes.NavigationInfo(headlight=False, type=['NONE']),
            basenodes.Viewpoint(position=(0.0, 0.0, 3.0)),
            basenodes.DirectionalLight(direction=(-1.0, 0.0, 0.0), intensity=2.0),
            basenodes.Shape(geometry=basenodes.Sphere(radius=1.0),
                            appearance=basenodes.Appearance(material=material))]


def view(name):
    environment = {'OPENGLCONTEXT_DEBUG_VIEW': name, 'OPENGLCONTEXT_IBL': 'off', 'OPENGLCONTEXT_TONE_MAPPING': 'none'}
    with scene_context(ball(), size=SIZE, environment=environment) as context:
        for _ in range(4):
            image = drawn_image(context)
    return np.asarray(image).astype(int)


def at(image, dx):
    """The pixel ``dx`` of 96 to the right of the ball's centre."""
    return image[SIZE[1] // 2, SIZE[0] // 2 + dx, :3]


@pytest.mark.parametrize('name,expected', [
    ('roughness', [ROUGHNESS] * 3),
    ('metallic', [METALLIC] * 3),
    ('albedo', [1.0, 0.0, 0.0]),
    ('normal', [0.5, 0.5, 1.0]),
])
def test_an_input_is_drawn_as_its_value(name, expected):
    assert np.allclose(at(view(name), 0) / 255.0, expected, atol=0.02)


def test_the_shadow_view_is_white_where_the_light_arrives_and_blue_where_none_faces_the_surface():
    image = view('shadow')
    assert np.allclose(at(image, 20) / 255.0, [1.0, 1.0, 1.0], atol=0.02)
    assert np.allclose(at(image, -20) / 255.0, [0.0, 0.0, 0.4], atol=0.02)


def test_a_term_is_drawn_where_it_has_light_and_black_where_it_has_none():
    lit, away = at(view('direct-diffuse'), 20), at(view('direct-diffuse'), -20)
    assert lit[0] > 20 and lit[1] == lit[2] == 0
    assert tuple(away) == (0, 0, 0)


def test_every_view_has_a_label_and_an_index_in_the_shader_order():
    assert len(renderoptions.DEBUG_VIEW_LABELS) == len(renderoptions.DEBUG_VIEWS)
    assert renderoptions.DEBUG_VIEWS[0] == 'off'
