//! The native loop of OpenGLContext's device pass.
//!
//! `view_runs` makes what a view draws of the static shapes of a `StaticStore`: each shape's model-view and
//! normal matrix, its instance record and the indirect record of its mesh's range, grouped into runs by the
//! run of the shape and the winding it has once placed.  The arithmetic is that of
//! `OpenGLContext/passes/webgpustore.py`, which tests compare it with.

mod lights;
mod record;
mod shadow;

use numpy::{IntoPyArray, PyArray1, PyArray2, PyReadonlyArray1, PyReadonlyArray2, PyReadonlyArray3, PyArrayMethods};
use pyo3::prelude::*;
use pyo3::types::PyBytes;
use std::collections::BTreeMap;

/// A matrix whose determinant is below this has no inverse here: its normal matrix is its own upper 3 by 3.
const SINGULAR: f64 = 1e-12;
/// The floats of a model-view, its normal matrix and the material half of an object block.
const HEAD: usize = 32;

#[pyfunction]
fn version() -> &'static str {
    env!("CARGO_PKG_VERSION")
}

/// What one run of a view collects.
#[derive(Default)]
struct Run {
    members: Vec<u32>,
    blocks: Vec<u8>,
    parts: Vec<u32>,
}

/// The model-view of the world matrix `world` seen through `view`, both row-vector: `world * view`.
fn model_view(world: &[f64], view: &[f64]) -> [f64; 16] {
    let mut made = [0.0; 16];
    for row in 0..4 {
        for column in 0..4 {
            let mut sum = 0.0;
            for k in 0..4 {
                sum += world[row * 4 + k] * view[k * 4 + column];
            }
            made[row * 4 + column] = sum;
        }
    }
    made
}

/// The normal matrix of a model-view as the draw records make it: the cofactors of its upper 3 by 3 over their
/// determinant, in float32 arithmetic of the float32 matrix's float64 values.
fn normal_matrix(modelview: &[f32; 16]) -> [f32; 16] {
    let m = |row: usize, column: usize| f64::from(modelview[row * 4 + column]);
    let mut cofactors = [[0.0f64; 3]; 3];
    for (row, (a, b)) in [(1usize, 2usize), (2, 0), (0, 1)].into_iter().enumerate() {
        cofactors[row][0] = m(a, 1) * m(b, 2) - m(a, 2) * m(b, 1);
        cofactors[row][1] = m(a, 2) * m(b, 0) - m(a, 0) * m(b, 2);
        cofactors[row][2] = m(a, 0) * m(b, 1) - m(a, 1) * m(b, 0);
    }
    let determinant = m(0, 0) * cofactors[0][0] + m(0, 1) * cofactors[0][1] + m(0, 2) * cofactors[0][2];
    let singular = determinant.abs() < SINGULAR;
    let mut padded = [0.0f32; 16];
    for row in 0..3 {
        for column in 0..3 {
            let value = if singular { m(row, column) } else { cofactors[row][column] / determinant };
            padded[row * 4 + column] = value as f32;
        }
    }
    padded[15] = 1.0;
    padded
}

/// Whether the sphere `sphere` (centre and radius in the shape's own space) of the shape placed by `world` is outside any of
/// the `planes` (`a, b, c, d` of a world-space plane, positive inside), after the shape's greatest scale.
fn outside(world: &[f64], sphere: &[f64], planes: &[f64]) -> bool {
    let (x, y, z) = (sphere[0], sphere[1], sphere[2]);
    let centre = [
        x * world[0] + y * world[4] + z * world[8] + world[12],
        x * world[1] + y * world[5] + z * world[9] + world[13],
        x * world[2] + y * world[6] + z * world[10] + world[14],
    ];
    let length = |at: usize| (world[at] * world[at] + world[at + 1] * world[at + 1] + world[at + 2] * world[at + 2]).sqrt();
    let reach = sphere[3] * length(0).max(length(4)).max(length(8));
    planes.chunks_exact(4).any(|plane| plane[0] * centre[0] + plane[1] * centre[1] + plane[2] * centre[2] + plane[3] < -reach)
}

/// How far in front of the eye the sphere of the shape placed by `world` is along `view`'s z axis: the nearer, the smaller.
fn depth(world: &[f64], sphere: &[f64], view: &[f64]) -> f64 {
    let (x, y, z) = (sphere[0], sphere[1], sphere[2]);
    let centre = [
        x * world[0] + y * world[4] + z * world[8] + world[12],
        x * world[1] + y * world[5] + z * world[9] + world[13],
        x * world[2] + y * world[6] + z * world[10] + world[14],
    ];
    -(centre[0] * view[2] + centre[1] * view[6] + centre[2] * view[10] + view[14])
}

