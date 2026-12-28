"""An octahedral impostor shows the view it is being looked at from (needs GL).

The atlas holds one baked picture per direction, and the whole technique rests
on the renderer picking the same one the baker rendered. Two pieces of
arithmetic have to agree for that: ``octahedral.direction_to_uv`` in Python,
which the baker lays the tiles out by, and ``octahedralUV`` in ``pbr.vert``,
which the shader reads them back with. They are written twice because one of
them has to run on the GPU, and a test that only exercised the Python half
would pass while every impostor in the world showed the wrong face.

So: an atlas whose every tile is a flat colour naming its own row and column,
an impostor wearing it, and the object turned to a series of known angles. The
colour that comes back says which tile the shader chose, and it is compared
against the tile the Python says it should have.

Skips (not fails) when GL is unavailable.
"""

import pytest
import numpy as np
from PIL import Image

from OpenGLContext.scenegraph import basenodes, octahedral
from OpenGLContext.scenegraph.imagedata import ImageDataTexture
from OpenGLContext.scenegraph.unlitmaterial import UnlitMaterial
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from tests.helpers import octahedral_impostor_gl as octahedral_impostor_gl_helpers
from tests.helpers.octahedral_impostor_gl import ANGLES, ATLAS, GRID

seen = octahedral_impostor_gl_helpers.seen

# desktop GL is what this module reads and counts
pytestmark = pytest.mark.usefixtures('desktop_gl')


def colour_for(row, column):
    """What tile (row, column) is painted, as 0-255 bytes."""
    return (int(round((column + 0.5) / GRID * 255.0)),
            int(round((row + 0.5) / GRID * 255.0)),
            128)


def expected_cell(axis, angle):
    """Which tile the shader ought to choose, worked out here in Python.

    The camera sits on +Z looking back at the origin, so the direction from
    the object to the eye is +Z in *world* space; turning the object by
    ``angle`` about ``axis`` turns that direction by the inverse in the
    object's own space, which is what the atlas is indexed by.
    """

    x, y, z = axis
    length = (x * x + y * y + z * z) ** 0.5
    x, y, z = x / length, y / length, z / length
    c, s = np.cos(-angle), np.sin(-angle)
    # Rodrigues, applied to the world +Z direction to the eye.
    v = np.array([0.0, 0.0, 1.0])
    k = np.array([x, y, z])
    turned = v * c + np.cross(k, v) * s + k * np.dot(k, v) * (1.0 - c)
    return octahedral.cell_of(turned, GRID)


def cell_from(colour):
    """Which tile a read-back colour names."""
    red, green = colour[0], colour[1]
    return (min(GRID - 1, int(green / 255.0 * GRID)),
            min(GRID - 1, int(red / 255.0 * GRID)))


class TestTheShaderPicksTheViewThePythonSaysItShould:
    def test_something_was_drawn(self, seen):
        assert seen and any(sum(colour) > 0 for colour in seen)

    def test_the_impostor_is_not_showing_one_view_from_everywhere(self, seen):
        """The failure a flat card would pass: the same tile at every angle."""
        assert len({tuple(colour) for colour in seen[1:]}) > 1

    @pytest.mark.parametrize('index', range(1, len(ANGLES)))
    def test_each_angle_shows_its_own_tile(self, seen, index):
        axis, angle = ANGLES[index]

        assert cell_from(seen[index]) == expected_cell(axis, angle)


def test_a_small_atlas_reads_nothing_of_the_neighbouring_views(render_scene, monkeypatch):
    """The tile's edge is sampled half a texel in, for the atlas's own size.

    The view the camera sees is green and every other view red, so any red on
    screen is the filter reaching across the tile's edge into a neighbour.
    """

    from tests.helpers.glrender import base_env, frames_of  # noqa: PLC0415 glrender skips its importer without glfw, and the subprocess tests here need none
    base_env(monkeypatch, OPENGLCONTEXT_SHADOWS='0', OPENGLCONTEXT_INSTANCE_MIN='999')
    row, column = expected_cell((0.0, 1.0, 0.0), 0.0)
    tile = ATLAS // GRID
    pixels = np.zeros((ATLAS, ATLAS, 4), 'uint8')
    pixels[..., 0] = 255
    pixels[..., 3] = 255
    pixels[row * tile:(row + 1) * tile, column * tile:(column + 1) * tile] = (0, 255, 0, 255)
    material = UnlitMaterial(emissiveColor=(1, 1, 1), octahedralViews=GRID,
                             emissiveTexture=ImageDataTexture(image=Image.fromarray(pixels, 'RGBA')))
    quad = PBRMesh(
        positions=np.array([(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], 'f'),
        normals=np.tile(np.array([0, 0, 1], 'f'), (4, 1)),
        texcoords=np.array([(0, 0), (1, 0), (1, 1), (0, 1)], 'f'),
        indices=np.array([0, 1, 2, 0, 2, 3], 'uint32'), solid=False)
    frame = frames_of(render_scene, [
        basenodes.Viewpoint(position=(0.0, 0.0, 4.0)),
        basenodes.Background(skyColor=[(0.0, 0.0, 1.0)]),
        basenodes.Shape(geometry=quad, appearance=basenodes.Appearance(material=material)),
    ], frames=2, size=(160, 160))[-1].astype(int)
    drawn = frame[..., 2] < 128                       # not the blue sky
    assert drawn.sum() > 4000
    assert int(frame[..., 0][drawn].max()) < 24
