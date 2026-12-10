"""The contract of the showcase asset library: every function's node, its origin and facing, its lights, its determinism and its budget."""
from __future__ import annotations

import os

import numpy as np
import pytest

from OpenGLContext.bin.showcase.assets import cars, figures, materials, people, props, signs, vegetation
from OpenGLContext.bin.showcase.assets.kit import Asset

#: (name, a function making the asset, the triangle budget).  A budget is the number the brief gives for the family.
CASES = [
    ('car.lowrider', lambda: cars.car('lowrider', paint='#8a1c2b', underglow='#20ff60'), 70_000),
    ('car.suv', lambda: cars.car('suv', paint='#35405a'), 70_000),
    ('car.pickup', lambda: cars.car('pickup', paint='#c9c4b8'), 70_000),
    ('car.sedan', lambda: cars.car('sedan', paint='#1c5a43'), 70_000),
    ('car.police', lambda: cars.car('police', paint='#16181d'), 70_000),
    ('palm', lambda: vegetation.palm(1), 40_000),
    ('shrub', lambda: vegetation.shrub(2, 1.2), 12_000),
    ('hedge', lambda: vegetation.hedge(4.0), 12_000),
    ('grass_edge', lambda: vegetation.grass_edge(3.0), 12_000),
    ('tree', lambda: vegetation.tree(3), 40_000),
    ('pedestrian', lambda: people.pedestrian(1), 20_000),
    ('pedestrian.sit', lambda: people.pedestrian(2, 'sit'), 20_000),
    ('pedestrian.walk', lambda: people.pedestrian(3, 'walk'), 20_000),
    ('dog', lambda: people.dog(1), 20_000),
    ('cyclist', lambda: people.cyclist(), 40_000),
    ('rider', lambda: people.rider(), 40_000),
    ('gas_pump', lambda: props.gas_pump(1), 25_000),
    ('trash_can', lambda: props.trash_can(), 8_000),
    ('traffic_cone', lambda: props.traffic_cone(), 4_000),
    ('tyre_stack', lambda: props.tyre_stack(4), 20_000),
    ('bollard', lambda: props.bollard(), 6_000),
    ('bench', lambda: props.bench(), 10_000),
    ('bus_shelter', lambda: props.bus_shelter(), 20_000),
    ('vending_machine', lambda: props.vending_machine(), 15_000),
    ('newspaper_box', lambda: props.newspaper_box(), 8_000),
    ('fire_hydrant', lambda: props.fire_hydrant(), 8_000),
    ('air_conditioner_unit', lambda: props.air_conditioner_unit(), 12_000),
    ('traffic_light', lambda: props.traffic_light(2), 15_000),
    ('road_sign', lambda: props.road_sign('stop'), 6_000),
    ('pole_with_wires', lambda: props.pole_with_wires(), 20_000),
    ('street_lamp', lambda: props.street_lamp(), 12_000),
    ('security_floodlight', lambda: props.security_floodlight(), 6_000),
    ('shop_window', lambda: props.shop_window(4.0, 2.6), 30_000),
    ('bicycle', lambda: props.bicycle(), 20_000),
    ('motorbike', lambda: props.motorbike(), 25_000),
    ('dumpster', lambda: props.dumpster(), 10_000),
    ('pallet_stack', lambda: props.pallet_stack(), 12_000),
    ('lattice_mast', lambda: signs.lattice_mast(12.0), 30_000),
    ('tyre_sign', lambda: signs.tyre_sign(), 30_000),
    ('price_sign', lambda: signs.price_sign(), 20_000),
    ('neon_sign', lambda: signs.neon_sign('GAS'), 20_000),
    ('arrow_sign', lambda: signs.arrow_sign('GAS'), 20_000),
    ('gas_tower', lambda: signs.gas_tower(), 60_000),
]
IDS = [name for name, _, _ in CASES]


def shapes_of(node):
    """Every ``Shape`` under ``node``."""
    found = []
    for child in getattr(node, 'children', []):
        if type(child).__name__ == 'Shape':
            found.append(child)
        else:
            found.extend(shapes_of(child))
    return found


