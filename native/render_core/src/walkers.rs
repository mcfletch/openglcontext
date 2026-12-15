//! One step of the walkers of `OpenGLContext/character/routes.py`: `walkers_step` moves every figure along its route and
//! settles what it is doing, the arithmetic of `Walkers.step`, whose NumPy form the tests compare it with.

use numpy::{PyReadonlyArray1, PyReadonlyArray2, PyReadwriteArray1, PyReadwriteArray2, PyUntypedArrayMethods};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use std::f64::consts::PI;

const WALKING: i8 = 0;
const WAITING: i8 = 1;
const TURNING: i8 = 2;
/// Metres from the end of an open route within which a figure stops there.
const ARRIVED: f64 = 0.03;
/// The columns of a segment: where it starts (x, z), what it spans (x, z), the station it begins at, its length and heading.
const SEGMENT: usize = 7;
/// The columns of a route: its length, whether it is closed, and whether a figure at its end starts again at the other.
const ROUTE: usize = 3;

/// NumPy's remainder, which has the divisor's sign.
fn modulo(a: f64, b: f64) -> f64 {
    let m = a % b;
    if m != 0.0 {
        if (b < 0.0) != (m < 0.0) {
            m + b
        } else {
            m
        }
    } else {
        0.0f64.copysign(b)
    }
}

/// NumPy's clip, which passes a value that is not a number through.
fn clip(value: f64, low: f64, high: f64) -> f64 {
    let raised = if value < low { low } else { value };
    if raised > high {
        high
    } else {
        raised
    }
}

/// An angle brought into `[-pi, pi)`.
fn wrap(angle: f64) -> f64 {
    modulo(angle + PI, 2.0 * PI) - PI
}

/// The routes: the segments of all of them end to end, `offsets[r]..offsets[r + 1]` those of route `r`.
struct Routes<'a> {
    segments: &'a [f64],
    offsets: &'a [i64],
    routes: &'a [f64],
}

impl Routes<'_> {
    fn length(&self, route: usize) -> f64 {
        self.routes[route * ROUTE]
    }

    fn closed(&self, route: usize) -> bool {
        self.routes[route * ROUTE + 1] != 0.0
    }

    fn wraps(&self, route: usize) -> bool {
        self.routes[route * ROUTE + 2] != 0.0
    }

    /// `(x, z, heading)` at `station` metres along `route`.
    fn sample(&self, route: usize, station: f64) -> (f64, f64, f64) {
        let length = self.length(route);
        let s = if self.closed(route) { modulo(station, length) } else { clip(station, 0.0, length) };
        let held = &self.segments[self.offsets[route] as usize * SEGMENT..self.offsets[route + 1] as usize * SEGMENT];
        let count = held.len() / SEGMENT;
        // The segment is the last that begins at or before the station; one that is not a number is past them all.
        let (mut low, mut high) = (0, count);
        while low < high {
            let middle = (low + high) / 2;
            if s < held[middle * SEGMENT + 4] {
                high = middle;
            } else {
                low = middle + 1;
            }
        }
        let at = &held[low.saturating_sub(1) * SEGMENT..];
        let span = if at[5] > 0.0 { at[5] } else { 1.0 };
        let along = (s - at[4]) / span;
        (at[0] + at[2] * along, at[1] + at[3] * along, at[6])
    }

    /// Metres to the end of an open route that is walked back, going `direction`; infinity where there is no such end.
    fn remaining(&self, route: usize, station: f64, direction: i8) -> f64 {
        if self.closed(route) || self.wraps(route) {
            return f64::INFINITY;
        }
        if direction > 0 {
            self.length(route) - station
        } else {
            station
        }
    }
}

/// How the walkers move, read from the attributes of a `Walkers`.
#[derive(FromPyObject)]
pub struct Ways {
    turn_rate: f64,
    turn_gait: f64,
    fade: f64,
    side_rate: f64,
    #[pyo3(attribute("FOLLOW_GAP"))]
    follow_gap: f64,
    #[pyo3(attribute("FOLLOW_LOOK"))]
    follow_look: f64,
    #[pyo3(attribute("FOLLOW_WIDTH"))]
    follow_width: f64,
}

