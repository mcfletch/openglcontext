"""Octahedral coding of unit normals in NumPy. The angular error of each format a G-buffer can store them in is measured.

The G-buffer's normal attachment holds two numbers in -1 to 1 for each surface normal.  ``encode`` and ``decode`` here are the arithmetic of
``shaders/slang/_octahedral.slang`` written out for a page; ``OpenGLContext.passes.normalcoding`` is the engine's NumPy reference, which a test
holds this module to.  ``error_table`` measures what each storage format costs in angle on random directions.

Run it: ``python docs/guide/examples/geometry_octahedral.py``
"""
from __future__ import annotations

import argparse
from typing import Optional

import numpy as np

#: A format's name, and the bytes it takes a sample.
FORMATS = ('octahedral float64', 'octahedral RG16F', 'octahedral RG16_SNORM', 'xyz RGB8')
BYTES = {'octahedral float64': 16, 'octahedral RG16F': 4, 'octahedral RG16_SNORM': 4, 'xyz RGB8': 3}


def random_normals(count: int, seed: int = 0) -> np.ndarray:
    """``count`` unit vectors spread evenly over the sphere, as ``(count, 3)``, from a generator seeded with ``seed``."""
    found = np.random.default_rng(seed).normal(size=(count, 3))
    return np.asarray(found / np.linalg.norm(found, axis=1, keepdims=True))


def fold(code: np.ndarray) -> np.ndarray:
    """The lower half of the octahedron reflected into the square's corners: swap the two components, flip each about 1, keep each sign."""
    sign = np.where(code >= 0.0, 1.0, -1.0)
    return np.asarray((1.0 - np.abs(code[:, ::-1])) * sign)


def encode(normals: np.ndarray) -> np.ndarray:
    """Each row of ``normals`` as two numbers in -1 to 1.

    The vector is scaled until ``|x| + |y| + |z|`` is 1, which puts it on the octahedron.  The upper half (z of 0 or more) keeps x and y; the
    lower half is folded outward so that the whole octahedron fills the square.
    """
    n = np.asarray(normals, dtype=np.float64)
    n = n / np.abs(n).sum(axis=1, keepdims=True)
    flat = n[:, :2]
    return np.asarray(np.where(n[:, 2:3] >= 0.0, flat, fold(flat)))


def decode(codes: np.ndarray) -> np.ndarray:
    """Each row of ``codes`` as a unit vector: z is what the octahedron leaves, a negative z means the point was folded, and the result is normalised."""
    code = np.asarray(codes, dtype=np.float64)
    z = 1.0 - np.abs(code).sum(axis=1, keepdims=True)
    xy = np.where(z >= 0.0, code, fold(code))
    n = np.concatenate([xy, z], axis=1)
    return np.asarray(n / np.linalg.norm(n, axis=1, keepdims=True))


def angle_degrees(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """The angle in degrees between each row of ``a`` and the same row of ``b``, both unit vectors, from the chord so that small angles keep their digits."""
    chord = np.linalg.norm(np.asarray(a) - np.asarray(b), axis=1)
    return np.asarray(np.degrees(2.0 * np.arcsin(np.clip(chord / 2.0, 0.0, 1.0))))


def through_half(codes: np.ndarray) -> np.ndarray:
    """``codes`` as a 16-bit float attachment (RG16F) holds them."""
    return np.asarray(codes, dtype=np.float16).astype(np.float64)


def through_snorm16(codes: np.ndarray) -> np.ndarray:
    """``codes`` as a 16-bit signed normalised attachment holds them: the nearest of 32767 steps each way."""
    return np.asarray(np.rint(np.clip(codes, -1.0, 1.0) * 32767.0) / 32767.0)


def through_rgb8(normals: np.ndarray) -> np.ndarray:
    """``normals`` stored as ``n * 0.5 + 0.5`` in three 8-bit channels and read back, normalised."""
    stored = np.rint((np.asarray(normals) * 0.5 + 0.5) * 255.0) / 255.0
    back = stored * 2.0 - 1.0
    return np.asarray(back / np.linalg.norm(back, axis=1, keepdims=True))


def error_table(count: int = 100_000, seed: int = 0) -> dict[str, tuple[float, float]]:
    """For each format of :data:`FORMATS`, the mean and the largest angular error in degrees over ``count`` random directions."""
    normals = random_normals(count, seed)
    codes = encode(normals)
    found = {
        'octahedral float64': decode(codes),
        'octahedral RG16F': decode(through_half(codes)),
        'octahedral RG16_SNORM': decode(through_snorm16(codes)),
        'xyz RGB8': through_rgb8(normals),
    }
    table = {}
    for name in FORMATS:
        error = angle_degrees(normals, found[name])
        table[name] = (float(error.mean()), float(error.max()))
    return table


def main(argv: Optional[list[str]] = None) -> None:
    """Print the error of each format."""
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--count', type=int, default=100_000, help='how many random directions to measure')
    parser.add_argument('--seed', type=int, default=0)
    arguments = parser.parse_args(argv)
    print('%-24s %6s %12s %12s' % ('format', 'bytes', 'mean degrees', 'max degrees'))
    for name, (mean, worst) in error_table(arguments.count, arguments.seed).items():
        print('%-24s %6d %12.5f %12.5f' % (name, BYTES[name], mean, worst))


if __name__ == '__main__':
    main()