/// The runs of the shapes in `slots` seen through `view`: for each, its kind (twice the run of its shapes, one
/// more where it is wound the other way), the positions in `slots` of its members, their instance records
/// (`HEAD` floats of matrices then `tail` floats of material) and their indirect records, the nearest shape's first.  A shape whose sphere
/// (`spheres`, four floats a column) is outside any of the world-space `planes` is left out.
#[pyfunction]
#[pyo3(signature = (worlds, tails, ranges, group, turned, slots, view, flipped, spheres, planes))]
#[allow(clippy::too_many_arguments, clippy::type_complexity)]
fn view_runs<'py>(
    py: Python<'py>,
    worlds: PyReadonlyArray3<'py, f64>,
    tails: PyReadonlyArray2<'py, f32>,
    ranges: PyReadonlyArray2<'py, u32>,
    group: PyReadonlyArray1<'py, i64>,
    turned: PyReadonlyArray1<'py, bool>,
    slots: PyReadonlyArray1<'py, i64>,
    view: PyReadonlyArray2<'py, f64>,
    flipped: bool,
    spheres: PyReadonlyArray2<'py, f64>,
    planes: PyReadonlyArray2<'py, f64>,
) -> PyResult<Vec<(i64, Bound<'py, PyArray1<u32>>, Bound<'py, PyBytes>, Bound<'py, PyArray2<u32>>)>> {
    let worlds = worlds.as_slice()?;
    let tails_all = tails.as_slice()?;
    let tail = tails.as_array().shape()[1];
    let ranges = ranges.as_slice()?;
    let group = group.as_slice()?;
    let turned = turned.as_slice()?;
    let slots = slots.as_slice()?;
    let view = view.as_slice()?;
    let spheres = spheres.as_slice()?;
    let planes = planes.as_slice()?;
    let made: BTreeMap<i64, Run> = py.allow_threads(|| {
        let mut runs: BTreeMap<i64, Run> = BTreeMap::new();
        let mut order: Vec<(f64, usize, usize)> = Vec::with_capacity(slots.len());
        for (position, &slot) in slots.iter().enumerate() {
            let slot = slot as usize;
            let world = &worlds[slot * 16..slot * 16 + 16];
            let sphere = &spheres[slot * 4..slot * 4 + 4];
            if !planes.is_empty() && outside(world, sphere, planes) {
                continue;
            }
            order.push((depth(world, sphere, view), position, slot));
        }
        order.sort_by(|a, b| a.0.partial_cmp(&b.0).unwrap_or(std::cmp::Ordering::Equal).then(a.1.cmp(&b.1)));
        for &(_, position, slot) in &order {
            let kind = 2 * group[slot] + i64::from(turned[slot] != flipped);
            let run = runs.entry(kind).or_default();
            let moved = model_view(&worlds[slot * 16..slot * 16 + 16], view);
            let mut head = [0.0f32; 16];
            for (to, from) in head.iter_mut().zip(moved.iter()) {
                *to = *from as f32;
            }
            let normal = normal_matrix(&head);
            for value in head.iter().chain(normal.iter()).chain(tails_all[slot * tail..(slot + 1) * tail].iter()) {
                run.blocks.extend_from_slice(&value.to_ne_bytes());
            }
            run.parts.extend_from_slice(&[
                ranges[slot * 3],
                1,
                ranges[slot * 3 + 1],
                ranges[slot * 3 + 2],
                run.members.len() as u32,
            ]);
            run.members.push(position as u32);
        }
        runs
    });
    let _ = HEAD;
    let mut found = Vec::with_capacity(made.len());
    for (kind, run) in made {
        let count = run.members.len();
        let parts = run.parts.into_pyarray(py).reshape([count, 5])?;
        found.push((kind, run.members.into_pyarray(py), PyBytes::new(py, &run.blocks), parts));
    }
    Ok(found)
}

#[pymodule]
fn opengl_render_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(version, m)?)?;
    m.add_function(wrap_pyfunction!(view_runs, m)?)?;
    m.add_function(wrap_pyfunction!(record::record_runs, m)?)?;
    m.add_function(wrap_pyfunction!(record::record_meshes, m)?)?;
    m.add_function(wrap_pyfunction!(record::record_mesh_set, m)?)?;
    m.add_function(wrap_pyfunction!(record::register_plan, m)?)?;
    m.add_function(wrap_pyfunction!(record::release_plans, m)?)?;
    m.add_function(wrap_pyfunction!(record::held_plans, m)?)?;
    m.add_function(wrap_pyfunction!(record::forget_device, m)?)?;
    m.add_function(wrap_pyfunction!(record::loaded_devices, m)?)?;
    lights::register(m)?;
    shadow::register(m)?;
    Ok(())
}
