"""A people editor spike: sliders on the left, a dressed, animated figure in a 3D view.

    python editor.py                        # the sliders at their defaults
    python editor.py --set gender=1,age=0.8 # start from some values
    python editor.py --set outfit=male_casualsuit01,clip=Walk_Loop

The window is an ordinary OpenGLContext context. The sliders are a non-modal
overlay panel built from ``PersonControls``' fields by
``OpenGLContext.ui.generate.page_for``. ``figure.Figure`` holds the body, the
clothes and the pose as arrays; this module copies them into ``PBRMesh``
vertices each frame.
"""

from __future__ import annotations

import argparse
import threading
import time
import zipfile
from pathlib import Path
from typing import Any, Optional

import numpy as np
from PIL import Image, ImageDraw

from OpenGLContext import atomicfiles, userpaths
from OpenGLContext.context import Context
from OpenGLContext.scenegraph.basenodes import (
    Appearance, Background, DirectionalLight, Shape, Transform, sceneGraph,
)
from OpenGLContext.scenegraph.imagedata import ImageDataTexture
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.ui import generate
from OpenGLContext.ui.geometry import Rect
from OpenGLContext.ui.panel import Panel
from OpenGLContext.ui.widgets import Button, Label, Separator

from bodyshape import Macros, Shaper
from clothing import SLOTS, AssetPack, default_pack
from controls import PAGES, PersonControls
from export import export_glb
from figure import Figure, Part
from motion import load_or_retarget
from rigging import Rig

#: The skin textures are in the MakeHuman system-assets pack.
PACK = default_pack()
SKIN_SIZE = 1024
#: Seconds for one turn of the turntable.
TURN_SECONDS = 14.0


class SkinLibrary:
    """Skin textures from the pack, chosen by the sliders and cached."""

    def __init__(self, pack: Path, swimwear: Optional[Image.Image] = None) -> None:
        self.pack = pack if pack.exists() else None
        self.images: dict[str, Image.Image] = {}
        #: A mask, white where the skin picture is painted over with cloth.
        self.swimwear = swimwear

    def choose(self, macros: Macros) -> str:
        """The pack's skin for these sliders: age band, dominant ancestry, nearest gender."""
        band = 'young' if macros.age < 0.62 else 'middleage' if macros.age < 0.85 else 'old'
        ancestry = macros.ancestry()
        race = max(('caucasian', 'african', 'asian'), key=lambda name: ancestry[name])
        sex = 'male' if macros.gender >= 0.5 else 'female'
        return 'skins/%s_%s_%s' % (band, race, sex)

    def preload(self) -> None:
        """Read every skin the sliders can choose, so that crossing an age band does not stall."""
        for band in ('young', 'middleage', 'old'):
            for race in ('caucasian', 'african', 'asian'):
                for sex in ('female', 'male'):
                    self.image('skins/%s_%s_%s' % (band, race, sex))

    def image(self, folder: str) -> Optional[Image.Image]:
        if self.pack is None:
            return None
        if folder not in self.images:
            with zipfile.ZipFile(self.pack) as archive:
                names = [name for name in archive.namelist()
                         if name.startswith(folder + '/') and name.endswith('.png')]
                if not names:
                    return None
                with archive.open(names[0]) as stream:
                    picture = Image.open(stream).convert('RGB')
                    picture.load()
            picture = picture.resize((SKIN_SIZE, SKIN_SIZE), Image.LANCZOS)
            if self.swimwear is not None:
                picture = Image.composite(Image.new('RGB', picture.size, (30, 30, 36)),
                                          picture, self.swimwear)
            self.images[folder] = picture
        return self.images[folder]


def swimwear_mask(shaper: Shaper) -> Image.Image:
    """Shorts and a chest band as a texture mask, from the base mesh's neutral pose.

    Vertex identity is anatomical, so the same triangles stay under the cloth as the body
    is reshaped. This stands in for underwear where no outfit is worn.
    """
    mesh = shaper.base.groups['body']
    base = shaper.base.positions
    low = base[mesh.source, 1].min()
    height = base[mesh.source, 1].max() - low
    fraction = (base[:, 1] - low) / height
    wide = np.abs(base[:, 0]) < 0.12 * height
    inside = (((fraction > 0.40) & (fraction < 0.535))
              | ((fraction > 0.69) & (fraction < 0.76) & wide))
    mask = Image.new('L', (SKIN_SIZE, SKIN_SIZE), 0)
    draw = ImageDraw.Draw(mask)
    for corners, texcoords in zip(mesh.base_triangles, mesh.texcoords[mesh.triangles]):
        if inside[corners].all():
            draw.polygon([(float(u) * SKIN_SIZE, (1.0 - float(v)) * SKIN_SIZE)
                          for u, v in texcoords], fill=255)
    return mask


