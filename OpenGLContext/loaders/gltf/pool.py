"""Materials shared between the glTF documents of one dataset.

A tileset is hundreds of documents that name the same few dozen materials. Loaded alone, each document builds an
:class:`~OpenGLContext.scenegraph.appearance.Appearance` of its own for the stone, the plaster and the roof tile, so no two neighbouring
shapes in a frame draw alike: the pass skips configuring a shape whose material is the previous shape's, binds the textures of a material
once for a run of shapes using it, and draws them in an order sorted by material, and each of those needs the materials to be the same
objects. A :class:`MaterialPool` handed to each :func:`~OpenGLContext.loaders.gltf.load_gltf` gives every document the pool's appearance
for a material it has already seen.

Two materials are one when their definitions agree (every factor, mode and extension, but not the name) and each texture they name is
the same image read the same way. A material tagged for a hook (:mod:`OpenGLContext.loaders.gltf.hooks`) is made into something of its
document's own, which may change it, and is never shared.
"""
from __future__ import annotations

import json
import threading
import weakref
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, Optional

from OpenGLContext.loaders.gltf import hooks
from OpenGLContext.loaders.gltf.textures import _texture_holder

if TYPE_CHECKING:
    import pygltflib

    from OpenGLContext.loaders.resolver import Resolver

__all__ = ['MaterialPool', 'TextureCache']


class TextureCache(dict):
    """A document's textures by index, and the pool its materials are shared through, if it has one."""

    def __init__(self, pool: Optional['MaterialPool'] = None) -> None:
        super().__init__()
        self.pool = pool


_POOLED: 'weakref.WeakSet[Any]' = weakref.WeakSet()


def is_pooled(material: Any) -> bool:
    """Whether ``material`` belongs to a :class:`MaterialPool`: other documents draw with it, so no one document's disposal deletes its textures."""
    try:
        return material in _POOLED
    except TypeError:
        return False


class MaterialPool:
    """The appearances a dataset's documents share, by what makes two materials draw alike. Safe to use from the threads that load tiles."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._found: dict[str, Any] = {}

    def __len__(self) -> int:
        with self._lock:
            return len(self._found)

    def shared(self, g: 'pygltflib.GLTF2', index: int, resolver: 'Resolver', textures: dict, build: Callable[[], Any]) -> Any:
        """The pool's appearance for material ``index`` of ``g``: one made with ``build`` the first time the pool meets it."""
        key = self._signature(g, index, resolver, textures)
        if key is None:
            return build()
        with self._lock:
            found = self._found.get(key)
        if found is None:
            made = build()
            with self._lock:
                found = self._found.setdefault(key, made)
                material = getattr(found, 'material', None)
                if material is not None:
                    _POOLED.add(material)
        return found

    @staticmethod
    def _signature(g: 'pygltflib.GLTF2', index: int, resolver: 'Resolver', textures: dict) -> Optional[str]:
        """A string that is the same for two materials that draw alike, or None for one that is not shared."""
        material = g.materials[index]
        description = material.to_dict()
        extras = description.get('extras')
        if hooks.EXTENSION in (description.get('extensions') or {}) or (isinstance(extras, dict) and hooks.EXTENSION in extras):
            return None
        description.pop('name', None)
        # a texture is named by the index it has in this document: the image it is, as read, is what two documents agree on
        held: list[Any] = []

        def expand(value: Any) -> Any:
            if isinstance(value, dict):
                if isinstance(value.get('index'), int) and 0 <= value['index'] < len(g.textures or []):
                    holder = _texture_holder(g, value['index'], resolver, textures)
                    held.append(holder)
                    rest = {k: expand(v) for k, v in value.items() if k != 'index'}
                    return {'texture': id(holder) if holder is not None else None, **rest}
                return {k: expand(v) for k, v in value.items()}
            if isinstance(value, list):
                return [expand(v) for v in value]
            return value

        # the holders are kept by the document's own cache and, once the appearance is in the pool, by the appearance, so an id names one
        return json.dumps(expand(description), sort_keys=True, default=str)
