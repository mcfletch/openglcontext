"""The Lightmap node: fields, the texture the pass reads, the material that carries it, X3D (no GL)."""
import numpy as np
import pytest
from PIL import Image
from vrml import x3d

from OpenGLContext.loaders import background
from OpenGLContext.loaders.loader import Loader
from OpenGLContext.passes import lightmapcoding
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.imagedata import ImageDataTexture
from OpenGLContext.scenegraph.lightmap import Lightmap, LightmapAtlas, lightmap_strength
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.scenegraph.scenegraph import X3DScene
from OpenGLContext.scenegraph.texturemapping import texture_mapping
from tests.helpers.lightmap_scenes import brick_wall, directional_lightmap, irradiance_lightmap, lightmap_images


def test_the_fields_have_their_documented_defaults():
    node = Lightmap()
    assert (node.uvSet, node.intensity) == (1, 1.0)
    assert not node.texture and not node.directionTexture
    assert not node.directional
    assert node.texture_for_pass() is None


def test_an_irradiance_lightmap_gives_the_pass_its_own_texture():
    node = irradiance_lightmap((0.5, 0.5, 0.5))
    assert node.texture_for_pass() is node.texture
    assert not node.directional


def test_a_directional_lightmap_gives_the_pass_one_atlas_with_the_direction_image_beside_the_ambient_one():
    node = directional_lightmap((0.2, 0.3, 0.4), (0, 1, 0), (1, 0.5, 0.25))
    atlas = node.texture_for_pass()
    assert isinstance(atlas, LightmapAtlas) and atlas.directional
    first, second = lightmap_images((0.2, 0.3, 0.4), (0, 1, 0), (1, 0.5, 0.25))
    assert np.array_equal(np.asarray(atlas.image), lightmapcoding.pack(np.asarray(first), np.asarray(second)))
    assert node.texture_for_pass() is atlas


def test_the_atlas_is_sampled_bilinearly_without_mip_maps_and_clamped():
    properties = LightmapAtlas().textureProperties
    assert (properties.generateMipMaps, str(properties.minificationFilter), str(properties.boundaryModeS)) == (
        False, 'AVG_PIXEL', 'CLAMP_TO_EDGE')


def test_the_atlas_is_made_again_when_a_source_image_is_set():
    node = directional_lightmap((0.2, 0.3, 0.4), (0, 1, 0), (1, 1, 1))
    atlas = node.texture_for_pass()
    before = np.asarray(atlas.image).copy()
    node.texture.image = Image.new('RGBA', (4, 4), (9, 9, 9, 9))
    assert node.texture_for_pass() is atlas
    assert not np.array_equal(np.asarray(atlas.image), before)


def test_a_direction_image_of_another_size_is_resampled_to_the_ambient_images():
    node = directional_lightmap((0.2, 0.3, 0.4), (0, 1, 0), (1, 1, 1))
    node.directionTexture.image = Image.new('RGBA', (2, 2), (128, 128, 128, 85))
    assert node.texture_for_pass().image.size == (8, 4)


def test_the_strength_is_the_materials_times_the_nodes_and_never_negative():
    material = PhysicalMaterial(lightmapStrength=2.0, lightmap=Lightmap(intensity=1.5))
    assert lightmap_strength(material) == pytest.approx(3.0)
    assert lightmap_strength(PhysicalMaterial(lightmapStrength=2.0)) == 2.0
    assert Lightmap(intensity=-1.0).strength == 0.0


def test_the_material_reads_its_lightmap_channel_from_the_node_and_the_coordinate_set_from_uv_set():
    node = directional_lightmap((0.2, 0.3, 0.4), (0, 1, 0), (1, 1, 1))
    material = PhysicalMaterial(lightmap=node)
    assert material.textures['lightmap'] is node.texture_for_pass()
    assert material.textureMapping('lightmap') == 'TEXCOORD_1'
    node.uvSet = 0
    assert material.textureMapping('lightmap') == ''


def test_a_lightmap_set_after_the_textures_were_read_is_seen():
    material = PhysicalMaterial()
    assert 'lightmap' not in material.textures
    material.lightmap = irradiance_lightmap((1, 1, 1))
    assert 'lightmap' in material.textures
    material.lightmap = Lightmap()
    assert 'lightmap' not in material.textures


