"""The plants of ``oglc-bridge``: lawn and leaf pictures, cards that bend their normals away from a plant's centre, shrubs, hedges and the tufts of the lawn.  No GL."""
import numpy as np
import pytest

from OpenGLContext.bin.showcase import bridgeflora as flora
from OpenGLContext.bin.showcase import bridgeplanting as planting


class TestPictures:

    def test_a_sprig_is_a_picture_with_leaves_and_a_transparent_ground(self):
        image = flora.sprig_image(1, (60, 108, 44), None, 128)
        alpha = np.asarray(image)[..., 3]
        assert image.size == (128, 128) and 0.08 < (alpha > 127).mean() < 0.6

    def test_flowers_add_the_flowers_colour(self):
        plain = np.asarray(flora.sprig_image(2, (60, 108, 44), None, 128))[..., :3].astype(int)
        flowering = np.asarray(flora.sprig_image(2, (60, 108, 44), (240, 60, 60), 128))[..., :3].astype(int)
        assert (flowering[..., 0] - flowering[..., 1] > 80).sum() > 3 * (plain[..., 0] - plain[..., 1] > 80).sum() + 20

    def test_a_tuft_is_dark_at_its_foot_and_lighter_at_its_tips(self):
        pixels = np.asarray(flora.tuft_image(1, 128, 0.0)).astype(float)
        opaque = pixels[..., 3] > 127
        rows = np.arange(128)[:, None] * np.ones((1, 128))
        low, high = pixels[..., 1][opaque & (rows > 100)].mean(), pixels[..., 1][opaque & (rows < 50)].mean()
        assert high > low + 15

    def test_a_lawn_has_variety_trodden_earth_and_no_seams_of_its_own(self):
        maps = flora.lawn_maps((12.0, 4.0), 24.0, 5, edge=0.4, paths=((0.5, 1.0),), worn=0.3)
        assert maps.base.shape == (96, 288, 3)
        green = maps.base[..., 1] - maps.base[..., 0]
        assert green.std() > 0.01
        path = maps.base[40:, 138:150].mean(axis=(0, 1))
        beside = maps.base[40:, 40:60].mean(axis=(0, 1))
        assert path[1] - path[0] < beside[1] - beside[0]

    def test_a_lawn_is_the_same_for_the_same_seed_and_another_otherwise(self):
        a, b, c = (flora.lawn_maps((6.0, 3.0), 16.0, seed).base for seed in (1, 1, 2))
        assert np.array_equal(a, b) and not np.array_equal(a, c)

    def test_a_hedge_surface_is_a_mass_of_leaves_with_relief(self):
        maps = flora.hedge_maps(128, 1)
        assert maps.height.std() > 0.1 and maps.base.max() <= 1.0


class TestCards:

    def test_cards_stand_on_their_points_and_face_away_from_the_centre(self):
        rng = np.random.default_rng(1)
        points = np.array([[2.0, 1.0, 0.0], [-2.0, 1.0, 0.0], [0.0, 2.0, 2.0]])
        found = flora.cards(points, 0.3, rng, away_from=np.zeros(3), tilt=0.0)
        assert len(found.positions) == 12 and len(found.indices) == 18
        feet = found.positions.reshape(3, 4, 3)[:, :2].mean(axis=1)
        assert np.allclose(feet, points, atol=0.2)

    def test_the_normals_are_unit_and_bent_toward_the_outside_of_the_plant(self):
        rng = np.random.default_rng(2)
        points = rng.normal(size=(40, 3)) + (0.0, 3.0, 0.0)
        found = flora.cards(points, 0.4, rng, away_from=np.zeros(3), shell=0.9)
        assert np.allclose(np.linalg.norm(found.normals, axis=1), 1.0, atol=1e-4)
        outward = found.positions - 0.0
        outward /= np.linalg.norm(outward, axis=1, keepdims=True)
        assert (np.sum(found.normals * outward, axis=1) > 0.5).mean() > 0.9

    def test_texture_runs_over_the_card_once(self):
        found = flora.cards(np.array([[0.0, 0.0, 1.0]]), 0.5, np.random.default_rng(3), away_from=np.zeros(3))
        assert found.texcoords.min() == 0.0 and found.texcoords.max() == 1.0

    def test_an_upright_card_stands_up(self):
        found = flora.cards(np.zeros((5, 3)), 0.3, np.random.default_rng(4), upright=True, tilt=0.0)
        corners = found.positions.reshape(5, 4, 3)
        assert np.allclose(corners[:, 2:, 1] - corners[:, :2, 1], 0.3, atol=1e-5)


