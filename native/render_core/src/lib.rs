//! The native loop of OpenGLContext's device pass.
//!
//! `view_runs` makes what a view draws of the static shapes of a `StaticStore`: each shape's model-view and
//! normal matrix, its instance record and the indirect record of its mesh's range, grouped into runs by the
//! run of the shape and the winding it has once placed.  The arithmetic is that of
//! `OpenGLContext/passes/webgpustore.py`, which tests compare it with.

mod boxes;
mod lights;
mod lod;
mod particles;
mod record;
mod shadow;
mod tape;
mod walkers;

use numpy::{IntoPyArray, PyArray1, PyArray2, PyArrayMethods, PyReadonlyArray1, PyReadonlyArray2, PyReadonlyArray3, PyUntypedArrayMethods};
use pyo3::exceptions::{PyIndexError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::PyBytes;
use std::collections::BTreeMap;

/// A matrix whose determinant is below this has no inverse here: its normal matrix is its own upper 3 by 3.
const SINGULAR: f64 = 1e-12;
/// The floats of a model-view, its normal matrix and the material half of an object block.
const HEAD: usize = 32;

/// The interface the engine calls (`OpenGLContext.nativecore.INTERFACE`): raised, here and there together, whenever a
/// function of this module is added, removed or changes its arguments or its answer, so the engine refuses a core built
/// from older sources.
const INTERFACE: u32 = 3;

#[pyfunction]
fn version() -> &'static str {
    env!("CARGO_PKG_VERSION")
}

/// What one run of a view collects.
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
#[allow(clippy::neg_cmp_op_on_partial_ord)] // a comparison with no number is false, and its negation is what is wanted
fn outside(world: &[f64], sphere: &[f64], planes: &[f64]) -> bool {
    let (x, y, z) = (sphere[0], sphere[1], sphere[2]);
    let centre = [
        x * world[0] + y * world[4] + z * world[8] + world[12],
        x * world[1] + y * world[5] + z * world[9] + world[13],
        x * world[2] + y * world[6] + z * world[10] + world[14],
    ];
    let length = |at: usize| (world[at] * world[at] + world[at + 1] * world[at + 1] + world[at + 2] * world[at + 2]).sqrt();
    let reach = sphere[3] * length(0).max(length(4)).max(length(8));
    // A sphere that is not wholly inside every plane is outside: one with no number for its place or its reach is outside too.
    planes.chunks_exact(4).any(|plane| !(plane[0] * centre[0] + plane[1] * centre[1] + plane[2] * centre[2] + plane[3] >= -reach))
}

/// A number that orders as distances along the view's axis do, nearest first: equal for equal distances (the two zeroes
/// among them), and greatest, and equal, for a distance that is not a number.
fn distance_key(distance: f64) -> u64 {
    if distance.is_nan() {
        return u64::MAX;
    }
    // Adding zero makes a negative zero positive.  A float's bits order as its value does once a negative number's are all
    // turned over and a positive number's sign bit is set.
    let bits = (distance + 0.0).to_bits();
    if bits >> 63 == 1 {
        !bits
    } else {
        bits | (1 << 63)
    }
}

/// The bytes of floats, in the machine's order.
fn bytes_of(values: &[f32]) -> &[u8] {
    // SAFETY: every byte of an f32 is initialised, u8 needs no alignment, and the slice borrows `values`.
    unsafe { std::slice::from_raw_parts(values.as_ptr().cast::<u8>(), std::mem::size_of_val(values)) }
}

