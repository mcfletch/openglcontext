//! The fit of a directional light's cascade to a slice of the camera's frustum.
//!
//! The arithmetic of `OpenGLContext/passes/shadowmath.py` (`frustum_corners_world`, `enclosing_sphere`, `directional_cascade`
//! with a texel snap and caster boxes), which the tests compare it with.  A matrix is row-vector, a point `p` placed by
//! `p * M`.

use numpy::{IntoPyArray, PyArray2, PyArrayMethods, PyReadonlyArray2, PyReadonlyArray3};
use pyo3::prelude::*;

/// Where a snapped cascade's texel centres stand, as a share of a texel past the grid's whole multiples.
const GRID_PHASE: f64 = 0.382;
/// Steps per doubling that a snapped cascade's radius is rounded up to.
const RADIUS_STEPS: f64 = 8.0;

type Vec3 = [f64; 3];
type Mat4 = [f64; 16];

fn sub(a: Vec3, b: Vec3) -> Vec3 {
    [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
}

fn length(a: Vec3) -> f64 {
    (a[0] * a[0] + a[1] * a[1] + a[2] * a[2]).sqrt()
}

fn mean(points: &[Vec3]) -> Vec3 {
    let mut sum = [0.0; 3];
    for point in points {
        for axis in 0..3 {
            sum[axis] += point[axis];
        }
    }
    let count = points.len() as f64;
    [sum[0] / count, sum[1] / count, sum[2] / count]
}

fn farthest(points: &[Vec3], from: Vec3) -> f64 {
    points.iter().map(|point| length(sub(*point, from))).fold(0.0, f64::max)
}

/// The inverse of a 4 by 4 matrix by Gauss-Jordan elimination with partial pivoting; None where it is singular.
fn inverse(matrix: &Mat4) -> Option<Mat4> {
    let mut work = *matrix;
    let mut made = [0.0; 16];
    for diagonal in 0..4 {
        made[diagonal * 5] = 1.0;
    }
    for column in 0..4 {
        let mut pivot = column;
        for row in column + 1..4 {
            if work[row * 4 + column].abs() > work[pivot * 4 + column].abs() {
                pivot = row;
            }
        }
        if work[pivot * 4 + column] == 0.0 {
            return None;
        }
        if pivot != column {
            for k in 0..4 {
                work.swap(pivot * 4 + k, column * 4 + k);
                made.swap(pivot * 4 + k, column * 4 + k);
            }
        }
        let divisor = work[column * 4 + column];
        for k in 0..4 {
            work[column * 4 + k] /= divisor;
            made[column * 4 + k] /= divisor;
        }
        for row in 0..4 {
            if row == column {
                continue;
            }
            let factor = work[row * 4 + column];
            if factor == 0.0 {
                continue;
            }
            for k in 0..4 {
                work[row * 4 + k] -= factor * work[column * 4 + k];
                made[row * 4 + k] -= factor * made[column * 4 + k];
            }
        }
    }
    Some(made)
}

fn multiply(a: &Mat4, b: &Mat4) -> Mat4 {
    let mut made = [0.0; 16];
    for row in 0..4 {
        for column in 0..4 {
            let mut sum = 0.0;
            for k in 0..4 {
                sum += a[row * 4 + k] * b[k * 4 + column];
            }
            made[row * 4 + column] = sum;
        }
    }
    made
}

/// The world-space corners of the slice of the frustum of `camera_view` and `camera_projection` between the window depths
/// `near_frac` and `far_frac`: the near face's four, then the far face's, x from -1 to 1 and y from -1 to 1 in each.
fn frustum_corners(camera_view: &Mat4, camera_projection: &Mat4, near_frac: f64, far_frac: f64) -> Option<[Vec3; 8]> {
    let inv = inverse(&multiply(camera_view, camera_projection))?;
    let mut corners = [[0.0; 3]; 8];
    for (number, corner) in corners.iter_mut().enumerate() {
        let x = if number & 2 == 0 { -1.0 } else { 1.0 };
        let y = if number & 1 == 0 { -1.0 } else { 1.0 };
        let z = if number < 4 { near_frac * 2.0 - 1.0 } else { far_frac * 2.0 - 1.0 };
        let clip = [x, y, z, 1.0];
        let mut world = [0.0; 4];
        for column in 0..4 {
            for k in 0..4 {
                world[column] += clip[k] * inv[k * 4 + column];
            }
        }
        *corner = [world[0] / world[3], world[1] / world[3], world[2] / world[3]];
    }
    Some(corners)
}

/// `(centre, radius)` of the smallest sphere about the slice's axis that holds its corners, or the sphere about their mean where that is smaller.
fn enclosing_sphere(corners: &[Vec3; 8]) -> (Vec3, f64) {
    let mut centre = mean(corners);
    let mut radius = farthest(corners, centre);
    let near_middle = mean(&corners[..4]);
    let far_middle = mean(&corners[4..]);
    let axis = sub(far_middle, near_middle);
    let span = length(axis);
    if span > 0.0 {
        let near_half = farthest(&corners[..4], near_middle);
        let far_half = farthest(&corners[4..], far_middle);
        let along = ((span * span + far_half * far_half - near_half * near_half) / (2.0 * span)).clamp(0.0, span);
        let axial = [
            near_middle[0] + axis[0] * (along / span),
            near_middle[1] + axis[1] * (along / span),
            near_middle[2] + axis[2] * (along / span),
        ];
        let reach = farthest(corners, axial);
        if reach < radius {
            centre = axial;
            radius = reach;
        }
    }
    (centre, radius)
}

fn stable_radius(radius: f64) -> f64 {
    if !(radius.is_finite() && radius > 0.0) {
        return radius;
    }
    2.0f64.powf(((radius.log2() * RADIUS_STEPS) - 1e-9).ceil() / RADIUS_STEPS)
}

/// The view of a camera at `eye` looking along `forward`, with the up of the world, as the float32 matrix `look_at_matrix` makes,
/// whose values are returned as float64.
fn look_at(eye: Vec3, forward: Vec3) -> Mat4 {
    let (ex, ey, ez) = (eye[0], eye[1], eye[2]);
    let (mut fx, mut fy, mut fz) = (forward[0], forward[1], forward[2]);
    let (mut ux, mut uy, mut uz) = (0.0, 1.0, 0.0);
    let f_length = (fx * fx + fy * fy + fz * fz).sqrt();
    if f_length > 1e-12 {
        fx /= f_length;
        fy /= f_length;
        fz /= f_length;
    }
    // The world's up is a unit vector, so the guard reads it as it stands.
    if (fx * ux + fy * uy + fz * uz).abs() > 0.999 {
        if fy.abs() > 0.9 {
            (ux, uy, uz) = (0.0, 0.0, 1.0);
        } else {
            (ux, uy, uz) = (0.0, 1.0, 0.0);
        }
    }
    let (mut sx, mut sy, mut sz) = (fy * uz - fz * uy, fz * ux - fx * uz, fx * uy - fy * ux);
    let s_length = (sx * sx + sy * sy + sz * sz).sqrt();
    if s_length > 1e-12 {
        sx /= s_length;
        sy /= s_length;
        sz /= s_length;
    }
    let (tx, ty, tz) = (sy * fz - sz * fy, sz * fx - sx * fz, sx * fy - sy * fx);
    let made: [f64; 16] = [
        sx, tx, -fx, 0.0,
        sy, ty, -fy, 0.0,
        sz, tz, -fz, 0.0,
        -(sx * ex + sy * ey + sz * ez), -(tx * ex + ty * ey + tz * ez), fx * ex + fy * ey + fz * ez, 1.0,
    ];
    made.map(|value| f64::from(value as f32))
}

/// The view and orthographic projection, as float32 values, of the cascade that fits `corners` for a light travelling along
/// `direction`; with `texel_snap` above zero it is a square about the corners' sphere moved to a whole texel of a world grid.
/// `boxes` are the world-space corners of the casters, eight to a box, which keep the near plane clear of those toward the light.
fn cascade(corners: &[Vec3; 8], direction: Vec3, texel_snap: f64, boxes: &[f64]) -> (Mat4, Mat4) {
    let snapped = texel_snap > 0.0;
    let (mut centre, radius) = if snapped {
        enclosing_sphere(corners)
    } else {
        let centre = mean(corners);
        (centre, farthest(corners, centre))
    };
    let length_of = length(direction);
    let f = if length_of <= 1e-12 {
        direction
    } else {
        [direction[0] / length_of, direction[1] / length_of, direction[2] / length_of]
    };
    let mut half = 0.0;
    if snapped && radius > 0.0 {
        let turn = look_at([0.0, 0.0, 0.0], f);
        half = stable_radius(radius) * texel_snap / (texel_snap - 2.0).max(1.0);
        let texel = 2.0 * half / texel_snap;
        let mut across = [0.0; 3];
        for column in 0..3 {
            for k in 0..3 {
                across[column] += centre[k] * turn[k * 4 + column];
            }
        }
        for value in across.iter_mut().take(2) {
            *value = ((*value / texel).floor() + GRID_PHASE) * texel;
        }
        for column in 0..3 {
            let mut sum = 0.0;
            for k in 0..3 {
                sum += across[k] * turn[column * 4 + k];
            }
            centre[column] = sum;
        }
    }
    let eye = [centre[0] - f[0] * (radius * 2.0), centre[1] - f[1] * (radius * 2.0), centre[2] - f[2] * (radius * 2.0)];
    let view = look_at(eye, f);
    let place = |point: Vec3| -> Vec3 {
        let mut local = [0.0; 3];
        for column in 0..3 {
            local[column] = point[0] * view[column] + point[1] * view[4 + column] + point[2] * view[8 + column] + view[12 + column];
        }
        local
    };
    let mut mins = [f64::INFINITY; 3];
    let mut maxs = [f64::NEG_INFINITY; 3];
    for corner in corners {
        let local = place(*corner);
        for axis in 0..3 {
            mins[axis] = mins[axis].min(local[axis]);
            maxs[axis] = maxs[axis].max(local[axis]);
        }
    }
    if snapped && radius > 0.0 {
        mins[0] = -half;
        mins[1] = -half;
        maxs[0] = half;
        maxs[1] = half;
    }
    let mut near = -maxs[2] - radius;
    let far = -mins[2] + radius;
    // A caster whose box overlaps the cascade sideways pulls the near plane to its corner nearest the light.
    let mut nearest: Option<f64> = None;
    for each in boxes.chunks_exact(24) {
        let mut low = [f64::INFINITY; 2];
        let mut high = [f64::NEG_INFINITY; 2];
        let mut top = f64::NEG_INFINITY;
        for corner in each.chunks_exact(3) {
            let local = place([corner[0], corner[1], corner[2]]);
            for axis in 0..2 {
                low[axis] = low[axis].min(local[axis]);
                high[axis] = high[axis].max(local[axis]);
            }
            top = top.max(local[2]);
        }
        if high[0] >= mins[0] && low[0] <= maxs[0] && high[1] >= mins[1] && low[1] <= maxs[1] {
            nearest = Some(nearest.map_or(top, |held| held.max(top)));
        }
    }
    if let Some(top) = nearest {
        near = near.min(-top);
    }
    let width = if maxs[0] - mins[0] == 0.0 { 1e-6 } else { maxs[0] - mins[0] };
    let tall = if maxs[1] - mins[1] == 0.0 { 1e-6 } else { maxs[1] - mins[1] };
    let deep = if far - near == 0.0 { 1e-6 } else { far - near };
    let mut ortho = [0.0; 16];
    ortho[0] = 2.0 / width;
    ortho[5] = 2.0 / tall;
    ortho[10] = -2.0 / deep;
    ortho[12] = -(maxs[0] + mins[0]) / width;
    ortho[13] = -(maxs[1] + mins[1]) / tall;
    ortho[14] = -(far + near) / deep;
    ortho[15] = 1.0;
    (view, ortho)
}

fn matrix_of(array: &PyReadonlyArray2<'_, f64>) -> PyResult<Mat4> {
    let slice = array.as_slice()?;
    slice
        .try_into()
        .map_err(|_| pyo3::exceptions::PyValueError::new_err("a matrix is 4 by 4 and contiguous"))
}

/// The eight corners, `(8, 3)`, of the slice of the camera's frustum between the window depths `near_frac` and `far_frac`; None where
/// the camera's matrices have no inverse.
#[pyfunction]
fn frustum_corners_world<'py>(
    py: Python<'py>,
    camera_view: PyReadonlyArray2<'py, f64>,
    camera_projection: PyReadonlyArray2<'py, f64>,
    near_frac: f64,
    far_frac: f64,
) -> PyResult<Option<Bound<'py, PyArray2<f64>>>> {
    let view = matrix_of(&camera_view)?;
    let projection = matrix_of(&camera_projection)?;
    Ok(frustum_corners(&view, &projection, near_frac, far_frac).map(|corners| {
        let flat: Vec<f64> = corners.iter().flatten().copied().collect();
        flat.into_pyarray(py).reshape([8, 3]).expect("24 floats make 8 corners")
    }))
}

