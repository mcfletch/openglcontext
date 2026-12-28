//! Recording the draws of the static store into a Vulkan command buffer, from Python's integer handles.
//!
//! `register_plan` keeps what a draw binds under a number.  `record_run_rows`, `record_mesh_rows` and `record_mesh_set` bind and draw
//! rows that name plans, with `ash` over the device of `OpenGL.vk`, leaving out the binds the row before already made.

use ash::vk::{self, Handle};
use pyo3::exceptions::{PyRuntimeError, PyValueError};
use pyo3::prelude::*;
use std::collections::HashMap;
use std::sync::{Arc, Mutex, OnceLock};

/// A descriptor set every run reads: its place in the layout, the set and its dynamic offsets.
type Shared = (u32, u64, Vec<u32>);

pub(crate) struct Loaded {
    pub(crate) device: ash::Device,
    instance: ash::Instance,
    /// What the driver answered for `vkCmdDrawIndexed` when the device was loaded: a device made later at the same handle
    /// by another driver answers another address.
    canary: usize,
}

/// The address `device`'s driver answers for the command a recording ends in.
fn canary_of(instance: &ash::Instance, device: u64) -> usize {
    let found = unsafe {
        (instance.fp_v1_0().get_device_proc_addr)(vk::Device::from_raw(device), c"vkCmdDrawIndexed".as_ptr())
    };
    found.map_or(0, |each| each as usize)
}

type Table = Mutex<HashMap<(u64, u64), Arc<Loaded>>>;

fn table() -> &'static Table {
    static TABLE: OnceLock<Table> = OnceLock::new();
    TABLE.get_or_init(|| Mutex::new(HashMap::new()))
}

/// The function pointers of the device with the raw handles `instance` and `device`, loaded once while the device lives.
///
/// A handle is an address, and a device made after another was destroyed may have the address of the first, from another driver:
/// an entry whose driver answers a different address for a command is loaded again.
pub(crate) fn loaded(instance: u64, device: u64) -> PyResult<Arc<Loaded>> {
    if instance == 0 || device == 0 {
        return Err(PyValueError::new_err("a null instance or device is not one to record on"));
    }
    let mut held = table().lock().map_err(|_| PyRuntimeError::new_err("the loaded devices are poisoned"))?;
    if let Some(found) = held.get(&(instance, device)) {
        if canary_of(&found.instance, device) == found.canary {
            return Ok(found.clone());
        }
        held.remove(&(instance, device));
    }
    let entry = unsafe { ash::Entry::load() }.map_err(|error| PyRuntimeError::new_err(format!("no Vulkan loader: {error}")))?;
    let instance_loaded = unsafe { ash::Instance::load(entry.static_fn(), vk::Instance::from_raw(instance)) };
    let made = unsafe { ash::Device::load(instance_loaded.fp_v1_0(), vk::Device::from_raw(device)) };
    let canary = canary_of(&instance_loaded, device);
    let found = Arc::new(Loaded { device: made, instance: instance_loaded, canary });
    held.insert((instance, device), found.clone());
    Ok(found)
}

/// Forget the device with the raw handles `instance` and `device`, which is being destroyed.
#[pyfunction]
pub fn forget_device(instance: u64, device: u64) -> PyResult<()> {
    let mut held = table().lock().map_err(|_| PyRuntimeError::new_err("the loaded devices are poisoned"))?;
    held.remove(&(instance, device));
    Ok(())
}

/// How many devices are loaded.
#[pyfunction]
pub fn loaded_devices() -> PyResult<usize> {
    Ok(table().lock().map_err(|_| PyRuntimeError::new_err("the loaded devices are poisoned"))?.len())
}

/// What a mesh plan binds, kept by number so that a draw of the plan names it with one integer: the pipeline and its layout, the
/// group at index 1, the vertex buffers from slot 0 and the index buffer.  A recording holds the plans it draws by `Arc`, so that
/// it does not hold the table's lock while the GIL is released.
struct Plan {
    pipeline: u64,
    layout: u64,
    set: u64,
    vertices: Vec<u64>,
    indices: u64,
}

