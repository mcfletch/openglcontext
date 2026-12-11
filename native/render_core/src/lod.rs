//! The level each level-of-detail node of a frame draws for one viewer: `lod_levels`, the arithmetic of
//! `LevelColumns.levels_for` in `OpenGLContext/passes/levelchoice.py` and of the distances and scales it is given
//! (`viewer_distances`, `uniform_scales` and `Viewer.tangents` in `scenegraph/lod.py`), which the tests compare it with.

use numpy::{IntoPyArray, PyArray1, PyReadonlyArray1, PyReadonlyArray2, PyReadonlyArray3, PyUntypedArrayMethods};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

use crate::model_view;

/// The level of a node that draws nothing.
const CULLED: i64 = -1;
/// The least a distance is taken to be where something is divided by it.
const TINY: f64 = 1e-9;

/// `value`, or [`TINY`] where it is smaller; a value that is not a number stays one.
fn floored(value: f64) -> f64 {
    if value < TINY {
        TINY
    } else {
        value
    }
}

/// How coarse `level` is of a node with `levels` of them.
fn rank(level: i64, levels: i64) -> i64 {
    if level == CULLED {
        levels
    } else {
        level
    }
}

/// The level a node draws, given its plain answer and the answer a band's width toward the finer side.
fn held(plain: i64, eased: i64, current: i64, levels: i64, shown: bool) -> i64 {
    if shown && rank(plain, levels) > rank(current, levels) {
        if rank(current, levels) >= rank(eased, levels) {
            current
        } else {
            eased
        }
    } else {
        plain
    }
}

/// The level of each node for a viewer whose `view` is the row-vector world-to-eye matrix.  `worlds` place the nodes,
/// `centres` are what their distances are measured to, `coverage` says which choose by the share of the window they
/// cover and the others by distance, `levels` how many each has, `band` its hysteresis, `radius` its radius,
/// `thresholds` its row of coverages or ranges, `empty` that it has none, `current` the level it draws and `shown`
/// that it has drawn one.  -1 is no level.
#[pyfunction]
#[allow(clippy::too_many_arguments)] // a column each
fn lod_levels<'py>(
    py: Python<'py>,
    worlds: PyReadonlyArray3<'py, f64>,
    view: PyReadonlyArray2<'py, f64>,
    tangent: f64,
    orthographic: bool,
    centres: PyReadonlyArray2<'py, f64>,
    coverage: PyReadonlyArray1<'py, bool>,
    levels: PyReadonlyArray1<'py, i64>,
    band: PyReadonlyArray1<'py, f64>,
    radius: PyReadonlyArray1<'py, f64>,
    thresholds: PyReadonlyArray2<'py, f64>,
    empty: PyReadonlyArray1<'py, bool>,
    current: PyReadonlyArray1<'py, i64>,
    shown: PyReadonlyArray1<'py, bool>,
) -> PyResult<Bound<'py, PyArray1<i64>>> {
    let count = worlds.shape()[0];
    let widest = thresholds.shape()[1];
    if worlds.shape()[1..] != [4, 4]
        || view.shape() != [4, 4]
        || centres.shape() != [count, 3]
        || thresholds.shape()[0] != count
        || widest == 0
        || [coverage.len(), levels.len(), band.len(), radius.len(), empty.len(), current.len(), shown.len()].iter().any(|held| *held != count)
    {
        return Err(PyValueError::new_err("each node has a place, a centre and a row of each column"));
    }
    let (worlds, view, centres) = (worlds.as_slice()?, view.as_slice()?, centres.as_slice()?);
    let (coverage, levels, band, radius) = (coverage.as_slice()?, levels.as_slice()?, band.as_slice()?, radius.as_slice()?);
    let (thresholds, empty, current, shown) = (thresholds.as_slice()?, empty.as_slice()?, current.as_slice()?, shown.as_slice()?);
    let mut chosen = Vec::with_capacity(count);
    for (at, world) in worlds.chunks_exact(16).enumerate() {
        let placed = model_view(world, view);
        let centre = &centres[3 * at..3 * at + 3];
        let eye: [f64; 3] = std::array::from_fn(|j| centre[0] * placed[j] + centre[1] * placed[4 + j] + centre[2] * placed[8 + j] + placed[12 + j]);
        let distance = (eye[0] * eye[0] + eye[1] * eye[1] + eye[2] * eye[2]).sqrt();
        let row = &thresholds[widest * at..widest * (at + 1)];
        let (count_of, now, was_shown) = (levels[at], current[at], shown[at]);
        let level = if coverage[at] {
            let mut scale = 0.0f64;
            for axis in 0..3 {
                let along = &placed[4 * axis..4 * axis + 3];
                let length = (along[0] * along[0] + along[1] * along[1] + along[2] * along[2]).sqrt();
                if length > scale || length.is_nan() {
                    scale = length;
                }
            }
            let reach = radius[at] * scale;
            if reach <= 0.0 {
                now
            } else {
                let seen = if orthographic { tangent / floored(distance) } else { tangent };
                let ratio = reach / floored(distance * seen);
                let covered = if distance <= reach || ratio > 1.0 { 1.0 } else { ratio };
                let by = |share: f64| {
                    if empty[at] {
                        return 0;
                    }
                    let past = row.iter().filter(|threshold| share < **threshold).count() as i64;
                    if past >= count_of {
                        CULLED
                    } else {
                        past
                    }
                };
                held(by(covered), by(covered / (1.0 - band[at])), now, count_of, was_shown)
            }
        } else {
            let by = |far: f64| {
                if empty[at] {
                    return 0;
                }
                let past = row.iter().take_while(|threshold| far >= **threshold).count() as i64;
                past.min(count_of - 1)
            };
            held(by(distance), by(distance / (1.0 + band[at])), now, count_of, was_shown)
        };
        chosen.push(level);
    }
    Ok(chosen.into_pyarray(py))
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(lod_levels, m)?)?;
    Ok(())
}
