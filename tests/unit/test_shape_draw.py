"""A shape that is one mesh is drawn from the record of what it sets and draws.

The record (:mod:`OpenGLContext.passes.shapedraw`) is held while nothing it was made from changes
and replayed by the lit pass. These tests hold it to the picture ``Shape.Render`` draws, to
every input it is made from, to what a still frame asks of GL and to what a shape costs.
"""
import sys
import numpy as np
import pytest

from OpenGLContext.passes import shapedraw
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.scenegraph.shape import Shape
from OpenGLContext.testing.glcontext import profile_unavailable
from OpenGLContext.testing.memo import check_memo_inputs
from OpenGLContext.testing.scaling import check_scaling
from OpenGLContext.testing.scenes import drawn_image, scene_context
from OpenGLContext.testing.stillframe import counting_gl
from tests.unit.frame_costs import counting


@pytest.fixture(autouse=True)
def core():
    refused = profile_unavailable('core')
    if refused:
        pytest.skip(refused)


def _look(colour, **fields):
    return basenodes.Appearance(material=basenodes.Material(diffuseColor=colour, **fields))


def _texture(seed=0):
    texels = [0xFF0000 + seed, 0x00FF00, 0x0000FF, 0xFFFF00 + seed]
    return basenodes.PixelTexture(image=[2, 2, 3, *texels])


def _surface(index):
    """A bumpy ball of vertices of its own, so no two share arrays"""
    rng = np.random.default_rng(index)
    points = []
    for ring in range(5):
        for side in range(6):
            angle = side * np.pi / 3.0
            radius = 0.45 * np.sin(np.pi * ring / 4.0) * (1.0 + 0.2 * rng.uniform(-1, 1))
            points.append((radius * np.cos(angle), 0.45 * np.cos(np.pi * ring / 4.0), radius * np.sin(angle)))
    faces = []
    for ring in range(4):
        for side in range(6):
            first, after = ring * 6 + side, ring * 6 + (side + 1) % 6
            faces += [first, first + 6, after + 6, after, -1]
    return basenodes.IndexedFaceSet(coord=basenodes.Coordinate(point=points), coordIndex=faces, creaseAngle=1.0)


def _placed(x, y, z, shape, scale=(1, 1, 1)):
    return basenodes.Transform(translation=(x, y, z), scale=scale, children=[shape])


def _mixed():
    """Shapes of every kind the record takes and several it leaves to ``Shape.Render``, in view"""
    painted = basenodes.Appearance(material=basenodes.Material(diffuseColor=(1, 1, 1)), texture=_texture())
    coloured = basenodes.IndexedFaceSet(
        coord=basenodes.Coordinate(point=[(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)]), coordIndex=[0, 1, 2, 3, -1],
        color=basenodes.Color(color=[(1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 0)]), colorPerVertex=True)
    open_surface = _surface(9)
    open_surface.solid = False
    generated = _surface(10)
    generated.texCoord = basenodes.TextureCoordinateGenerator(mode='COORD')
    kids = [basenodes.DirectionalLight(direction=(-0.4, -1, -0.5), intensity=1.4)]
    placed = [
        (basenodes.Sphere(radius=0.4), _look((0.9, 0.2, 0.1))),
        (basenodes.Sphere(radius=0.4), _look((0.1, 0.8, 0.2), shininess=0.8)),
        (basenodes.Box(size=(0.7, 0.7, 0.7)), painted),
        (basenodes.Box(size=(0.7, 0.5, 0.9)), _look((0.2, 0.3, 0.9))),
        (_surface(1), _look((0.5, 0.5, 0.1))),
        (_surface(2), basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.8, 0.6, 0.2), metallic=1.0,
                                                                     roughness=0.3))),
        (coloured, _look((1, 1, 1))),
        (open_surface, _look((0.3, 0.9, 0.9))),
        (generated, painted),
        (basenodes.Cone(bottomRadius=0.4, height=0.8), _look((0.6, 0.1, 0.6))),
        (basenodes.Cylinder(radius=0.3, height=0.8), basenodes.Appearance(material=basenodes.Material(
            diffuseColor=(0.7, 0.7, 0.2), transparency=0.5))),
        (basenodes.Text(string=['text']), _look((1, 1, 1))),
        (basenodes.IndexedLineSet(coord=basenodes.Coordinate(point=[(0, 0, 0), (1, 1, 0), (1, 0, 0)]),
                                  coordIndex=[0, 1, 2, -1]), _look((1, 1, 0), emissiveColor=(1, 1, 0))),
        (basenodes.Sphere(radius=0.4), None),
    ]
    for index, (geometry, appearance) in enumerate(placed):
        scale = (-1, 1, 1) if index == 3 else ((1.0, 1.6, 1.0) if index == 1 else (1, 1, 1))
        kids.append(_placed((index % 4) * 1.3 - 2.0, 0.9 - (index // 4) * 1.2, -6 - (index % 3), basenodes.Shape(
            geometry=geometry, appearance=appearance), scale))
    return kids