#[derive(Default)]
struct Plans {
    held: Vec<Option<Arc<Plan>>>,
    free: Vec<u32>,
}

fn plans() -> &'static Mutex<Plans> {
    static PLANS: OnceLock<Mutex<Plans>> = OnceLock::new();
    PLANS.get_or_init(|| Mutex::new(Plans::default()))
}

/// Keep a plan's handles and answer its number, which `record_mesh_set` takes and `release_plans` gives back.
#[pyfunction]
pub fn register_plan(pipeline: u64, layout: u64, set: u64, vertices: Vec<u64>, indices: u64) -> PyResult<u32> {
    let mut held = plans().lock().map_err(|_| PyRuntimeError::new_err("the plans are poisoned"))?;
    let plan = Arc::new(Plan { pipeline, layout, set, vertices, indices });
    if let Some(at) = held.free.pop() {
        held.held[at as usize] = Some(plan);
        return Ok(at);
    }
    held.held.push(Some(plan));
    Ok((held.held.len() - 1) as u32)
}

/// Let go of the plans with these numbers.
#[pyfunction]
pub fn release_plans(numbers: Vec<u32>) -> PyResult<()> {
    let mut held = plans().lock().map_err(|_| PyRuntimeError::new_err("the plans are poisoned"))?;
    for at in numbers {
        if let Some(slot) = held.held.get_mut(at as usize) {
            if slot.take().is_some() {
                held.free.push(at);
            }
        }
    }
    Ok(())
}

/// How many plans are held.
#[pyfunction]
pub fn held_plans() -> PyResult<usize> {
    let held = plans().lock().map_err(|_| PyRuntimeError::new_err("the plans are poisoned"))?;
    Ok(held.held.iter().filter(|each| each.is_some()).count())
}

