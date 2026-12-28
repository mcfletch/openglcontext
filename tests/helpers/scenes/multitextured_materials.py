"""MultiTexture, texture projectors and specular-glossiness materials."""

from tests.helpers.scenes.basic import DEFINITIONS, SCENES
from tests.helpers.scenes.x3d_documents import SPHERE, SUN, document, shape


def pixels(rows):
    """A PixelTexture of ``rows`` of 0xRRGGBB (or 0xRRGGBBAA, four components) values."""
    components = 4 if any(value > 0xFFFFFF for row in rows for value in row) else 3
    text = ' '.join('0x%0*X' % (2 * components, value) for row in rows for value in row)
    return ("<PixelTexture image='%d %d %d %s'/>" % (len(rows[0]), len(rows), components, text)).encode()


CHECKER = pixels([[0xFF3030, 0xFFFFFF] * 2, [0xFFFFFF, 0xFF3030] * 2] * 2)
STRIPES = pixels([[0x2040FF, 0x20C0FF, 0x40FF80, 0xFFE040, 0xFF8040, 0xFF2020]] * 2)
RAMP = pixels([[0x202020, 0x606060, 0xA0A0A0, 0xE0E0E0], [0xE0E0E0, 0xA0A0A0, 0x606060, 0x202020]])
SOFT = pixels([[0xFF000080, 0x00FF0040, 0x0000FFC0, 0xFFFF00FF]] * 2)


def multitexture(*textures, mode='', source='', function='', color='1 1 1', alpha='1'):
    """A MultiTexture of ``textures``; ``mode``, ``source`` and ``function`` are lists of names, quoted as X3D has them."""
    names = {'mode': mode, 'source': source, 'function': function}
    fields = b''.join(b" %s='%s'" % (key.encode(), ' '.join('"%s"' % n for n in value.split()).encode())
                      for key, value in names.items() if value)
    return (b"<MultiTexture color='" + color.encode() + b"' alpha='" + alpha.encode() + b"'" + fields + b'>'
            + b''.join(textures) + b'</MultiTexture>')


def layered_sphere(texture, material=b"<Material diffuseColor='0.9 0.9 0.9' specularColor='0.4 0.4 0.4' shininess='0.4'/>",
                   geometry=SPHERE, extra=b'', lights=SUN, **named):
    return document(shape(material + texture + extra, geometry), lights, **named)


def modulated_layers():
    return layered_sphere(multitexture(CHECKER, STRIPES, mode='MODULATE MODULATE'))


def added_layers():
    return layered_sphere(multitexture(STRIPES, RAMP, mode='MODULATE ADD'))


