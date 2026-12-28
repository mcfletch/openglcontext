"""What each path of a walk is drawn with, as the order of a frame's shapes reads it"""
import numpy as np

from OpenGLContext import frustum
from OpenGLContext.passes._flat import FlatPass
from OpenGLContext.passes.shaderfeatures import shape_needs
from OpenGLContext.passes.walklooks import WalkLooks
from OpenGLContext.scenegraph import basenodes, rendermodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.memo import check_memo_inputs


def _scene(count=6):
    shared = basenodes.Appearance(material=PhysicalMaterial())
    shapes = [basenodes.Shape(geometry=basenodes.Box(), appearance=shared if index % 2 else basenodes.Appearance(
        material=PhysicalMaterial(baseColor=(0.1 * index, 0.5, 0.5)))) for index in range(count)]
    passing = FlatPass(basenodes.sceneGraph(children=[
        basenodes.Transform(translation=(index * 3.0, 0, 0), children=[shape]) for index, shape in enumerate(shapes)]), [])
    passing.frustum = frustum.Frustum(planes=np.zeros((0, 4), 'f'))
    return shapes, passing


def _ranks(labels):
    """``labels`` as the order each first appears in, so that two numberings of the same grouping are equal"""
    seen: dict = {}
    return tuple(seen.setdefault(label, len(seen)) for label in labels)


def _asked(passing, rows):
    walked = passing._walkPaths()  # noqa: SLF001 the walk holds the looks
    looks = walked.derive('looks', lambda: WalkLooks(len(walked.nodes)))
    group, moded, needs, needs_list = looks.of(rows, walked.nodes)
    return _ranks(group.tolist()), tuple(moded.tolist()), _ranks(None if needs_list[each] is None else needs_list[each] for each in needs.tolist())


def _worked_out(passing, rows):
    nodes = [passing._walkPaths(fresh=True).nodes[row] for row in rows.tolist()]  # noqa: SLF001 as above
    return (_ranks((getattr(node.appearance, 'material', None), node.appearance) for node in nodes),
            tuple(bool(rendermodes.has_modes(node.appearance)) for node in nodes), _ranks(shape_needs(node) for node in nodes))


def test_the_looks_of_the_shapes_asked_follow_every_input_they_are_made_from():
    shapes, passing = _scene()
    rows = np.array([passing._walkPaths().nodes.index(shape) for shape in shapes])  # noqa: SLF001 as above
    for _settling in range(3):
        _asked(passing, rows)
    check_memo_inputs(lambda: _asked(passing, rows), [
        ('an appearance is replaced', lambda: setattr(shapes[1], 'appearance', basenodes.Appearance(material=PhysicalMaterial()))),
        ('a blend mode is set', lambda: setattr(shapes[2].appearance, 'blendMode', rendermodes.BlendMode())),
        ('a material is transmissive', lambda: setattr(shapes[4].appearance.material, 'transmission', 0.5)),
        ('a shape is given another appearance after a texture moved', lambda: (
            setattr(shapes[0].appearance, 'textureTransform', basenodes.TextureTransformMatrix3D()),
            setattr(shapes[5], 'appearance', shapes[0].appearance))),
    ], fresh=lambda: _worked_out(passing, rows))


def test_a_path_is_asked_once_until_its_shape_changes(monkeypatch):
    shapes, passing = _scene()
    rows = np.array([passing._walkPaths().nodes.index(shape) for shape in shapes])  # noqa: SLF001 as above
    for _settling in range(3):
        _asked(passing, rows)
    asked = []
    real = shape_needs
    monkeypatch.setattr('OpenGLContext.passes.shaderfeatures.shape_needs', lambda node: asked.append(node) or real(node))
    _asked(passing, rows)
    assert not asked
    shapes[3].appearance = basenodes.Appearance(material=PhysicalMaterial())
    _asked(passing, rows)
    assert asked == [shapes[3]]


def test_the_looks_of_a_table_of_many_appearances_start_afresh_when_carried():
    looks = WalkLooks(2)
    looks._groups.update({index: index for index in range(100)})  # noqa: SLF001 more groups than the table has room for
    assert len(looks.forgetting([0])._groups) == 0  # noqa: SLF001 as above
