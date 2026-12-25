//! Recording the draws of the static store into a Vulkan command buffer, from Python's integer handles.
//!
//! `record_runs` binds and draws each run it is given with `ash` over the device of `OpenGL.vk`: the pipeline and
//! the descriptor sets shared by the runs, then for each run its own set and mapping offset, vertex and index
//! buffers and its indirect multi-draw, leaving out the binds the run before it already made.

use ash::vk::{self, Handle};
use pyo3::exceptions::{PyRuntimeError, PyValueError};
use pyo3::prelude::*;
use std::collections::HashMap;
use std::sync::{Arc, Mutex, OnceLock};

/// One run as Python gives it: the pipeline and its layout, the run's own descriptor set and the mapping block's
/// dynamic offset, the vertex buffers (the second and third 0 for none) and the index buffer, and the indirect records.
/// The third vertex buffer is the joints and weights of a run of skinned meshes, bound after the second.
#[derive(FromPyObject, Clone, Copy)]
pub struct Run(
    u64, // pipeline
    u64, // layout
    u64, // set
    u32, // mapping_offset
    u64, // vertices
    u64, // extras
    u64, // indices
    u64, // indirect
    u64, // indirect_offset
    u32, // count
    u64, // skin
);

/// The vertex buffers a run binds: what [`Run`] has room for.
pub const RUN_BUFFERS: u32 = 3;

impl Run {
    fn pipeline(&self) -> u64 { self.0 }
    fn layout(&self) -> u64 { self.1 }
    fn set(&self) -> u64 { self.2 }
    fn mapping_offset(&self) -> u32 { self.3 }
    fn vertices(&self) -> u64 { self.4 }
    fn extras(&self) -> u64 { self.5 }
    fn indices(&self) -> u64 { self.6 }
    fn indirect(&self) -> u64 { self.7 }
    fn indirect_offset(&self) -> u64 { self.8 }
    fn count(&self) -> u32 { self.9 }
    fn skin(&self) -> u64 { self.10 }
}

/// A descriptor set every run reads: its place in the layout, the set and its dynamic offsets.
type Shared = (u32, u64, Vec<u32>);

