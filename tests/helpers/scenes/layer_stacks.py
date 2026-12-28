"""X3D layer stacks and several views."""

from tests.helpers.scenes.basic import SCENES


LAYER_RED, LAYER_GREEN, LAYER_BLUE = (255, 0, 0), (0, 255, 0), (0, 0, 255)


def glowing_layer_shape(colour, geometry=b"<Box size='4 4 4'/>"):
    """A shape lit by its own emissive colour alone."""
    red, green, blue = (value / 255.0 for value in colour)
    return (b"<Shape><Appearance><Material diffuseColor='0 0 0' emissiveColor='%g %g %g'/></Appearance>" % (red, green, blue)
            + geometry + b"</Shape>")


def layers_document(body):
    from OpenGLContext.loaders.loader import Loader

    return Loader.loads(b"<X3D version='4.0'><Scene>" + body + b"</Scene></X3D>", 'layers.x3d')


NEAR_RED = b"<Viewpoint position='0 0 10'/><Transform translation='0 0 5'>" + glowing_layer_shape(LAYER_RED) + b"</Transform>"
FAR_GREEN = b"<Transform translation='0 0 -20'>" + glowing_layer_shape(LAYER_GREEN) + b"</Transform>"


def layer_over_the_one_beneath():
    return layers_document(b"<LayerSet order='0 1'><Layer>" + FAR_GREEN + b"</Layer></LayerSet>" + NEAR_RED)


def layer_zero_on_top():
    return layers_document(b"<LayerSet order='1 0'><Layer>" + FAR_GREEN + b"</Layer></LayerSet>" + NEAR_RED)


def layer_left_out_of_the_order():
    return layers_document(b"<LayerSet order='0'><Layer>" + FAR_GREEN + b"</Layer></LayerSet>" + NEAR_RED)


def hidden_layer():
    return layers_document(b"<LayerSet order='0 1'><Layer visible='false'>" + FAR_GREEN + b"</Layer></LayerSet>" + NEAR_RED)


BIG_GREEN = b"<Transform translation='0 0 -20'>" + glowing_layer_shape(LAYER_GREEN, b"<Box size='100 100 1'/>") + b"</Transform>"


def layer_in_its_viewport():
    return layers_document(b"<LayerSet order='0 1'><Layer><Viewport containerField='viewport' clipBoundary='0.5 1 0.5 1'/>"
                           + BIG_GREEN + b"</Layer></LayerSet>" + NEAR_RED)


def viewport_group():
    return layers_document(b"<Viewpoint position='0 0 10'/><Viewport clipBoundary='0 0.5 0 1'>" + BIG_GREEN + b"</Viewport>")


def layer_background_in_its_viewport():
    return layers_document(b"<LayerSet order='0 1'><Layer><Viewport containerField='viewport' clipBoundary='0 0.5 0 0.5'/>"
                           b"<Background skyColor='0 0 1'/></Layer></LayerSet>" + NEAR_RED)


def layer_with_its_own_viewpoint():
    aside = b"<Transform translation='100 0 0'>" + glowing_layer_shape(LAYER_GREEN) + b"</Transform>"
    return layers_document(b"<LayerSet order='0 1'><Layer><Viewpoint position='100 0 10'/>" + aside
                           + b"</Layer></LayerSet><Viewpoint position='0 0 10'/>")


def layer_with_the_default_viewpoint():
    return layers_document(b"<LayerSet order='0 1'><Layer>" + glowing_layer_shape(LAYER_GREEN) + b"</Layer></LayerSet>"
                           b"<Viewpoint position='100 100 100'/>")


def two_layers_with_two_viewpoints():
    small = b"<Box size='2 2 2'/>"
    return layers_document(
        b"<LayerSet order='0 1' activeLayer='1'><Layer><Viewpoint position='0 0 10'/><Transform translation='0 2 0'>"
        + glowing_layer_shape(LAYER_GREEN, small) + b"</Transform></Layer></LayerSet><Viewpoint position='0 0 10'/>"
        b"<Transform translation='0 -2 0'>" + glowing_layer_shape(LAYER_RED, small) + b"</Transform>")


def a_light_lights_only_its_layer():
    lit = b"<Shape><Appearance><Material diffuseColor='1 1 1'/></Appearance><Box size='4 4 4'/></Shape>"
    return layers_document(
        b"<NavigationInfo headlight='false'/><Viewpoint position='0 0 10'/><Transform translation='-3 0 0'>" + lit
        + b"</Transform><LayerSet order='0 1'><Layer><NavigationInfo headlight='false'/>"
        b"<PointLight location='0 0 10' radius='1000' global='true'/><Transform translation='3 0 0'>" + lit
        + b"</Transform></Layer></LayerSet>")


