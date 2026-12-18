//! The boxes a frame places and culls: the corners of each box in the world, and which boxes a set of frusta see.
//!
//! The arithmetic of `OpenGLContext/passes/webgpuscene.py` (`world_corners`) and `OpenGLContext/passes/webgpushadow.py`
//! (`inside_frusta`), which the tests compare it with.  A matrix is row-vector, a point `p` placed by `p * M`.

use numpy::{
    IntoPyArray, PyArray2, PyArray3, PyArrayMethods, PyReadonlyArray1, PyReadonlyArray2,
    PyReadonlyArray3, PyUntypedArrayMethods,
};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

/// The eight corners of each of `worlds`' places of a box in its own space: `local` is `(8, 3)` for one box that all share, or
/// `(n, 8, 3)` for one each, and `worlds` is `(n, 4, 4)`; the answer is `(n, 8, 3)`.
#[pyfunction]
fn world_corners<'py>(
    py: Python<'py>,
    local: PyReadonlyArray3<'py, f64>,
    worlds: PyReadonlyArray3<'py, f64>,
) -> PyResult<Bound<'py, PyArray3<f64>>> {
    let count = worlds.shape()[0];
    let shared = local.shape()[0] == 1;
    if local.shape()[1] != 8 || local.shape()[2] != 3 || (!shared && local.shape()[0] != count) {
        return Err(PyValueError::new_err(
            "local is (8, 3) boxes: one, or one for each world",
        ));
    }
    if worlds.shape()[1] != 4 || worlds.shape()[2] != 4 {
        return Err(PyValueError::new_err("a world is 4 by 4"));
    }
    let local = local.as_slice()?;
    let worlds = worlds.as_slice()?;
    let made = py.allow_threads(|| {
        let mut made = vec![0.0f64; count * 24];
        for (number, world) in worlds.chunks_exact(16).enumerate() {
            let own = if shared {
                &local[..24]
            } else {
                &local[number * 24..number * 24 + 24]
            };
            for corner in 0..8 {
                let (x, y, z) = (own[corner * 3], own[corner * 3 + 1], own[corner * 3 + 2]);
                for axis in 0..3 {
                    made[number * 24 + corner * 3 + axis] = x * world[axis]
                        + y * world[4 + axis]
                        + z * world[8 + axis]
                        + world[12 + axis];
                }
            }
        }
        made
    });
    made.into_pyarray(py).reshape([count, 8, 3])
}

/// Which of the `(n, 8, 3)` boxes each of `maps` frusta sees, as an `(maps, n)` array.
///
/// `linear` is `(3, 5 * maps)` and `offset` `(5 * maps,)`: for each map the five margins `w + x`, `w - x`, `w + y`, `w - y` and `w`
/// of a corner are its product with five columns of `linear` plus five of `offset`.  A box is out of a map where the greatest margin
/// of its corners is negative for any of the first four, or not above zero for the fifth.
#[pyfunction]
#[allow(clippy::neg_cmp_op_on_partial_ord)] // a comparison with no number is false, and its negation is what is wanted
fn boxes_inside<'py>(
    py: Python<'py>,
    corners: PyReadonlyArray3<'py, f64>,
    linear: PyReadonlyArray2<'py, f64>,
    offset: PyReadonlyArray1<'py, f64>,
) -> PyResult<Bound<'py, PyArray2<bool>>> {
    let count = corners.shape()[0];
    let columns = offset.len();
    if corners.shape()[1] != 8
        || corners.shape()[2] != 3
        || linear.shape() != [3, columns]
        || columns % 5 != 0
    {
        return Err(PyValueError::new_err(
            "corners are (n, 8, 3), linear (3, 5m) and offset (5m,)",
        ));
    }
    let maps = columns / 5;
    let corners = corners.as_slice()?;
    let linear = linear.as_slice()?;
    let offset = offset.as_slice()?;
    let seen = py.allow_threads(|| {
        let mut seen = vec![false; maps * count];
        let mut margins = vec![0.0f64; columns];
        for (number, boxed) in corners.chunks_exact(24).enumerate() {
            for (column, margin) in margins.iter_mut().enumerate() {
                let mut greatest = f64::NEG_INFINITY;
                for corner in boxed.chunks_exact(3) {
                    let value = corner[0] * linear[column]
                        + corner[1] * linear[columns + column]
                        + corner[2] * linear[2 * columns + column];
                    // numpy's maximum is a number only where both are: a corner with none makes the margin none.
                    greatest = if value.is_nan() || greatest.is_nan() {
                        f64::NAN
                    } else {
                        greatest.max(value)
                    };
                }
                *margin = greatest + offset[column];
            }
            for map in 0..maps {
                let own = &margins[map * 5..map * 5 + 5];
                let out = own[..4].iter().any(|margin| *margin < 0.0) || own[4] <= 0.0;
                seen[map * count + number] = !out;
            }
        }
        seen
    });
    seen.into_pyarray(py).reshape([maps, count])
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(world_corners, m)?)?;
    m.add_function(wrap_pyfunction!(boxes_inside, m)?)?;
    Ok(())
}