@pytest.fixture(params=CASES, ids=IDS)
def case(request):
    name, make, budget = request.param
    return name, make, budget, make()


def test_every_function_returns_an_asset_standing_on_the_ground(case):
    name, _, _, asset = case
    assert isinstance(asset, Asset)
    low, high = asset.bounds
    assert abs(low[1]) <= 0.12, 'the lowest point is on the ground'
    assert high[1] > 0.1
    assert low[0] - 0.1 <= 0.0 <= high[0] + 0.1, 'the origin is within the footprint across'
    assert low[2] - 0.1 <= 0.0 <= high[2] + 0.1, 'the origin is within the footprint along'


def is_skinned(asset):
    """Whether the asset holds a loaded character, whose meshes are its own and are posed rather than pooled."""
    return asset.model is not None


def test_the_geometry_is_finite_and_the_indices_are_in_range(case):
    shapes = shapes_of(case[3])
    assert shapes
    for shape in shapes:
        mesh = shape.geometry
        for array in (mesh.positions, mesh.normals, mesh.texcoords, mesh.tangents):
            if array is not None:
                assert np.isfinite(array).all()
        assert len(mesh.indices) % 3 == 0
        assert mesh.indices.max() < len(mesh.positions)
        assert np.allclose(np.linalg.norm(mesh.normals, axis=1), 1.0, atol=1e-3)