def _frame(context, records):
    context.contextDefinition.shapeRecords = records
    for _ in range(2):
        context.OnDraw(force=1)
    return drawn_image(context)


def test_every_kind_of_shape_is_drawn_as_it_is_without_records():
    with scene_context(_mixed(), size=(160, 120), instancing=False) as context:
        slow = _frame(context, False)
        fast = _frame(context, True)
    assert slow.std() > 5
    assert np.array_equal(slow, fast)


def test_plain_shapes_are_not_drawn_through_shape_render(monkeypatch):
    spheres = [_placed(index * 0.9 - 3, 0, -6, basenodes.Shape(
        geometry=basenodes.Sphere(radius=0.4), appearance=_look((index / 6.0, 0.5, 0.5)))) for index in range(6)]
    with scene_context(spheres, size=(96, 96), instancing=False) as context:
        context.OnDraw(force=1)
        asked = counting(monkeypatch, Shape, 'Render')
        context.OnDraw(force=1)
        assert not asked
        context.contextDefinition.shapeRecords = False
        context.OnDraw(force=1)
        assert len(asked) == 6


def test_shapes_the_record_does_not_take_are_drawn_among_those_it_does(monkeypatch):
    """A mesh with generated texture coordinates goes through ``Shape.Render`` among shapes drawn from records"""
    with scene_context(_mixed(), size=(96, 96), instancing=False) as context:
        context.OnDraw(force=1)
        asked = counting(monkeypatch, Shape, 'Render')
        context.OnDraw(force=1)
    assert len(asked) == 1


def _zoned_row():
    """Six spheres in a row, the three on the left inside a zone that dims the environment"""
    row = [_placed(index * 0.9 - 3, 0, -6, basenodes.Shape(
        geometry=basenodes.Sphere(radius=0.4), appearance=_look((index / 6.0, 0.5, 0.5)))) for index in range(6)]
    zone = basenodes.Transform(translation=(-2.1, 0, -6), children=[
        basenodes.Zone(size=(3.0, 3.0, 3.0), blend=0.0, settings=[basenodes.ZoneEnvironment(intensity=0.1)])])
    return [basenodes.DirectionalLight(direction=(-0.4, -1, -0.5), intensity=1.4), *row, zone]


def test_a_frame_with_a_zone_draws_the_shapes_from_records(monkeypatch):
    """A zone is an object's own state, set before its draw, so it does not send every shape through ``Shape.Render``"""
    with scene_context(_zoned_row(), size=(96, 96), instancing=False) as context:
        context.OnDraw(force=1)
        asked = counting(monkeypatch, Shape, 'Render')
        context.OnDraw(force=1)
        assert not asked


