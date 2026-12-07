"""The wave field of open water: a spectrum of many waves, in NumPy.

Water is not three sine waves.  A few waves crossing make a lattice that comes
back to itself within a few hundred metres; a sea is the sum of waves of every
length running in a range of directions, and no two of them have a length that
divides another.  The field here is two such sums.

**The swell** is :data:`SWELL_COUNT` waves a vertex shader can carry.  Their
wavelengths run from 2.5 times the style's ``wavelength`` down to 0.7 of it,
which spans the peak of a Pierson-Moskowitz-shaped spectrum

    S(k) ~ k^-3 exp(-1.25 (kp / k)^2)

whose peak wavenumber ``kp`` belongs to the style's ``wavelength``.  The waves
are spread over a range of headings about the wind (the style's ``spread``),
broader for the shorter ones, and each travels at the speed deep water gives a
wave of its length: ``speed`` is the crest speed of a wave of the peak
wavelength, and the others follow ``sqrt(wavelength)``.  The style's ``crest``
turns each wave into a Gerstner wave: a point of the surface moves toward the
crest as well as up, which narrows crests and flattens troughs.

**The detail** is :data:`DETAIL_COUNT` waves that tilt the surface's normal and
move nothing: they are finer than any mesh a caller will pay for, so they are
read per pixel.  They run from 2 to 0.3 times the style's ``ripple``, over the
whole compass, at a strength that drifts with the gusts.

Both sums are read from tables of constants (:data:`SWELL` and :data:`DETAIL`)
that the shaders carry as literals, so a table entry is a number in four
languages and ``python -m OpenGLContext.scenegraph.water`` writes
them.  Everything else -- amplitudes, wavelengths, headings, phases -- follows
from the style's fields, so the shaders and this module give the same field.
Phases come from the table and the style's ``seed``, and a style is the same
water on every run.

The field is a function of where a point of the *undisturbed sheet* is
(``x0``, ``z0``) and the time.  :func:`point` says where that point is on the
surface, and :func:`height` and :func:`normal` answer for a point of the world
by finding the point of the sheet that is there.
"""
from __future__ import annotations

from typing import Any, NamedTuple, Optional

import numpy as np

__all__ = ['FULL_SAMPLES', 'LEAST_SAMPLES', 'carried', 'DETAIL', 'DETAIL_COUNT', 'DETAIL_PHASE', 'Swell', 'SWELL', 'SWELL_COUNT', 'SWELL_GAIN', 'SWELL_SLOPES', 'CREST_LIMIT',
           'components', 'detail_slope', 'fold', 'glsl_tables', 'heading', 'height', 'normal', 'point', 'sheet_normal', 'slang_tables', 'write_tables']

TWO_PI = 2.0 * np.pi

#: The swell's waves and the detail's.
SWELL_COUNT = 40
DETAIL_COUNT = 16

#: Metres a second squared.  Each wave travels at the speed deep water gives a wave of its length.
GRAVITY = 9.81

#: How many mesh vertices a wave of the swell is spread over to be drawn whole, and over how few it is drawn not at all.  Between the two it fades
#: out, so that a mesh too coarse for a wave does not alias it into a longer one that is not in the water.
FULL_SAMPLES = 4.0
LEAST_SAMPLES = 2.0

#: The most of the surface's own fold the crest may use: at 1 a crest's slope would be vertical.  A style's ``crest`` is
#: held to this, which keeps the surface from folding through itself and the map from a point of the sheet to a point of the world
#: one to one.
CREST_LIMIT = 0.95

#: The swell's longest and shortest waves as the log2 of their wavelength over the style's, and the detail's over the ripple's.
_SWELL_OCTAVES = (1.30, -0.51)
_DETAIL_OCTAVES = (1.0, -1.74)

#: How far the shortest swell waves are spread beyond the longest: the heading's range grows from 0.6 to 1 of the style's ``spread``.
_SWELL_BROADENING = (0.6, 0.4)

#: The detail waves' headings run this many radians either side of the wind.
_DETAIL_SPREAD = 2.2

#: The slope of the detail, as the sum of the squares of its waves' shares of the style's ``steepness``.
_DETAIL_ENERGY = 2.57

