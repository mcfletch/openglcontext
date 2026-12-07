"""Signs: a lattice mast, a tyre sign, a price sign and neon lettering."""
from __future__ import annotations

from OpenGLContext.bin.showcase.assets._blocky import blocky
from OpenGLContext.bin.showcase.assets import kit

__all__ = ['lattice_mast', 'neon_sign', 'price_sign', 'tyre_sign']


def lattice_mast(height: float = 12.0) -> kit.Asset:
    """A steel lattice mast ``height`` metres tall."""
    return blocky(('mast', round(height, 2)), (0.8, height, 0.8), 'steel.galvanized')


def tyre_sign() -> kit.Asset:
    """A giant tyre sign."""
    return blocky('tyre_sign', (3.5, 3.5, 0.6), 'rubber')


def price_sign() -> kit.Asset:
    """A lit price sign."""
    return blocky('price_sign', (2.4, 1.6, 0.3), 'neon:#ff3040')


def neon_sign(text: str = 'GAS') -> kit.Asset:
    """Neon lettering reading ``text``."""
    return blocky(('neon', text), (0.6 * len(text), 0.8, 0.1), 'neon:#ff2030')
