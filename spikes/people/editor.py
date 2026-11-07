"""A people editor spike: sliders on the left, the shaped body in a 3D view.

    python editor.py                        # the sliders at their defaults
    python editor.py --set gender=1,age=0.8 # start from some values

The window is an ordinary OpenGLContext context. The sliders are a
non-modal overlay panel built from ``PersonControls``' fields by
``OpenGLContext.ui.generate.page_for``; the body is a ``PBRMesh`` whose
vertices ``bodyshape.Shaper`` rewrites when a slider has moved.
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

from bodyshape import Macros, Shaper, normals_of
from controls import PAGES, PersonControls

HERE = Path(__file__).resolve().parent
#: The skin textures are in the MakeHuman system-assets pack.
PACK = HERE.parents[2] / 'blender-asset-packs' / 'makehuman_system_assets_cc0.zip'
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
    """The sliders and the figure they shape."""

    initialPosition = (-0.5, 0.9, 2.5)
    #: Camera distance as a multiple of the one that frames the figure; the wheel changes it.
    zoom = 1.0
    #: The camera's offset from the figure's middle for a figure 1.7 m tall, in metres. The
    #: sideways shift puts the figure in the middle of the window the sidebar leaves free.
    FRAMING = np.array([-0.5, 0.0, 2.5])
    start: dict[str, float] = {}
    data: Optional[Path] = None

    def OnInit(self) -> None:
        self.shaper = Shaper(self.data)
        self.controls = PersonControls()
        for name, value in self.start.items():
            setattr(self.controls, name, value)
        self.skins = SkinLibrary(PACK, self._swimwear_mask())
        # Reading a target costs about 40 ms; a drag that meets a new one stutters. All 348
        # macro targets take about two seconds on a thread of their own, and the 18 skins a few more.
        self.preloaded = threading.Event()
        threading.Thread(target=self._preload, daemon=True).start()
        self.shown: Optional[tuple] = None
        self.skin_folder = ''
        self.last_update_ms = 0.0
        self.turned = 0.0
        self.figure_height = 1.7
        self.grabbed: Optional[tuple[float, float]] = None
        self.last_idle = time.time()

        self.material = PhysicalMaterial(baseColor=(0.85, 0.7, 0.62), roughness=0.62, metallic=0.0)
        self.body = self._mesh('body', self.material)
        # The skin texture carries the eyeball in the patch the helper eyes map to.
        self.eyes = [self._mesh('helper-l-eye', self.material),
                     self._mesh('helper-r-eye', self.material)]
        self.figure = Transform(children=[
            Shape(geometry=self.body, appearance=self.body.appearance),
            *[Shape(geometry=eye, appearance=eye.appearance) for eye in self.eyes]])
        self.sg = sceneGraph(children=[
            Background(skyColor=[(0.20, 0.22, 0.26)]),
            DirectionalLight(direction=(-0.4, -0.5, -0.8), intensity=3.0),
            DirectionalLight(direction=(0.7, -0.2, -0.3), intensity=1.0, color=(0.7, 0.8, 1.0)),
            self.figure])

        self.pages: dict[str, generate.Grid] = {
            name: generate.page_for(self.controls, include=fields)
            for name, fields in PAGES.items()}
        self.page_name = 'Basics'
        self.status = Label(text='')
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

    # -- the figure ---------------------------------------------------------
    def _swimwear_mask(self) -> Image.Image:
        """Shorts and a chest band as a texture mask, from the base mesh's neutral pose.

        Vertex identity is anatomical, so the same triangles stay under the cloth as the body
        is reshaped. This stands in for the garment system the spike leaves out.
        """
        mesh = self.shaper.base.groups['body']
        base = self.shaper.base.positions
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

    def _mesh(self, group: str, material: PhysicalMaterial) -> PBRMesh:
        mesh = self.shaper.base.groups[group]
        positions = np.zeros((len(mesh.source), 3), np.float32)
        # An OBJ puts texture coordinate (0, 0) at an image's lower left and
        # ImageDataTexture at its upper left.
        texcoords = mesh.texcoords * np.array([1.0, -1.0], np.float32) + np.array([0.0, 1.0], np.float32)
        return PBRMesh(positions=positions, normals=positions.copy(), texcoords=texcoords,
                       indices=mesh.triangles, unique=True,
                       appearance=Appearance(material=material))

    def _preload(self) -> None:
        self.shaper.preload()
        self.skins.preload()
        self.preloaded.set()
        self.shown = None

    def _apply(self) -> None:
        """Reshape the figure to the sliders if they have moved."""
        signature = self.controls.signature()
        if signature == self.shown:
            return
        started = time.perf_counter()
        macros = self.controls.macros()
        positions = self.shaper.shape(macros, self.controls.details())
        for mesh, group in [(self.body, 'body'), (self.eyes[0], 'helper-l-eye'),
                            (self.eyes[1], 'helper-r-eye')]:
            parts = self.shaper.base.groups[group]
            normals = normals_of(positions, parts.base_triangles)
            mesh.set_vertices(positions[parts.source], normals[parts.source])
        folder = self.skins.choose(macros)
        if folder != self.skin_folder:
            self.skin_folder = folder
            picture = self.skins.image(folder)
            if picture is not None:
                self.material.baseTexture = ImageDataTexture(image=picture)
        self.shown = signature
        self.last_update_ms = (time.perf_counter() - started) * 1000.0
        height = float(positions[self.shaper.base.groups['body'].source][:, 1].max())
        if abs(height - self.figure_height) > 0.005:
            self.figure_height = height
            self._place_camera()
        self.status.text = 'Height %.2f m   update %.1f ms   skin %s%s' % (
            height, self.last_update_ms, folder.split('/')[-1],
            '' if self.preloaded.is_set() else '   (loading targets)')
        self.triggerRedraw(1)

    # -- the panel ------------------------------------------------------------
    def _show_page(self, panel: Panel, widget: Any) -> None:
        self.page_name = str(widget.action).split(':', 1)[1]
        self._rebuild_sidebar()

    def _rebuild_sidebar(self) -> None:
        reset = Button(text='Reset', action='reset')
        self.sidebar.commands['reset'] = self._reset
        turn = generate.page_for(self.controls, include=['turntable'])
        self.sidebar.children = [
            *self.tabs, Separator(), self.pages[self.page_name], Separator(),
            turn, reset, self.status]
        self.overlays.invalidate()

    def _reset(self, panel: Panel, widget: Any) -> None:
        self.controls.reset()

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
        self.figure.rotation = (0.0, 1.0, 0.0, float(np.radians(self.turned)))
        self.triggerRedraw(1)

    def _place_camera(self) -> None:
        """Put the camera where a figure of this height fits the window, at the zoom the wheel set."""
        middle = np.array([0.0, self.figure_height / 2.0, 0.0])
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
        self._apply()
        if self.controls.turntable:
            self.turned = (self.turned + step * 360.0 / TURN_SECONDS) % 360.0
            self._turn()
        return True


def parse_values(text: str) -> dict[str, float]:
    values: dict[str, float] = {}
    for item in filter(None, text.split(',')):
        name, _, number = item.partition('=')
        values[name.strip()] = float(number)
    return values


def main(argv: Optional[list[str]] = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--set', default='', help='name=value,... start values')
    parser.add_argument('--data', type=Path, help='the MPFB data directory')
    parser.add_argument('--zoom', type=float, default=1.0, help='camera distance factor')
    options = parser.parse_args(argv)
    PeopleEditor.start = parse_values(options.set)
    PeopleEditor.data = options.data
    PeopleEditor.zoom = options.zoom
    PeopleEditor.ContextMainLoop(size=(1280, 800), title="People editor spike")


if __name__ == '__main__':
    main()
