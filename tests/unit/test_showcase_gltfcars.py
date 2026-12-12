"""The showcase's cars read from modelled ``.glb`` files: which model stands in for a kind, the paint, the lamps and the wheels."""
from __future__ import annotations

import numpy as np
import pytest

from OpenGLContext.bin.showcase.assets import gltfcars, kit
from OpenGLContext.loaders.gltf.writer import SceneNode, write_glb
from OpenGLContext.scenegraph.appearance import Appearance
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial

#: What the car files name, for each of the models the tests stand in for.
PREFIXES = {'coupe50': 'coupe', 'wagon79': 'estate', 'cargovan75': 'van', 'fullvan75': 'fullvan'}


def _piece(material: str, colour: tuple[float, float, float], at: tuple[float, float, float] = (0.0, 0.0, 0.0)) -> PBRMesh:
    positions = np.array([(0, 0, 0), (1, 0, 0), (0, 1, 0)], 'f') + np.asarray(at, 'f')
    return PBRMesh(positions=positions, indices=np.array([0, 1, 2], np.uint32),
                   appearance=Appearance(material=PhysicalMaterial(DEF=material, baseColor=colour)))


def write_car(directory, model: str) -> None:
    """A car file for ``model`` under ``directory``: a body, four wheels, a headlamp and a tail lamp, named as the modelled cars are."""
    prefix = PREFIXES[model]
    wheels = [SceneNode(name='%s.wheel.%s.%s' % (prefix, end, side), mesh=_piece('%s.tyre' % prefix, (0.02, 0.02, 0.02)),
                        translation=(0.8 if side == 'right' else -0.8, 0.3, -1.2 if end == 'front' else 1.2))
              for end in ('front', 'rear') for side in ('left', 'right')]
    body = SceneNode(name='%s.body' % prefix, mesh=[_piece('%s.paint' % prefix, (0.5, 0.5, 0.5)), _piece('%s.light.headlamp.left' % prefix, (1.0, 1.0, 1.0)),
                                                  _piece('%s.light.tail.left' % prefix, (0.8, 0.0, 0.0)), _piece('%s.light.turn.front.left' % prefix, (1.0, 0.5, 0.0))])
    folder = directory / model
    folder.mkdir(parents=True, exist_ok=True)
    write_glb([SceneNode(name=prefix, children=[body, *wheels])], path=str(folder / ('%s.glb' % model)))


@pytest.fixture
def cars_dir(tmp_path):
    for model in PREFIXES:
        write_car(tmp_path, model)
    return tmp_path


class TestWhichModelStandsIn:
    def test_the_kinds_map_to_models_by_seed(self, cars_dir):
        models = gltfcars.CarModels(cars_dir)
        assert {models.model_for('sedan', seed) for seed in (0, 1)} == {'coupe50', 'wagon79'}
        assert models.model_for('pickup', 0) != models.model_for('pickup', 1)

    def test_a_kind_without_a_model_is_left_to_the_procedural_cars(self, cars_dir):
        models = gltfcars.CarModels(cars_dir)
        assert models.model_for('police') is None
        assert models.car('police') is None

    def test_a_missing_file_leaves_the_others_standing_in(self, tmp_path):
        write_car(tmp_path, 'coupe50')
        models = gltfcars.CarModels(tmp_path)
        assert models.model_for('suv', 0) is None
        assert models.model_for('sedan', 1) == 'coupe50'

    def test_a_directory_with_no_models_is_refused(self, tmp_path):
        with pytest.raises(FileNotFoundError, match='no car model'):
            gltfcars.CarModels(tmp_path)

    def test_a_flat_directory_is_read_too(self, tmp_path):
        write_car(tmp_path, 'coupe50')
        (tmp_path / 'coupe50' / 'coupe50.glb').rename(tmp_path / 'coupe50.glb')
        assert gltfcars.CarModels(tmp_path).model_for('lowrider') == 'coupe50'

    @pytest.mark.parametrize(('model', 'prefix'), sorted(PREFIXES.items()))
    def test_the_prefix_of_a_model_is_what_its_nodes_carry(self, model, prefix):
        assert gltfcars.prefix_of(model) == prefix


