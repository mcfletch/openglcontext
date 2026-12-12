"""Cars from glTF files: :class:`CarModels` makes the showcase's :class:`~OpenGLContext.bin.showcase.assets.kit.Asset` of a car from a modelled ``.glb``.

A directory holds one file for each model, ``<model>/<model>.glb`` or ``<model>.glb``.  A file carries its parts as nodes named
``<prefix>.wheel.front.left`` and the other three wheels, ``<prefix>.door.left`` and so on, its paint as the material ``<prefix>.paint`` and each
lamp as a material ``<prefix>.light.<name>`` that loads dark; its coarser levels are ``MSFT_lod`` chains, which the loader makes
``ScreenCoverageLOD`` nodes.  The origin is on the ground at the middle of the body, the nose toward -Z, in metres.

The scene's car kinds (``'sedan'``, ``'suv'``, ``'pickup'``, ``'lowrider'``) each map to the models of :data:`BODIES` that stand in for them; the
kinds without one (``'police'``) are left to the procedural cars.  A model painted a colour is loaded once for it, and every car of that model and
colour shares the loaded nodes.  No GL.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Optional

import numpy as np

from OpenGLContext.bin.showcase.assets import kit, materials

__all__ = ['BODIES', 'LAMPS', 'CarModels', 'car_of', 'prefix_of']

log = logging.getLogger(__name__)

#: The models each scene kind is drawn as, in the order a car's seed chooses among them.
BODIES: dict[str, tuple[str, ...]] = {
    'sedan': ('coupe50', 'wagon79'),
    'suv': ('wagon79', 'fullvan75'),
    'pickup': ('cargovan75', 'fullvan75'),
    'lowrider': ('coupe50',),
}

#: The lamps that glow when a car's lights are on, by the first word of the lamp's name: the linear emissive colour and strength.
LAMPS: dict[str, tuple[tuple[float, float, float], float]] = {'headlamp': ((1.0, 0.93, 0.8), 6.0), 'tail': ((1.0, 0.03, 0.02), 1.5)}

_WHEELS = ('wheel.front.left', 'wheel.front.right', 'wheel.rear.left', 'wheel.rear.right')
#: The model files' node prefixes where the prefix is not the model's name.
_PREFIXES = {'wagon79': 'estate', 'cargovan75': 'van'}


def prefix_of(model: str) -> str:
    """The prefix a model's nodes and materials carry: ``'estate'`` for ``'wagon79'``, the name without its year digits otherwise."""
    return _PREFIXES.get(model, model.rstrip('0123456789'))


class CarModels:
    """The car files under ``directory``, and the assets made from them."""

    def __init__(self, directory: str | Path) -> None:
        self.directory = Path(directory)
        self._loaded: dict[tuple[str, str, bool], Any] = {}
        #: The assets :meth:`car` has made, which a scene keeps out of what it merges into static meshes: a merge would fold the levels of detail into one.
        self.made: list[kit.Asset] = []
        #: The models whose file is in the directory, by name.
        self.paths = {name: path for name in sorted({m for models in BODIES.values() for m in models}) if (path := self._find(name)) is not None}
        if not self.paths:
            raise FileNotFoundError('no car model found in %s; expected <model>/<model>.glb for one of %s' % (
                self.directory, ', '.join(sorted({m for models in BODIES.values() for m in models}))))

    def _find(self, name: str) -> Optional[Path]:
        for path in (self.directory / name / ('%s.glb' % name), self.directory / ('%s.glb' % name)):
            if path.is_file():
                return path
        return None

    def model_for(self, kind: str, seed: int = 0) -> Optional[str]:
        """The model that stands in for a car of ``kind`` and ``seed``, from the files present; None where the kind has none."""
        present = [name for name in BODIES.get(kind, ()) if name in self.paths]
        return present[int(seed) % len(present)] if present else None

    def car(self, kind: str, *, paint: str = '#808080', seed: int = 0, lights_on: bool = True) -> Optional[kit.Asset]:
        """An asset of the model for ``kind``, painted ``paint`` (``'#rrggbb'``), with its headlamps and tail lamps lit if ``lights_on``; None where no model stands in for ``kind``."""
        model = self.model_for(kind, seed)
        if model is None:
            return None
        scene = self._scene(model, paint, lights_on)
        asset = kit.Asset()
        asset.children = [scene.group]
        prefix = prefix_of(model)
        for part in _WHEELS:
            node = scene.getDEF('%s_%s' % (prefix, part.replace('.', '_')))
            if node is not None:
                asset.named[part] = node
                asset.wheels.append(node)
        asset.bounds = (np.asarray(scene.minimum, 'd'), np.asarray(scene.maximum, 'd'))
        asset.material_names = frozenset(scene.materials)
        self.made.append(asset)
        return asset

    def _scene(self, model: str, paint: str, lights_on: bool) -> Any:
        key = (model, paint, lights_on)
        scene = self._loaded.get(key)
        if scene is None:
            from OpenGLContext.loaders.gltf.loader import load_gltf  # noqa: PLC0415 only a scene that uses models loads a file

            scene = self._loaded[key] = load_gltf(str(self.paths[model]))
            self._finish(scene, prefix_of(model), paint, lights_on)
            log.info('car model %s loaded from %s', model, self.paths[model])
        return scene

    @staticmethod
    def _finish(scene: Any, prefix: str, paint: str, lights_on: bool) -> None:
        """Paint the body and set the lamps on a freshly loaded ``scene``."""
        colour = materials.hex_colour(paint)
        for name, material in scene.materials.items():
            if name == '%s.paint' % prefix:
                material.baseColor = colour
            elif name.startswith('%s.light.' % prefix) and lights_on:
                lamp = name[len(prefix) + len('.light.'):].split('.')[0]
                glow = LAMPS.get(lamp)
                if glow is not None:
                    material.emissiveColor, material.emissiveStrength = glow


def car_of(models: Optional[CarModels], kind: str, **kwargs: Any) -> kit.Asset:
    """The car ``kind`` of ``models`` where it has a model that stands in for it, else the procedural car :func:`~OpenGLContext.bin.showcase.assets.cars.car`.

    ``kwargs`` are those of the procedural ``car``; a car with an ``underglow`` is always the procedural one, since the modelled cars have none.
    """
    from OpenGLContext.bin.showcase.assets import cars  # noqa: PLC0415 the procedural cars are the fallback

    if models is not None and not kwargs.get('underglow'):
        asset = models.car(kind, paint=kwargs.get('paint', '#808080'), seed=kwargs.get('seed', 0), lights_on=kwargs.get('lights_on', True))
        if asset is not None:
            return asset
    return cars.car(kind, **kwargs)
