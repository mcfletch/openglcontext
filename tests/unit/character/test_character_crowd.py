"""Posing many figures together, against posing them one at a time.

Pure Python/numpy -- no GL. A crowd exists only to be faster, so the whole of
what it has to prove is that it is not *different*: every figure ends the frame
in the pose it would have been in had it been updated on its own, whatever it
happens to be doing -- one clip, a cross-fade, a masked layer over another, an
additive layer on top.
"""
import numpy as np
import pytest

import pygltflib

from OpenGLContext.character.crowd import Crowd, Member
from OpenGLContext.character.model import CharacterModel
from OpenGLContext.loaders.gltf import load_gltf, parse_gltf
from tests.helpers._character_assets import character_glb, skinned_bar_glb


@pytest.fixture(scope='module')
def document():
    return parse_gltf(character_glb())


def _figure(document):
    model = CharacterModel(load_gltf(document=document))
    model.mixer.pose_write = 'all'
    return model


def _pose_of(model):
    """Where every joint of a figure has ended up."""
    return np.concatenate([
        np.asarray([list(x.translation) for x in model.mixer.rig.transforms]),
        np.asarray([list(x.rotation) for x in model.mixer.rig.transforms]),
        np.asarray([list(x.scale) for x in model.mixer.rig.transforms]),
    ], axis=1)


def _skin_of(model):
    return [np.asarray(mesh.skin_matrices)
            for skin in model.mixer.skins for mesh in skin.meshes]


def _both_ways(document, arrange, steps=6, dt=1 / 30.0):
    """One figure updated alone and one in a crowd, told to do the same thing."""
    alone, together = _figure(document), _figure(document)
    crowd = Crowd()
    crowd.add(together)
    for model in (alone, together):
        arrange(model)
    for _ in range(steps):
        alone.update(dt)
        crowd.update(dt)
    return alone, together


class TestOneFigureAgrees:
    def test_a_single_clip(self, document):
        alone, together = _both_ways(document, lambda m: m.play('raise'))

        assert np.allclose(_pose_of(alone), _pose_of(together), atol=1e-9)

    def test_a_cross_fade_in_progress(self, document):
        def arrange(model):
            model.play('raise')
            model.play('kick', fade=1.0)

        alone, together = _both_ways(document, arrange, steps=3)

        assert np.allclose(_pose_of(alone), _pose_of(together), atol=1e-9)

    def test_a_masked_layer_over_the_base(self, document):
        def arrange(model):
            model.play('kick')
            model.layer('upper', mask=model.mask('spine')).play('raise')

        alone, together = _both_ways(document, arrange)

        assert np.allclose(_pose_of(alone), _pose_of(together), atol=1e-9)

    def test_a_layer_at_part_weight(self, document):
        def arrange(model):
            model.play('kick')
            model.layer('half', weight=0.4).play('raise')

        alone, together = _both_ways(document, arrange)

        assert np.allclose(_pose_of(alone), _pose_of(together), atol=1e-9)

    def test_an_additive_layer(self, document):
        def arrange(model):
            model.play('kick')
            model.layer('recoil', additive=True).play('raise')

        alone, together = _both_ways(document, arrange)

        assert np.allclose(_pose_of(alone), _pose_of(together), atol=1e-9)

    def test_the_joint_matrices_agree_too(self, document):
        """The pose is what is seen; the joint matrices are what is drawn."""
        alone, together = _both_ways(document, lambda m: m.play('raise'))

        for one, other in zip(_skin_of(alone), _skin_of(together), strict=True):
            assert np.allclose(one, other, atol=1e-9)


