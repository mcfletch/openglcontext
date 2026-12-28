"""The terrain viewer's forest: pack trees as one vegetation field."""
import numpy as np

from OpenGLContext.bin import terrain_view
from OpenGLContext.loaders.tiles3d import foliage, vegetation
from OpenGLContext.scenegraph.vegetation import treeart
from tests._treefixture import write_species


def _flat(x, z):
    return np.full(np.shape(x), 30.0)


def test_the_engine_holds_no_procedural_conifer() -> None:
    for name in ('conifer', 'conifer_glb', 'needle_texture', 'tree_texture',
                 'tree_billboard', 'tree_billboard_glb'):
        assert not hasattr(foliage, name), name
    assert not hasattr(vegetation, 'conifer')


def test_a_scatter_becomes_a_table_of_both_conifers() -> None:
    scatter = vegetation.scatter_disc((0.0, 0.0, 0.0), 60.0, 0.03, seed=1,
                                      height_fn=_flat, scale_range=(0.7, 1.8))
    positions, yaws, heights, kinds = terrain_view.forest_table(scatter, species=2)
    assert len(positions) == len(yaws) == len(heights) == len(kinds) == len(scatter)
    assert set(kinds.tolist()) == {0, 1}
    np.testing.assert_allclose(heights, scatter.scales * terrain_view.TREE_HEIGHT, rtol=1e-5)


def test_the_forest_is_a_vegetation_field(tmp_path) -> None:
    species = treeart.conifer_species(write_species(str(tmp_path)))
    scatter = vegetation.scatter_disc((0.0, 0.0, 0.0), 200.0, 0.02, seed=1, height_fn=_flat)
    field = terrain_view.make_forest(species, scatter)
    assert field.tree_count == len(scatter)
    assert field.near_radius == terrain_view.TREE_NEAR


def test_yes_is_an_option() -> None:
    assert terrain_view.build_parser().parse_args(['--yes']).yes
