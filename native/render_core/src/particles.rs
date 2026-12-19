//! The step of a particle pool: `pool_drift`, `pool_move` and `pool_age`, the arithmetic of `ParticlePool.step` in
//! `OpenGLContext/scenegraph/particlesim.py` over the pool's own float32 arrays, which the tests compare it with
//! bit for bit.  The models of a step (a wind, a bounds) run between the calls, in Python.  `pool_instances` writes
//! the rows of the instance buffer from the same arrays.

use numpy::{PyReadonlyArray1, PyReadwriteArray1, PyReadwriteArray2, PyUntypedArrayMethods};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

/// The rows `0..live` of an `(n, 3)` array, as the floats they are.
fn rows<'a>(held: &'a mut PyReadwriteArray2<'_, f32>, live: usize, what: &str) -> PyResult<&'a mut [f32]> {
    if held.shape()[1] != 3 || held.shape()[0] < live {
        return Err(PyValueError::new_err(format!("{what} has a row of 3 floats for each of the {live} living particles")));
    }
    let all = held.as_slice_mut()?;
    Ok(&mut all[..3 * live])
}

/// One float per living particle.
fn column<'a>(held: &'a mut PyReadwriteArray1<'_, f32>, live: usize, what: &str) -> PyResult<&'a mut [f32]> {
    if held.len() < live {
        return Err(PyValueError::new_err(format!("{what} has a float for each of the {live} living particles")));
    }
    Ok(&mut held.as_slice_mut()?[..live])
}

/// Lose `drag` of the velocity as an exponential decay (`factor` is `exp(-drag * dt)`), and add the gravity's share of `dt`,
/// which pulls each particle by its `scale` (a scale of 1 everywhere where there is none).
#[pyfunction]
#[pyo3(signature = (velocity, live, dt, factor=None, gravity=None, scale=None))]
fn pool_drift(
    mut velocity: PyReadwriteArray2<'_, f32>,
    live: usize,
    dt: f64,
    factor: Option<f64>,
    gravity: Option<[f64; 3]>,
    scale: Option<PyReadonlyArray1<'_, f32>>,
) -> PyResult<()> {
    let velocity = rows(&mut velocity, live, "the velocity")?;
    if let Some(factor) = factor {
        let factor = factor as f32;
        for value in velocity.iter_mut() {
            *value *= factor;
        }
    }
    if let Some(gravity) = gravity {
        let dt = dt as f32;
        let pull = [gravity[0] as f32 * dt, gravity[1] as f32 * dt, gravity[2] as f32 * dt];
        match scale {
            None => {
                for row in velocity.chunks_exact_mut(3) {
                    for axis in 0..3 {
                        row[axis] += pull[axis];
                    }
                }
            }
            Some(scale) => {
                let scale = scale.as_slice()?;
                if scale.len() < live {
                    return Err(PyValueError::new_err(format!("the scale has a float for each of the {live} living particles")));
                }
                for (row, share) in velocity.chunks_exact_mut(3).zip(scale.iter()) {
                    for axis in 0..3 {
                        row[axis] += pull[axis] * *share;
                    }
                }
            }
        }
    }
    Ok(())
}

/// Keep where the particles were in `previous` and move them by their velocity over `dt`.
#[pyfunction]
fn pool_move(
    mut position: PyReadwriteArray2<'_, f32>,
    mut previous: PyReadwriteArray2<'_, f32>,
    mut velocity: PyReadwriteArray2<'_, f32>,
    live: usize,
    dt: f64,
) -> PyResult<()> {
    let (position, previous, velocity) = (
        rows(&mut position, live, "the position")?,
        rows(&mut previous, live, "the previous position")?,
        rows(&mut velocity, live, "the velocity")?,
    );
    let dt = dt as f32;
    previous.copy_from_slice(position);
    for (place, speed) in position.iter_mut().zip(velocity.iter()) {
        *place += *speed * dt;
    }
    Ok(())
}