#: A wave of the swell amplitude is ``SWELL_GAIN * amplitude * share``, which makes the field's standard deviation half the style's
#: ``amplitude``.
SWELL_GAIN = 0.5 * np.sqrt(2.0)


def _fract(value: Any) -> Any:
    return value - np.floor(value)


def _swell_table(count: int = SWELL_COUNT, octaves: tuple[float, float] = _SWELL_OCTAVES) -> np.ndarray:
    """``(SWELL_COUNT, 4)``: each wave's wavelength over the style's, its heading in units of the style's spread, its share and its phase.

    The shares follow the spectrum: a height amplitude of ``sqrt(S(k) dk)`` over waves evenly spaced in the log of the wavelength is
    ``ratio * exp(-0.625 ratio^2)``, and the shares are those, scaled so that their squares add to one.  The positions along the
    spectrum, the headings and the phases are low-discrepancy sequences, which are not periodic and do not cluster.
    """
    index = np.arange(count)
    along = (index + 0.5 + 0.7 * (_fract((index + 1) * 0.7548776662466927 + 0.5381433132192782) - 0.5)) / count
    ratio = 2.0 ** (octaves[0] + (octaves[1] - octaves[0]) * along)
    unit = 2.0 * _fract((index + 1) * 0.5698402909980532 + 0.7535131086748066) - 1.0
    turn = unit * np.sqrt(np.abs(unit)) * (_SWELL_BROADENING[0] + _SWELL_BROADENING[1] * along)
    share = ratio * np.exp(-0.625 * ratio ** 2)
    share = share / np.sqrt(np.sum(share ** 2))
    phase = TWO_PI * _fract((index + 1) * 0.6180339887498949 + 0.17)
    return np.stack([ratio, turn, share, phase], axis=-1)


def _detail_table() -> np.ndarray:
    """``(DETAIL_COUNT, 4)``: each wave's wavelength over the style's ``ripple``, its heading from the wind in radians, its share of
    the ``steepness`` and its phase."""
    index = np.arange(DETAIL_COUNT)
    along = (index + 0.5 + 0.7 * (_fract((index + 1) * 0.8191725133961645 + 0.2) - 0.5)) / DETAIL_COUNT
    ratio = 2.0 ** (_DETAIL_OCTAVES[0] + (_DETAIL_OCTAVES[1] - _DETAIL_OCTAVES[0]) * along)
    turn = _DETAIL_SPREAD * (2.0 * _fract((index + 1) * 0.41421356237309503 + 0.6) - 1.0)
    share = ratio ** 0.2
    share = share * np.sqrt(_DETAIL_ENERGY / np.sum(share ** 2))
    phase = TWO_PI * _fract((index + 1) * 0.2360679774997897 + 0.45)
    return np.stack([ratio, turn, share, phase], axis=-1)


#: Wavelength ratio, heading, share and phase of each wave of the swell and of the detail.
SWELL = _swell_table()
DETAIL = _detail_table()

#: The sum of ``share / ratio`` of the swell, which the amplitude and the wavelength make the steepest slope of the surface:
#: ``SWELL_GAIN * amplitude * 2 pi / wavelength * SWELL_SLOPES``.  The crest's bound is made from it.
SWELL_SLOPES = float(np.sum(SWELL[:, 2] / SWELL[:, 0]))

#: The detail's phases, as a column of its own for the shaders' benefit.
DETAIL_PHASE = DETAIL[:, 3]

#: The phase the style's ``seed`` adds to wave ``i``: a turn of ``fract(seed * _SEED_MIX * (i + 1))``.
_SEED_MIX = 0.3247179572447460


def _style_number(style: Any, name: str, default: float = 0.0) -> float:
    return float(getattr(style, name, default))


def heading(style: Any) -> float:
    """Which way the wind blows, in radians from +x toward +z: the way the style flows where it does, its ``wind`` otherwise."""
    if style.flow[0] or style.flow[1]:
        return float(np.arctan2(style.flow[1], style.flow[0]))
    return _style_number(style, 'wind')


def seed_phase(style: Any, count: int) -> np.ndarray:
    """What the style's ``seed`` adds to each of ``count`` waves' phases, in radians."""
    seed = _style_number(style, 'seed')
    return TWO_PI * _fract(seed * _SEED_MIX * (np.arange(count) + 1.0))


