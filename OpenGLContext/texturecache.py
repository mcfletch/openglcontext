"""Cache of compiled textures for a context"""
import weakref
from collections.abc import Callable
from typing import Any, Optional

from OpenGLContext import atlas
class TextureCache( object ):
    """Cache ID: texture-object mapping

    XXX
        I think there should be one of these per-context,
        but as of yet, there's just the one instance. Will
        need to pass in the mode to the render functions to
        make per-context caches viable.
    """
    def __init__( self, atlasSize: Optional[int] = None ) -> None:
        self.textures: 'weakref.WeakValueDictionary[tuple[Any, bool, bool, bool, Any], Any]' = weakref.WeakValueDictionary()
        self.atlases = atlas.AtlasManager( max_size = atlasSize )
    def getTexture( self, pil: Any, textureClass: Callable[..., Any],
                    mode: Any = None, repeating: bool = False,
                    atlasable: bool = True, topFirst: bool = False ) -> Any:
        """Get a texture for the given pil image and textureClass

        repeating -- a texture that tiles cannot share an atlas page with its
            neighbours, so it gets one of its own
        atlasable -- whether an atlas page is acceptable at all.  A page is a
            sub-rectangle of a larger texture, so sampling it needs the
            texture-coordinate transform that places it, which the
            fixed-function pipeline carries on its texture matrix stack.  A
            shader has no such stack, so a caller drawing through one asks for
            a texture of its own.
        topFirst -- the image's top row is stored first, at t=0
            (:class:`OpenGLContext.texture.Texture`). An atlas page holds the
            bottom row first, so such a texture has one of its own.
        """
        current = None
        if hasattr( pil, 'info' ):
            ID = pil.info.get('url')
        else:
            ID = None
            # don't have a URL, can't cache...
        # A page of an atlas is the same whatever class was asked for; a texture of its own is of that class.
        own = topFirst or repeating or not atlasable
        keys: list[tuple[Any, bool, bool, bool, Any]] = [] if own else [(ID, repeating, atlasable, topFirst, None)]
        keys.append((ID, repeating, atlasable, topFirst, textureClass))
        if ID is not None:
            for key in keys:
                current = self.textures.get( key )
                if current:
                    return current
        if own:
            current = textureClass(pil, topFirst=True) if topFirst else textureClass(pil)
            key = keys[-1]
        else:
            try:
                current =  self.atlases.add( pil )
                key = keys[0]
            except atlas.AtlasError:
                current = textureClass(pil)
                key = keys[-1]
        if ID is not None and current is not None:
            self.textures[key] = current
        return current