def lit_layers_with_a_headlight_each():
    sphere = b"<Shape><Appearance><Material diffuseColor='0.8 0.4 0.2' specularColor='0.5 0.5 0.5'/></Appearance><Sphere radius='1.5'/></Shape>"
    box = b"<Shape><Appearance><Material diffuseColor='0.2 0.5 0.8'/></Appearance><Box size='2 2 2'/></Shape>"
    return layers_document(
        b"<Viewpoint position='0 0 8'/><Transform translation='-1.5 0 0'>" + sphere + b"</Transform>"
        b"<LayerSet order='0 1'><Layer><NavigationInfo headlight='false'/><DirectionalLight direction='-1 -1 -1' global='true'/>"
        b"<Viewpoint position='0 0 8'/><Transform translation='1.5 0 0'>" + box + b"</Transform></Layer></LayerSet>")


def a_layer_with_fog():
    return layers_document(
        b"<Viewpoint position='0 0 10'/><Transform translation='-3 0 0'>" + glowing_layer_shape(LAYER_RED, b"<Box size='3 3 3'/>")
        + b"</Transform><LayerSet order='0 1'><Layer><Fog color='0.2 0.2 0.8' visibilityRange='15' fogType='LINEAR'/>"
        b"<Viewpoint position='0 0 10'/><Transform translation='3 0 0'>" + glowing_layer_shape(LAYER_GREEN, b"<Box size='3 3 3'/>")
        + b"</Transform></Layer></LayerSet>")


def a_transparent_layer_over_another():
    veil = (b"<Shape><Appearance><Material diffuseColor='0 0 1' transparency='0.5'/></Appearance><Box size='5 5 5'/></Shape>")
    return layers_document(b"<LayerSet order='0 1'><Layer><NavigationInfo headlight='true'/><Viewpoint position='0 0 10'/>" + veil
                           + b"</Layer></LayerSet>" + NEAR_RED)


def a_hud_over_the_scene():
    hud = glowing_layer_shape(LAYER_BLUE, b"<Rectangle2D size='20 10'/>")
    return layers_document(
        b"<LayerSet order='0 1'><LayoutLayer><Layout containerField='layout' size='20 10' sizeUnits='\"PIXEL\"' "
        b"align='\"LEFT\" \"BOTTOM\"' scaleMode='\"PIXEL\"'/>" + hud + b"</LayoutLayer></LayerSet>" + NEAR_RED)


def a_screen_group_in_pixels():
    square = glowing_layer_shape(LAYER_BLUE, b"<Rectangle2D size='10 10'/>")
    return layers_document(b"<Viewpoint position='0 0 10'/><Transform translation='0 0 -50'><ScreenGroup>" + square
                           + b"</ScreenGroup></Transform>")


def layers_of_lit_pbr_shapes():
    metal = (b"<Shape><Appearance><PhysicalMaterial baseColor='0.9 0.7 0.3' metallic='1' roughness='0.3'/></Appearance>"
             b"<Sphere radius='1.5'/></Shape>")
    return layers_document(
        b"<Viewpoint position='0 0 8'/><DirectionalLight direction='-1 -1 -1' global='true'/>"
        b"<LayerSet order='0 1'><Layer><DirectionalLight direction='1 -1 -1' global='true'/><Viewpoint position='0 0 8'/>"
        b"<Transform translation='1.5 0 0'>" + metal + b"</Transform></Layer></LayerSet>"
        b"<Transform translation='-1.5 0 0'>" + metal + b"</Transform>")


LAYER_SCENES = {
    'a layer over the one beneath': layer_over_the_one_beneath,
    'layer zero on top': layer_zero_on_top,
    'a layer left out of the order': layer_left_out_of_the_order,
    'a hidden layer': hidden_layer,
    'a layer in its viewport': layer_in_its_viewport,
    'a viewport group': viewport_group,
    'a layer background in its viewport': layer_background_in_its_viewport,
    'a layer with its own viewpoint': layer_with_its_own_viewpoint,
    'a layer with the default viewpoint': layer_with_the_default_viewpoint,
    'two layers with two viewpoints': two_layers_with_two_viewpoints,
    'a light lights only its layer': a_light_lights_only_its_layer,
    'lit layers with lights of their own': lit_layers_with_a_headlight_each,
    'a layer with fog': a_layer_with_fog,
    'a transparent layer over another': a_transparent_layer_over_another,
    'a hud over the scene': a_hud_over_the_scene,
    'a screen group in pixels': a_screen_group_in_pixels,
    'layers of lit pbr shapes': layers_of_lit_pbr_shapes,
}
SCENES.update(LAYER_SCENES)


def pickable_layer(pickable='true'):
    """A green box in a layer over a red box that fills the view: a click at the middle is on the layer, one at a corner is not."""
    return layers_document(
        b"<LayerSet order='0 1'><Layer pickable='" + pickable.encode() + b"'><Group>"
        + glowing_layer_shape(LAYER_GREEN, b"<Box size='2 2 2'/>") + b"</Group></Layer></LayerSet>"
        b"<Viewpoint position='0 0 10'/><Group><Transform translation='0 0 5'>" + glowing_layer_shape(LAYER_RED)
        + b"</Transform></Group>")


LAYER_PICK_SCENES = {
    'a pickable layer over the world': lambda: pickable_layer('true'),
    'a layer that is not pickable': lambda: pickable_layer('false'),
}