class TestFlora:

    def plot(self):
        garden = flora.Flora(seed=3, detail=0.5)
        garden.plant_shrub('hydrangea', (0.0, 0.0, 0.0), radius=0.8, seed=1)
        return garden

    def test_a_shrub_is_stems_and_cards_in_several_tints_cut_out_by_alpha(self):
        garden = self.plot()
        shapes = garden.shapes()
        masked = [s for s in shapes if getattr(s.appearance, 'alphaMode', 'OPAQUE') == 'MASK']
        assert len(masked) >= 4 and len(shapes) > len(masked)
        assert all(not s.geometry.solid for s in masked)
        tints = {tuple(s.appearance.material.baseColor) for s in masked}
        assert len(tints) >= 3

    def test_a_shrub_is_wider_than_tall_and_stays_in_its_radius(self):
        shapes = self.plot().shapes()
        points = np.concatenate([s.geometry.positions for s in shapes if getattr(s.appearance, 'alphaMode', '') == 'MASK'])
        assert points[:, 1].min() >= -0.05 and points[:, 1].max() < 2.2
        assert np.hypot(points[:, 0], points[:, 2]).max() < 1.6

    def test_the_same_seed_plants_the_same_shrub(self):
        def count(seed):
            garden = flora.Flora(seed=seed, detail=0.5)
            garden.plant_shrub('laurel', (0.0, 0.0, 0.0), radius=0.7, seed=2)
            return sum(len(s.geometry.positions) for s in garden.shapes())
        assert count(4) == count(4)

    def test_tufts_are_cut_out_and_cast_no_shadow(self):
        garden = flora.Flora(seed=1, detail=0.5)
        points = np.stack([np.linspace(0, 3, 30), np.zeros(30), np.zeros(30)], axis=1)
        garden.plant_tufts(points, np.random.default_rng(1))
        shapes = garden.shapes()
        assert shapes and all(s.appearance.alphaMode == 'MASK' and s.castShadow is False for s in shapes)
        assert sum(len(s.geometry.indices) for s in shapes) == 30 * 3 * 6

    def test_a_hedge_is_a_solid_block_with_cards_standing_out_of_it(self):
        garden = flora.Flora(seed=1, detail=0.5)
        garden.plant_hedge((0.0, 0.0, 0.0), (6.0, 0.0, 0.0), height=1.0, width=0.6, seed=1)
        shapes = garden.shapes()
        opaque = [s for s in shapes if getattr(s.appearance, 'alphaMode', 'OPAQUE') != 'MASK']
        assert opaque and any(getattr(s.appearance, 'alphaMode', '') == 'MASK' for s in shapes)
        top = max(s.geometry.positions[:, 1].max() for s in opaque)
        assert 0.9 < top < 1.3

    def test_shapes_are_merged_by_material_and_square_of_ground(self):
        garden = flora.Flora(seed=1, cell=10.0, detail=0.5)
        points = np.array([[1.0, 0.0, 1.0], [2.0, 0.0, 1.0], [41.0, 0.0, 1.0]])
        garden.plant_tufts(points, np.random.default_rng(1))
        xs = sorted({round(float(s.geometry.positions[:, 0].mean()) / 20) for s in garden.shapes()})
        assert len(xs) == 2


class TestPlanting:

    def test_tufts_thin_with_distance_from_the_nearest_eye_and_stop_at_far(self):
        rng = np.random.default_rng(1)
        eyes = np.array([[0.0, 1.0, 0.0]])
        points = planting.tuft_points(rng, eyes, (-30.0, 30.0), (-30.0, 30.0), spacing=0.5, near=3.0, far=12.0)
        d = np.hypot(points[:, 0], points[:, 2])
        assert d.max() <= 12.5
        near = (d < 3.0).sum() / (np.pi * 9.0)
        mid = ((d > 6.0) & (d < 8.0)).sum() / (np.pi * (64.0 - 36.0))
        assert near > 1.5 * mid > 0

    def test_tufts_keep_clear_of_the_discs_given(self):
        rng = np.random.default_rng(2)
        eyes = np.array([[0.0, 1.0, 0.0]])
        points = planting.tuft_points(rng, eyes, (-5.0, 5.0), (-5.0, 5.0), spacing=0.2, avoid=[(0.0, 0.0, 2.0)])
        assert (np.hypot(points[:, 0], points[:, 2]) > 2.0).all()

    def test_the_eyes_of_the_camera_paths_are_sampled(self):
        eyes = planting.eye_samples(['underpass', 'lawn'], 5)
        assert eyes.shape == (10, 3)
