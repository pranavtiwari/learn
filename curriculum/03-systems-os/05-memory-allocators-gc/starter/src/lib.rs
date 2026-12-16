//! TODO: implement the allocator and GC. See README.
use std::collections::{BTreeMap, BTreeSet};
use std::fmt;

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum AllocError {
    InvalidSize,
    OutOfMemory,
    InvalidFree(usize),
    OutOfBounds { offset: usize, len: usize },
}
impl fmt::Display for AllocError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result { write!(f, "alloc error") }
}
impl std::error::Error for AllocError {}

pub fn size_class(_bytes: usize) -> usize { todo!("implement size_class") }

#[derive(Debug, Clone, Copy)]
struct AllocInfo { total: usize, requested: usize }

#[derive(Debug, Clone)]
pub struct Allocator {
    heap: Vec<u8>,
    free: BTreeMap<usize, usize>,
    allocated: BTreeMap<usize, AllocInfo>,
}
impl Allocator {
    pub fn new(_capacity: usize) -> Self { todo!("implement Allocator::new") }
    pub fn capacity(&self) -> usize { todo!("implement Allocator::capacity") }
    pub fn num_allocations(&self) -> usize { todo!("implement Allocator::num_allocations") }
    pub fn num_free_blocks(&self) -> usize { todo!("implement Allocator::num_free_blocks") }
    pub fn allocated_bytes(&self) -> usize { todo!("implement Allocator::allocated_bytes") }
    pub fn free_bytes(&self) -> usize { todo!("implement Allocator::free_bytes") }
    pub fn largest_free_block(&self) -> usize { todo!("implement Allocator::largest_free_block") }
    pub fn internal_fragmentation(&self) -> usize { todo!("implement Allocator::internal_fragmentation") }
    pub fn alloc(&mut self, _size: usize) -> Result<usize, AllocError> { todo!("implement Allocator::alloc") }
    pub fn free(&mut self, _offset: usize) -> Result<(), AllocError> { todo!("implement Allocator::free") }
    pub fn write(&mut self, _offset: usize, _data: &[u8]) -> Result<(), AllocError> { todo!("implement Allocator::write") }
    pub fn read(&self, _offset: usize, _len: usize) -> Result<Vec<u8>, AllocError> { todo!("implement Allocator::read") }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Color { White, Gray, Black }

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum GcError {
    UnknownObject(usize),
    InvalidField { object: usize, field: usize },
    Alloc(AllocError),
}
impl fmt::Display for GcError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result { write!(f, "gc error") }
}
impl std::error::Error for GcError {}
impl From<AllocError> for GcError { fn from(_e: AllocError) -> Self { todo!("implement From<AllocError> for GcError") } }

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub struct GcReport { pub marked: usize, pub swept: usize, pub remaining: usize }

#[derive(Debug, Clone)]
struct Object { value: i64, fields: Vec<Option<usize>>, color: Color, offset: usize }

pub struct Heap {
    allocator: Allocator,
    objects: BTreeMap<usize, Object>,
    roots: BTreeSet<usize>,
    next_id: usize,
}
impl Heap {
    pub fn new(_capacity_bytes: usize) -> Self { todo!("implement Heap::new") }
    pub fn allocator(&self) -> &Allocator { todo!("implement Heap::allocator") }
    pub fn len(&self) -> usize { todo!("implement Heap::len") }
    pub fn is_empty(&self) -> bool { todo!("implement Heap::is_empty") }
    pub fn contains(&self, _id: usize) -> bool { todo!("implement Heap::contains") }
    pub fn alloc(&mut self, _value: i64, _num_fields: usize) -> Result<usize, GcError> { todo!("implement Heap::alloc") }
    pub fn value(&self, _id: usize) -> Result<i64, GcError> { todo!("implement Heap::value") }
    pub fn field_count(&self, _id: usize) -> Result<usize, GcError> { todo!("implement Heap::field_count") }
    pub fn get_field(&self, _id: usize, _field: usize) -> Result<Option<usize>, GcError> { todo!("implement Heap::get_field") }
    pub fn set_field(&mut self, _id: usize, _field: usize, _target: Option<usize>) -> Result<(), GcError> { todo!("implement Heap::set_field") }
    pub fn add_root(&mut self, _id: usize) -> Result<(), GcError> { todo!("implement Heap::add_root") }
    pub fn remove_root(&mut self, _id: usize) -> bool { todo!("implement Heap::remove_root") }
    pub fn is_root(&self, _id: usize) -> bool { todo!("implement Heap::is_root") }
    pub fn roots(&self) -> Vec<usize> { todo!("implement Heap::roots") }
    pub fn color_of(&self, _id: usize) -> Result<Color, GcError> { todo!("implement Heap::color_of") }
    pub fn mark_count(&self) -> usize { todo!("implement Heap::mark_count") }
    pub fn collect(&mut self) -> GcReport { todo!("implement Heap::collect") }
}
