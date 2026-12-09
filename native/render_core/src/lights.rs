//! The tile lists of a view's lights: `tile_lists` lays the lights that cover each tile end to end, the arithmetic of
//! `bin_rows` in `OpenGLContext/passes/webgpulights.py`, whose NumPy form the tests compare it with.

use numpy::{IntoPyArray, PyArray1, PyReadonlyArray1, PyReadonlyArray2, PyUntypedArrayMethods};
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

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(tile_lists, m)?)?;
    Ok(())
}
