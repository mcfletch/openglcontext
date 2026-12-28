"""The crowd street harness builds its population from what the machine has.

``tests/helpers/_crowd_street_harness.py`` draws its figures from the showcase
roster's folder where that holds generated files.  A machine without them gets
a synthetic rig, whose joints are numbered and which therefore has no humanoid
skeleton for a stride to be measured on.
"""
from __future__ import annotations

import pytest

from tests.helpers import _crowd_street_harness as harness


@pytest.fixture
def no_roster(tmp_path, monkeypatch):
    """An application-data directory that holds no showcase figures."""
    from OpenGLContext import userpaths
    monkeypatch.setattr(userpaths, 'appdatadirectory', lambda: str(tmp_path))
    return tmp_path


class TestSyntheticFigures:
    def test_walkers_are_added_when_the_roster_is_absent(self, no_roster):
        options = harness._options(['figures=roster', 'walkers=1.0', 'builds=2'])
        population, nodes, provenance = harness.people(4, options)
        assert len(nodes) == 4
        assert len(population.walkers.route) == 4

    def test_the_provenance_names_the_synthetic_rig_and_the_fixed_stride(self, no_roster):
        options = harness._options(['figures=roster', 'walkers=1.0'])
        _population, _nodes, provenance = harness.people(2, options)
        assert provenance == {'figures': 'synthetic', 'stride': 'fixed'}

    def test_a_synthetic_request_walks_too(self):
        options = harness._options(['figures=synthetic', 'walkers=1.0'])
        _population, _nodes, provenance = harness.people(2, options)
        assert provenance['figures'] == 'synthetic'

    def test_idle_figures_need_no_stride(self, no_roster):
        options = harness._options(['figures=roster', 'walkers=0.0'])
        _population, _nodes, provenance = harness.people(2, options)
        assert provenance == {'figures': 'synthetic', 'stride': 'none'}


class TestRosterFolder:
    def test_a_folder_of_glb_files_is_the_roster(self, no_roster):
        import os
        from tests.helpers._crowd_asset import crowd_character_glb
        folder = os.path.join(str(no_roster), 'OpenGLContext', 'showcase', 'figures')
        os.makedirs(folder)
        with open(os.path.join(folder, 'a.glb'), 'wb') as handle:
            handle.write(crowd_character_glb(joints=8, vertices=64, seed=1))
        documents, source = harness.roster_documents(harness._options(['figures=roster']))
        assert source == 'roster'
        assert len(documents) == 1

    def test_an_empty_application_folder_falls_back_to_the_synthetic_rig(self, no_roster):
        documents, source = harness.roster_documents(harness._options(['figures=roster']))
        assert source == 'synthetic'
        assert len(documents) == 3


class TestWalkStride:
    def test_a_humanoid_model_has_its_stride_measured(self):
        from OpenGLContext.character import CharacterModel
        from tests.helpers._locomotion_assets import PLANTED, striding, walker_glb
        model = CharacterModel.load(walker_glb({'walk': striding(duration=1.0)}))
        speed, how = harness.walk_stride(model, 'walk')
        assert how == 'measured'
        assert speed == pytest.approx(1.0 / PLANTED, rel=0.02)

    def test_a_model_with_numbered_joints_takes_the_fixed_stride(self):
        from OpenGLContext.character import CharacterModel
        from tests.helpers._crowd_asset import crowd_character_glb
        model = CharacterModel.load(crowd_character_glb(joints=8, vertices=64, seed=1))
        assert harness.walk_stride(model, 'clip00') == (harness.FIXED_STRIDE, 'fixed')


class TestSliceEnvironment:
    """``slice=1`` draws with the hero town's settings; ``ladder=1`` leaves the quality ladder on instead of holding it still."""

    def test_the_slice_holds_the_ladder_still_unless_it_is_asked_for(self):
        held = harness.slice_environment(harness._options(['slice=1']))
        assert held['OPENGLCONTEXT_QUALITY_ADAPT'] == 'off'
        assert held['OPENGLCONTEXT_RENDER_SCALE'] == '0.5'

    def test_ladder_one_runs_the_ladder(self):
        free = harness.slice_environment(harness._options(['slice=1', 'ladder=1']))
        assert free['OPENGLCONTEXT_QUALITY_ADAPT'] == 'settings'

    def test_no_slice_sets_nothing(self):
        assert harness.slice_environment(harness._options(['slice=0', 'ladder=1'])) == {}

    def test_without_leaves_a_setting_out(self):
        environment = harness.slice_environment(harness._options(['slice=1', 'without=BLOOM,REFLECTIONS']))
        assert 'OPENGLCONTEXT_BLOOM' not in environment and 'OPENGLCONTEXT_REFLECTIONS' not in environment
        assert environment['OPENGLCONTEXT_TAA'] == 'taau'