class TestTheAsset:
    def test_it_is_an_asset_with_the_four_wheels(self, cars_dir):
        asset = gltfcars.CarModels(cars_dir).car('sedan', seed=0)
        assert isinstance(asset, kit.Asset)
        assert sorted(asset.named) == sorted(('wheel.front.left', 'wheel.front.right', 'wheel.rear.left', 'wheel.rear.right'))
        assert len(asset.wheels) == 4
        assert asset.size[0] > 0.0

    def test_paint_is_the_linear_colour_asked_for(self, cars_dir):
        models = gltfcars.CarModels(cars_dir)
        models.car('lowrider', paint='#ff0000')
        scene = models._scene('coupe50', '#ff0000', True)
        assert np.allclose(scene.materials['coupe.paint'].baseColor[:3], (1.0, 0.0, 0.0))

    def test_two_paints_of_one_model_do_not_share_a_colour(self, cars_dir):
        models = gltfcars.CarModels(cars_dir)
        red = models._scene('coupe50', '#ff0000', True)
        blue = models._scene('coupe50', '#0000ff', True)
        assert red is not blue
        assert not np.allclose(red.materials['coupe.paint'].baseColor[:3], blue.materials['coupe.paint'].baseColor[:3])

    def test_cars_of_one_model_and_paint_share_their_nodes(self, cars_dir):
        models = gltfcars.CarModels(cars_dir)
        first, second = models.car('lowrider', paint='#336699'), models.car('lowrider', paint='#336699')
        assert first is not second
        assert first.children[0] is second.children[0]


class TestTheLamps:
    def test_the_headlamps_and_tail_lamps_glow_when_the_lights_are_on(self, cars_dir):
        models = gltfcars.CarModels(cars_dir)
        models.car('lowrider', lights_on=True)
        scene = models._scene('coupe50', '#808080', True)
        head, tail = scene.materials['coupe.light.headlamp.left'], scene.materials['coupe.light.tail.left']
        assert float(head.emissiveStrength) == gltfcars.LAMPS['headlamp'][1]
        assert float(max(head.emissiveColor)) * float(head.emissiveStrength) > 3.0
        assert float(tail.emissiveColor[0]) > float(tail.emissiveColor[1])

    def test_the_turn_lamps_stay_dark(self, cars_dir):
        models = gltfcars.CarModels(cars_dir)
        models.car('lowrider', lights_on=True)
        turn = models._scene('coupe50', '#808080', True).materials['coupe.light.turn.front.left']
        assert float(max(turn.emissiveColor)) == 0.0

    def test_no_lamp_glows_when_the_lights_are_off(self, cars_dir):
        models = gltfcars.CarModels(cars_dir)
        models.car('lowrider', lights_on=False)
        scene = models._scene('coupe50', '#808080', False)
        assert all(float(max(m.emissiveColor)) == 0.0 for name, m in scene.materials.items() if '.light.' in name)


class TestInTheScenes:
    def test_the_bridge_draws_its_cars_from_the_models(self, cars_dir):
        from OpenGLContext.bin.showcase.bridge import Bridge  # noqa: PLC0415 only these tests build the scene

        models = gltfcars.CarModels(cars_dir)
        scene = Bridge(detail=0.25, towers=1, omit=['skyline', 'palms', 'people', 'facades'], models=models)
        #: ten parked, five queued and two driving, less the police car
        assert len(models.made) == 16
        assert all(asset in scene.children for asset in models.made)
        assert {asset.children[0] for asset in models.made}.__len__() > 4

    def test_the_bridge_keeps_the_modelled_cars_out_of_the_static_merge(self, cars_dir):
        from OpenGLContext.bin.showcase.bridge import Bridge  # noqa: PLC0415 only these tests build the scene

        models = gltfcars.CarModels(cars_dir)
        Bridge(detail=0.25, towers=1, omit=['skyline', 'palms', 'people', 'facades'], models=models)
        for asset in models.made:
            assert asset.children[0].children, 'the loaded group still has its parts'

    def test_the_station_keeps_its_underglow_car_and_police_car_procedural(self, cars_dir):
        from OpenGLContext.bin.showcase.scene import Showcase  # noqa: PLC0415 only these tests build the scene

        models = gltfcars.CarModels(cars_dir)
        scene = Showcase(detail=0.25, towers=1, omit=['people'], models=models)
        #: four placed and two driving, less the lowrider with its underglow and the police car
        assert len(models.made) == 6
        assert all(asset in scene.children for asset in models.made)

    def test_no_models_draws_the_procedural_cars(self):
        from OpenGLContext.bin.showcase.bridge import Bridge  # noqa: PLC0415 only these tests build the scene

        scene = Bridge(detail=0.25, towers=1, omit=['skyline', 'palms', 'people', 'facades'])
        assert scene.models is None
        assert scene.models_made == []