class Swell(NamedTuple):
    """The waves of a style's swell, one entry each."""

    number: np.ndarray
    """The wavenumber, ``2 pi / wavelength``, in radians a metre."""
    cos: np.ndarray
    sin: np.ndarray
    """The heading as a unit vector, ``(cos, sin)`` along ``(x, z)``."""
    amplitude: np.ndarray
    """Metres."""
    omega: np.ndarray
    """Radians a second."""
    phase: np.ndarray
    """At time zero and the origin."""
    bunching: float
    """The Gerstner steepness of every wave, ``crest`` over the steepest slope: a wave moves a point of the sheet toward its crest by
    this times its own amplitude."""


def carried(wavelength: Any, spacing: float) -> Any:
    """How much of a wave of ``wavelength`` metres a mesh with ``spacing`` metres between vertices draws, from 0 to 1.

    All of it from :data:`FULL_SAMPLES` vertices a wavelength, none from :data:`LEAST_SAMPLES`; 1 for a spacing of 0, which is a surface that
    is not meshed.
    """
    if spacing <= 0.0:
        return np.ones_like(np.asarray(wavelength, dtype='d'))
    return np.clip((np.asarray(wavelength, dtype='d') / spacing - LEAST_SAMPLES) / (FULL_SAMPLES - LEAST_SAMPLES), 0.0, 1.0)


def components(style: Any, spacing: float = 0.0) -> Swell:
    """The swell of ``style``: wavenumbers, headings, amplitudes, speeds and phases of its :data:`SWELL_COUNT` waves.

    A mesh whose vertices are ``spacing`` metres apart draws each wave as much as :func:`carried` says; 0 draws every wave whole.
    """
    amplitude = _style_number(style, 'amplitude')
    wavelength = max(_style_number(style, 'wavelength', 1.0), 1e-6)
    spread = _style_number(style, 'spread')
    ratio, turn, share, phase = SWELL.T
    angle = heading(style) + spread * turn
    number = TWO_PI / (wavelength * ratio)
    height = amplitude * SWELL_GAIN * share
    omega = number * _style_number(style, 'speed') * np.sqrt(ratio)
    steepest = float(np.sum(height * number))
    height = height * carried(wavelength * ratio, spacing)
    crest = float(np.clip(_style_number(style, 'crest'), 0.0, CREST_LIMIT))
    return Swell(number, np.cos(angle), np.sin(angle), height, omega, phase + seed_phase(style, SWELL_COUNT),
                 crest / steepest if steepest > 0.0 else 0.0)


class _Terms(NamedTuple):
    """The sums over the swell at points of the sheet."""

    height: np.ndarray
    move_x: np.ndarray
    move_z: np.ndarray
    slope_x: np.ndarray
    slope_z: np.ndarray
    bunch_xx: np.ndarray
    bunch_xz: np.ndarray
    bunch_zz: np.ndarray


def _terms(style: Any, x0: Any, z0: Any, when: float, spacing: float = 0.0) -> _Terms:
    x0 = np.asarray(x0, dtype='d')
    z0 = np.asarray(z0, dtype='d')
    shape = np.broadcast(x0, z0).shape
    zero = np.zeros(shape, dtype='d')
    height = zero.copy()
    move_x = zero.copy()
    move_z = zero.copy()
    slope_x = zero.copy()
    slope_z = zero.copy()
    bunch_xx = zero.copy()
    bunch_xz = zero.copy()
    bunch_zz = zero.copy()
    swell = components(style, spacing)
    for i in range(SWELL_COUNT):
        if not swell.amplitude[i]:
            continue
        along = x0 * swell.cos[i] + z0 * swell.sin[i]
        phase = swell.number[i] * along - swell.omega[i] * float(when) + swell.phase[i]
        rising = np.sin(phase)
        leaning = np.cos(phase)
        amplitude = swell.amplitude[i]
        slope = amplitude * swell.number[i] * leaning
        height += amplitude * rising
        slope_x += slope * swell.cos[i]
        slope_z += slope * swell.sin[i]
        if swell.bunching:
            move = swell.bunching * amplitude * leaning
            move_x += move * swell.cos[i]
            move_z += move * swell.sin[i]
            bunch = swell.bunching * amplitude * swell.number[i] * rising
            bunch_xx += bunch * swell.cos[i] * swell.cos[i]
            bunch_xz += bunch * swell.cos[i] * swell.sin[i]
            bunch_zz += bunch * swell.sin[i] * swell.sin[i]
    return _Terms(height, move_x, move_z, slope_x, slope_z, bunch_xx, bunch_xz, bunch_zz)