/// A light's view and projection matrices.
type ViewAndProjection<'py> = (Bound<'py, PyArray2<f32>>, Bound<'py, PyArray2<f32>>);

/// The light view and orthographic projection, each `(4, 4)` float32, of the cascade that fits the slice `corners`, `(8, 3)`.
#[pyfunction]
#[pyo3(signature = (corners, direction, texel_snap, boxes=None))]
fn directional_cascade<'py>(
    py: Python<'py>,
    corners: PyReadonlyArray2<'py, f64>,
    direction: [f64; 3],
    texel_snap: f64,
    boxes: Option<PyReadonlyArray3<'py, f64>>,
) -> PyResult<ViewAndProjection<'py>> {
    let flat = corners.as_slice()?;
    let mut held = [[0.0; 3]; 8];
    if flat.len() != 24 {
        return Err(pyo3::exceptions::PyValueError::new_err("a slice has eight corners"));
    }
    for (number, corner) in held.iter_mut().enumerate() {
        *corner = [flat[number * 3], flat[number * 3 + 1], flat[number * 3 + 2]];
    }
    let boxes = match &boxes {
        Some(found) => found.as_slice()?,
        None => &[],
    };
    let (view, projection) = py.allow_threads(|| cascade(&held, direction, texel_snap, boxes));
    let to_f32 = |matrix: Mat4| -> Vec<f32> { matrix.iter().map(|value| *value as f32).collect() };
    Ok((
        to_f32(view).into_pyarray(py).reshape([4, 4])?,
        to_f32(projection).into_pyarray(py).reshape([4, 4])?,
    ))
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(frustum_corners_world, m)?)?;
    m.add_function(wrap_pyfunction!(directional_cascade, m)?)?;
    Ok(())
}