def test_a_frame_with_a_zone_is_drawn_as_it_is_without_records():
    with scene_context(_zoned_row(), size=(160, 120), instancing=False) as context:
        slow = _frame(context, False)
        fast = _frame(context, True)
    assert slow.std() > 5
    assert np.array_equal(slow, fast)


def _mirror_room():
    from tests.unit import webgpu_mirror_scenes as mirrors
    return mirrors.a_mirror_on_the_wall()


def test_a_frame_with_a_mirror_draws_the_shapes_that_are_not_mirrors_from_records(monkeypatch):
    """The room has a mirror and three shapes; the mirror is the one ``Shape.Render`` draws in the viewer's frame"""
    with scene_context(_mirror_room(), size=(96, 96), instancing=False, shadows=False) as context:
        for _ in range(4):
            context.OnDraw(force=1)
        asked = counting(monkeypatch, Shape, 'Render')
        context.OnDraw(force=1)
        assert len(asked) == 1, 'only the mirror is drawn through Shape.Render'
        context.contextDefinition.shapeRecords = False
        asked.clear()
        context.OnDraw(force=1)
        assert len(asked) > 4, 'the room and the mirror view are drawn through Shape.Render without records'


def test_a_room_with_a_mirror_is_drawn_as_it_is_without_records():
    with scene_context(_mirror_room(), size=(96, 96), instancing=False, shadows=False) as context:
        context.contextDefinition.shapeRecords = False
        for _ in range(4):
            context.OnDraw(force=1)
        slow = drawn_image(context)
        context.contextDefinition.shapeRecords = True
        for _ in range(4):
            context.OnDraw(force=1)
        fast = drawn_image(context)
    assert slow.std() > 5
    assert np.array_equal(slow, fast)


# -- every input the record is made from ----------------------------------------------

def _ball():
    material = basenodes.Material(diffuseColor=(0.8, 0.1, 0.1))
    texture = _texture(0)
    appearance = basenodes.Appearance(material=material, texture=texture)
    sphere = basenodes.Sphere(radius=0.9)
    shape = basenodes.Shape(geometry=sphere, appearance=appearance)
    return shape, appearance, material, texture, sphere


def test_the_record_follows_every_input_it_is_made_from():
    shape, appearance, material, texture, sphere = _ball()
    scene = [basenodes.DirectionalLight(direction=(-0.4, -1, -0.5)),
             basenodes.Transform(translation=(0, 0, -4), children=[shape])]
    with scene_context(scene, size=(96, 96), instancing=False) as context:
        context.OnDraw(force=1)
        edits = {
            'material.diffuseColor': lambda: setattr(material, 'diffuseColor', (0.1, 0.9, 0.1)),
            'material.shininess': lambda: setattr(material, 'shininess', 0.9),
            'texture.image': lambda: setattr(texture, 'image', _texture(30).image),
            'texture.image again': lambda: setattr(appearance.texture, 'image', [2, 2, 3, 0x808080, 0x0, 0xFFFFFF, 0x404040]),
            'appearance.textureTransform': lambda: setattr(appearance, 'textureTransform', basenodes.TextureTransform(
                scale=(3, 3))),
            'appearance.texture': lambda: setattr(appearance, 'texture', None),
            'material.transparency': lambda: setattr(material, 'transparency', 0.6),
            'geometry.radius': lambda: setattr(sphere, 'radius', 0.5),
            'shape.geometry': lambda: setattr(shape, 'geometry', basenodes.Box(size=(1.2, 1.2, 1.2))),
            'shape.appearance': lambda: setattr(shape, 'appearance', _look((0.2, 0.2, 0.9))),
        }

        def answer(records):
            def ask():
                return _frame(context, records)
            return ask

        check_memo_inputs(answer(True), edits, fresh=answer(False), same=np.array_equal)


# -- what a still frame asks of GL ----------------------------------------------------

