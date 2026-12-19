//! The arithmetic of a view's lights, each function the twin of a NumPy one the tests compare it with: `tile_lists`
//! lays the lights that cover each tile end to end (`bin_rows` in `OpenGLContext/passes/webgpulights.py`),
//! `emitter_lights` places the lights of glowing shapes (`emitters_of` in `webgpuemitters.py`) and `light_grid_shape`
//! sizes the grid a reflection's hit finds its lights in (`shape_of` in `webgpulightgrid.py`).

use numpy::{IntoPyArray, PyArray1, PyArray2, PyArrayMethods, PyReadonlyArray1, PyReadonlyArray2, PyReadonlyArray3, PyUntypedArrayMethods};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

/// The words of a view's tile lists: word 0 is where tile 0's list starts, which is the word after the `tiles` offsets
/// that follow it, word `t + 1` is where tile `t`'s list ends, and the lists follow.  `rects` are the first and last
/// column and the first and last row of the tiles each light of `lights` covers, in the order the lists are to hold them.
#[pyfunction]
fn tile_lists<'py>(
    py: Python<'py>,
    rects: PyReadonlyArray2<'py, i64>,
    lights: PyReadonlyArray1<'py, u32>,
    grid_width: usize,
    tiles: usize,
) -> PyResult<Bound<'py, PyArray1<u32>>> {
    let shape = rects.shape();
    if shape.len() != 2 || shape[1] != 4 || shape[0] != lights.len() {
        return Err(PyValueError::new_err("rects are four columns a light, and each light has a number"));
    }
    let rects = rects.as_slice()?;
    let lights = lights.as_slice()?;
    let words = py.allow_threads(|| -> Result<Vec<u32>, String> {
        let mut counts = vec![0u32; tiles];
        for rect in rects.chunks_exact(4) {
            let (x0, x1, y0, y1) = (rect[0], rect[1], rect[2], rect[3]);
            if x0 < 0 || y0 < 0 || x1 < x0 || y1 < y0 || (x1 as usize) >= grid_width || (y1 as usize) * grid_width + (x1 as usize) >= tiles {
                return Err("a light covers tiles outside the grid".to_string());
            }
            for y in y0 as usize..=y1 as usize {
                for count in &mut counts[y * grid_width + x0 as usize..=y * grid_width + x1 as usize] {
                    *count += 1;
                }
            }
        }
        let mut words = vec![0u32; tiles + 1 + counts.iter().map(|count| *count as usize).sum::<usize>()];
        words[0] = (tiles + 1) as u32;
        let mut next = vec![0u32; tiles];
        let mut at = tiles as u32 + 1;
        for (tile, count) in counts.iter().enumerate() {
            next[tile] = at;
            at += count;
            words[tile + 1] = at;
        }
        for (rect, light) in rects.chunks_exact(4).zip(lights) {
            let (x0, x1, y0, y1) = (rect[0] as usize, rect[1] as usize, rect[2] as usize, rect[3] as usize);
            for y in y0..=y1 {
                for tile in y * grid_width + x0..=y * grid_width + x1 {
                    words[next[tile] as usize] = *light;
                    next[tile] += 1;
                }
            }
        }
        Ok(words)
    });
    match words {
        Ok(words) => Ok(words.into_pyarray(py)),
        Err(message) => Err(PyValueError::new_err(message)),
    }
}

/// The lights of glowing shapes: positions `(n, 3)`, colours `(n, 3)`, intensities, source radii, how far each light
/// sits inside its shape, and the way each faces `(n, 3)` (zeros for a light that lights every way).
type EmitterColumns<'py> = (
    Bound<'py, PyArray2<f64>>,
    Bound<'py, PyArray2<f64>>,
    Bound<'py, PyArray1<f64>>,
    Bound<'py, PyArray1<f64>>,
    Bound<'py, PyArray1<f64>>,
    Bound<'py, PyArray2<f64>>,
);

