"""GGX visible-normal sampling of the directions a rough surface sends a reflection ray in, checked against the lobe it samples.

``sample_visible_normal`` is ``sample_visible_normal`` of ``OpenGLContext/shaders/slang/_visible_normal.slang`` over NumPy arrays (Heitz 2018).
A ray is the view direction mirrored about a sampled normal.  :func:`histogram_error` compares a histogram of the sampled normals with the
density they are drawn from, ``G1(v) max(v.h, 0) D(h) / v.n``, integrated numerically, and :func:`mirror_spread` and
:func:`discarded_share` give the widths and the losses the page quotes.

Run it: ``python docs/guide/examples/reflections_lobe.py``.
"""
from __future__ import annotations

import math

import numpy as np

__all__ = ['discarded_share', 'expected_discarded_share', 'ggx_d', 'histogram_error', 'main', 'mirror_spread', 'reflections', 'sample_visible_normal', 'smith_g1', 'visible_density']


def ggx_d(cos_h: np.ndarray, alpha: float) -> np.ndarray:
    """The GGX distribution of normals, per steradian of the hemisphere: ``alpha^2 / (pi ((alpha^2 - 1) cos^2 + 1)^2)``."""
    return np.asarray(alpha * alpha / (math.pi * ((alpha * alpha - 1.0) * cos_h * cos_h + 1.0) ** 2))


def smith_g1(cos_v: float, alpha: float) -> float:
    """The share of the microsurface that a direction at ``cos_v`` to the normal sees: ``2 cos / (cos + sqrt(alpha^2 + (1 - alpha^2) cos^2))``."""
    return 2.0 * cos_v / (cos_v + math.sqrt(alpha * alpha + (1.0 - alpha * alpha) * cos_v * cos_v))


def visible_density(theta: np.ndarray, phi: np.ndarray, view_angle: float, alpha: float) -> np.ndarray:
    """The density of the normals visible from a view ``view_angle`` radians from the normal, at polar angle ``theta`` and azimuth ``phi``.

    ``D_v(h) = G1(v) max(v.h, 0) D(h) / (v.n)``, per steradian; it integrates to 1 over the hemisphere.
    """
    cos_v = math.cos(view_angle)
    v_dot_h = math.sin(view_angle) * np.sin(theta) * np.cos(phi) + cos_v * np.cos(theta)
    return np.asarray(smith_g1(cos_v, alpha) * np.maximum(v_dot_h, 0.0) * ggx_d(np.cos(theta), alpha) / cos_v)


def sample_visible_normal(view: np.ndarray, alpha: float, u: np.ndarray) -> np.ndarray:
    """Normals visible from ``view`` (a unit vector in the surface's frame, z up) for the points ``u`` of the unit square, shape ``(n, 2)``.

    The view is stretched by ``alpha``, a point of the disk is warped to the half of it that faces the stretched view, and the result is
    stretched back, as the shader does.
    """
    h = np.array([alpha * view[0], alpha * view[1], view[2]])
    h = h / np.linalg.norm(h)
    lensq = h[0] * h[0] + h[1] * h[1]
    t1 = np.array([-h[1], h[0], 0.0]) / math.sqrt(lensq) if lensq > 0.0 else np.array([1.0, 0.0, 0.0])
    t2 = np.cross(h, t1)
    r = np.sqrt(u[:, 0])
    phi = 2.0 * math.pi * u[:, 1]
    a = r * np.cos(phi)
    b = r * np.sin(phi)
    s = 0.5 * (1.0 + h[2])
    b = (1.0 - s) * np.sqrt(np.maximum(1.0 - a * a, 0.0)) + s * b
    n = a[:, None] * t1 + b[:, None] * t2 + np.sqrt(np.maximum(1.0 - a * a - b * b, 0.0))[:, None] * h
    out = np.stack([alpha * n[:, 0], alpha * n[:, 1], np.maximum(0.0, n[:, 2])], axis=1)
    return np.asarray(out / np.linalg.norm(out, axis=1)[:, None])


def _view(angle: float) -> np.ndarray:
    return np.array([math.sin(angle), 0.0, math.cos(angle)])