def point(style: Any, x0: Any, z0: Any, when: float = 0.0, spacing: float = 0.0) -> np.ndarray:
    """Where the point of the sheet at ``(x0, z0)`` is at ``when``, as ``(..., 3)`` world ``(x, height, z)``, level 0.

    With no ``crest`` the point only rises and falls.  With one it also moves toward the crest nearest it.
    """
    terms = _terms(style, x0, z0, when, spacing)
    return np.stack([np.asarray(x0, dtype='d') + terms.move_x, terms.height, np.asarray(z0, dtype='d') + terms.move_z], axis=-1)


def fold(style: Any, x0: Any, z0: Any, when: float = 0.0, spacing: float = 0.0) -> np.ndarray:
    """How much the surface is pinched at ``(x0, z0)``, from 0 where the sheet is stretched or level to 1 at a crest about to break.

    One minus the determinant of the map from the sheet to the surface's plan.
    """
    terms = _terms(style, x0, z0, when, spacing)
    return 1.0 - ((1.0 - terms.bunch_xx) * (1.0 - terms.bunch_zz) - terms.bunch_xz ** 2)


def _sheet_of(style: Any, x: Any, z: Any, when: float, spacing: float = 0.0) -> tuple[np.ndarray, np.ndarray, _Terms]:
    """The point of the sheet that is at the world's ``(x, z)``, found by Newton's method, and the swell's terms there."""
    x = np.asarray(x, dtype='d')
    z = np.asarray(z, dtype='d')
    x0, z0 = np.broadcast_arrays(x, z)
    x0 = x0.copy()
    z0 = z0.copy()
    terms = _terms(style, x0, z0, when, spacing)
    if not components(style).bunching:
        return x0, z0, terms
    for _ in range(8):
        miss_x = x0 + terms.move_x - x
        miss_z = z0 + terms.move_z - z
        if max(float(np.max(np.abs(miss_x), initial=0.0)), float(np.max(np.abs(miss_z), initial=0.0))) < 1e-7:
            break
        a = 1.0 - terms.bunch_xx
        b = -terms.bunch_xz
        d = 1.0 - terms.bunch_zz
        determinant = a * d - b * b
        x0 = x0 - (d * miss_x - b * miss_z) / determinant
        z0 = z0 - (a * miss_z - b * miss_x) / determinant
        terms = _terms(style, x0, z0, when, spacing)
    return x0, z0, terms


def height(style: Any, x: Any, z: Any, when: float = 0.0, spacing: float = 0.0) -> np.ndarray:
    """How far the surface stands above its level over the world's ``(x, z)``, in metres."""
    return _sheet_of(style, x, z, when, spacing)[2].height


def sheet_normal(style: Any, x0: Any, z0: Any, when: float = 0.0, steepness: Optional[float] = None, footprint: float = 0.0,
                 terms: Optional[_Terms] = None, spacing: float = 0.0) -> np.ndarray:
    """The surface normal at the point of the sheet ``(x0, z0)``, as ``(..., 3)`` unit vectors: the swell's tilt, and the detail's on
    top of it.

    This is the normal a vertex of a flat sheet is drawn with.  ``steepness`` is the detail's strength, the style's where it is
    None, and ``footprint`` the metres of surface one pixel covers (:func:`detail_slope`).
    """
    if terms is None:
        terms = _terms(style, x0, z0, when, spacing)
    drag_x = 1.0 - terms.bunch_xx
    drag_z = 1.0 - terms.bunch_zz
    cross = terms.bunch_xz
    # The tangents of the surface along the sheet's x and z are (drag_x, slope_x, -cross) and (-cross, slope_z, drag_z); their cross
    # product points up and is the normal's direction.
    out_x = terms.slope_z * -cross - drag_z * terms.slope_x
    out_y = drag_z * drag_x - cross * cross
    out_z = -cross * terms.slope_x - terms.slope_z * drag_x
    fine_x, fine_z = detail_slope(style, x0, z0, when, steepness, footprint)
    # The detail tilts the normal as the swell's slope does: by adding its slope to the plan's.
    result = np.stack([out_x - fine_x * out_y, out_y, out_z - fine_z * out_y], axis=-1)
    result /= np.linalg.norm(result, axis=-1, keepdims=True)
    return result


