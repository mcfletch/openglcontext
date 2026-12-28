"""The cars of installed vehicle packs, as a release command installs them (``OpenGLContext.contentpacks.vehicles``)."""
import json

from OpenGLContext.contentpacks import publish, vehicles
from OpenGLContext.contentpacks.store import ContentStore

URL = 'https://example.invalid/releases/download/%s/%s'


def _release(tmp_path, index, register=True):
    art = tmp_path / 'art'
    art.mkdir()
    (art / 'vehicles.json').write_text(json.dumps(index))
    (art / 'wagon.glb').write_text('glb')
    (art / 'wagon.jpg').write_text('jpg')

    def declare(build):
        return [build.entry('cars', build.archive(str(art), 'cars'), title='Cars', copyright='CC0', marker='vehicles.json')]

    (tmp_path / 'game').mkdir()
    return publish.Release(namespace='car-factory', url=URL, catalog=str(tmp_path / 'game' / 'packs.json'), declare=declare,
                           into=str(tmp_path / 'dist'), register=register,
                           store=lambda: ContentStore(vehicles.STORE, root=str(tmp_path / 'store')))


def _installed(tmp_path, index, **named):
    release = _release(tmp_path, index, **named)
    assert publish.main(release, ['--install']) == 0
    return vehicles.installed_vehicles(release.open_store())


INDEX = {'vehicles': [{'name': 'wagon79', 'title': 'Estate wagon, 1979', 'file': 'wagon.glb', 'preview': 'wagon.jpg'},
                      {'name': 'coupe50', 'file': 'wagon.glb'}]}


def test_an_installed_pack_s_cars_are_listed_with_their_files(tmp_path):
    coupe, wagon = _installed(tmp_path, INDEX)
    assert (coupe.name, coupe.title, coupe.preview) == ('coupe50', 'coupe50', None)
    assert wagon.title == 'Estate wagon, 1979' and wagon.pack == 'car-factory/cars'
    with open(wagon.model) as handle:
        assert handle.read() == 'glb'
    assert wagon.preview.endswith('wagon.jpg')


def test_a_pack_installed_without_registering_is_not_listed(tmp_path):
    assert _installed(tmp_path, INDEX, register=False) == []


def test_an_entry_naming_a_file_outside_its_pack_is_left_out(tmp_path, caplog):
    index = {'vehicles': [{'name': 'thief', 'file': '../../secret'}, {'name': 'missing', 'file': 'gone.glb'},
                          {'title': 'nameless', 'file': 'wagon.glb'}, {'name': 'wagon79', 'file': 'wagon.glb'}]}
    assert [car.name for car in _installed(tmp_path, index)] == ['wagon79']
    assert 'thief' in caplog.text


def test_an_index_that_is_not_one_lists_nothing(tmp_path, caplog):
    assert _installed(tmp_path, ['not', 'an', 'index']) == []
    assert 'vehicles.json' in caplog.text


def test_an_empty_store_has_no_cars(tmp_path):
    assert vehicles.installed_vehicles(ContentStore(vehicles.STORE, root=str(tmp_path / 'none'))) == []