def reflections(view_angle: float, roughness: float, count: int = 200_000, seed: int = 1) -> tuple[np.ndarray, np.ndarray]:
    """``count`` sampled normals and the reflections of a view ``view_angle`` radians from the normal about them, both ``(count, 3)``.

    ``alpha`` is ``roughness ** 2``, as in the shader.
    """
    alpha = max(roughness * roughness, 1e-3)
    view = _view(view_angle)
    normals = sample_visible_normal(view, alpha, np.random.default_rng(seed).random((count, 2)))
    mirrored = 2.0 * (normals @ view)[:, None] * normals - view
    return normals, mirrored


def histogram_error(view_angle: float, roughness: float, count: int = 200_000, bins: int = 24, seed: int = 1) -> float:
    """The largest difference, over ``bins`` bins of the normals' polar angle, between the share of samples in a bin and the density's integral over it."""
    alpha = max(roughness * roughness, 1e-3)
    normals, _mirrored = reflections(view_angle, roughness, count, seed)
    theta_edges = np.linspace(0.0, 0.5 * math.pi, bins + 1)
    found, _ = np.histogram(np.arccos(np.clip(normals[:, 2], -1.0, 1.0)), bins=theta_edges)
    steps = 400
    phi = (np.arange(360) + 0.5) * (2.0 * math.pi / 360)
    expected = np.zeros(bins)
    for index in range(bins):
        theta = theta_edges[index] + (np.arange(steps) + 0.5) * ((theta_edges[index + 1] - theta_edges[index]) / steps)
        density = visible_density(theta[:, None], phi[None, :], view_angle, alpha)
        expected[index] = (density * np.sin(theta)[:, None]).sum() * ((theta_edges[index + 1] - theta_edges[index]) / steps) * (2.0 * math.pi / 360)
    return float(np.abs(found / count - expected).max())


def mirror_spread(view_angle: float, roughness: float, count: int = 100_000, seed: int = 1) -> float:
    """The median angle, in degrees, between the sampled reflections and the mirror reflection of the view."""
    _normals, mirrored = reflections(view_angle, roughness, count, seed)
    view = _view(view_angle)
    exact = np.array([-view[0], -view[1], view[2]])
    return float(np.degrees(np.median(np.arccos(np.clip(mirrored @ exact, -1.0, 1.0)))))


def discarded_share(view_angle: float, roughness: float, count: int = 100_000, seed: int = 1) -> float:
    """The share of the reflections that point below the surface, which ``trace_fragment`` of ``ssr_trace.slang`` leaves with no ray."""
    _normals, mirrored = reflections(view_angle, roughness, count, seed)
    return float((mirrored[:, 2] <= 0.0).mean())


def expected_discarded_share(view_angle: float, roughness: float) -> float:
    """The share of the visible-normal density whose reflection points below the surface, integrated over the hemisphere on a grid."""
    alpha = max(roughness * roughness, 1e-3)
    polar, around = 1500, 720
    theta = (np.arange(polar) + 0.5) * (0.5 * math.pi / polar)
    phi = (np.arange(around) + 0.5) * (2.0 * math.pi / around)
    t, p = np.meshgrid(theta, phi, indexing='ij')
    weight = visible_density(t, p, view_angle, alpha) * np.sin(t) * (0.5 * math.pi / polar) * (2.0 * math.pi / around)
    normal = np.stack([np.sin(t) * np.cos(p), np.sin(t) * np.sin(p), np.cos(t)], axis=-1)
    view = _view(view_angle)
    below = 2.0 * (normal @ view) * normal[..., 2] - view[2] <= 0.0
    return float(weight[below].sum())


def main() -> None:
    """Print the histogram error, the spread about the mirror direction and the discarded share for views at 30 and 75 degrees."""
    print('view  roughness  histogram error  median spread  discarded')
    for degrees in (30.0, 75.0):
        for roughness in (0.1, 0.3, 0.6):
            angle = math.radians(degrees)
            print('%3.0f   %9.1f  %15.4f  %9.1f deg  %8.1f%%' % (
                degrees, roughness, histogram_error(angle, roughness), mirror_spread(angle, roughness), 100.0 * discarded_share(angle, roughness)))


if __name__ == '__main__':
    main()
