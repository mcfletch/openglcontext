"""A figure with a coarser mesh for when it is far away.

Pure Python/numpy -- no GL. What a level has to be is the *same body*: posed by
the skeleton that is already being posed, drawn in the same place, and refused
outright where it is skinned to something else.
"""
import numpy as np
import pytest

import pygltflib

from vrml.vrml97 import nodetypes

from OpenGLContext import visitor
from OpenGLContext.character.levels import levels_match
from OpenGLContext.character.model import CharacterModel
from OpenGLContext.loaders.gltf import load_gltf, parse_gltf
from OpenGLContext.scenegraph.lod import LOD
from OpenGLContext.scenegraph.walk import reachable
from tests.helpers._character_assets import character_glb, skinned_bar_glb


@pytest.fixture(scope='module')
def fine():
    return parse_gltf(skinned_bar_glb(rings=8))


@pytest.fixture(scope='module')
def coarse():
    return parse_gltf(skinned_bar_glb(rings=3))


def _with_parts(rings, names, offsets=None):
    """The skinned bar split into parts named ``names``: one node and one skin each, over the rig's two joints.

    ``offsets`` maps a part's name to the translation its node is placed at.
    """
    data = pygltflib.GLTF2.load_from_bytes(skinned_bar_glb(rings=rings))
    bar, skin = data.nodes[2], data.skins[0]
    data.nodes, data.skins = data.nodes[:2], []
    data.scenes[0].nodes = [0]
    for name in names:
        data.skins.append(pygltflib.Skin(joints=list(skin.joints), inverseBindMatrices=skin.inverseBindMatrices, skeleton=skin.skeleton))
        data.nodes.append(pygltflib.Node(name=name, mesh=bar.mesh, skin=len(data.skins) - 1, translation=list((offsets or {}).get(name, (0.0, 0.0, 0.0)))))
        data.scenes[0].nodes.append(len(data.nodes) - 1)
    return parse_gltf(b''.join(data.save_to_bytes()))


def _model(document):
    return CharacterModel(load_gltf(document=document))


def _lods(node):
    return [each for each in reachable(node, fields=('children',))
            if isinstance(each, LOD)]


class TestTakingALevel:
    def test_a_coarser_mesh_of_the_same_rig_is_taken(self, fine, coarse):
        model = _model(fine)

        assert model.add_level(None, 20.0, document=coarse) is True
        assert len(_lods(model.group)) == len(model.mixer.skins)

    def test_a_different_skeleton_is_refused(self, fine):
        """A coarse mesh posed by the wrong bones is worse than a fine one."""
        model = _model(fine)
        other = parse_gltf(character_glb())

        assert model.add_level(None, 20.0, document=other) is False
        assert _lods(model.group) == []

    def test_the_levels_are_told_apart_by_their_joint_names(self, fine, coarse):
        assert levels_match(load_gltf(document=fine), load_gltf(document=coarse))
        assert not levels_match(load_gltf(document=fine),
                                load_gltf(document=parse_gltf(character_glb())))

    def test_the_finer_level_is_the_one_named_first(self, fine, coarse):
        model = _model(fine)
        model.add_level(None, 20.0, document=coarse)

        node = _lods(model.group)[0]
        near = _skinned_under(node.level[0])
        far = _skinned_under(node.level[1])

        assert len(near[0].positions) > len(far[0].positions)


class TestALevelOfDifferentParts:
    """A coarse export may leave a part out (a hat, hair painted into the skin) and a figure is still one body."""

    def test_a_part_the_coarse_level_lacks_is_not_drawn_at_range(self):
        model = _model(_with_parts(8, ('Bar', 'Cap')))

        assert model.add_level(None, 20.0, document=_with_parts(3, ('Bar',))) is True

        (node,) = _lods(model.group)
        assert len(_skinned_under(node.level[0])) == 2
        assert len(_skinned_under(node.level[1])) == 1

    def test_parts_are_paired_by_name_whatever_their_order(self):
        model = _model(_with_parts(8, ('Bar', 'Cap')))

        assert model.add_level(None, 20.0, document=_with_parts(3, ('Cap',))) is True

        (node,) = _lods(model.group)
        (far,) = _skinned_under(node.level[1])
        capped = [skin for skin in model.mixer.skins if far in skin.meshes]
        assert [model.scene.node_names[int(skin.mesh_node)] for skin in capped] == ['Cap']

    @pytest.mark.parametrize('suffix', ['_lod1', '.LOD2', '-lod1'])
    def test_a_level_number_at_the_end_of_a_name_is_not_part_of_it(self, suffix):
        model = _model(_with_parts(8, ('Bar', 'Cap')))

        assert model.add_level(None, 20.0, document=_with_parts(3, ('Cap' + suffix,))) is True

        (node,) = _lods(model.group)
        (far,) = _skinned_under(node.level[1])
        capped = [skin for skin in model.mixer.skins if far in skin.meshes]
        assert [model.scene.node_names[int(skin.mesh_node)] for skin in capped] == ['Cap']

    def test_a_part_the_figure_has_no_place_for_refuses_the_level(self):
        model = _model(_with_parts(8, ('Bar', 'Cap')))

        assert model.add_level(None, 20.0, document=_with_parts(3, ('Bar', 'Wing'))) is False
        assert _lods(model.group) == []

    def test_the_levels_match_where_parts_are_left_out(self):
        assert levels_match(load_gltf(document=_with_parts(8, ('Bar', 'Cap'))), load_gltf(document=_with_parts(3, ('Bar',))))
        assert not levels_match(load_gltf(document=_with_parts(8, ('Bar',))), load_gltf(document=_with_parts(3, ('Bar', 'Cap'))))