/// Record one indexed draw of a mesh for each of `members`, in order, into the command buffer `commands`, which a render pass is open in.
///
/// A member is the position of a template: `plan[t]` is the number of its plan (`register_plan`), `list[t]` which of the lists of `shared`
/// sets it reads, and `args[t]` its index count, first index and base vertex.  The draw of the member at position `i` reads its group's
/// object block at the dynamic offset `first_offset + i * stride`.
#[pyfunction]
#[pyo3(signature = (instance, device, commands, shared, plan, list, args, members, first_offset, stride))]
#[allow(clippy::too_many_arguments)]
pub fn record_mesh_set(
    py: Python<'_>,
    instance: u64,
    device: u64,
    commands: u64,
    shared: Vec<Vec<Shared>>,
    plan: numpy::PyReadonlyArray1<u32>,
    list: numpy::PyReadonlyArray1<u32>,
    args: numpy::PyReadonlyArray2<i32>,
    members: numpy::PyReadonlyArray1<u32>,
    first_offset: u32,
    stride: u32,
) -> PyResult<()> {
    let plan = plan.as_slice()?;
    let list = list.as_slice()?;
    let args = args.as_slice()?;
    let members = members.as_slice()?;
    // The plans the members draw are taken under the lock and the lock is let go before the GIL is: `release_plans` runs on
    // whichever thread drops a plan, holding the GIL while it waits for the lock.
    let mut chosen: Vec<Arc<Plan>> = Vec::with_capacity(members.len());
    // The offset of the draw of each member is `first_offset + position * stride`, which must fit the 32 bits a dynamic offset has.
    if let Some(last) = members.len().checked_sub(1) {
        let furthest = u32::try_from(last).ok().and_then(|last| last.checked_mul(stride)).and_then(|spread| first_offset.checked_add(spread));
        if furthest.is_none() {
            return Err(PyValueError::new_err("the offsets of the draws do not fit 32 bits"));
        }
    }
    {
        let held = plans().lock().map_err(|_| PyRuntimeError::new_err("the plans are poisoned"))?;
        for &member in members {
            let at = member as usize;
            if at >= plan.len() || at >= list.len() || args.len() < 3 * (at + 1) {
                return Err(pyo3::exceptions::PyIndexError::new_err("a member names a template the set does not have"));
            }
            if args[3 * at] < 0 || args[3 * at + 1] < 0 {
                return Err(PyValueError::new_err("a template draws a negative number of indices or from a negative first index"));
            }
            match held.held.get(plan[at] as usize) {
                Some(Some(found)) => chosen.push(found.clone()),
                _ => return Err(PyRuntimeError::new_err("a template's plan was released")),
            }
        }
    }
    let table = loaded(instance, device)?;
    py.allow_threads(|| unsafe {
        let device = &table.device;
        let commands = vk::CommandBuffer::from_raw(commands);
        let (mut pipeline, mut current, mut indices) = (0u64, usize::MAX, 0u64);
        let mut vertices: &[u64] = &[];
        for (position, &member) in members.iter().enumerate() {
            let at = member as usize;
            let each = &chosen[position];
            let wanted = list[at] as usize;
            let layout = vk::PipelineLayout::from_raw(each.layout);
            if each.pipeline != pipeline || wanted != current {
                if each.pipeline != pipeline {
                    pipeline = each.pipeline;
                    device.cmd_bind_pipeline(commands, vk::PipelineBindPoint::GRAPHICS, vk::Pipeline::from_raw(pipeline));
                }
                current = wanted;
                if let Some(sets) = shared.get(current) {
                    for (index, set, offsets) in sets {
                        device.cmd_bind_descriptor_sets(
                            commands, vk::PipelineBindPoint::GRAPHICS, layout, *index, &[vk::DescriptorSet::from_raw(*set)], offsets);
                    }
                }
            }
            let offset = first_offset + position as u32 * stride;
            device.cmd_bind_descriptor_sets(
                commands, vk::PipelineBindPoint::GRAPHICS, layout, 1, &[vk::DescriptorSet::from_raw(each.set)], &[offset]);
            if each.vertices.as_slice() != vertices {
                vertices = each.vertices.as_slice();
                let mut buffers = [vk::Buffer::null(); 4];
                let count = vertices.len().min(4);
                for (to, from) in buffers.iter_mut().zip(vertices.iter()) {
                    *to = vk::Buffer::from_raw(*from);
                }
                device.cmd_bind_vertex_buffers(commands, 0, &buffers[..count], &[0u64; 4][..count]);
            }
            if each.indices != indices {
                indices = each.indices;
                device.cmd_bind_index_buffer(commands, vk::Buffer::from_raw(indices), 0, vk::IndexType::UINT32);
            }
            device.cmd_draw_indexed(commands, args[3 * at] as u32, 1, args[3 * at + 1] as u32, args[3 * at + 2], 0);
        }
    });
    Ok(())
}

/// The columns of a row of `record_mesh_rows`: the plan's place in the table the call is given, the list of shared sets, how many dynamic
/// offsets the group has (0, 1 or 2) and the two of them, then the draw's index count, instance count, first index, base vertex and first instance.
pub const ROW_WIDTH: usize = 10;