/// `|det m| m^-1 v` for the 3 by 3 `m` given by rows: the adjugate's product times the determinant's sign, which is
/// nothing for a matrix that has no inverse.
fn area_vector(m: [[f64; 3]; 3], v: [f64; 3]) -> [f64; 3] {
    let cofactor = |r: usize, c: usize| {
        let (r0, r1) = ((r + 1) % 3, (r + 2) % 3);
        let (c0, c1) = ((c + 1) % 3, (c + 2) % 3);
        m[r0][c0] * m[r1][c1] - m[r0][c1] * m[r1][c0]
    };
    let det = m[0][0] * cofactor(0, 0) + m[0][1] * cofactor(0, 1) + m[0][2] * cofactor(0, 2);
    let sign = if det > 0.0 { 1.0 } else if det < 0.0 { -1.0 } else { 0.0 };
    std::array::from_fn(|i| sign * (0..3).map(|j| cofactor(j, i) * v[j]).sum::<f64>())
}

/// The lights of shapes that glow.  `worlds` are `(n, 4, 4)` row-vector places, `centres` and `halves` the centre and
/// half-extents of each shape's box, `colours` its emissive colour and `surfaces` its mesh's area and summed area
/// vector in its own space (an area of 0 for a shape lit as its box).  A shape is split along its longest side into at
/// most `max_parts` parts, each of which sits `near` of the shape's smallest extent inside it and gives a light for the
/// area that faces one way and one for the rest, where each is more than `least_share` of the shape's.
#[pyfunction]
#[allow(clippy::too_many_arguments)]
fn emitter_lights<'py>(
    py: Python<'py>,
    worlds: PyReadonlyArray3<'py, f64>,
    centres: PyReadonlyArray2<'py, f64>,
    halves: PyReadonlyArray2<'py, f64>,
    colours: PyReadonlyArray2<'py, f64>,
    surfaces: PyReadonlyArray2<'py, f64>,
    max_parts: usize,
    near: f64,
    least_share: f64,
) -> PyResult<EmitterColumns<'py>> {
    let count = worlds.shape()[0];
    if worlds.shape()[1..] != [4, 4]
        || [&centres, &halves, &colours].iter().any(|each| each.shape() != [count, 3])
        || surfaces.shape() != [count, 4]
        || max_parts < 1
    {
        return Err(PyValueError::new_err(
            "each shape has a 4 by 4 place, a centre, half-extents, a colour of three and a surface of four",
        ));
    }
    let (worlds, centres, halves, colours, surfaces) =
        (worlds.as_slice()?, centres.as_slice()?, halves.as_slice()?, colours.as_slice()?, surfaces.as_slice()?);
    let mut position = Vec::with_capacity(3 * count);
    let mut colour = Vec::with_capacity(3 * count);
    let mut faced = Vec::with_capacity(3 * count);
    let (mut intensity, mut source, mut inside) = (Vec::with_capacity(count), Vec::with_capacity(count), Vec::with_capacity(count));
    for (at, world) in worlds.chunks_exact(16).enumerate() {
        let mut scale = [0.0f64; 3];
        let mut full = [0.0f64; 3];
        for axis in 0..3 {
            let row = &world[4 * axis..4 * axis + 3];
            scale[axis] = (row[0] * row[0] + row[1] * row[1] + row[2] * row[2]).sqrt();
            full[axis] = 2.0 * halves[3 * at + axis] * scale[axis];
        }
        let centre = &centres[3 * at..3 * at + 3];
        let place: [f64; 3] =
            std::array::from_fn(|j| centre[0] * world[j] + centre[1] * world[4 + j] + centre[2] * world[8 + j] + world[12 + j]);
        let mut order = [0usize, 1, 2];
        order.sort_by(|a, b| full[*a].total_cmp(&full[*b]));
        let (longest, middle) = (order[2], order[1]);
        let (length, cross) = (full[longest], full[middle]);
        // What faces one way and what every way, in world units: the box's surface where the mesh gave none.
        let surface = &surfaces[4 * at..4 * at + 4];
        let (facing, every_way) = if surface[0] > 0.0 {
            let own = [surface[1], surface[2], surface[3]];
            let own_facing = (own[0] * own[0] + own[1] * own[1] + own[2] * own[2]).sqrt();
            let linear: [[f64; 3]; 3] = std::array::from_fn(|r| std::array::from_fn(|c| world[4 * r + c]));
            let pairs = (scale[0] * scale[1] + scale[1] * scale[2] + scale[2] * scale[0]) / 3.0;
            (area_vector(linear, own), (surface[0] - own_facing).max(0.0) * pairs)
        } else {
            ([0.0; 3], 2.0 * (full[0] * full[1] + full[1] * full[2] + full[2] * full[0]))
        };
        let facing_area = (facing[0] * facing[0] + facing[1] * facing[1] + facing[2] * facing[2]).sqrt();
        let total = facing_area + every_way;
        let faces = facing_area > least_share * total;
        let spreads = every_way > least_share * total || !faces;
        let unit: [f64; 3] = std::array::from_fn(|j| facing[j] / facing_area.max(1e-30));
        // a box of no finite size is one light
        let parts = ((length / cross.max(1e-3)).ceil() as usize).clamp(1, max_parts);
        let share = parts as f64;
        let divisor = scale[longest].max(1e-12);
        let radius = (0.5 * (length / share).max(cross)).max(1e-3);
        let sunk = near * full[order[0]];
        for which in 0..parts {
            let along = (2.0 * which as f64 + 1.0) / share - 1.0;
            let spot: [f64; 3] = std::array::from_fn(|j| place[j] + world[4 * longest + j] / divisor * (0.5 * length * along));
            for (lit, given, way) in [(faces, facing_area, unit), (spreads, every_way / 4.0, [0.0; 3])] {
                if !lit {
                    continue;
                }
                position.extend_from_slice(&spot);
                colour.extend_from_slice(&colours[3 * at..3 * at + 3]);
                faced.extend_from_slice(&way);
                intensity.push(given / share);
                source.push(radius);
                inside.push(sunk);
            }
        }
    }
    let lights = intensity.len();
    Ok((
        position.into_pyarray(py).reshape([lights, 3])?,
        colour.into_pyarray(py).reshape([lights, 3])?,
        intensity.into_pyarray(py),
        source.into_pyarray(py),
        inside.into_pyarray(py),
        faced.into_pyarray(py).reshape([lights, 3])?,
    ))
}