class TestOneChoiceForAFigure:
    """The parts of a figure are one body at one distance, so one LOD node chooses for all of them."""

    def test_parts_placed_alike_share_one_node(self):
        model = _model(_with_parts(8, ('Bar', 'Cap', 'Hat')))

        assert model.add_level(None, 20.0, document=_with_parts(3, ('Bar', 'Cap', 'Hat'))) is True

        (node,) = _lods(model.group)
        assert len(_skinned_under(node.level[0])) == 3
        assert len(_skinned_under(node.level[1])) == 3

    def test_parts_placed_differently_keep_a_node_each(self):
        offsets = {'Bar': (0.0, 0.0, 0.0), 'Cap': (0.0, 0.5, 0.0)}
        model = _model(_with_parts(8, ('Bar', 'Cap'), offsets))

        assert model.add_level(None, 20.0, document=_with_parts(3, ('Bar', 'Cap'), offsets)) is True

        assert len(_lods(model.group)) == 2


class TestTheRendererReachesTheLevelItDraws:
    """A level has to be held in a node the rendering traversal walks into.

    That traversal follows ``renderedChildren`` and nothing else
    (:mod:`OpenGLContext.visitor`), and it is how the flat pass gathers the
    node-paths it draws from.  A level held in a node offering none is a level
    whose meshes are never gathered: the figure keeps its skeleton, poses every
    frame, and puts nothing on screen.
    """

    def _reachable(self, model):
        return visitor.find(model.group, nodetypes.Rendering)

    def test_taking_a_level_leaves_the_near_meshes_reachable(self, fine,
                                                             coarse):
        """Close up, a figure draws what it drew before it had any levels."""
        model = _model(fine)
        before = len(self._reachable(model))
        assert before, 'a figure with no levels should already draw something'

        assert model.add_level(None, 20.0, document=coarse) is True

        assert len(self._reachable(model)) == before

    def test_the_coarse_level_is_reachable_once_it_is_chosen(self, fine,
                                                             coarse):
        model = _model(fine)
        model.add_level(None, 20.0, document=coarse)
        for node in _lods(model.group):
            node.select(1000.0)

        assert self._reachable(model), 'the level chosen for range draws nothing'


def _skinned_under(node):
    return [each for each in reachable(node, fields=('children', 'geometry'))
            if getattr(each, 'skin_joints', None) is not None]


class TestOnePoseForEveryLevel:
    def test_both_levels_are_posed_by_the_one_skeleton(self, fine, coarse):
        """The point of a level: the geometry differs and nothing else does."""
        model = _model(fine)
        before = [len(skin.meshes) for skin in model.mixer.skins]
        model.add_level(None, 20.0, document=coarse)

        model.play(sorted(model.clips)[0])
        model.update(0.5)

        assert [len(skin.meshes) for skin in model.mixer.skins] == \
            [count + 1 for count in before], 'the coarse meshes joined the skin'
        for skin in model.mixer.skins:
            assert len(skin.meshes) >= 2
            posed = [mesh.skin_matrices for mesh in skin.meshes]
            assert all(matrices is not None for matrices in posed)
            for matrices in posed[1:]:
                assert np.allclose(matrices, posed[0])

    def test_the_levels_share_one_range_of_the_joint_palette(self, fine, coarse):
        """They are handed the same matrices, so there is one range to hold."""
        model = _model(fine)
        model.add_level(None, 20.0, document=coarse)

        for skin in model.mixer.skins:
            peers = [getattr(mesh, '_palette_peer', None)
                     for mesh in skin.meshes[1:]]
            assert peers and all(peer is skin.meshes[0] for peer in peers)

    def test_posing_costs_what_one_level_costs(self, fine, coarse):
        """A second level must not double the animation work."""
        plain = _model(fine)
        plain.play(sorted(plain.clips)[0])
        levelled = _model(fine)
        levelled.add_level(None, 20.0, document=coarse)
        levelled.play(sorted(levelled.clips)[0])

        assert len(levelled.mixer._skin_plans) == len(plain.mixer._skin_plans)