class TestManyFiguresAgree:
    def test_every_figure_of_a_mixed_crowd(self, document):
        """Figures on different clips at different phases, together and alone."""
        clips = ['raise', 'kick']
        crowd = Crowd()
        alone, together = [], []
        for index in range(7):
            one, other = _figure(document), _figure(document)
            for model in (one, other):
                model.play(clips[index % 2])
                model.mixer.layers[0].tracks[0].time = 0.13 * index
            alone.append(one)
            together.append(crowd.add(other) and other)
        for _ in range(5):
            for model in alone:
                model.update(1 / 30.0)
            crowd.update(1 / 30.0)

        for one, other in zip(alone, together, strict=True):
            assert np.allclose(_pose_of(one), _pose_of(other), atol=1e-9)

    def test_figures_whose_layers_are_at_different_weights_agree(self, document):
        """The same layers at unequal weights is one group, not one weight.

        A crowd gathers figures by the *shape* of the work, so a layer dialled
        between two poses puts every figure of the crowd in one group whatever
        each has that layer turned up to -- which is what a crowd part way
        through stopping and starting looks like. The strength has to come from
        each figure rather than from whichever of them the group is led by.
        """
        weights = [1.0, 0.65, 0.3, 1.0, 0.0]
        crowd = Crowd()
        alone, together = [], []
        for weight in weights:
            one, other = _figure(document), _figure(document)
            for model in (one, other):
                model.play('kick')
                model.layer('upper').play('raise')
                model.layer('upper').weight = weight
            alone.append(one)
            crowd.add(other)
            together.append(other)
        for _ in range(4):
            for model in alone:
                model.update(1 / 30.0)
            crowd.update(1 / 30.0)

        for one, other in zip(alone, together, strict=True):
            assert np.allclose(_pose_of(one), _pose_of(other), atol=1e-9)

    def test_figures_doing_different_things_still_agree(self, document):
        crowd = Crowd()
        alone, together = [], []
        for index in range(4):
            one, other = _figure(document), _figure(document)
            for model in (one, other):
                model.play('raise')
                if index % 2:
                    model.layer('upper', mask=model.mask('spine')).play('kick')
            alone.append(one)
            crowd.add(other)
            together.append(other)
        for _ in range(4):
            for model in alone:
                model.update(1 / 30.0)
            crowd.update(1 / 30.0)

        for one, other in zip(alone, together, strict=True):
            assert np.allclose(_pose_of(one), _pose_of(other), atol=1e-9)


class TestMembership:
    def test_a_figure_of_another_build_is_refused(self, document):
        """A joint has to mean the same joint in every figure of a crowd."""
        crowd = Crowd()
        crowd.add(_figure(document))
        other = CharacterModel(load_gltf(document=parse_gltf(skinned_bar_glb())))

        with pytest.raises(ValueError):
            crowd.add(other)

    def test_a_figure_taken_out_is_no_longer_posed(self, document):
        crowd = Crowd()
        model = _figure(document)
        crowd.add(model)
        crowd.remove(model)

        assert len(crowd) == 0
        assert crowd.update(1 / 30.0) == 0

    def test_a_figure_taken_out_draws_the_matrices_it_is_given(self, document):
        """A compute shader's claim on the palette ends with membership."""
        crowd = Crowd()
        model = _figure(document)
        crowd.add(model)
        meshes = [mesh for skin in model.mixer.skins for mesh in skin.meshes]
        for mesh in meshes:
            mesh._skin_from_gpu = True          # as a compute pass leaves it
        crowd.remove(model)

        assert meshes and not any(mesh._skin_from_gpu for mesh in meshes)


class TestNotPosingEveryone:
    def test_a_budget_poses_that_many_and_takes_turns(self, document):
        crowd = Crowd()
        for _ in range(5):
            crowd.add(_figure(document))

        assert crowd.update(1 / 30.0, budget=2) == 2
        assert crowd.update(1 / 30.0, budget=2) == 2

    def test_every_figure_comes_round_within_a_few_frames(self, document):
        """A budget must not starve a figure; whose turn it is moves on."""
        crowd = Crowd()
        models = [_figure(document) for _ in range(4)]
        for model in models:
            crowd.add(model)
            model.play('raise')
        seen = set()
        for _ in range(4):
            posed = crowd._take_turns(list(crowd.members), 1)
            seen.update(id(member) for member in posed)
            crowd._turn = crowd._turn

        assert len(seen) == 4

    def test_a_rate_poses_a_figure_less_often_than_every_frame(self, document):
        crowd = Crowd()
        member = crowd.add(_figure(document), rate=10.0)
        member.mixer.play('raise')

        posed = sum(crowd.update(1 / 60.0) for _ in range(60))

        assert 8 <= posed <= 12, posed

    def test_the_clock_still_runs_for_a_figure_not_being_posed(self, document):
        """A figure posed every third frame is where its clip says it is when
        its turn comes, not three frames behind."""
        crowd = Crowd()
        member = crowd.add(_figure(document), rate=1.0)
        track = member.mixer.play('raise')

        for _ in range(30):
            crowd.update(1 / 30.0)

        assert track.time == pytest.approx(1.0, abs=1e-6)


class TestTheSkeletonComputedOnTheGPU:
    def test_a_rig_with_a_joint_that_is_a_matrix_is_posed_on_the_processor(self, document, monkeypatch):
        """The compute shader composes joints from translation, rotation and scale, so a sheared or mirrored joint it cannot take is left to the processor."""
        from OpenGLContext.character import gpuskeleton

        made = []
        monkeypatch.setattr(gpuskeleton, 'skeleton_for', lambda *arguments: made.append(arguments))
        crowd = Crowd()
        crowd.add(_figure(document))
        crowd._mode = object()  # noqa: SLF001 what a pass hands the crowd with the frame
        layout = crowd._layout  # noqa: SLF001 the rig the crowd poses
        assert layout is not None and not layout._any_baked  # noqa: SLF001 the rig's own flag
        layout._any_baked = True  # noqa: SLF001 one joint is a matrix
        assert crowd._compute_skeleton() is None  # noqa: SLF001 the call under test
        assert made == []
        layout._any_baked = False  # noqa: SLF001 the rig's own flag
        crowd._compute_skeleton()  # noqa: SLF001 the call under test
        assert len(made) == 1