/// Move every walker on by `dt` seconds; the rows that came to the end of an open route in this step, in their order, which
/// the caller gives a time to wait.  `walked` and `turned` arrive saying which walkers are new, and leave saying which
/// moved and which changed their heading.
#[pyfunction]
#[allow(clippy::too_many_arguments)]
#[allow(clippy::neg_cmp_op_on_partial_ord)] // a side that is not a number is not within the width
fn walkers_step(
    py: Python<'_>,
    dt: f64,
    ways: Ways,
    segments: PyReadonlyArray2<'_, f64>,
    offsets: PyReadonlyArray1<'_, i64>,
    routes: PyReadonlyArray2<'_, f64>,
    route: PyReadonlyArray1<'_, i32>,
    lane: PyReadonlyArray1<'_, f64>,
    pace: PyReadonlyArray1<'_, f64>,
    mut station: PyReadwriteArray1<'_, f64>,
    mut direction: PyReadwriteArray1<'_, i8>,
    mut side: PyReadwriteArray1<'_, f64>,
    mut position: PyReadwriteArray2<'_, f64>,
    mut heading: PyReadwriteArray1<'_, f64>,
    mut goal: PyReadwriteArray1<'_, f64>,
    mut moving: PyReadwriteArray1<'_, f64>,
    mut speed: PyReadwriteArray1<'_, f64>,
    mut timer: PyReadwriteArray1<'_, f64>,
    mut state: PyReadwriteArray1<'_, i8>,
    mut walked: PyReadwriteArray1<'_, bool>,
    mut turned: PyReadwriteArray1<'_, bool>,
) -> PyResult<Vec<usize>> {
    let short = || PyValueError::new_err("the walkers' arrays are one row a walker, and the routes' are laid end to end");
    let count = route.len();
    if segments.shape()[1] != SEGMENT || routes.shape()[1] != ROUTE || offsets.len() != routes.shape()[0] + 1 || position.shape() != [count, 2] {
        return Err(short());
    }
    let held = Routes { segments: segments.as_slice()?, offsets: offsets.as_slice()?, routes: routes.as_slice()? };
    let total = (held.segments.len() / SEGMENT) as i64;
    if held.offsets.windows(2).any(|pair| pair[0] < 0 || pair[1] <= pair[0] || pair[1] > total) {
        return Err(PyValueError::new_err("each route has a segment of its own"));
    }
    let route = route.as_slice()?;
    let number_of_routes = held.routes.len() / ROUTE;
    if let Some(wrong) = route.iter().find(|r| **r < 0 || **r as usize >= number_of_routes) {
        return Err(PyValueError::new_err(format!("there is no route {wrong} among {number_of_routes}")));
    }
    let lane = lane.as_slice()?;
    let pace = pace.as_slice()?;
    let station = station.as_slice_mut()?;
    let direction = direction.as_slice_mut()?;
    let side = side.as_slice_mut()?;
    let position = position.as_slice_mut()?;
    let heading = heading.as_slice_mut()?;
    let goal = goal.as_slice_mut()?;
    let moving = moving.as_slice_mut()?;
    let speed = speed.as_slice_mut()?;
    let timer = timer.as_slice_mut()?;
    let state = state.as_slice_mut()?;
    let walked = walked.as_slice_mut()?;
    let turned = turned.as_slice_mut()?;
    let rows = [
        lane.len(), pace.len(), station.len(), direction.len(), side.len(), heading.len(), goal.len(), moving.len(), speed.len(), timer.len(),
        state.len(), walked.len(), turned.len(),
    ];
    if rows.iter().any(|each| *each != count) {
        return Err(short());
    }
    Ok(py.allow_threads(|| {
        let away = |direction: i8| if direction > 0 { 0.0 } else { PI };
        // Those that have waited long enough turn to face back along the route.
        for i in 0..count {
            timer[i] -= dt;
            if state[i] == WAITING && timer[i] <= 0.0 {
                direction[i] = -direction[i];
                let (_x, _z, tangent) = held.sample(route[i] as usize, station[i]);
                goal[i] = wrap(tangent + away(direction[i]));
                state[i] = TURNING;
            }
        }
        for i in 0..count {
            if state[i] != TURNING {
                continue;
            }
            let delta = wrap(goal[i] - heading[i]);
            let limit = ways.turn_rate * dt;
            heading[i] = wrap(heading[i] + clip(delta, -limit, limit));
            if delta != 0.0 {
                turned[i] = true;
            }
            if delta.abs() <= limit {
                heading[i] = goal[i];
                state[i] = WALKING;
            }
        }
        // The speed each is held to by the one ahead of it and by the end of its route, all read before any walk weight moves.
        let fade = ways.fade.max(1e-6);
        let caps: Vec<f64> = (0..count)
            .map(|i| {
                let r = route[i] as usize;
                let mut cap = f64::INFINITY;
                if count > 1 {
                    for j in 0..count {
                        if route[j] != route[i] || direction[j] != direction[i] || state[j] != WALKING || !((side[i] - side[j]).abs() < ways.follow_width) {
                            continue;
                        }
                        let mut gap = (station[j] - station[i]) * f64::from(direction[i]);
                        if held.closed(r) {
                            gap = modulo(gap, held.length(r));
                        }
                        if gap > 0.0 && gap < ways.follow_gap + ways.follow_look {
                            cap = cap.min((gap - ways.follow_gap).max(0.0) / fade);
                        }
                    }
                }
                let end = held.remaining(r, station[i], direction[i]) / fade;
                if cap.is_nan() || end.is_nan() {
                    f64::NAN
                } else {
                    cap.min(end)
                }
            })
            .collect();
        let limit = if ways.fade > 0.0 { dt / ways.fade } else { f64::INFINITY };
        let mut arrived = Vec::new();
        for i in 0..count {
            let wanted = match state[i] {
                WALKING => {
                    // A walker whose pace is zero goes nowhere, so its walk has no weight.
                    let share = if pace[i] > 0.0 { caps[i] / pace[i] } else { 0.0 };
                    if share.is_nan() || share < 1.0 {
                        share
                    } else {
                        1.0
                    }
                }
                TURNING => ways.turn_gait,
                _ => 0.0,
            };
            moving[i] += clip(wanted - moving[i], -limit, limit);
            speed[i] = if state[i] == WALKING { pace[i] * moving[i] } else { 0.0 };

            let r = route[i] as usize;
            let distance = f64::from(direction[i]) * speed[i] * dt;
            walked[i] |= distance != 0.0;
            let reached = station[i] + distance;
            let length = held.length(r);
            station[i] = if held.closed(r) || held.wraps(r) { modulo(reached, length) } else { clip(reached, 0.0, length) };

            let across = clip(lane[i] * f64::from(direction[i]) - side[i], -ways.side_rate * dt, ways.side_rate * dt);
            walked[i] |= across != 0.0;
            side[i] += across;

            if state[i] == WALKING && held.remaining(r, station[i], direction[i]) < ARRIVED {
                station[i] = if direction[i] > 0 { length } else { 0.0 };
                state[i] = WAITING;
                walked[i] = true;
                arrived.push(i);
            }

            let (x, z, tangent) = held.sample(r, station[i]);
            let found = (x + side[i] * -tangent.cos(), z + side[i] * tangent.sin());
            walked[i] |= found.0 != position[2 * i] || found.1 != position[2 * i + 1];
            position[2 * i] = found.0;
            position[2 * i + 1] = found.1;
            if state[i] == WALKING {
                let faced = wrap(tangent + away(direction[i]));
                turned[i] |= faced != heading[i];
                heading[i] = faced;
            }
        }
        arrived
    }))
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(walkers_step, m)?)?;
    Ok(())
}