/// The columns of `view_runs` have a row for each of `count` shapes, and a slot is one of them.
#[allow(clippy::too_many_arguments)] // the length of each column
fn check_columns(
    count: usize, tails: usize, ranges: usize, group: usize, turned: usize, spheres: usize, view: usize, planes: usize, slots: &[i64],
) -> PyResult<()> {
    let short = |name: &str, held: usize, wanted: usize| -> PyResult<()> {
        if held < wanted {
            return Err(PyValueError::new_err(format!("{name} has {held} rows for {count} shapes")));
        }
        Ok(())
    };
    short("tails", tails, count)?;
    short("ranges", ranges / 3, count)?;
    short("group", group, count)?;
    short("turned", turned, count)?;
    short("spheres", spheres / 4, count)?;
    if view != 16 {
        return Err(PyValueError::new_err("the view is a 4 by 4 matrix"));
    }
    if planes % 4 != 0 {
        return Err(PyValueError::new_err("the planes are four numbers each"));
    }
    if let Some(slot) = slots.iter().find(|slot| **slot < 0 || **slot as usize >= count) {
        return Err(PyIndexError::new_err(format!("slot {slot} is not one of the {count} shapes")));
    }
    Ok(())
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
    let worlds_shape = [worlds.shape()[0], worlds.shape()[1], worlds.shape()[2]];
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
    let shape = worlds_shape;
    if shape[1] != 4 || shape[2] != 4 {
        return Err(PyValueError::new_err("each world is a 4 by 4 matrix"));
    }
    if slots.len() > u32::MAX as usize || shape[0] > u32::MAX as usize {
        return Err(PyValueError::new_err("a view holds fewer than 2^32 shapes"));
    }
    check_columns(
        shape[0], tails_all.len() / tail.max(1), ranges.len(), group.len(), turned.len(), spheres.len(), view.len(), planes.len(), slots)?;
    let made: BTreeMap<i64, Run> = py.allow_threads(|| {
        // The shapes in view with their distance as a key that orders as the distances do, and what each run will hold.
        let mut order: Vec<(u64, u32, u32, i64)> = Vec::with_capacity(slots.len());
        let mut sizes: BTreeMap<i64, usize> = BTreeMap::new();
        // Shapes of one run often follow one another, so the count of the last is kept out of the map.
        let (mut last, mut counted) = (None::<i64>, 0usize);
        for (position, &slot) in slots.iter().enumerate() {
            let at = slot as usize;
            let world = &worlds[at * 16..at * 16 + 16];
            let sphere = &spheres[at * 4..at * 4 + 4];
            if !planes.is_empty() && outside(world, sphere, planes) {
                continue;
            }
            let kind = 2 * group[at] + i64::from(turned[at] != flipped);
            if last != Some(kind) {
                if let Some(held) = last {
                    *sizes.entry(held).or_default() += counted;
                }
                (last, counted) = (Some(kind), 0);
            }
            counted += 1;
            order.push((distance_key(depth(world, sphere, view)), position as u32, slot as u32, kind));
        }
        if let Some(held) = last {
            *sizes.entry(held).or_default() += counted;
        }
        // A position is one shape's, so no two keys are equal and the order does not depend on how they are sorted.
        order.sort_unstable_by_key(|each| (each.0, each.1));
        let record = (HEAD + tail) * 4;
        let mut runs: BTreeMap<i64, Run> = sizes
            .into_iter()
            .map(|(kind, count)| {
                (kind, Run { members: Vec::with_capacity(count), blocks: Vec::with_capacity(count * record), parts: Vec::with_capacity(count * 5) })
            })
            .collect();
        for &(_, position, slot, kind) in &order {
            let slot = slot as usize;
            // Every kind in the order was counted into the map.
            let Some(run) = runs.get_mut(&kind) else { continue };
            let moved = model_view(&worlds[slot * 16..slot * 16 + 16], view);
            let mut head = [0.0f32; 16];
            for (to, from) in head.iter_mut().zip(moved.iter()) {
                *to = *from as f32;
            }
            let normal = normal_matrix(&head);
            run.blocks.extend_from_slice(bytes_of(&head));
            run.blocks.extend_from_slice(bytes_of(&normal));
            run.blocks.extend_from_slice(bytes_of(&tails_all[slot * tail..(slot + 1) * tail]));
            run.parts.extend_from_slice(&[
                ranges[slot * 3],
                1,
                ranges[slot * 3 + 1],
                ranges[slot * 3 + 2],
                run.members.len() as u32,
            ]);
            run.members.push(position);
        }
        runs
    });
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
    m.add("INTERFACE", INTERFACE)?;
    m.add_function(wrap_pyfunction!(view_runs, m)?)?;
    m.add_function(wrap_pyfunction!(record::record_runs, m)?)?;
    m.add("RUN_BUFFERS", record::RUN_BUFFERS)?;
    m.add_function(wrap_pyfunction!(record::record_meshes, m)?)?;
    m.add_function(wrap_pyfunction!(record::record_mesh_set, m)?)?;
    m.add_function(wrap_pyfunction!(record::record_mesh_rows, m)?)?;
    m.add_function(wrap_pyfunction!(record::record_run_rows, m)?)?;
    m.add_function(wrap_pyfunction!(tape::record_tape, m)?)?;
    m.add_function(wrap_pyfunction!(record::register_plan, m)?)?;
    m.add_function(wrap_pyfunction!(record::release_plans, m)?)?;
    m.add_function(wrap_pyfunction!(record::held_plans, m)?)?;
    m.add_function(wrap_pyfunction!(record::forget_device, m)?)?;
    m.add_function(wrap_pyfunction!(record::loaded_devices, m)?)?;
    boxes::register(m)?;
    lights::register(m)?;
    lod::register(m)?;
    particles::register(m)?;
    shadow::register(m)?;
    walkers::register(m)?;
    Ok(())
}