def skin_for(figure: Figure, values: dict[str, Any]) -> Optional[Image.Image]:
    """The skin picture for slider ``values``, with the swimwear painted in, without opening a window."""
    library = SkinLibrary(PACK, swimwear_mask(figure.shaper))
    macros = Macros(**{name: float(values[name]) for name in Macros.names() if name in values})
    return library.image(library.choose(macros))


class Sidebar(Panel):
    """The sliders, docked down the left of the window."""

    PROTO = 'PeopleSidebar'
    #: Reference-pixel width of the column.
    columnWidth = 440

    def __init__(self, **named: Any) -> None:
        named.setdefault('modal', False)
        named.setdefault('closeOnEscape', False)
        super().__init__(**named)

    def layout(self, viewport: tuple[int, int], metrics: Any) -> None:
        self.link()
        view_width, view_height = int(viewport[0]), int(viewport[1])
        self.scaleSkin(metrics)
        self._title_height = metrics.line_height if self.title else 0
        width = min(view_width // 2, metrics.pixels(self.columnWidth))
        self.rect = Rect(0, 0, width, view_height)
        self.arrange_content(metrics)

    def arrange_content(self, metrics: Any) -> None:
        content = self.contentRect()
        cursor = content.top
        spacing = int(self.activeSkin().rowSpacing)
        for child in self.layoutChildren():
            height = int(child.natural_size(metrics, content.width)[1])
            child.parent = self
            child.arrange(Rect(content.x, cursor - height, content.width, height), metrics)
            cursor -= height + spacing


class PeopleEditor(Context):
    """The sliders and the figure they shape, dress and animate."""

    initialPosition = (-0.5, 0.9, 2.5)
    #: Camera distance as a multiple of the one that frames the figure; the wheel changes it.
    zoom = 1.0
    #: How far up the figure the camera looks, as a fraction of its height.
    focus = 0.5
    #: The camera's offset from the figure's middle for a figure 1.7 m tall, in metres. The
    #: sideways shift puts the figure in the middle of the window the sidebar leaves free.
    FRAMING = np.array([-0.5, 0.0, 2.5])
    start: dict[str, Any] = {}
    start_page = 'Basics'
    data: Optional[Path] = None

    def OnInit(self) -> None:
        self.shaper = Shaper(self.data)
        self.controls = PersonControls()
        for name, value in self.start.items():
            setattr(self.controls, name, value)
        self.skins = SkinLibrary(PACK, swimwear_mask(self.shaper))
        # Reading a target costs about 40 ms; a drag that meets a new one stutters. All 348
        # macro targets take about two seconds on a thread of their own, and the 18 skins a few more.
        self.preloaded = threading.Event()
        threading.Thread(target=self._preload, daemon=True).start()

        rig = Rig.load(self.shaper.data)
        rest = rig.rest_translations(rig.heads(self.shaper.shape(Macros())))
        cache = Path(userpaths.cachedirectory()) / 'opengl-people-spike' / 'clips.pickle'
        clips = load_or_retarget(rig, rest, cache)
        self.figure = Figure(self.shaper, rig, clips, AssetPack(PACK))

        self.shown: Optional[tuple] = None
        self.worn: Optional[dict[str, str]] = None
        self.skin_folder = ''
        self.turned = 0.0
        self.grabbed: Optional[tuple[float, float]] = None
        self.figure_height = 1.7
        self.clock = 0.0
        self.last_idle = time.time()
        self.pose_ms = 0.0
        self.update_ms = 0.0
        self.meshes: dict[str, PBRMesh] = {}

        self.material = PhysicalMaterial(baseColor=(0.85, 0.7, 0.62), roughness=0.62, metallic=0.0)
        self.node = Transform(children=[])
        self.sg = sceneGraph(children=[
            Background(skyColor=[(0.20, 0.22, 0.26)]),
            DirectionalLight(direction=(-0.4, -0.5, -0.8), intensity=3.0),
            DirectionalLight(direction=(0.7, -0.2, -0.3), intensity=1.0, color=(0.7, 0.8, 1.0)),
            self.node])

        self.pages: dict[str, generate.Grid] = {
            name: generate.page_for(self.controls, include=fields)
            for name, fields in PAGES.items()}
        self._offer_clips()
        self.page_name = self.start_page
        self.status = Label(text='')
        self.skin_label = Label(text='')
        self.tabs = [Button(text=name, action='page:' + name) for name in PAGES]
        self.sidebar = Sidebar(title='Person')
        for name in PAGES:
            self.sidebar.commands['page:' + name] = self._show_page
        self._rebuild_sidebar()
        self.overlays.push(self.sidebar)
        self._apply()
        # Bound methods: handlers are held weakly, so a lambda would be collected at once.
        self.addEventHandler('mousebutton', button=0, state=1, function=self.OnGrab)
        self.addEventHandler('mousebutton', button=0, state=0, function=self.OnLetGo)
        self.addEventHandler('mousemove', buttons=(0,), function=self.OnDrag)
        self.addEventHandler('mousebutton', button=4, state=1, function=self.OnZoomIn)
        self.addEventHandler('mousebutton', button=3, state=1, function=self.OnZoomOut)

    def _offer_clips(self) -> None:
        """Give the clip selector the library's clip names."""
        names = ['rest'] + self.figure.clips.names()
        for widget in self.pages['Animation'].children:
            if getattr(widget, 'fieldName', '') == 'clip':
                widget.options = names

    # -- the figure ---------------------------------------------------------
    def _preload(self) -> None:
        self.shaper.preload()
        self.skins.preload()
        for slot, (_, names) in SLOTS.items():
            for name in names:
                self.figure.garment(slot, name)
        self.preloaded.set()
        self.shown = None

    def _mesh_for(self, part: Part) -> Shape:
        """A shape drawing one part, wearing the skin or the garment's own picture."""
        garment = part.garment
        if garment is None:
            appearance = Appearance(material=self.material)
        else:
            material = PhysicalMaterial(baseColor=(1.0, 1.0, 1.0), metallic=0.0,
                                        roughness=max(0.35, 1.0 - garment.shininess))
            if garment.texture is not None:
                picture = garment.texture if garment.transparent else garment.texture.convert('RGB')
                material.baseTexture = ImageDataTexture(image=picture)
            appearance = Appearance(material=material)
            if garment.transparent:
                appearance.alphaMode = 'MASK'
                appearance.alphaCutoff = 0.5
            else:
                appearance.alphaMode = 'OPAQUE'
        # An OBJ puts texture coordinate (0, 0) at an image's lower left and
        # ImageDataTexture at its upper left.
        texcoords = (part.mesh.texcoords * np.array([1.0, -1.0], np.float32)
                     + np.array([0.0, 1.0], np.float32))
        zeros = np.zeros((len(part.mesh.source), 3), np.float32)
        mesh = PBRMesh(positions=zeros, normals=zeros.copy(), texcoords=texcoords,
                       indices=part.triangles, unique=True, appearance=appearance,
                       solid=garment is None or not garment.transparent)
        self.meshes[part.name] = mesh
        return Shape(geometry=mesh, appearance=appearance)

    def _apply(self) -> None:
        """Bring the figure up to date with the sliders: its clothes, its shape, its skin."""
        started = time.perf_counter()
        looks = self.controls.looks()
        rebuilt = False
        if looks != self.worn:
            self.figure.dress(looks)
            self.meshes = {}
            self.node.children = [self._mesh_for(part) for part in self.figure.parts]
            self.worn = looks
            self.shown = None
            rebuilt = True
        signature = self.controls.signature()
        if signature == self.shown and not rebuilt:
            return
        macros = self.controls.macros()
        self.figure.reshape(macros, self.controls.details())
        folder = self.skins.choose(macros)
        if folder != self.skin_folder:
            self.skin_folder = folder
            picture = self.skins.image(folder)
            if picture is not None:
                self.material.baseTexture = ImageDataTexture(image=picture)
        self.shown = signature
        height = self.figure.height
        if abs(height - self.figure_height) > 0.005:
            self.figure_height = height
            self._place_camera()
        self.update_ms = (time.perf_counter() - started) * 1000.0
        self._pose()

    def _pose(self) -> None:
        """Skin every part for the clip and time in force and copy the result into the meshes."""
        started = time.perf_counter()
        clip = str(self.controls.clip)
        for part, positions, normals in self.figure.posed(clip, self.clock):
            mesh = self.meshes.get(part.name)
            if mesh is not None:
                mesh.set_vertices(positions, normals)
        self.pose_ms = (time.perf_counter() - started) * 1000.0
        self.status.text = 'Height %.2f m   shape %.0f ms   pose %.1f ms' % (
            self.figure.height, self.update_ms, self.pose_ms)
        self.skin_label.text = '%s%s' % (
            self.skin_folder.split('/')[-1], '' if self.preloaded.is_set() else '   (loading)')
        self.triggerRedraw(1)

    # -- the panel ------------------------------------------------------------
    def _show_page(self, panel: Panel, widget: Any) -> None:
        self.page_name = str(widget.action).split(':', 1)[1]
        self._rebuild_sidebar()

    def _rebuild_sidebar(self) -> None:
        reset = Button(text='Reset', action='reset')
        export = Button(text='Export .glb', action='export')
        self.sidebar.commands['reset'] = self._reset
        self.sidebar.commands['export'] = self._export
        turn = generate.page_for(self.controls, include=['turntable'])
        tabs = generate.Grid(children=self.tabs, columns=3, spacing=2.0, columnSpacing=4.0,
                             columnFlex=[1.0, 1.0, 1.0])
        self.sidebar.children = [
            tabs, Separator(), self.pages[self.page_name], Separator(),
            turn, reset, export, self.status, self.skin_label]
        self.overlays.invalidate()

    def _reset(self, panel: Panel, widget: Any) -> None:
        self.controls.reset()

    def _export(self, panel: Panel, widget: Any) -> None:
        """Write the figure as it stands to person.glb in the working directory."""
        started = time.perf_counter()
        path = Path('person.glb').resolve()
        skin = self.skins.image(self.skin_folder)
        atomicfiles.write_bytes(str(path), export_glb(self.figure, skin))
        self.skin_label.text = 'wrote %s (%.1f s)' % (path.name, time.perf_counter() - started)
        self.triggerRedraw(1)

    # -- the pointer ----------------------------------------------------------
    #: Degrees of turn for a pixel of drag, and the share of the distance a wheel notch moves.
    DRAG_DEGREES = 0.4
    ZOOM_STEP = 0.9

    def OnGrab(self, event: Any) -> None:
        self.grabbed = tuple(event.getPickPoint())

    def OnLetGo(self, event: Any) -> None:
        self.grabbed = None

    def OnDrag(self, event: Any) -> None:
        if self.grabbed is None:
            return
        x, y = event.getPickPoint()
        self.turned = (self.turned + (x - self.grabbed[0]) * self.DRAG_DEGREES) % 360.0
        self.grabbed = (x, y)
        self._turn()

    def _turn(self) -> None:
        self.node.rotation = (0.0, 1.0, 0.0, float(np.radians(self.turned)))
        self.triggerRedraw(1)

    def _place_camera(self) -> None:
        """Put the camera where a figure of this height fits the window, at the zoom the wheel set."""
        middle = np.array([0.0, self.figure_height * self.focus, 0.0])
        self.platform.setPosition(tuple(middle + self.FRAMING * (self.figure_height / 1.7) * self.zoom))
        self.triggerRedraw(1)

    def _dolly(self, factor: float) -> None:
        self.zoom = min(4.0, max(0.2, self.zoom * factor))
        self._place_camera()

    def OnZoomIn(self, event: Any) -> None:
        self._dolly(self.ZOOM_STEP)

    def OnZoomOut(self, event: Any) -> None:
        self._dolly(1.0 / self.ZOOM_STEP)

    # -- the loop ---------------------------------------------------------------
    def OnIdle(self, *arguments: Any) -> bool:
        now = time.time()
        step = now - self.last_idle
        self.last_idle = now
        before = self.shown
        self._apply()
        animating = self.controls.playing and str(self.controls.clip) != 'rest'
        if animating:
            self.clock += step * float(self.controls.speed)
            if self.shown == before:
                self._pose()
        if self.controls.turntable:
            self.turned = (self.turned + step * 360.0 / TURN_SECONDS) % 360.0
            self._turn()
        return True


def parse_values(text: str) -> dict[str, Any]:
    values: dict[str, Any] = {}
    for item in filter(None, text.split(',')):
        name, _, number = item.partition('=')
        try:
            values[name.strip()] = float(number)
        except ValueError:
            values[name.strip()] = number.strip()
    return values


def main(argv: Optional[list[str]] = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--set', default='', help='name=value,... start values')
    parser.add_argument('--data', type=Path, help='the MPFB data directory')
    parser.add_argument('--page', default='Basics', choices=list(PAGES), help='the tab to open on')
    parser.add_argument('--focus', type=float, default=0.5, help='height the camera looks at, 0 to 1')
    parser.add_argument('--zoom', type=float, default=1.0, help='camera distance factor')
    options = parser.parse_args(argv)
    PeopleEditor.start = parse_values(options.set)
    PeopleEditor.data = options.data
    PeopleEditor.zoom = options.zoom
    PeopleEditor.focus = options.focus
    PeopleEditor.start_page = options.page
    PeopleEditor.ContextMainLoop(size=(1280, 800), title="People editor spike")


if __name__ == '__main__':
    main()
