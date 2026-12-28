"""What more than one test module takes from ``tests/unit/loading/test_hdr_loader.py``."""

import numpy as np


def float_to_rgbe(rgb):
    """Encode an (H,W,3) float array to (H,W,4) uint8 RGBE (Radiance convention)."""
    rgb = np.asarray(rgb, dtype=np.float64)
    out = np.zeros(rgb.shape[:2] + (4,), dtype=np.uint8)
    mx = rgb.max(axis=2)
    nz = mx > 1e-32
    frac, exp = np.frexp(mx[nz])            # mx = frac * 2**exp, frac in [0.5,1)
    scale = frac * 256.0 / mx[nz]
    rgb_nz = rgb[nz]
    out_nz = out[nz]
    out_nz[:, 0] = np.clip(rgb_nz[:, 0] * scale, 0, 255).astype(np.uint8)
    out_nz[:, 1] = np.clip(rgb_nz[:, 1] * scale, 0, 255).astype(np.uint8)
    out_nz[:, 2] = np.clip(rgb_nz[:, 2] * scale, 0, 255).astype(np.uint8)
    out_nz[:, 3] = (exp + 128).astype(np.uint8)
    out[nz] = out_nz
    return out


def _header(width, height):
    return (b'#?RADIANCE\n'
            b'FORMAT=32-bit_rle_rgbe\n'
            b'\n'
            + ('-Y %d +X %d\n' % (height, width)).encode('ascii'))


def encode_flat(rgb):
    """Flat (uncompressed) RGBE: four raw bytes per pixel."""
    h, w = rgb.shape[:2]
    rgbe = float_to_rgbe(rgb)
    return _header(w, h) + rgbe.tobytes()


def encode_new_rle(rgb):
    """New-style adaptive-RLE, all-literal runs (exercises the literal path)."""
    h, w = rgb.shape[:2]
    assert 8 <= w < 32768
    rgbe = float_to_rgbe(rgb)
    body = bytearray()
    for y in range(h):
        body += bytes([2, 2, (w >> 8) & 0xff, w & 0xff])
        for ch in range(4):
            chan = rgbe[y, :, ch]
            x = 0
            while x < w:
                n = min(128, w - x)
                body.append(n)                     # literal run of n
                body += chan[x:x + n].tobytes()
                x += n
    return _header(w, h) + bytes(body)
