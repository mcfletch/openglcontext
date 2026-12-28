"""Several views."""

from OpenGLContext.scenegraph import basenodes
from tests.helpers.scenes.basic import SCENES, lit, sun
from tests.helpers.scenes.layer_stacks import LAYER_BLUE, NEAR_RED, glowing_layer_shape, layers_document
from tests.helpers.scenes.shading_edges import WIRE_SCENES


def quad_views_context(arrangement='quad', unlayered=False, wireframe=False):
    """A context class whose window is split into views (three along the axes and one perspective for ``quad``).

    ``unlayered`` styles the three orthographic views without layers, and ``wireframe`` draws them as edges.
    """
    import dataclasses

    from OpenGLContext.context import MultiViewContext

    class Views(MultiViewContext):
        def setupViews(self):
            for view in self.startViews(arrangement=arrangement, chrome=False).views:
                if unlayered and not view.windowView:
                    view.style = dataclasses.replace(view.style, layers=False)
                if wireframe and not view.windowView:
                    view.style = dataclasses.replace(view.style, wireframe=True)

    return Views


def views_of_a_lit_scene():
    return [sun(), basenodes.Transform(translation=(-1.2, 0, 0), children=[lit(basenodes.Box(size=(1.6, 1.6, 1.6)))]),
            basenodes.Transform(translation=(1.2, 0.4, 0), children=[lit(basenodes.Sphere(radius=0.9), (0.2, 0.6, 0.9))]),
            basenodes.Viewpoint(position=(0, 0, 8), fieldOfView=0.9)]


def views_of_a_screen_group():
    return layers_document(b"<Viewpoint position='0 0 10'/><ScreenGroup>" + glowing_layer_shape(
        LAYER_BLUE, b"<Rectangle2D size='6 6'/>") + b"</ScreenGroup>")


def views_with_a_hud_layer():
    hud = glowing_layer_shape(LAYER_BLUE, b"<Rectangle2D size='20 10'/>")
    return layers_document(
        b"<LayerSet order='0 1'><LayoutLayer><Layout containerField='layout' size='20 10' sizeUnits='\"PIXEL\"' "
        b"align='\"LEFT\" \"BOTTOM\"' scaleMode='\"PIXEL\"'/>" + hud + b"</LayoutLayer></LayerSet>" + NEAR_RED)


def views_of_glass_and_a_veil():
    """A blended sphere in front of a box that is behind it along the z axis."""
    return [sun(), basenodes.Viewpoint(position=(0, 0, 8), fieldOfView=0.9),
            basenodes.Transform(translation=(0, 0, -2), children=[lit(basenodes.Box(size=(3.0, 3.0, 1.0)), (0.1, 0.6, 0.2))]),
            lit(basenodes.Sphere(radius=1.2), (0.9, 0.1, 0.1), transparency=0.5)]


def views_of_a_shadow():
    floor = basenodes.Transform(translation=(0, -1.5, 0), children=[lit(basenodes.Box(size=(9, 0.2, 9)), (0.7, 0.7, 0.7))])
    return [basenodes.DirectionalLight(direction=(0, -1, 0), intensity=1.5, shadowMapResolution=256), floor,
            basenodes.Transform(translation=(0, 0, 0), children=[lit(basenodes.Sphere(radius=0.9), (0.8, 0.3, 0.2))]),
            basenodes.Viewpoint(position=(0, 3, 7), orientation=(1, 0, 0, -0.4), fieldOfView=1.0)]


#: A blended sphere over a box in each view.  Desktop GL draws the sphere black in a window of several views, which the parity scenes leave out.
BLENDED_VIEW_SCENE = views_of_glass_and_a_veil

VIEW_SCENES = {
    'quad views in wireframe': views_of_a_lit_scene,
    'quad views of a lit scene': views_of_a_lit_scene,
    'quad views of a screen group': views_of_a_screen_group,
    'quad views of a hud layer': views_with_a_hud_layer,
    'quad views without layers': views_with_a_hud_layer,
    'quad views of a shadow': views_of_a_shadow,
}
CONTEXTS = {
    'quad views in wireframe': lambda: quad_views_context(wireframe=True),
    'quad views of a lit scene': quad_views_context,
    'quad views of a screen group': quad_views_context,
    'quad views of a hud layer': quad_views_context,
    'quad views without layers': lambda: quad_views_context(unlayered=True),
    'quad views of a shadow': quad_views_context,
}
SIZES = {name: (128, 128) for name in VIEW_SCENES}
WIRE_SCENES['quad views in wireframe'] = views_of_a_lit_scene
SCENES.update(VIEW_SCENES)
