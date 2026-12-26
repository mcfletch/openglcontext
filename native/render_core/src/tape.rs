//! Playing a frame's tape: the commands Python wrote as words, made in order on a Vulkan command buffer.
//!
//! `OpenGLContext/backends/vulkan/commands.py` writes the words and has the numbers of the commands.  A command is its number
//! followed by its arguments, one word each; a structure is the address of one Python holds until the tape is played.

use crate::record::loaded;
use ash::vk::{self, Handle};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

const BIND_PIPELINE: u64 = 1;
const BIND_GROUP: u64 = 2;
const VIEWPORT: u64 = 3;
const SCISSOR: u64 = 4;
const SHADING_RATE: u64 = 5;
const VERTEX_BUFFER: u64 = 6;
const INDEX_BUFFER: u64 = 7;
const DRAW: u64 = 8;
const DRAW_INDEXED: u64 = 9;
const DRAW_INDIRECT: u64 = 10;
const DISPATCH: u64 = 11;
const BARRIER: u64 = 12;
const BEGIN_RENDERING: u64 = 13;
const END_RENDERING: u64 = 14;
const RESET_QUERIES: u64 = 15;
const TIMESTAMP: u64 = 16;
const BEGIN_QUERY: u64 = 17;
const END_QUERY: u64 = 18;

/// The words not read yet.
struct Words<'a> {
    left: &'a [u64],
}

impl<'a> Words<'a> {
    fn some(&mut self, count: usize) -> Result<&'a [u64], String> {
        if self.left.len() < count {
            return Err(format!("the tape ends {} words into a command that has {count} more", self.left.len()));
        }
        let (taken, left) = self.left.split_at(count);
        self.left = left;
        Ok(taken)
    }

    fn take<const N: usize>(&mut self) -> Result<[u64; N], String> {
        let taken = self.some(N)?;
        Ok(std::array::from_fn(|at| taken[at]))
    }
}

/// The signed number in the low half of a word.
fn signed(word: u64) -> i32 {
    word as u32 as i32
}

fn bind_point(word: u64) -> vk::PipelineBindPoint {
    vk::PipelineBindPoint::from_raw(word as i32)
}