def normal(style: Any, x: Any, z: Any, when: float = 0.0, steepness: Optional[float] = None, footprint: float = 0.0,
           spacing: float = 0.0) -> np.ndarray:
    """The surface normal over the world's ``(x, z)`` as ``(..., 3)`` unit vectors (:func:`sheet_normal` at the sheet's point there)."""
    x0, z0, terms = _sheet_of(style, x, z, when, spacing)
    return sheet_normal(style, x0, z0, when, steepness, footprint, terms, spacing)


#: The gusts the detail's strength varies with: a heading from the wind and a length in multiples of the style's ``ripple``.
GUST_TRAINS = ((0.40, 23.0), (-1.30, 37.0))

#: The detail's strength in the calmest patch and in the gustiest, as shares of the style's ``steepness``.
GUST_CALM = 0.1
GUST_PEAK = 1.6

#: How fast the gusts drift, as a share of the style's ``speed``.
GUST_DRIFT = 0.6

#: A detail wave fades out as its wavelength falls from this many pixels across to half as many.  Finer than that it cannot be drawn,
#: only aliased into a grid.
PIXELS_PER_WAVE = 4.0


def gust(style: Any, x0: Any, z0: Any, when: float) -> np.ndarray:
    """How strongly the wind ruffles the water at each point, as a multiple of the style's ``steepness``, from :data:`GUST_CALM` to
    :data:`GUST_PEAK`."""
    x0 = np.asarray(x0, dtype='d')
    z0 = np.asarray(z0, dtype='d')
    scale = max(_style_number(style, 'ripple', 1.0), 1e-6)
    drift = _style_number(style, 'speed') * GUST_DRIFT * when
    wind = heading(style)
    total = np.zeros(np.broadcast(x0, z0).shape, dtype='d')
    for turn, stretch in GUST_TRAINS:
        angle = wind + turn
        along = x0 * np.cos(angle) + z0 * np.sin(angle) - drift
        total = total + np.sin(TWO_PI * along / (scale * stretch))
    return GUST_CALM + (GUST_PEAK - GUST_CALM) * (0.5 + 0.25 * total)


def resolved(wavelength: float, footprint: float) -> float:
    """How much of a detail wave a pixel of ``footprint`` metres can show, from 0 to 1."""
    if footprint <= 0.0:
        return 1.0
    across = wavelength / footprint
    return float(np.clip((across - PIXELS_PER_WAVE / 2.0) / (PIXELS_PER_WAVE / 2.0), 0.0, 1.0))


def detail_slope(style: Any, x0: Any, z0: Any, when: float = 0.0, steepness: Optional[float] = None,
                 footprint: float = 0.0) -> tuple[np.ndarray, np.ndarray]:
    """The slope of the detail, along x and along z, at points of the sheet.

    The detail is :data:`DETAIL` over the style's ``ripple``, finer than any mesh a caller will pay for, so it tilts the normal and
    moves nothing: it breaks the highlight into glitter.  Its strength varies in drifting gusts (:func:`gust`).  Water that moves moves
    its detail too, carried with the flow and each wave at its own speed; still water's detail holds still.

    ``footprint`` is the metres of surface one pixel covers; a wave too fine for it to show is faded out.  Zero draws them all.
    """
    x0 = np.asarray(x0, dtype='d')
    z0 = np.asarray(z0, dtype='d')
    shape = np.broadcast(x0, z0).shape
    strength = _style_number(style, 'steepness') if steepness is None else float(steepness)
    if strength <= 0.0:
        zero = np.zeros(shape, dtype='d')
        return zero, zero.copy()
    moving = bool((_style_number(style, 'amplitude') and _style_number(style, 'speed')) or style.flow[0] or style.flow[1])
    when = float(when) if moving else 0.0
    drift_x = x0 - float(style.flow[0]) * when
    drift_z = z0 - float(style.flow[1]) * when
    scale = max(_style_number(style, 'ripple', 1.0), 1e-6)
    wind = heading(style)
    level = strength * gust(style, drift_x, drift_z, when)
    slope_x = np.zeros(shape, dtype='d')
    slope_z = np.zeros(shape, dtype='d')
    seed = seed_phase(style, DETAIL_COUNT)
    for i in range(DETAIL_COUNT):
        ratio, turn, share, phase = DETAIL[i]
        shown = resolved(scale * ratio, float(footprint))
        if not shown:
            continue
        angle = wind + turn
        number = TWO_PI / (scale * ratio)
        along = drift_x * np.cos(angle) + drift_z * np.sin(angle)
        tilt = level * share * shown * np.cos(number * along - np.sqrt(GRAVITY * number) * when + phase + seed[i])
        slope_x = slope_x + tilt * np.cos(angle)
        slope_z = slope_z + tilt * np.sin(angle)
    return slope_x, slope_z