def _field(count, kind='unique'):
    shapes = []
    for index in range(count):
        geometry = _surface(index) if kind == 'unique' else basenodes.Sphere(radius=0.4)
        shapes.append(_placed((index % 10) * 1.1 - 5, 2 - (index // 10) * 1.1, -14, basenodes.Shape(
            geometry=geometry, appearance=_look((index % 7 / 7.0, index % 5 / 5.0, index % 3 / 3.0)))))
    return [basenodes.DirectionalLight(direction=(-0.4, -1, -0.5))] + shapes


def test_a_still_frame_of_unique_shapes_makes_nothing_and_draws_each_once():
    count = 60
    with scene_context(_field(count), size=(96, 96), instancing=False) as context:
        for _ in range(3):
            context.OnDraw(force=1)
        names = ('glDrawElements', 'glDrawArrays', 'glBindBufferBase', 'glActiveTexture', 'glBufferData',
                 'glGenBuffers', 'glGenVertexArrays', 'glCompileShader', 'glTexImage2D')
        with counting_gl(names) as work:
            context.OnDraw(force=1)
    calls = work.calls
    assert calls['glDrawElements'] + calls['glDrawArrays'] == count
    assert calls['glBindBufferBase'] <= count + 8
    assert calls['glActiveTexture'] <= 8
    assert not (calls['glBufferData'] or calls['glGenBuffers'] or calls['glGenVertexArrays']
                or calls['glCompileShader'] or calls['glTexImage2D'])


def _python_calls(work):
    """How many Python functions ``work`` calls"""
    count = [0]

    def profile(_frame, event, _argument):
        if event == 'call':
            count[0] += 1

    sys.setprofile(profile)
    try:
        work()
    finally:
        sys.setprofile(None)
    return count[0]


def test_a_shape_costs_a_bounded_number_of_python_calls_a_frame():
    sizes = {}

    def prepare(n):
        context_manager = scene_context(_field(n), size=(96, 96), instancing=False)
        context = context_manager.__enter__()
        prepare.managers.append(context_manager)
        for _ in range(3):
            context.OnDraw(force=1)

        def work():
            sizes[n] = _python_calls(lambda: context.OnDraw(force=1))
            return sizes[n]
        return work

    prepare.managers = []
    try:
        check_scaling(prepare, n=20, most=4.4, measure='count')
    finally:
        for manager in reversed(prepare.managers):
            manager.__exit__(None, None, None)
    per_shape = (sizes[80] - sizes[20]) / 60.0
    assert per_shape <= 45, 'a shape costs %.1f Python calls a frame' % per_shape


def test_shape_draws_are_made_again_when_the_environment_changes():
    from OpenGLContext.passes import shapestate
    scene = _field(3, 'sphere')
    with scene_context(scene, size=(96, 96), instancing=False) as context:
        context.OnDraw(force=1)
        shape = scene[1].children[0]
        held = context.cache.getData(shape, shapedraw.DRAW_KEY)
        assert held is not None
        assert context.cache.getData(shape, shapedraw.DRAW_KEY) is held
        shapestate.environment_changed()
        context.OnDraw(force=1)
        assert context.cache.getData(shape, shapedraw.DRAW_KEY) is not held


def test_draws_that_set_the_same_uniforms_hold_the_one_state():
    scene = _field(3, 'sphere')
    with scene_context(scene, size=(96, 96), instancing=False) as context:
        context.OnDraw(force=1)
        looks = [context.cache.getData(each.children[0], shapedraw.DRAW_KEY).look for each in scene[1:]]
    colours = {tuple(look.appearance.material.diffuseColor) for look in looks}
    assert len(looks) == 3 and len(colours) == 3
    fit = shapedraw.Fit((), 0, None, False)
    states = [shapedraw.state_of(look, fit, False) for look in looks]
    assert states[0] is states[1] is states[2]
    assert shapedraw.state_of(looks[0], fit, True) is not states[0]