/// Record one indexed draw for each row of `rows`, in order, into the command buffer `commands`, which a render pass is open in.
///
/// `plan[row[0]]` is the number of the row's plan (`register_plan`) and `row[1]` the list of `shared` sets it reads, each bound under
/// the row's layout whenever its pipeline or its list changes.  A row is recorded leaving out the binds the draw before it already made.
#[pyfunction]
#[pyo3(signature = (instance, device, commands, shared, plan, rows))]
pub fn record_mesh_rows(
    py: Python<'_>,
    instance: u64,
    device: u64,
    commands: u64,
    shared: Vec<Vec<Shared>>,
    plan: numpy::PyReadonlyArray1<u32>,
    rows: numpy::PyReadonlyArray2<i64>,
) -> PyResult<()> {
    let plan = plan.as_slice()?;
    let rows = rows.as_slice()?;
    if rows.len() % ROW_WIDTH != 0 {
        return Err(PyValueError::new_err("a row of draws has ten columns"));
    }
    let count = rows.len() / ROW_WIDTH;
    let mut chosen: Vec<Arc<Plan>> = Vec::with_capacity(count);
    {
        let held = plans().lock().map_err(|_| PyRuntimeError::new_err("the plans are poisoned"))?;
        for row in rows.chunks_exact(ROW_WIDTH) {
            let at = usize::try_from(row[0]).ok().filter(|at| *at < plan.len());
            let Some(at) = at else {
                return Err(pyo3::exceptions::PyIndexError::new_err("a row names a plan the call does not have"));
            };
            if !(0..=2).contains(&row[2]) || row[3..5].iter().any(|each| u32::try_from(*each).is_err())
                || row[5..8].iter().any(|each| u32::try_from(*each).is_err()) || i32::try_from(row[8]).is_err() || u32::try_from(row[9]).is_err()
                || usize::try_from(row[1]).is_err()
            {
                return Err(PyValueError::new_err("a row of draws holds a value out of the range of its argument"));
            }
            match held.held.get(plan[at] as usize) {
                Some(Some(found)) => chosen.push(found.clone()),
                _ => return Err(PyRuntimeError::new_err("a row's plan was released")),
            }
        }
    }
    let table = loaded(instance, device)?;
    py.allow_threads(|| unsafe {
        let device = &table.device;
        let commands = vk::CommandBuffer::from_raw(commands);
        let (mut pipeline, mut current, mut indices) = (0u64, usize::MAX, 0u64);
        let mut vertices: &[u64] = &[];
        for (row, each) in rows.chunks_exact(ROW_WIDTH).zip(chosen.iter()) {
            let wanted = row[1] as usize;
            let layout = vk::PipelineLayout::from_raw(each.layout);
            if each.pipeline != pipeline || wanted != current {
                if each.pipeline != pipeline {
                    pipeline = each.pipeline;
                    device.cmd_bind_pipeline(commands, vk::PipelineBindPoint::GRAPHICS, vk::Pipeline::from_raw(pipeline));
                }
                current = wanted;
                if let Some(sets) = shared.get(current) {
                    for (index, set, offsets) in sets {
                        device.cmd_bind_descriptor_sets(
                            commands, vk::PipelineBindPoint::GRAPHICS, layout, *index, &[vk::DescriptorSet::from_raw(*set)], offsets);
                    }
                }
            }
            let offsets = [row[3] as u32, row[4] as u32];
            device.cmd_bind_descriptor_sets(
                commands, vk::PipelineBindPoint::GRAPHICS, layout, 1, &[vk::DescriptorSet::from_raw(each.set)], &offsets[..row[2] as usize]);
            if each.vertices.as_slice() != vertices {
                vertices = each.vertices.as_slice();
                let mut buffers = [vk::Buffer::null(); 4];
                let used = vertices.len().min(4);
                for (to, from) in buffers.iter_mut().zip(vertices.iter()) {
                    *to = vk::Buffer::from_raw(*from);
                }
                device.cmd_bind_vertex_buffers(commands, 0, &buffers[..used], &[0u64; 4][..used]);
            }
            if each.indices != indices {
                indices = each.indices;
                device.cmd_bind_index_buffer(commands, vk::Buffer::from_raw(indices), 0, vk::IndexType::UINT32);
            }
            device.cmd_draw_indexed(commands, row[5] as u32, row[6] as u32, row[7] as u32, row[8] as i32, row[9] as u32);
        }
    });
    Ok(())
}

/// The columns of a row of `record_run_rows`: the plan's place in the table the call is given, the list of shared sets, the mapping block's
/// dynamic offset, and the byte offset and number of the indirect records of the run's multi-draw.
pub const RUN_ROW_WIDTH: usize = 5;