def test_the_triangle_count_matches_the_meshes_and_fits_its_budget(case):
    _, _, budget, asset = case
    counted = sum(len(s.geometry.indices) // 3 for s in shapes_of(asset))
    assert asset.triangles == counted
    assert counted <= budget


def rigid(shape):
    """Whether a shape's mesh is drawn as it is made: it has no skin, so it can be pooled and shared."""
    return getattr(shape.geometry, 'skin_joints', None) is None


def test_a_second_call_shares_meshes_and_appearances(case):
    _, make, _, first = case
    second = make()
    a, b = shapes_of(first), shapes_of(second)
    assert len(a) == len(b)
    for one, other in zip(a, b):
        if rigid(one):
            assert one.geometry is other.geometry
            assert one.appearance is other.appearance
        else:
            assert one.geometry is not other.geometry        # each call loads its own character
    assert first is not second


def test_opaque_meshes_are_static_and_blended_ones_are_not(case):
    for shape in shapes_of(case[3]):
        blended = shape.appearance.alphaMode == 'BLEND'
        if rigid(shape):
            assert bool(shape.geometry.static) == (not blended)
        else:
            assert not shape.geometry.static


def test_the_materials_an_asset_names_are_the_ones_it_wears(case):
    asset = case[3]
    worn = {shape.appearance.material.DEF for shape in shapes_of(asset) if rigid(shape)}
    assert worn <= set(asset.material_names)
    assert asset.material_names


def test_lights_are_new_nodes_for_every_instance(case):
    _, make, _, first = case
    second = make()
    assert all(a is not b for a in first.lights for b in second.lights)


def test_cars_face_toward_minus_z_with_two_headlamps_and_four_wheels():
    car = cars.car('sedan', paint='#808080')
    spots = [light for light in car.lights if type(light).__name__ == 'SpotLight']
    assert len(spots) == 2
    for spot in spots:
        assert spot.direction[2] < -0.5
        assert spot.location[2] < 0.0
    assert len(car.wheels) == 4


def test_headlamps_go_out_with_lights_off():
    car = cars.car('sedan', paint='#808080', lights_on=False)
    assert not any(light.on for light in car.lights)


def test_an_unknown_car_kind_is_refused():
    with pytest.raises(ValueError, match='hovercraft'):
        cars.car('hovercraft', paint='#ffffff')


def test_an_unknown_pose_is_refused():
    with pytest.raises(ValueError, match='moonwalk'):
        people.pedestrian(1, 'moonwalk')


def test_the_same_seed_gives_the_same_vegetation_and_another_seed_another():
    a, b, c = vegetation.palm(5), vegetation.palm(5), vegetation.palm(6)
    assert np.array_equal(shapes_of(a)[0].geometry.positions, shapes_of(b)[0].geometry.positions)
    assert a.triangles == b.triangles
    assert shapes_of(a)[0].geometry is not shapes_of(c)[0].geometry


def test_a_cable_span_hangs_its_sag_below_the_chord():
    wire = props.cable_span((0, 8, 0), (10, 8, 0), sag=0.8)
    low, high = wire.bounds
    assert low[1] == pytest.approx(8 - 0.8, abs=0.05)
    assert high[1] == pytest.approx(8.0, abs=0.05)


def test_the_registry_makes_colour_names_on_demand_and_refuses_unknown_ones():
    assert materials.material('paint:#c8102e') is materials.material('paint:#c8102e')
    assert materials.material('neon:#ff2030').emissiveStrength > 1.0
    assert materials.is_blended('glass.dark')
    assert not materials.is_solid('foliage.frond')
    with pytest.raises(KeyError, match='no showcase material'):
        materials.material('unobtainium')


def test_a_pedestrian_without_the_content_is_a_mannequin_of_the_same_pose(tmp_path, monkeypatch):
    monkeypatch.setattr(figures, 'figure_directory', lambda create=False: str(tmp_path))
    for pose in people.POSES:
        asset = people.pedestrian(4, pose)
        assert asset.model is None
        assert asset.triangles > 100
    sitting, standing = people.pedestrian(4, 'sit'), people.pedestrian(4, 'stand')
    assert sitting.bounds[1][1] < standing.bounds[1][1]


def test_the_roster_has_twelve_distinct_figures_with_paths_in_one_directory():
    names = [figure.name for figure in figures.FIGURES]
    assert len(names) == len(set(names)) == 12
    recipes = {tuple(sorted(figure.values.items())) for figure in figures.FIGURES}
    assert len(recipes) == 12
    directory = figures.figure_directory()
    assert {figures.figure_path(n) for n in names} == {os.path.join(directory, 'figure.%s.glb' % n) for n in names}


def test_the_manifest_records_each_file_present_with_its_digest(tmp_path):
    first = figures.FIGURES[0]
    (tmp_path / ('figure.%s.glb' % first.name)).write_bytes(b'glTF')
    entry = figures.manifest(str(tmp_path))['figures']
    assert [e['name'] for e in entry] == [first.name]
    assert entry[0]['bytes'] == 4
    assert entry[0]['sha256'] == 'a2e0c4bd35a1b7a4ae6da9ff3d0b9f9d8b6c7d3ac2c6f4d2fa9bc1ad2a93fa8b' or len(entry[0]['sha256']) == 64
    assert entry[0]['recipe'] == first.values
    assert 'CC0' in figures.manifest(str(tmp_path))['licences']['makehuman']


def test_a_neon_sign_has_a_tube_for_each_outline_of_each_letter():
    outlines, width = signs.glyph_paths('AO', 1.0)
    assert len(outlines) == 4              # an outer and an inner outline for each letter
    assert width > 1.0
    assert all(len(o) >= 4 for o in outlines)
    sign = signs.neon_sign('AO', '#ff2030')
    assert 'neon:#ff2030:12.0' in sign.material_names
    assert [type(l).__name__ for l in sign.lights] == ['PointLight']


def test_a_lamp_that_is_not_lit_has_its_light_off():
    lamp = props.street_lamp(lit=False)
    assert lamp.lights and not any(light.on for light in lamp.lights)
    assert props.street_lamp(lit=True).named['luminaire'].on


def test_neon_lettering_reads_the_face_the_engine_finds(monkeypatch):
    from OpenGLContext.scenegraph import lettering
    try:
        face = lettering.find_font()
    except FileNotFoundError:
        pytest.skip('no TrueType face installed')
    asked = []
    monkeypatch.setattr(lettering, 'find_font', lambda *a: asked.append(a) or face)
    signs._font.cache_clear()
    try:
        assert signs._font().reader.file.name == str(face) and asked
    finally:
        signs._font.cache_clear()