class TestFiguresBlendedTogether:
    """Figures doing different things are one blend on the device, and a crowd that cannot be blended so is not asked again for a while."""

    @staticmethod
    def figures(count):
        from types import SimpleNamespace

        def mixer(tracks):
            layer = SimpleNamespace(tracks=[SimpleNamespace(weight=1.0) for _ in range(tracks)], weight=1.0, mask=None, additive=False,
                                    _settle=lambda dt: None)
            return SimpleNamespace(layers=[layer], writable_slots=lambda: [])

        crowd = Crowd()
        for number in range(count):
            crowd.members.append(Member(mixer(1 + number % 2)))
        return crowd

    def test_figures_of_different_signatures_are_blended_in_one_call_where_the_device_can(self, monkeypatch):
        crowd = self.figures(6)
        blended, posed = [], []
        monkeypatch.setattr(Crowd, '_blend_on_gpu', lambda self, group, read_joints=True: blended.append((len(group), read_joints)) or True)
        monkeypatch.setattr(Crowd, '_pose_group', lambda self, group: posed.append(len(group)))
        assert crowd.update(0.0, bounds=False) == 6
        assert blended == [(6, False)] and not posed and crowd.groups == 1

    def test_a_refreshed_bounds_pose_is_made_set_by_set(self, monkeypatch):
        crowd = self.figures(6)
        posed = []
        monkeypatch.setattr(Crowd, '_blend_on_gpu', lambda self, group, read_joints=True: pytest.fail('blended together'))
        monkeypatch.setattr(Crowd, '_pose_group', lambda self, group: posed.append(len(group)))
        crowd.update(0.0, bounds=True)
        assert sorted(posed) == [3, 3] and crowd.groups == 2

    def test_a_crowd_the_device_could_not_blend_together_is_posed_set_by_set_and_asked_again_after_a_pause(self, monkeypatch):
        crowd = self.figures(6)
        asked, posed = [], []
        monkeypatch.setattr(Crowd, '_blend_on_gpu', lambda self, group, read_joints=True: asked.append(len(group)) or False)
        monkeypatch.setattr(Crowd, '_pose_group', lambda self, group: posed.append(len(group)))
        for _ in range(Crowd.TOGETHER_PAUSE + 2):
            crowd.update(0.0, bounds=False)
        assert asked == [6, 6] and len(posed) == 2 * (Crowd.TOGETHER_PAUSE + 2)

    def test_a_figure_whose_joints_are_read_keeps_the_sets_apart(self, monkeypatch):
        crowd = self.figures(4)
        crowd.members[0].mixer.writable_slots = lambda: [3]
        posed = []
        monkeypatch.setattr(Crowd, '_blend_on_gpu', lambda self, group, read_joints=True: pytest.fail('blended together'))
        monkeypatch.setattr(Crowd, '_pose_group', lambda self, group: posed.append(len(group)))
        crowd.update(0.0, bounds=False)
        assert sorted(posed) == [2, 2]


def test_a_mesh_given_the_palette_reserves_its_range_without_asking_for_the_context_s(monkeypatch):
    from types import SimpleNamespace

    from OpenGLContext.scenegraph import skinning
    from OpenGLContext.scenegraph.pbrmesh import PBRMesh

    monkeypatch.setattr(skinning, 'ranges_for', lambda mode: pytest.fail('the palette was asked for'))
    mesh = SimpleNamespace(skin_on_gpu=True, _skin_from_gpu=False, _skin_slot=-1)
    palette = SimpleNamespace(reserve=lambda owner, joints: (owner, joints) == (mesh, 5) and 7)
    assert PBRMesh.skin_from_gpu(mesh, object(), 5, palette) == 7
    assert mesh._skin_from_gpu is True
    assert PBRMesh.skin_from_gpu(SimpleNamespace(skin_on_gpu=False), object(), 5, palette) is None