pub(crate) struct Loaded {
    pub(crate) device: ash::Device,
    /// `vkCmdSetFragmentShadingRateKHR`, None where the device was made without the extension.
    pub(crate) shading_rate: Option<vk::PFN_vkCmdSetFragmentShadingRateKHR>,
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
    let shading_rate = unsafe {
        (instance_loaded.fp_v1_0().get_device_proc_addr)(vk::Device::from_raw(device), c"vkCmdSetFragmentShadingRateKHR".as_ptr())
            .map(|each| std::mem::transmute::<unsafe extern "system" fn(), vk::PFN_vkCmdSetFragmentShadingRateKHR>(each))
    };
    let found = Arc::new(Loaded { device: made, shading_rate, instance: instance_loaded, canary });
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

/// Record `runs` into the command buffer `commands`, which a render pass is open in.
///
/// `shared` are the sets every run reads, bound under the layout of the first run's pipeline each time the pipeline
/// changes; `most` is the most records one multi-draw takes.
#[pyfunction]
#[pyo3(signature = (instance, device, commands, shared, runs, most))]
pub fn record_runs(
    py: Python<'_>,
    instance: u64,
    device: u64,
    commands: u64,
    shared: Vec<Shared>,
    runs: Vec<Run>,
    most: u32,
) -> PyResult<()> {
    let table = loaded(instance, device)?;
    let most = most.max(1);
    py.allow_threads(|| unsafe {
        let device = &table.device;
        let commands = vk::CommandBuffer::from_raw(commands);
        let (mut pipeline, mut vertices, mut extras, mut skin, mut indices) = (0u64, 0u64, 0u64, 0u64, 0u64);
        for run in &runs {
            let layout = vk::PipelineLayout::from_raw(run.layout());
            if run.pipeline() != pipeline {
                pipeline = run.pipeline();
                device.cmd_bind_pipeline(commands, vk::PipelineBindPoint::GRAPHICS, vk::Pipeline::from_raw(pipeline));
                for (index, set, offsets) in &shared {
                    device.cmd_bind_descriptor_sets(
                        commands, vk::PipelineBindPoint::GRAPHICS, layout, *index, &[vk::DescriptorSet::from_raw(*set)], offsets);
                }
            }
            device.cmd_bind_descriptor_sets(
                commands, vk::PipelineBindPoint::GRAPHICS, layout, 1, &[vk::DescriptorSet::from_raw(run.set())], &[run.mapping_offset()]);
            if run.vertices() != vertices || run.extras() != extras || run.skin() != skin {
                vertices = run.vertices();
                extras = run.extras();
                skin = run.skin();
                let bound = [vk::Buffer::from_raw(vertices), vk::Buffer::from_raw(extras), vk::Buffer::from_raw(skin)];
                // The joints and weights follow the second buffer where there is one, and the vertices where there is not.
                let count = match (extras != 0, skin != 0) {
                    (true, true) => 3,
                    (true, false) => 2,
                    (false, true) => {
                        device.cmd_bind_vertex_buffers(commands, 0, &[bound[0], bound[2]], &[0, 0]);
                        0
                    }
                    (false, false) => 1,
                };
                if count != 0 {
                    device.cmd_bind_vertex_buffers(commands, 0, &bound[..count], &[0, 0, 0][..count]);
                }
            }
            if run.indices() != indices {
                indices = run.indices();
                device.cmd_bind_index_buffer(commands, vk::Buffer::from_raw(indices), 0, vk::IndexType::UINT32);
            }
            let mut done = 0u32;
            while done < run.count() {
                let take = (run.count() - done).min(most);
                device.cmd_draw_indexed_indirect(
                    commands, vk::Buffer::from_raw(run.indirect()), run.indirect_offset() + 20 * u64::from(done), take, 20);
                done += take;
            }
        }
    });
    Ok(())
}

/// One draw of a mesh as Python gives it: the pipeline and its layout, the group at index 1 with its dynamic offsets,
/// the vertex buffers from slot 0 and the index buffer, the arguments of the indexed draw, and which of the lists of
/// shared sets the draw reads.
#[derive(FromPyObject, Clone)]
pub struct MeshDraw(
    u64,      // pipeline
    u64,      // layout
    u64,      // set
    Vec<u32>, // dynamic offsets of the set
    Vec<u64>, // vertex buffers, slot 0 upward
    u64,      // indices
    u32,      // index count
    u32,      // instance count
    u32,      // first index
    i32,      // base vertex
    u32,      // first instance
    usize,    // the list of shared sets
);

/// Record `draws` into the command buffer `commands`, which a render pass is open in, each with its own group, vertex
/// and index buffers, leaving out the binds the draw before it already made.
///
/// `shared` are lists of the sets a draw reads besides its own, bound under its layout whenever its pipeline or its
/// list changes.
#[pyfunction]
#[pyo3(signature = (instance, device, commands, shared, draws))]
pub fn record_meshes(
    py: Python<'_>,
    instance: u64,
    device: u64,
    commands: u64,
    shared: Vec<Vec<Shared>>,
    draws: Vec<MeshDraw>,
) -> PyResult<()> {
    let table = loaded(instance, device)?;
    py.allow_threads(|| unsafe {
        let device = &table.device;
        let commands = vk::CommandBuffer::from_raw(commands);
        let (mut pipeline, mut list, mut indices) = (0u64, usize::MAX, 0u64);
        let mut vertices: &[u64] = &[];
        for draw in &draws {
            let layout = vk::PipelineLayout::from_raw(draw.1);
            if draw.0 != pipeline || draw.11 != list {
                if draw.0 != pipeline {
                    pipeline = draw.0;
                    device.cmd_bind_pipeline(commands, vk::PipelineBindPoint::GRAPHICS, vk::Pipeline::from_raw(pipeline));
                }
                list = draw.11;
                if let Some(sets) = shared.get(list) {
                    for (index, set, offsets) in sets {
                        device.cmd_bind_descriptor_sets(
                            commands, vk::PipelineBindPoint::GRAPHICS, layout, *index, &[vk::DescriptorSet::from_raw(*set)], offsets);
                    }
                }
            }
            device.cmd_bind_descriptor_sets(
                commands, vk::PipelineBindPoint::GRAPHICS, layout, 1, &[vk::DescriptorSet::from_raw(draw.2)], &draw.3);
            if draw.4.as_slice() != vertices {
                vertices = draw.4.as_slice();
                let buffers: Vec<vk::Buffer> = vertices.iter().map(|each| vk::Buffer::from_raw(*each)).collect();
                let offsets = vec![0u64; buffers.len()];
                device.cmd_bind_vertex_buffers(commands, 0, &buffers, &offsets);
            }
            if draw.5 != indices {
                indices = draw.5;
                device.cmd_bind_index_buffer(commands, vk::Buffer::from_raw(indices), 0, vk::IndexType::UINT32);
            }
            device.cmd_draw_indexed(commands, draw.6, draw.7, draw.8, draw.9, draw.10);
        }
    });
    Ok(())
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
/// `plan[row[0]]` is the number of the row's plan (`register_plan`) and `row[1]` the list of `shared` sets it reads, as `record_meshes`
/// takes them; the draw is recorded as `record_meshes` records it, leaving out the binds the draw before it already made.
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
/// `record_runs` records a run, leaving out the binds the row before it already made.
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
