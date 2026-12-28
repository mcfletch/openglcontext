"""The meadow's cards are as bright as the grass geometry they take over from."""

import pytest

from OpenGLContext.bin.cover_demo import Meadow
from OpenGLContext.scenegraph.vegetation import GroundCover
from OpenGLContext.testing.scenes import drawn_image, scene_context

#: How far the band drawn as cards may be from the band drawn as geometry, as a ratio of mean luminances
TOLERANCE = 0.15
#: The rows of a 300 pixel square picture from the demo's viewpoint that lie just past the clumps' reach
HANDOVER = slice(170, 200)


def _band(meadow, clump_radius):
    """The mean linear luminance of the hand-over band with the grass's geometry reaching ``clump_radius`` metres."""
    position, orientation = meadow.viewpoint()
    cover = GroundCover(meadow.field, meadow.species, clump_radius=clump_radius,
                        card_radius=max(clump_radius, meadow.cover.card_radius),
                        mask=meadow.cover.mask, holes=meadow.cover.holes, shade=meadow.terrain.shade)
    cover.update(position)
    children = [cover if child is meadow.cover else child for child in meadow.children]
    try:
        with scene_context(children, size=(300, 300), renderer='pbr') as context:
            context.getViewPlatform().setPosition(position)
            context.getViewPlatform().setOrientation(orientation)
            image = drawn_image(context)
    finally:
        cover.shutdown()
    return float(((image[HANDOVER] / 255.0) ** 2.2 @ (0.2126, 0.7152, 0.0722)).mean())


@pytest.mark.usefixtures('desktop_gl')
def test_the_cards_past_the_clumps_match_them(tmp_path):
    meadow = Meadow(background=False, art=str(tmp_path))
    try:
        cards = _band(meadow, meadow.cover.clump_radius)
        geometry = _band(meadow, 90.0)
    finally:
        meadow.shutdown()
    assert cards == pytest.approx(geometry, rel=TOLERANCE)
