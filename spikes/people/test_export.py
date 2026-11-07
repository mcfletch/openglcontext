"""The exported figure, through the engine's own character machinery."""

import numpy as np

from export import export_glb


def load(figure):
    from OpenGLContext.character.model import CharacterModel
    return CharacterModel.load(export_glb(figure, None))


def meshes_of(model):
    found = []

    def walk(node):
        geometry = getattr(node, 'geometry', None)
        if geometry is not None and getattr(geometry, 'positions', None) is not None:
            found.append(geometry)
        for child in getattr(node, 'children', None) or []:
            walk(child)

    walk(model.group)
    return found


def test_the_engine_loads_a_figure_as_a_humanoid_with_every_clip(figure):
    model = load(figure)
    assert model.humanoid is not None
    assert len(model.clips) == 43 and 'Walk_Loop' in model.clips
    assert len(meshes_of(model)) == len(figure.parts)


def test_the_engines_skinning_agrees_with_the_editors_at_a_moment_in_a_clip(figure):
    model = load(figure)
    model.play('Walk_Loop')
    model.update(0.37)
    ours = {part.name: positions for part, positions, _ in figure.posed('Walk_Loop', 0.37)}
    for mesh, part in zip(meshes_of(model), figure.parts):
        theirs = np.asarray(mesh.posed_positions())
        assert theirs.shape == ours[part.name].shape
        assert np.abs(theirs - ours[part.name]).max() < 1e-4, part.name


def test_the_exported_rest_pose_is_the_shaped_body(figure):
    model = load(figure)
    body = meshes_of(model)[0]
    assert np.abs(np.asarray(body.positions) - figure.parts[0].rest_positions).max() < 1e-5