def layer_mode_row(modes, textures=(CHECKER, STRIPES), **named):
    """A row of boxes, one for each of ``modes``, each a MultiTexture of ``textures`` combined by it."""
    boxes = []
    for index, mode in enumerate(modes):
        placed = b"<Transform translation='%.1f %.1f 0'>" % (-2.25 + 1.5 * (index % 4), 0.85 - 1.7 * (index // 4))
        boxes.append(placed + shape(
            b"<Material diffuseColor='0.8 0.8 0.8'/>" + multitexture(*textures, mode='MODULATE ' + mode, **named),
            b"<Box size='1.3 1.3 1.3'/>") + b'</Transform>')
    return document(b''.join(boxes), SUN)


def modes_of_the_first_half():
    return layer_mode_row(['REPLACE', 'MODULATE_2X', 'MODULATE_4X', 'ADD', 'ADD_SIGNED', 'ADD_SIGNED_2X', 'ADD_SMOOTH', 'SUBTRACT'])


def modes_of_the_second_half():
    return layer_mode_row(['BLEND_DIFFUSE_ALPHA', 'BLEND_TEXTURE_ALPHA', 'BLEND_FACTOR_ALPHA', 'BLEND_CURRENT_ALPHA',
                           'MODULATE_ALPHA_ADD_COLOR', 'MODULATE_INV_ALPHA_ADD_COLOR', 'MODULATE_INV_COLOR_ADD_ALPHA',
                           'DOT_PRODUCT_3'], textures=(SOFT, STRIPES), color='0.9 0.5 0.2', alpha='0.4')


def modes_of_colour_and_alpha():
    return layer_mode_row(['SELECT_ARG1', 'SELECT_ARG2', 'OFF', 'MODULATE,REPLACE', 'REPLACE,MODULATE', 'ADD,SUBTRACT',
                           'BLENDTEXTUREALPHA', 'MODULATEALPHA_ADDCOLOR'], textures=(SOFT, CHECKER))


def sources_and_functions():
    """Six boxes, each reading a source or a function on its second layer."""
    boxes = []
    for index, (source, function) in enumerate([('DIFFUSE', ''), ('SPECULAR', ''), ('FACTOR', ''), ('', 'COMPLEMENT'),
                                                 ('', 'ALPHA_REPLICATE'), ('FACTOR', 'COMPLEMENT')]):
        text = multitexture(SOFT, CHECKER, mode='MODULATE ADD', color='0.3 0.5 1.0', alpha='0.6')
        for key, value in (('source', source), ('function', function)):
            if value:
                text = text.replace(b"<MultiTexture ", b"<MultiTexture %s='\"\" \"%s\"' " % (key.encode(), value.encode()))
        placed = b"<Transform translation='%.1f %.1f 0'>" % (-2.0 + 2.0 * (index % 3), 0.95 - 1.9 * (index // 3))
        boxes.append(placed + shape(
            b"<Material diffuseColor='0.9 0.6 0.3' specularColor='0.2 0.8 0.5' shininess='0.3'/>" + text,
            b"<Box size='1.5 1.5 1.5'/>") + b'</Transform>')
    return document(b''.join(boxes), SUN)


def layer_transforms():
    transforms = (b"<MultiTextureTransform><TextureTransform scale='2 1'/>"
                  b"<TextureTransform translation='0.25 0' rotation='0.6' center='0.5 0.5'/></MultiTextureTransform>")
    return layered_sphere(multitexture(CHECKER, STRIPES, mode='MODULATE MODULATE'), extra=transforms)


def two_coordinate_sets():
    """Two layers, each on a coordinate set of its own: the second set is the first turned a quarter."""
    face = (b"<IndexedTriangleSet index='0 1 2 0 2 3' solid='false'><Coordinate point='-2 -2 0 2 -2 0 2 2 0 -2 2 0'/>"
            b"<MultiTextureCoordinate><TextureCoordinate point='0 0 1 0 1 1 0 1'/>"
            b"<TextureCoordinate point='0 1 0 0 1 0 1 1'/></MultiTextureCoordinate></IndexedTriangleSet>")
    return document(shape(b"<Material diffuseColor='0.9 0.9 0.9'/>" + multitexture(
        STRIPES, CHECKER, mode='MODULATE MODULATE'), face), SUN)


def one_layer_alone():
    return layered_sphere(multitexture(CHECKER, mode='MODULATE'))


def layers_beyond_four():
    return layered_sphere(multitexture(CHECKER, STRIPES, RAMP, SOFT, CHECKER, mode='MODULATE MODULATE MODULATE MODULATE'))


def generated_layer_sphere(generators):
    """A sphere whose layers each read a TextureCoordinateGenerator of ``generators`` (mode, parameters)."""
    coordinates = b'<MultiTextureCoordinate>' + b''.join(
        b"<TextureCoordinateGenerator mode='%s' parameter='%s'/>" % (mode.encode(), parameters.encode())
        for mode, parameters in generators) + b'</MultiTextureCoordinate>'
    geometry = (b"<IndexedFaceSet solid='true' coordIndex='%s'>" % _OCTAHEDRON_INDEX
                + b"<Coordinate point='" + _OCTAHEDRON_POINTS + b"'/>" + coordinates + b"</IndexedFaceSet>")
    return document(shape(b"<Material diffuseColor='0.9 0.9 0.9'/>" + multitexture(
        *([STRIPES, CHECKER, RAMP][:len(generators)]), mode=' '.join(['MODULATE'] * len(generators))), geometry), SUN)


_OCTAHEDRON_POINTS = b'2 0 0 -2 0 0 0 2 0 0 -2 0 0 0 2 0 0 -2 1 1 1 -1 1 1 1 -1 1 1 1 -1'
_OCTAHEDRON_INDEX = b'0 2 4 -1 2 1 4 -1 1 3 4 -1 3 0 4 -1 2 0 5 -1 1 2 5 -1 3 1 5 -1 0 3 5 -1'


def sphere_map_generators():
    return generated_layer_sphere([('SPHERE', ''), ('CAMERA_SPACE_NORMAL', '')])


def position_generators():
    return generated_layer_sphere([('COORD', ''), ('CAMERA_SPACE_POSITION', ''), ('COORD_EYE', '')])


def local_sphere_generators():
    return generated_layer_sphere([('SPHERE_LOCAL', ''), ('CAMERA_SPACE_REFLECTION_VECTOR', '')])


def noise_generators():
    return generated_layer_sphere([('NOISE', '2 2 2 0 0 0'), ('NOISE_EYE', '1 1 1 0.5 0 0')])


def refracting_generators():
    return generated_layer_sphere([('SPHERE_REFLECT', '1.5 0.3'), ('SPHERE_REFLECT_LOCAL', '1.2 0.0')])


def a_generator_for_the_first_set():
    """A plain texture on geometry whose coordinates are a generator's, with no MultiTexture."""
    geometry = (b"<IndexedFaceSet solid='true' coordIndex='%s'>" % _OCTAHEDRON_INDEX
                + b"<Coordinate point='" + _OCTAHEDRON_POINTS + b"'/>"
                + b"<TextureCoordinateGenerator mode='SPHERE'/></IndexedFaceSet>")
    return document(shape(b"<Material diffuseColor='0.9 0.9 0.9'/>" + STRIPES, geometry), SUN)


FACES = ('frontTexture', 'backTexture', 'leftTexture', 'rightTexture', 'topTexture', 'bottomTexture')


def cube_map(colours=(0xFF2020, 0x20FF20, 0x2020FF, 0xFFFF20, 0x20FFFF, 0xFF20FF)):
    """A ComposedCubeMapTexture of six 2 by 2 faces, each a colour in two brightnesses."""
    faces = b''.join(
        b"<PixelTexture containerField='%s' image='2 2 3 0x%06X 0x%06X 0x%06X 0x%06X'/>" % (
            name.encode(), colour, colour // 2 & 0x7F7F7F, colour // 2 & 0x7F7F7F, colour)
        for name, colour in zip(FACES, colours))
    return b'<ComposedCubeMapTexture>' + faces + b'</ComposedCubeMapTexture>'


#: A camera off the axes of the cube map: on them, the reflection of a sphere crosses the seams between faces exactly at
#: pixel centres, and GL and WebGPU choose a face differently where two are equally near.
OFF_AXIS = b"<Viewpoint position='0.37 0.23 6' orientation='0.3 0.4 1 0.2' fieldOfView='1.0'/>"


def cube_map_alone():
    return layered_sphere(cube_map(), viewpoint=OFF_AXIS)


def cube_map_layer():
    return layered_sphere(multitexture(CHECKER, cube_map(), mode='MODULATE MODULATE'), viewpoint=OFF_AXIS)


VOLUME = b"<PixelTexture3D image='3 2 2 2 0xFF0000 0x00FF00 0x0000FF 0xFFFF00 0xFF00FF 0x00FFFF 0xFFFFFF 0x404040'/>"


def volume_across_the_bounds():
    return layered_sphere(VOLUME)


def volume_in_a_multitexture():
    return layered_sphere(multitexture(CHECKER, VOLUME, mode='MODULATE MODULATE'))


def volume_coordinates():
    geometry = (b"<IndexedTriangleSet index='0 1 2 0 2 3' solid='false'><Coordinate point='-2 -2 0 2 -2 0 2 2 0 -2 2 0'/>"
                b"<TextureCoordinate3D point='0 0 0 1 0 0.5 1 1 1 0 1 0.5'/></IndexedTriangleSet>")
    return document(shape(b"<Material diffuseColor='0.9 0.9 0.9'/>" + VOLUME, geometry), SUN)


def layers_with_gouraud():
    return layered_sphere(multitexture(CHECKER, STRIPES, mode='MODULATE ADD'))


def layers_on_a_metal():
    return document(shape(b"<PhysicalMaterial baseColor='0.9 0.7 0.3' metallic='1' roughness='0.35'/>"
                          + multitexture(CHECKER, STRIPES, mode='MODULATE MODULATE')), SUN)


def layers_on_a_dielectric():
    return document(shape(b"<PhysicalMaterial baseColor='0.8 0.8 0.8' metallic='0' roughness='0.5'/>"
                          + multitexture(STRIPES, SOFT, mode='MODULATE BLEND_TEXTURE_ALPHA')), SUN)


def layers_of_an_unlit_surface():
    return document(shape(b"<UnlitMaterial emissiveColor='0.9 0.8 0.7'/>" + multitexture(CHECKER, STRIPES, mode='MODULATE ADD')), SUN)


def layers_with_a_cut_out():
    body = (b"<Shape><Appearance alphaMode='MASK' alphaCutoff='0.5'><PhysicalMaterial baseColor='0.8 0.8 0.8' metallic='0' "
            b"roughness='0.5'/>" + multitexture(SOFT, STRIPES, mode='MODULATE MODULATE') + b"</Appearance>" + SPHERE + b"</Shape>")
    return document(body, SUN)


def layers_with_vertex_colours():
    face = (b"<IndexedFaceSet solid='false' colorPerVertex='true' coordIndex='0 1 2 -1'>"
            b"<Coordinate point='-2 -2 0 2 -2 0 0 2 0'/><Color color='1 0.3 0.3 0.3 1 0.3 0.3 0.3 1'/>"
            b"<TextureCoordinate point='0 0 1 0 0.5 1'/></IndexedFaceSet>")
    return document(shape(b"<Material diffuseColor='1 1 1'/>" + multitexture(STRIPES, CHECKER, mode='MODULATE MODULATE'), face), SUN)


MULTITEXTURE_SCENES = {
    'two layers modulated': modulated_layers,
    'two layers added': added_layers,
    'the first eight modes': modes_of_the_first_half,
    'the blending modes': modes_of_the_second_half,
    'select, off and split modes': modes_of_colour_and_alpha,
    'sources and functions': sources_and_functions,
    'layer transforms': layer_transforms,
    'a coordinate set for each layer': two_coordinate_sets,
    'one layer': one_layer_alone,
    'more layers than are combined': layers_beyond_four,
    'sphere maps of a view': sphere_map_generators,
    'position generators': position_generators,
    'local sphere map and reflection vector': local_sphere_generators,
    'noise generators': noise_generators,
    'refracting sphere maps': refracting_generators,
    'a generator for the first set': a_generator_for_the_first_set,
    'a cube map': cube_map_alone,
    'a cube map layer': cube_map_layer,
    'a volume across the bounds': volume_across_the_bounds,
    'a volume in a multitexture': volume_in_a_multitexture,
    'volume coordinates': volume_coordinates,
    'layers under gouraud shading': layers_with_gouraud,
    'layers on a metal': layers_on_a_metal,
    'layers on a dielectric': layers_on_a_dielectric,
    'layers of an unlit surface': layers_of_an_unlit_surface,
    'layers with a cut out': layers_with_a_cut_out,
    'layers with vertex colours': layers_with_vertex_colours,
    'layers in linear light': modulated_layers,
}
DEFINITIONS['layers under gouraud shading'] = {'shading': 'gouraud'}
DEFINITIONS['layers in linear light'] = {'colorSpace': 'linear'}
SCENES.update(MULTITEXTURE_SCENES)


def projector_ground(projectors, ball_material=b"<Material diffuseColor='0.8 0.8 0.8'/>", appearance=b'', unlit=False):
    """A floor and a sphere seen from above and in front, with ``projectors`` (X3D text) over them and a weak light."""
    floor = (b"<Transform translation='0 -1.5 0'>" + shape(b"<Material diffuseColor='0.8 0.8 0.8'/>", b"<Box size='8 0.2 8'/>")
             + b"</Transform>")
    ball = b"<Transform translation='0 -0.5 0'>" + shape(ball_material + appearance, b"<Sphere radius='0.9'/>") + b"</Transform>"
    view = b"<Viewpoint position='0 5 5' orientation='1 0 0 -0.78' fieldOfView='1.1'/>"
    return document(floor + ball, SUN.replace(b"-1 -1 -1", b"0 -1 -0.3") + projectors, viewpoint=view)


def projector(texture=CHECKER, location='0 4 0', direction='0 -1 0', field='0.9', parallel=False, **fields):
    named = b''.join(b" %s='%s'" % (key.encode(), str(value).encode()) for key, value in fields.items())
    tag = b'TextureProjectorParallel' if parallel else b'TextureProjector'
    return (b'<' + tag + b" location='" + location.encode() + b"' direction='" + direction.encode()
            + b"' fieldOfView='" + field.encode() + b"'" + named + b'>' + texture + b'</' + tag + b'>')


def a_projector_on_the_ground():
    return projector_ground(projector())


def a_parallel_projector():
    return projector_ground(projector(parallel=True, field='-2 -2 2 2'))


def a_projector_with_alpha():
    return projector_ground(projector(SOFT, intensity='0.8', color='1 0.8 0.5'))


def two_projectors():
    return projector_ground(projector(location='-1.5 4 0', field='0.6') + projector(STRIPES, location='1.5 4 0', field='0.6'))


def a_projector_that_is_off():
    return projector_ground(projector(on='false'))


def a_projector_in_a_group():
    """A projector that is not global casts only on its group's shapes."""
    ball = shape(b"<Material diffuseColor='0.8 0.8 0.8'/>", b"<Sphere radius='0.9'/>")
    floor = (b"<Transform translation='0 -1.5 0'>" + shape(b"<Material diffuseColor='0.8 0.8 0.8'/>", b"<Box size='8 0.2 8'/>")
             + b"</Transform>")
    view = b"<Viewpoint position='0 5 5' orientation='1 0 0 -0.78' fieldOfView='1.1'/>"
    body = floor + b"<Group>" + projector(global_='false').replace(b'global_', b'global') + ball + b"</Group>"
    return document(body, SUN.replace(b"-1 -1 -1", b"0 -1 -0.3"), viewpoint=view)


def a_projector_with_a_near_bound():
    return projector_ground(projector(nearDistance='4.5', farDistance='6'))


def a_projector_on_a_metal():
    return projector_ground(projector(), ball_material=b"<PhysicalMaterial baseColor='0.9 0.7 0.3' metallic='1' roughness='0.3'/>")


def a_projector_on_a_layered_surface():
    return projector_ground(projector(), appearance=multitexture(STRIPES, RAMP, mode='MODULATE MODULATE'))


def a_projector_on_a_textured_surface():
    return projector_ground(projector(), appearance=CHECKER)


def a_projector_on_an_unlit_surface():
    return projector_ground(projector(), ball_material=b"<UnlitMaterial emissiveColor='0.9 0.9 0.9'/>")


def a_turned_projector():
    return projector_ground(projector(upVector='1 0 0', location='0.5 4 0.5', direction='0 -1 -0.2'))


def a_projector_without_a_picture():
    return projector_ground(projector(texture=b''))


PROJECTOR_SCENES = {
    'a projector on the ground': a_projector_on_the_ground,
    'a parallel projector': a_parallel_projector,
    'a projector with alpha': a_projector_with_alpha,
    'two projectors': two_projectors,
    'a projector that is off': a_projector_that_is_off,
    'a projector that is not global': a_projector_in_a_group,
    'a projector with a near bound': a_projector_with_a_near_bound,
    'a projector on a metal': a_projector_on_a_metal,
    'a projector on a layered surface': a_projector_on_a_layered_surface,
    'a projector on a textured surface': a_projector_on_a_textured_surface,
    'a projector on an unlit surface': a_projector_on_an_unlit_surface,
    'a turned projector': a_turned_projector,
    'a projector without a picture': a_projector_without_a_picture,
}
SCENES.update(PROJECTOR_SCENES)


def glossy(material, geometry=SPHERE, lights=b"<PointLight location='3 3 4' intensity='1.5' global='true'/>"):
    return document(shape(material, geometry), lights, head=b"<head><component name='X_ITE' level='1'/></head>")


def specular_glossiness_sphere():
    return glossy(b"<SpecularGlossinessMaterial diffuseColor='0.2 0.3 0.8' specularColor='0.9 0.6 0.3' glossiness='0.7'/>")


def rough_specular_glossiness_sphere():
    return glossy(b"<SpecularGlossinessMaterial diffuseColor='0.7 0.2 0.2' specularColor='0.3 0.3 0.3' glossiness='0.25'/>")


def specular_glossiness_metal():
    return glossy(b"<SpecularGlossinessMaterial diffuseColor='0 0 0' specularColor='1 0.8 0.3' glossiness='0.85'/>")


def specular_glossiness_map():
    return glossy(b"<SpecularGlossinessMaterial diffuseColor='0.8 0.8 0.8' specularColor='1 1 1' glossiness='1'>" + SOFT_MAP
                  + b"</SpecularGlossinessMaterial>")


SOFT_MAP = pixels([[0xFF8040FF, 0x40FF80C0, 0x4080FF60, 0xFFFFFF20]] * 2).replace(
    b"<PixelTexture ", b"<PixelTexture containerField='specularGlossinessTexture' ")


def specular_glossiness_diffuse_map():
    return glossy(b"<SpecularGlossinessMaterial specularColor='0.5 0.5 0.5' glossiness='0.6'>"
                  + CHECKER.replace(b"<PixelTexture ", b"<PixelTexture containerField='diffuseTexture' ")
                  + b"</SpecularGlossinessMaterial>")


def specular_glossiness_emissive():
    return glossy(b"<SpecularGlossinessMaterial diffuseColor='0.4 0.4 0.4' specularColor='0.5 0.5 0.5' glossiness='0.5' "
                  b"emissiveColor='0.3 0.05 0.0' transparency='0.3'/>")


SPECULAR_GLOSSINESS_SCENES = {
    'specular glossiness': specular_glossiness_sphere,
    'rough specular glossiness': rough_specular_glossiness_sphere,
    'specular glossiness as a metal': specular_glossiness_metal,
    'a specular glossiness map': specular_glossiness_map,
    'a specular glossiness diffuse map': specular_glossiness_diffuse_map,
    'specular glossiness emissive and transparent': specular_glossiness_emissive,
    'specular glossiness with image based light': specular_glossiness_sphere,
}
DEFINITIONS['specular glossiness with image based light'] = {'ibl': 'analytic'}
SCENES.update(SPECULAR_GLOSSINESS_SCENES)