/// The corner of a grid of lights, the size of a cell of it and its cells along each axis.
type Grid = ([f64; 3], [f64; 3], [u32; 3]);

/// The grid of the lights among `rows` that a range or a radius ends: it spans their positions with cells as near cubes as
/// `cells` of them allow, at most `most_along` on an axis.  `kind`, `radius`, `position` and `range` are the columns of a
/// row, and a light of kind `off` or `directional` is not one of them.  None where no light ends.
#[pyfunction]
#[allow(clippy::too_many_arguments)]
fn light_grid_shape(
    rows: PyReadonlyArray2<'_, f32>,
    kind: usize,
    radius: usize,
    position: usize,
    range: usize,
    off: f32,
    directional: f32,
    cells: u32,
    most_along: u32,
) -> PyResult<Option<Grid>> {
    let width = rows.shape()[1];
    if kind >= width || radius >= width || range >= width || position + 3 > width || cells < 1 || most_along < 1 {
        return Err(PyValueError::new_err("the columns of a light are within its row"));
    }
    let mut low = [f64::INFINITY; 3];
    let mut high = [f64::NEG_INFINITY; 3];
    for row in rows.as_slice()?.chunks_exact(width) {
        if row[kind] == off || row[kind] == directional || !(row[range] > 0.0 || row[radius] > 0.0) {
            continue;
        }
        let centre = &row[position..position + 3];
        if !centre.iter().all(|value| value.is_finite()) {
            continue;
        }
        for axis in 0..3 {
            low[axis] = low[axis].min(f64::from(centre[axis]));
            high[axis] = high[axis].max(f64::from(centre[axis]));
        }
    }
    if low[0] > high[0] {
        return Ok(None);
    }
    let extent: [f64; 3] = std::array::from_fn(|axis| (high[axis] - low[axis]).max(1.0));
    let edge = (extent[0] * extent[1] * extent[2] / f64::from(cells)).powf(1.0 / 3.0);
    let mut dims: [u32; 3] = std::array::from_fn(|axis| (extent[axis] / edge).clamp(1.0, f64::from(most_along)) as u32);
    while dims.iter().map(|each| u64::from(*each)).product::<u64>() > u64::from(cells) {
        let mut widest = 0;
        for axis in 1..3 {
            if dims[axis] > dims[widest] {
                widest = axis;
            }
        }
        dims[widest] -= 1;
    }
    Ok(Some((low, std::array::from_fn(|axis| extent[axis] / f64::from(dims[axis])), dims)))
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(tile_lists, m)?)?;
    m.add_function(wrap_pyfunction!(emitter_lights, m)?)?;
    m.add_function(wrap_pyfunction!(light_grid_shape, m)?)?;
    Ok(())
}