/// Turn and age the particles by `dt`, move the survivors (those whose age is below their lifetime) down over the dead,
/// write the lowest and highest corner of what is left to `extent` (2 by 3), and answer how many are left.
#[pyfunction]
#[allow(clippy::too_many_arguments)] // a column each
fn pool_age(
    mut position: PyReadwriteArray2<'_, f32>,
    mut velocity: PyReadwriteArray2<'_, f32>,
    mut age: PyReadwriteArray1<'_, f32>,
    mut lifetime: PyReadwriteArray1<'_, f32>,
    mut size: PyReadwriteArray1<'_, f32>,
    mut scale: PyReadwriteArray1<'_, f32>,
    mut rotation: PyReadwriteArray1<'_, f32>,
    mut spin: PyReadwriteArray1<'_, f32>,
    mut random: PyReadwriteArray1<'_, f32>,
    mut extent: PyReadwriteArray2<'_, f32>,
    live: usize,
    dt: f64,
) -> PyResult<usize> {
    let (position, velocity) = (rows(&mut position, live, "the position")?, rows(&mut velocity, live, "the velocity")?);
    let (age, lifetime, size) = (column(&mut age, live, "the age")?, column(&mut lifetime, live, "the lifetime")?, column(&mut size, live, "the size")?);
    let scale = column(&mut scale, live, "the scale")?;
    let (rotation, spin, random) = (column(&mut rotation, live, "the rotation")?, column(&mut spin, live, "the spin")?, column(&mut random, live, "the random")?);
    if extent.shape() != [2, 3] {
        return Err(PyValueError::new_err("the extent is 2 rows of 3"));
    }
    let dt = dt as f32;
    for (turn, rate) in rotation.iter_mut().zip(spin.iter()) {
        *turn += *rate * dt;
    }
    for years in age.iter_mut() {
        *years += dt;
    }
    let mut left = 0;
    for at in 0..live {
        if age[at] < lifetime[at] {
            if left != at {
                position.copy_within(3 * at..3 * at + 3, 3 * left);
                velocity.copy_within(3 * at..3 * at + 3, 3 * left);
                age[left] = age[at];
                lifetime[left] = lifetime[at];
                size[left] = size[at];
                scale[left] = scale[at];
                rotation[left] = rotation[at];
                spin[left] = spin[at];
                random[left] = random[at];
            }
            left += 1;
        }
    }
    if left > 0 {
        let corners = extent.as_slice_mut()?;
        for axis in 0..3 {
            let (mut low, mut high) = (position[axis], position[axis]);
            for row in position[..3 * left].chunks_exact(3) {
                let value = row[axis];
                // a value that is not a number makes the extent one, as it does the array's own minimum
                if value < low || value.is_nan() {
                    low = value;
                }
                if value > high || value.is_nan() {
                    high = value;
                }
            }
            corners[axis] = low;
            corners[3 + axis] = high;
        }
    }
    Ok(left)
}

/// The floats in a row of the instance buffer: position (3), size, rotation, life, random, frame, colour (4), velocity (3), one spare.
const ROW: usize = 16;

/// Write a row for each of the `live` particles into `out`: where it is, its size and rotation, how far through its life it is
/// (`age / lifetime`), its random number, frame 0, white where `white` and the velocity.  The colour and the frame of a particle that has
/// them are written over the rows by the caller.
#[pyfunction]
#[allow(clippy::too_many_arguments)] // a column each
fn pool_instances(
    mut out: PyReadwriteArray2<'_, f32>,
    mut position: PyReadwriteArray2<'_, f32>,
    mut velocity: PyReadwriteArray2<'_, f32>,
    mut size: PyReadwriteArray1<'_, f32>,
    mut rotation: PyReadwriteArray1<'_, f32>,
    mut age: PyReadwriteArray1<'_, f32>,
    mut lifetime: PyReadwriteArray1<'_, f32>,
    mut random: PyReadwriteArray1<'_, f32>,
    live: usize,
    white: bool,
) -> PyResult<()> {
    if out.shape()[1] != ROW || out.shape()[0] < live {
        return Err(PyValueError::new_err(format!("the rows have {ROW} floats for each of the {live} living particles")));
    }
    let (position, velocity) = (rows(&mut position, live, "the position")?, rows(&mut velocity, live, "the velocity")?);
    let (size, rotation, age) = (column(&mut size, live, "the size")?, column(&mut rotation, live, "the rotation")?, column(&mut age, live, "the age")?);
    let (lifetime, random) = (column(&mut lifetime, live, "the lifetime")?, column(&mut random, live, "the random")?);
    let out = &mut out.as_slice_mut()?[..ROW * live];
    for (at, row) in out.chunks_exact_mut(ROW).enumerate() {
        row[0..3].copy_from_slice(&position[3 * at..3 * at + 3]);
        row[3] = size[at];
        row[4] = rotation[at];
        row[5] = age[at] / lifetime[at];
        row[6] = random[at];
        row[7] = 0.0;
        if white {
            row[8..12].fill(1.0);
        }
        row[12..15].copy_from_slice(&velocity[3 * at..3 * at + 3]);
    }
    Ok(())
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    // The step takes the scale of each particle; a library built without it steps in NumPy.
    m.add("POOL_SCALES", true)?;
    m.add_function(wrap_pyfunction!(pool_drift, m)?)?;
    m.add_function(wrap_pyfunction!(pool_move, m)?)?;
    m.add_function(wrap_pyfunction!(pool_age, m)?)?;
    m.add_function(wrap_pyfunction!(pool_instances, m)?)?;
    Ok(())
}