def test_the_states_that_are_kept_hold_no_node_of_the_scene():
    """The table of states outlives every scene: a state holds the values it sets, not the nodes they were read from"""
    import gc
    import weakref

    from OpenGLContext.passes.pbrpass import _ALPHA_MODES
    from OpenGLContext.scenegraph.imagedata import ImageDataTexture
    from OpenGLContext.scenegraph.texturemapping import IDENTITY

    material = PhysicalMaterial(baseColor=(0.5, 0.5, 0.5))
    texture = ImageDataTexture()
    appearance = basenodes.Appearance(material=material)
    look = shapedraw.Look(material, appearance, IDENTITY, (0, True), 1.0, _ALPHA_MODES['OPAQUE'], 0.5, False, 0.0, 1.0,
                          None, {'baseColor': texture}, ('a look no other test makes',))
    state = shapedraw.state_of(look, shapedraw.Fit((), 0, None, False), False)
    assert shapedraw.state_of(look, shapedraw.Fit((), 0, None, False), False) is state
    held = [weakref.ref(node) for node in (material, appearance, texture)]
    del look, material, appearance, texture
    gc.collect()
    assert [each() for each in held] == [None, None, None]


def _drawn_with_texture(texture):
    shape = basenodes.Shape(geometry=basenodes.Box(size=(0.8, 0.8, 0.8)), appearance=basenodes.Appearance(
        material=PhysicalMaterial(baseColor=(1, 1, 1), baseTexture=texture)))
    return shape, [basenodes.DirectionalLight(direction=(-0.4, -1, -0.5)), _placed(0, 0, -3, shape)]


def test_a_draw_whose_texture_failed_to_load_is_settled():
    """A texture whose url names nothing is not coming: the shape draws without the map, from a draw that is kept"""
    import time

    from vrml.x3d import loadsensor

    from OpenGLContext.scenegraph.imagetexture import ImageTexture

    texture = ImageTexture(url=['/nonexistent/directory/no-such-image.png'])
    shape, scene = _drawn_with_texture(texture)
    with scene_context(scene, size=(96, 96), instancing=False) as context:
        deadline = time.monotonic() + 20
        while loadsensor.load_state(texture) != loadsensor.FAILED:
            assert time.monotonic() < deadline, 'the read did not finish'
            time.sleep(0.01)
        context.OnDraw(force=1)
        held = context.cache.getData(shape, shapedraw.DRAW_KEY)
        assert held.settled
        context.OnDraw(force=1)
        assert context.cache.getData(shape, shapedraw.DRAW_KEY) is held


def test_a_draw_whose_texture_is_still_loading_is_made_again():
    from vrml.x3d import loadsensor

    from OpenGLContext.scenegraph.imagedata import ImageDataTexture

    texture = ImageDataTexture()
    loadsensor.set_load_state(texture, loadsensor.LOADING)
    shape, scene = _drawn_with_texture(texture)
    with scene_context(scene, size=(96, 96), instancing=False) as context:
        context.OnDraw(force=1)
        held = context.cache.getData(shape, shapedraw.DRAW_KEY)
        assert not held.settled
        context.OnDraw(force=1)
        assert context.cache.getData(shape, shapedraw.DRAW_KEY) is not held


def test_a_shape_that_draws_itself_is_set_up_from_its_record(monkeypatch):
    from OpenGLContext.passes import pbrpass
    labels = [_placed(index * 1.5 - 3, 0, -6, basenodes.Shape(
        geometry=basenodes.Text(string=['label %d' % index]), appearance=_look((1, 1, 1)))) for index in range(5)]
    with scene_context(labels, size=(96, 96), instancing=False) as context:
        for _ in range(3):
            context.OnDraw(force=1)
        configured = counting(monkeypatch, pbrpass.PBRShaderProgram, 'configure_appearance')
        context.OnDraw(force=1)
        assert not configured
        context.contextDefinition.shapeRecords = False
        context.OnDraw(force=1)
        assert len(configured) == 5