def test_changing_the_node_moves_the_materials_version_and_the_draws_texture_mapping():
    chain = brick_wall(directional_lightmap((0.2, 0.3, 0.4), (0, 1, 0), (1, 1, 1)))
    shape = chain[-1]
    material = shape.appearance.material
    version = material.factorVersion
    material.lightmap.intensity = 3.0
    assert material.factorVersion > version
    before = texture_mapping(shape.appearance, shape.geometry).codes
    material.lightmap.uvSet = 0
    assert texture_mapping(shape.appearance, shape.geometry).codes != before


def test_a_shape_takes_a_lightmap_on_a_material_of_its_own():
    chain = brick_wall(None)
    shape = chain[-1]
    shared = shape.appearance.material
    node = irradiance_lightmap((1, 1, 1))
    node.apply(shape)
    assert shape.appearance.material is not shared
    assert shape.appearance.material.lightmap is node
    assert not shared.lightmap


def test_a_shape_without_a_physical_material_cannot_carry_one():
    shape = basenodes.Shape(appearance=basenodes.Appearance(material=basenodes.Material()))
    with pytest.raises(ValueError):
        Lightmap().apply(shape)


def test_x3d_writes_and_reads_the_node_with_its_images():
    node = directional_lightmap((0.2, 0.3, 0.4), (0, 1, 0), (1, 1, 1), uvSet=0, intensity=2.5)
    material = PhysicalMaterial(baseColor=(1, 0.5, 0.2), lightmap=node)
    scene = X3DScene(children=[basenodes.Shape(appearance=basenodes.Appearance(material=material),
                                               geometry=basenodes.Box())])
    text = x3d.dumps(scene, encoding='xml')
    assert 'reference="Lightmap"' in text
    scene = Loader.loads(text.encode(), 'lightmap.x3d')
    assert background.wait_for_idle(20.0)
    back = scene.children[0].appearance.material.lightmap
    assert isinstance(back, Lightmap)
    assert (back.uvSet, back.intensity) == (0, 2.5)
    assert back.directional
    assert np.array_equal(np.asarray(back.texture.image.convert('RGBA')), np.asarray(node.texture.image))


def test_x3d_reads_a_lightmap_element_in_a_physical_material():
    png = ('iVBORw0KGgoAAAANSUhEUgAAAAQAAAAECAYAAACp8Z5+AAAAFUlEQVR4nGNMSUn5z4AEmBjQAGEBAI5sAjOsfSkJAAAAAElFTkSuQmCC')
    document = ('<X3D profile="Full" version="4.1"><head><component name="OpenGLContext" level="1"/></head><Scene>'
                '<Shape><Appearance><PhysicalMaterial><Lightmap containerField="lightmap" intensity="3" uvSet="0">'
                '<ImageTexture containerField="texture" url=\'"data:image/png;base64,%s"\'/>'
                '</Lightmap></PhysicalMaterial></Appearance><Box/></Shape></Scene></X3D>' % png)
    scene = Loader.loads(document.encode(), 'lightmap.x3d')
    assert background.wait_for_idle(20.0)
    node = scene.children[0].appearance.material.lightmap
    assert isinstance(node, Lightmap)
    assert (node.intensity, node.uvSet) == (3.0, 0)
    assert not [p for p in scene.problems if p.severity != 'info']


def test_a_material_whose_lightmap_is_an_image_texture_of_a_url_reads_its_factors(tmp_path):
    """A texture node of a url has no ``image`` field; the material still watches what its lightmap reads."""
    from PIL import Image  # noqa: PLC0415 kept with its use
    from OpenGLContext.scenegraph.imagetexture import ImageTexture  # noqa: PLC0415 kept with its use
    from OpenGLContext.scenegraph.lightmap import Lightmap  # noqa: PLC0415 kept with its use
    from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: PLC0415 kept with its use
    path = tmp_path / 'baked.png'
    Image.new('RGBA', (4, 4), (200, 100, 50, 255)).save(path)
    texture = ImageTexture(url=[str(path)])
    material = PhysicalMaterial(lightmap=Lightmap(texture=texture))
    before = material.factorVersion
    texture.url = [str(tmp_path / 'other.png')]
    assert material.factorVersion > before