class TestTheRangesOfAGroupKeptFromFrameToFrame:
    """``Crowd._palette_targets`` keeps where each mesh reads its joints while the group, the palette and its ranges, and every mesh's claim stand."""

    @staticmethod
    def crowd(count=3):
        from types import SimpleNamespace

        palette = SimpleNamespace(stamp=1, buffer=object(), asked=[])

        def reserve(owner, joints):
            palette.asked.append(owner)
            return 10 * owner.number

        palette.reserve = reserve
        crowd = Crowd()
        meshes = []
        for number in range(count):
            mesh = SimpleNamespace(number=number + 1, skin_on_gpu=True, _skin_from_gpu=False, skin_is_computed=False)

            def skin_from_gpu(mode, joints, given, mesh=mesh):
                mesh._skin_from_gpu = mesh.skin_is_computed = True
                return given.reserve(mesh, joints)

            mesh.skin_from_gpu = skin_from_gpu
            meshes.append(mesh)
            skin = SimpleNamespace(meshes=[mesh])
            crowd.members.append(Member(SimpleNamespace(_skin_plans=[(skin, np.arange(4), np.eye(4)[None], 0)])))
        crowd._skeleton = SimpleNamespace(describe_skins=lambda plans: None, skin_counts=[4])
        crowd._palette, crowd._mode = palette, None
        return crowd, palette, meshes

    def test_a_second_frame_of_the_same_group_asks_no_mesh(self):
        crowd, palette, _meshes = self.crowd()
        first = crowd._palette_targets(crowd.members)
        assert [base for *_rest, base in first] == [10, 20, 30] and len(palette.asked) == 3
        assert crowd._palette_targets(list(crowd.members)) is first
        assert len(palette.asked) == 3

    @pytest.mark.parametrize('change', ['group', 'stamp', 'palette', 'claim', 'mesh'])
    def test_each_input_changed_finds_the_ranges_again(self, change):
        from types import SimpleNamespace

        crowd, palette, meshes = self.crowd()
        crowd._palette_targets(crowd.members)
        group = crowd.members
        if change == 'group':
            group = crowd.members[:2]
        elif change == 'stamp':
            palette.stamp += 1
        elif change == 'palette':
            crowd._palette = SimpleNamespace(stamp=palette.stamp, reserve=palette.reserve, asked=palette.asked)
        elif change == 'claim':
            meshes[1].skin_is_computed = False          # the mesh's claim was let go
        else:
            later = SimpleNamespace(number=9, skin_on_gpu=True, _skin_from_gpu=False, skin_is_computed=False)
            later.skin_from_gpu = lambda mode, joints, given: given.reserve(later, joints)
            crowd.members[2].mixer._skin_plans[0][0].meshes.append(later)     # a level of the figure made later
        asked = len(palette.asked)
        found = crowd._palette_targets(group)
        assert len(palette.asked) == asked + len(group) + (change == 'mesh')
        assert len(found) == len(group) + (change == 'mesh')

    def test_a_palette_with_no_stamp_is_asked_every_frame(self):
        crowd, palette, _meshes = self.crowd()
        del palette.stamp
        crowd._palette_targets(crowd.members)
        crowd._palette_targets(crowd.members)
        assert len(palette.asked) == 6


def test_the_bits_of_a_mask_are_worked_out_once_for_the_crowd():
    from types import SimpleNamespace

    from OpenGLContext.character.crowd import _MaskTable

    asked = []
    layer = SimpleNamespace(mask=frozenset({1, 2}), slot_mask=lambda layout: asked.append(layout) or np.array([False, True, True, False]))
    known = {}
    first = _MaskTable('rig', 1, known)
    assert first.index(layer) == 0.0
    second = _MaskTable('rig', 1, known)
    assert second.index(layer) == 0.0 and len(asked) == 1
    assert np.array_equal(second.rows(), [[0b110]])
    other = SimpleNamespace(mask=frozenset({3}), slot_mask=lambda layout: asked.append(layout) or np.array([False, False, False, True]))
    assert second.index(other) == 1.0 and len(asked) == 2
    assert _MaskTable('rig', 2, known).index(layer) == 0.0 and len(asked) == 3, 'another width is worked out again'


def test_the_same_targets_are_packed_once_and_another_list_or_skin_layout_again():
    from OpenGLContext.character.gpuskeleton import SkeletonCompute

    class Skeleton(SkeletonCompute):
        def _upload(self, name, data):
            pass

        def run(self, pose, targets, palette_buffer, count=0):
            return False

        def _blend_ready(self):
            return False

        def blend(self, tracks, layers, spans, masks=None):
            return False

        def release(self):
            pass

    skeleton = Skeleton(8)
    skeleton.skin_offsets, skeleton.skin_counts = [0], [4]
    targets = [(0, 0, 2, 16), (1, 0, 2, 20)]
    first = skeleton._pack_targets(targets)
    assert first[0].tolist() == [[0, 0, 4, 16], [1, 0, 4, 20]] and first[1].tolist() == [2, 2] and first[2] == 4
    assert skeleton._pack_targets(targets) is first
    assert skeleton._pack_targets(list(targets)) is not first
    skeleton.skin_counts = [6]
    assert skeleton._pack_targets(targets)[0].tolist() == [[0, 0, 6, 16], [1, 0, 6, 20]]