/// Make the commands of `words` on `commands`.
///
/// # Safety
/// The handles are of `device`, live and used as Vulkan lets them be, and each address is of the structure its command takes.
unsafe fn play(table: &crate::record::Loaded, commands: vk::CommandBuffer, words: &[u64]) -> Result<(), String> {
    let device = &table.device;
    let mut words = Words { left: words };
    let mut offsets: Vec<u32> = Vec::new();
    let mut images: Vec<vk::ImageMemoryBarrier> = Vec::new();
    let every = vk::PipelineStageFlags::ALL_COMMANDS;
    while !words.left.is_empty() {
        let [command] = words.take()?;
        match command {
            BIND_PIPELINE => {
                let [point, pipeline] = words.take()?;
                device.cmd_bind_pipeline(commands, bind_point(point), vk::Pipeline::from_raw(pipeline));
            }
            BIND_GROUP => {
                let [point, layout, index, set, count] = words.take()?;
                offsets.clear();
                offsets.extend(words.some(count as usize)?.iter().map(|each| *each as u32));
                device.cmd_bind_descriptor_sets(
                    commands, bind_point(point), vk::PipelineLayout::from_raw(layout), index as u32,
                    &[vk::DescriptorSet::from_raw(set)], &offsets);
            }
            VIEWPORT => {
                let [x, y, width, height] = words.take()?;
                // A viewport of negative height puts clip space's y up.
                let (y, height) = (signed(y) as f32, signed(height) as f32);
                device.cmd_set_viewport(commands, 0, &[vk::Viewport {
                    x: signed(x) as f32, y: y + height, width: signed(width) as f32, height: -height, min_depth: 0.0, max_depth: 1.0,
                }]);
            }
            SCISSOR => {
                let [x, y, width, height] = words.take()?;
                device.cmd_set_scissor(commands, 0, &[vk::Rect2D {
                    offset: vk::Offset2D { x: signed(x), y: signed(y) },
                    extent: vk::Extent2D { width: width as u32, height: height as u32 },
                }]);
            }
            SHADING_RATE => {
                let [width, height] = words.take()?;
                let set = table.shading_rate.ok_or("the tape sets a shading rate and the device has no command for it")?;
                let size = vk::Extent2D { width: width as u32, height: height as u32 };
                let keep = [vk::FragmentShadingRateCombinerOpKHR::KEEP; 2];
                set(commands, &size, &keep);
            }
            VERTEX_BUFFER => {
                let [slot, buffer] = words.take()?;
                device.cmd_bind_vertex_buffers(commands, slot as u32, &[vk::Buffer::from_raw(buffer)], &[0]);
            }
            INDEX_BUFFER => {
                let [buffer, kind] = words.take()?;
                device.cmd_bind_index_buffer(commands, vk::Buffer::from_raw(buffer), 0, vk::IndexType::from_raw(kind as i32));
            }
            DRAW => {
                let [vertices, instances, first_vertex, first_instance] = words.take()?;
                device.cmd_draw(commands, vertices as u32, instances as u32, first_vertex as u32, first_instance as u32);
            }
            DRAW_INDEXED => {
                let [indices, instances, first_index, base_vertex, first_instance] = words.take()?;
                device.cmd_draw_indexed(
                    commands, indices as u32, instances as u32, first_index as u32, signed(base_vertex), first_instance as u32);
            }
            DRAW_INDIRECT => {
                let [buffer, offset, count, indexed] = words.take()?;
                let buffer = vk::Buffer::from_raw(buffer);
                if indexed != 0 {
                    device.cmd_draw_indexed_indirect(commands, buffer, offset, count as u32, 20);
                } else {
                    device.cmd_draw_indirect(commands, buffer, offset, count as u32, 16);
                }
            }
            DISPATCH => {
                let [x, y, z] = words.take()?;
                device.cmd_dispatch(commands, x as u32, y as u32, z as u32);
            }
            BARRIER => {
                let [memory, count] = words.take()?;
                images.clear();
                for address in words.some(count as usize)? {
                    images.push(*(*address as *const vk::ImageMemoryBarrier));
                }
                let whole = [vk::MemoryBarrier::default()
                    .src_access_mask(vk::AccessFlags::MEMORY_WRITE)
                    .dst_access_mask(vk::AccessFlags::MEMORY_READ | vk::AccessFlags::MEMORY_WRITE)];
                let whole = if memory != 0 { &whole[..] } else { &[] };
                device.cmd_pipeline_barrier(commands, every, every, vk::DependencyFlags::empty(), whole, &[], &images);
            }
            BEGIN_RENDERING => {
                let [address] = words.take()?;
                device.cmd_begin_rendering(commands, &*(address as *const vk::RenderingInfo));
            }
            END_RENDERING => device.cmd_end_rendering(commands),
            RESET_QUERIES => {
                let [pool, first, count] = words.take()?;
                device.cmd_reset_query_pool(commands, vk::QueryPool::from_raw(pool), first as u32, count as u32);
            }
            TIMESTAMP => {
                let [pool, index] = words.take()?;
                device.cmd_write_timestamp(commands, vk::PipelineStageFlags::BOTTOM_OF_PIPE, vk::QueryPool::from_raw(pool), index as u32);
            }
            BEGIN_QUERY => {
                let [pool, index] = words.take()?;
                device.cmd_begin_query(commands, vk::QueryPool::from_raw(pool), index as u32, vk::QueryControlFlags::empty());
            }
            END_QUERY => {
                let [pool, index] = words.take()?;
                device.cmd_end_query(commands, vk::QueryPool::from_raw(pool), index as u32);
            }
            other => return Err(format!("the tape has the command {other}, which this recorder does not know")),
        }
    }
    Ok(())
}

/// Make the commands of the tape `words` on the command buffer `commands`, in order.
///
/// A tape this cannot read is a `ValueError`; the commands ahead of the fault have been made.
#[pyfunction]
#[pyo3(signature = (instance, device, commands, words))]
pub fn record_tape(
    py: Python<'_>,
    instance: u64,
    device: u64,
    commands: u64,
    words: numpy::PyReadonlyArray1<u64>,
) -> PyResult<()> {
    let table = loaded(instance, device)?;
    let words = words.as_slice()?;
    py.allow_threads(|| unsafe { play(&table, vk::CommandBuffer::from_raw(commands), words) }).map_err(PyValueError::new_err)
}