BEGIN = 'SPECTRUM TABLES BEGIN'
END = 'SPECTRUM TABLES END'


def _rows(table: np.ndarray, make: str) -> str:
    return ',\n'.join('    %s(%s)' % (make, ', '.join('%.9g' % value for value in row)) for row in table)


def glsl_tables() -> str:
    """:data:`SWELL` and :data:`DETAIL` as GLSL constants, which ``shaders/_wave_inc.glsl`` carries between its table markers."""
    return (
        'const int SWELL_COUNT = %d;\nconst int DETAIL_COUNT = %d;\n'
        '// The steepest slope the swell makes is gain * 2 pi / peak * SWELL_SLOPES.\nconst float SWELL_SLOPES = %.9g;\n'
        '// Each swell wave: its wavelength over the peak\'s, its heading in units of waveSpread, its share of the height and its phase.\n'
        'const vec4 SWELL[SWELL_COUNT] = vec4[SWELL_COUNT](\n%s\n);\n'
        '// Each ripple wave: its wavelength over waveRippleScale, its heading from the wind in radians, its share of the steepness and its phase.\n'
        'const vec4 DETAIL[DETAIL_COUNT] = vec4[DETAIL_COUNT](\n%s\n);\n'
        % (SWELL_COUNT, DETAIL_COUNT, SWELL_SLOPES, _rows(SWELL, 'vec4'), _rows(DETAIL, 'vec4')))


def slang_tables() -> str:
    """:data:`SWELL` and :data:`DETAIL` as Slang constants, which ``shaders/slang/_lit_waves.slang`` carries between its table markers."""
    return (
        'static const uint SWELL_COUNT = %du;\nstatic const uint DETAIL_COUNT = %du;\n'
        '// The steepest slope the swell makes is gain * 2 pi / peak * SWELL_SLOPES.\nstatic const float SWELL_SLOPES = %.9g;\n'
        '// Each swell wave: its wavelength over the peak\'s, its heading in units of the spread, its share of the height and its phase.\n'
        'static const float4 SWELL[%d] = {\n%s\n};\n'
        '// Each ripple wave: its wavelength over the ripple scale, its heading from the wind in radians, its share of the steepness and its phase.\n'
        'static const float4 DETAIL[%d] = {\n%s\n};\n'
        % (SWELL_COUNT, DETAIL_COUNT, SWELL_SLOPES, SWELL_COUNT, _rows(SWELL, 'float4'), DETAIL_COUNT, _rows(DETAIL, 'float4')))


def between_markers(text: str) -> tuple[str, str, str]:
    """``text`` as what comes before the table's markers, what is between them and what comes after."""
    begin = text.index(BEGIN)
    begin = text.index('\n', begin) + 1
    end = text.rindex('\n', 0, text.index(END)) + 1
    return text[:begin], text[begin:end], text[end:]


def shader_files() -> dict[str, Any]:
    """The shader files that carry the tables, by the function that writes them."""
    import pathlib

    shaders = pathlib.Path(__file__).resolve().parents[2] / 'shaders'
    return {'glsl_tables': shaders / '_wave_inc.glsl', 'slang_tables': shaders / 'slang' / '_lit_waves.slang'}


def write_tables() -> list[str]:
    """Write the tables into the shader files that carry them; the names of the files that changed."""
    changed = []
    for writer, path in shader_files().items():
        before, old, after = between_markers(path.read_text(encoding='utf-8'))
        new = globals()[writer]()
        if new != old:
            path.write_text(before + new + after, encoding='utf-8')
            changed.append(str(path))
    return changed
