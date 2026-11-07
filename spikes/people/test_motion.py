"""The rig, the retargeted clips, and skinning on the CPU."""

import numpy as np
import pytest

from bodyshape import Macros
from motion import SOURCE
from rigging import Pose


def test_the_rig_is_the_vrm_humanoid_with_parents_first(rig):
    assert rig.names[0] == 'root' and rig.names[1] == 'hips'
    assert {'leftUpperArm', 'rightLowerLeg', 'head', 'leftThumbMetacarpal', 'rightLittleDistal'} <= set(rig.names)
    assert all(parent < bone for bone, parent in enumerate(rig.parent))


def test_every_vertex_has_normalised_influences(rig):
    assert np.allclose(rig.skin_weights.sum(axis=1), 1.0, atol=1e-5)
    assert rig.skin_bones.max() < len(rig.names)


def test_joints_move_with_the_shape(shaper, rig):
    short = rig.heads(shaper.shape(Macros(gender=1, height=0.0)))
    tall = rig.heads(shaper.shape(Macros(gender=1, height=1.0)))
    assert tall[rig.names.index('head'), 1] > short[rig.names.index('head'), 1] + 0.5
    assert abs(tall[rig.names.index('leftFoot'), 1]) < 0.15


def test_the_rest_pose_skins_every_part_to_where_it_is(figure, rig):
    rotation = np.zeros((len(rig.names), 4))
    rotation[:, 3] = 1.0
    pose = Pose(rig, figure.heads, rotation, figure.rest)
    for part in figure.parts:
        posed, _ = pose.skin(part.rest_positions, part.bones, part.weights, part.rest_normals)
        assert np.abs(posed - part.rest_positions).max() < 1e-5


def test_all_the_libraries_clips_are_retargeted(clips):
    assert len(clips.clips) == 43
    for clip in clips.clips.values():
        assert clip.duration > 0
        assert len(clip.rotations) > 40


@pytest.mark.skipif(not SOURCE.exists(), reason='the clip library is missing')
def test_the_t_pose_clip_holds_the_arms_out_and_idle_holds_them_in(figure):
    def width(clip: str) -> float:
        body = figure.posed(clip, 0.0)[0][1]
        return float(np.ptp(body[:, 0]))
    assert width('A_TPose') > 1.4
    assert width('Idle_Loop') < 0.8


def test_walking_moves_the_legs_and_stays_on_the_spot(figure):
    first = figure.posed('Walk_Loop', 0.0)[0][1]
    later = figure.posed('Walk_Loop', 0.33)[0][1]
    assert np.abs(first - later).max() > 0.2
    assert abs(float(first[:, 2].mean() - later[:, 2].mean())) < 0.1
    assert first[:, 1].min() > -0.05 and later[:, 1].min() > -0.05


def test_the_hips_travel_scales_with_the_body(shaper, rig, clips, figure):
    hips = figure.hips
    tall = rig.rest_translations(rig.heads(shaper.shape(Macros(gender=1, height=1.0))))
    short = rig.rest_translations(rig.heads(shaper.shape(Macros(gender=1, height=0.0))))
    _, up = clips.translation_track('Walk_Loop', hips, tall, hips)
    _, down = clips.translation_track('Walk_Loop', hips, short, hips)
    assert np.ptp(up[:, 1]) > np.ptp(down[:, 1])
    assert up[:, 1].mean() > down[:, 1].mean() + 0.3
