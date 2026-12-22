"""The GGX specular terms of the lit pass in NumPy, with the integrals that check them.

``d_ggx``, ``v_smith_ggx_correlated`` and ``f_schlick`` are the functions of ``shaders/slang/_brdf_terms.slang`` written for
arrays.  ``alpha`` is the squared perceptual roughness, as it is in the shader.  The checks are the two properties the terms are
built to have: the distribution of microfacet normals integrates to 1 over the projected area of the surface, and the visibility
term is the height-correlated Smith masking-shadowing function divided by ``4 (n.l) (n.v)``.

Run it with ``python docs/guide/examples/lighting_brdf.py``.
"""
from __future__ import annotations

from typing import Any

import numpy as np

#: An ndarray or a NumPy scalar: the terms take either.
Array = Any


def d_ggx(n_dot_h: Array, alpha: float) -> Array:
    """The density of microfacet normals at the angle whose cosine is ``n_dot_h``, per unit of solid angle of the half vector."""
    a2 = alpha * alpha
    d = n_dot_h * n_dot_h * (a2 - 1.0) + 1.0
    return a2 / np.maximum(np.pi * d * d, 1e-7)


def v_smith_ggx_correlated(n_dot_v: Array, n_dot_l: Array, alpha: float) -> Array:
    """Smith's height-correlated masking-shadowing over ``4 (n.l) (n.v)``, the form the shader writes."""
    a2 = alpha * alpha
    ggx_v = n_dot_l * np.sqrt(n_dot_v * n_dot_v * (1.0 - a2) + a2)
    ggx_l = n_dot_v * np.sqrt(n_dot_l * n_dot_l * (1.0 - a2) + a2)
    return 0.5 / np.maximum(ggx_v + ggx_l, 1e-5)


def f_schlick(cos_theta: Array, f0: float, f90: float = 1.0) -> Array:
    """Schlick's Fresnel: ``f0`` at normal incidence, ``f90`` at grazing incidence."""
    return f0 + (f90 - f0) * np.clip(1.0 - cos_theta, 0.0, 1.0) ** 5


def smith_lambda(cosine: Array, alpha: float) -> Array:
    """Smith's ``Lambda`` for the GGX distribution: how much of a direction at ``cosine`` to the normal the surface hides from itself."""
    return 0.5 * (np.sqrt(1.0 + alpha * alpha * (1.0 / (cosine * cosine) - 1.0)) - 1.0)


def smith_visibility(n_dot_v: Array, n_dot_l: Array, alpha: float) -> Array:
    """The height-correlated masking-shadowing ``G2 = 1 / (1 + Lambda(v) + Lambda(l))`` over ``4 (n.l) (n.v)``."""
    g2 = 1.0 / (1.0 + smith_lambda(n_dot_v, alpha) + smith_lambda(n_dot_l, alpha))
    return g2 / (4.0 * n_dot_l * n_dot_v)


def cosine_grid(steps: int) -> tuple[Array, Array]:
    """Midpoints ``u`` of ``steps`` cells over ``cos(theta)`` in 0 to 1 and the width of each cell.

    The cells are ``u = 1 - w^3`` for ``w`` evenly spaced, which makes them narrow near ``u = 1`` where the distribution of a smooth
    surface has its peak.
    """
    w = (np.arange(steps) + 0.5) / steps
    return 1.0 - w ** 3, 3.0 * w ** 2 / steps


def projected_area(alpha: float, steps: int = 4000) -> float:
    """The integral of ``D(h) (n.h)`` over the hemisphere of half vectors, which is 1 for a distribution of microfacet normals.

    The integral is ``2 pi`` times the sum of ``D(u) u du`` over ``u = cos(theta)``.
    """
    u, width = cosine_grid(steps)
    return float(2.0 * np.pi * np.sum(d_ggx(u, alpha) * u * width))


def directional_albedo(n_dot_v: float, alpha: float, f0: float = 1.0, steps: int = 400) -> float:
    """The share of the light from every direction that a surface of ``f0`` reflects toward a viewer at ``n_dot_v``.

    The integral is ``D V F (n.l)`` over the light directions, taken over the half vector, where ``d(omega_l) = 4 (v.h) d(omega_h)``.
    A value under 1 for ``f0`` of 1 is the energy the single-scattering lobe loses to the light that bounces between microfacets.
    """
    sin_v = np.sqrt(1.0 - n_dot_v * n_dot_v)
    v = np.array([sin_v, 0.0, n_dot_v])
    cos_h, width = cosine_grid(steps)
    phi = (np.arange(2 * steps) + 0.5) / steps * np.pi
    c, p = np.meshgrid(cos_h, phi, indexing='ij')
    s = np.sqrt(1.0 - c * c)
    h = np.stack([s * np.cos(p), s * np.sin(p), c], axis=-1)
    v_dot_h = h @ v
    l = 2.0 * v_dot_h[..., None] * h - v
    n_dot_l = l[..., 2]
    valid = (n_dot_l > 0.0) & (v_dot_h > 0.0)
    safe_l = np.where(valid, n_dot_l, 1.0)
    integrand = d_ggx(c, alpha) * v_smith_ggx_correlated(n_dot_v, safe_l, alpha) * f_schlick(v_dot_h, f0) * safe_l * 4.0 * v_dot_h
    integrand = np.where(valid, integrand, 0.0)
    # d(omega_h) = d(cos h) d(phi), and phi runs over 2 pi in 2 * steps midpoints of width pi / steps
    return float((integrand * width[:, None]).sum() * (np.pi / steps))


def main() -> None:
    print('integral of D (n.h) over the hemisphere')
    for roughness in (0.2, 0.5, 1.0):
        print('  roughness %.1f  alpha %.2f  %.4f' % (roughness, roughness ** 2, projected_area(roughness ** 2)))
    cosines = np.linspace(0.05, 1.0, 20)
    gap = max(float(np.abs(v_smith_ggx_correlated(cv, cl, 0.25) - smith_visibility(cv, cl, 0.25)).max()) for cv in cosines for cl in cosines)
    print('largest difference between the shader\'s V and G2 / (4 n.l n.v): %.2e' % gap)
    print('directional albedo of a perfect-reflectance lobe (f0 = 1) at n.v = 0.8')
    for roughness in (0.2, 0.5, 1.0):
        print('  roughness %.1f  %.3f' % (roughness, directional_albedo(0.8, roughness ** 2)))


if __name__ == '__main__':
    main()