/// Record the multi-draw of each row of `rows`, in order, into the command buffer `commands`, which a render pass is open in.
///
/// `plan[row[0]]` is the number of the row's plan (`register_plan`: the run's vertex buffers, its extras and its joints and weights in the
/// slots they take, and its index buffer) and `row[1]` the list of `shared` sets it reads.  The records of every row are in the buffer
/// `indirect`, `row[3]` bytes in, `row[4]` of them, and `most` is the most records one multi-draw takes.  Each row is recorded as
/// `record_mesh_rows` records a draw, leaving out the binds the row before it already made.
#[pyfunction]
#[pyo3(signature = (instance, device, commands, shared, plan, rows, indirect, most))]
#[allow(clippy::too_many_arguments)]
pub fn record_run_rows(
    py: Python<'_>,
    instance: u64,
    device: u64,
    commands: u64,
    shared: Vec<Vec<Shared>>,
    plan: numpy::PyReadonlyArray1<u32>,
    rows: numpy::PyReadonlyArray2<i64>,
    indirect: u64,
    most: u32,
) -> PyResult<()> {
    let plan = plan.as_slice()?;
    let rows = rows.as_slice()?;
    if rows.len() % RUN_ROW_WIDTH != 0 {
        return Err(PyValueError::new_err("a row of runs has five columns"));
    }
    let mut chosen: Vec<Arc<Plan>> = Vec::with_capacity(rows.len() / RUN_ROW_WIDTH);
    {
        let held = plans().lock().map_err(|_| PyRuntimeError::new_err("the plans are poisoned"))?;
        for row in rows.chunks_exact(RUN_ROW_WIDTH) {
            let at = usize::try_from(row[0]).ok().filter(|at| *at < plan.len());
            let Some(at) = at else {
                return Err(pyo3::exceptions::PyIndexError::new_err("a row names a plan the call does not have"));
            };
            if usize::try_from(row[1]).is_err() || u32::try_from(row[2]).is_err() || row[3] < 0 || u32::try_from(row[4]).is_err() {
                return Err(PyValueError::new_err("a row of runs holds a value out of the range of its argument"));
            }
            match held.held.get(plan[at] as usize) {
                Some(Some(found)) => chosen.push(found.clone()),
                _ => return Err(PyRuntimeError::new_err("a row's plan was released")),
            }
        }
    }
    let table = loaded(instance, device)?;
    let most = most.max(1);
    py.allow_threads(|| unsafe {
        let device = &table.device;
        let commands = vk::CommandBuffer::from_raw(commands);
        let indirect = vk::Buffer::from_raw(indirect);
        let (mut pipeline, mut current, mut indices) = (0u64, usize::MAX, 0u64);
        let mut vertices: &[u64] = &[];
        for (row, each) in rows.chunks_exact(RUN_ROW_WIDTH).zip(chosen.iter()) {
            let wanted = row[1] as usize;
            let layout = vk::PipelineLayout::from_raw(each.layout);
            if each.pipeline != pipeline || wanted != current {
                if each.pipeline != pipeline {
                    pipeline = each.pipeline;
                    device.cmd_bind_pipeline(commands, vk::PipelineBindPoint::GRAPHICS, vk::Pipeline::from_raw(pipeline));
                }
                current = wanted;
                if let Some(sets) = shared.get(current) {
                    for (index, set, offsets) in sets {
                        device.cmd_bind_descriptor_sets(
                            commands, vk::PipelineBindPoint::GRAPHICS, layout, *index, &[vk::DescriptorSet::from_raw(*set)], offsets);
                    }
                }
            }
            device.cmd_bind_descriptor_sets(
                commands, vk::PipelineBindPoint::GRAPHICS, layout, 1, &[vk::DescriptorSet::from_raw(each.set)], &[row[2] as u32]);
            if each.vertices.as_slice() != vertices {
                vertices = each.vertices.as_slice();
                let mut buffers = [vk::Buffer::null(); 4];
                let used = vertices.len().min(4);
                for (to, from) in buffers.iter_mut().zip(vertices.iter()) {
                    *to = vk::Buffer::from_raw(*from);
                }
                device.cmd_bind_vertex_buffers(commands, 0, &buffers[..used], &[0u64; 4][..used]);
            }
            if each.indices != indices {
                indices = each.indices;
                device.cmd_bind_index_buffer(commands, vk::Buffer::from_raw(indices), 0, vk::IndexType::UINT32);
            }
            let (at, count) = (row[3] as u64, row[4] as u32);
            let mut done = 0u32;
            while done < count {
                let take = (count - done).min(most);
                device.cmd_draw_indexed_indirect(commands, indirect, at + 20 * u64::from(done), take, 20);
                done += take;
            }
        }
    });
    Ok(())
}
