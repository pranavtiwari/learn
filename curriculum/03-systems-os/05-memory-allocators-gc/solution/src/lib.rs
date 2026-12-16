//! Coalescing first-fit free-list allocator + tri-color mark-sweep GC.
//! Simulated heap is a `Vec<u8>`; block layout is header(8B) + payload,
//! every block total is 8-aligned and at least 16 bytes.
use std::collections::{BTreeMap, BTreeSet};
use std::fmt;

const HEADER: usize = 8;
const MIN_BLOCK: usize = 16;

fn align8(n: usize) -> usize { (n + 7) & !7 }
fn block_total(size: usize) -> usize { align8(size + HEADER).max(MIN_BLOCK) }

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum AllocError {
    InvalidSize,
    OutOfMemory,
    InvalidFree(usize),
    OutOfBounds { offset: usize, len: usize },
}
impl fmt::Display for AllocError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            AllocError::InvalidSize => write!(f, "invalid allocation size"),
            AllocError::OutOfMemory => write!(f, "out of memory"),
            AllocError::InvalidFree(o) => write!(f, "invalid or double free at offset {o}"),
            AllocError::OutOfBounds { offset, len } => write!(f, "access [{offset}, {}) outside allocation", offset + len),
        }
    }
}
impl std::error::Error for AllocError {}

/// Smallest power-of-two size class >= max(16, bytes). (Slab intuition helper.)
pub fn size_class(bytes: usize) -> usize {
    if bytes <= 16 { return 16; }
    bytes.checked_next_power_of_two().unwrap_or(usize::MAX)
}

#[derive(Debug, Clone, Copy)]
struct AllocInfo { total: usize, requested: usize }

#[derive(Debug, Clone)]
pub struct Allocator {
    heap: Vec<u8>,
    free: BTreeMap<usize, usize>,        // block start -> total size
    allocated: BTreeMap<usize, AllocInfo>, // block start -> info
}
impl Allocator {
    pub fn new(capacity: usize) -> Self {
        let cap = capacity & !7;
        let mut free = BTreeMap::new();
        if cap >= MIN_BLOCK { free.insert(0, cap); }
        Self { heap: vec![0; cap], free, allocated: BTreeMap::new() }
    }
    pub fn capacity(&self) -> usize { self.heap.len() }
    pub fn num_allocations(&self) -> usize { self.allocated.len() }
    pub fn num_free_blocks(&self) -> usize { self.free.len() }
    pub fn allocated_bytes(&self) -> usize {
        self.allocated.values().map(|a| a.total - HEADER).sum()
    }
    pub fn free_bytes(&self) -> usize { self.free.values().sum() }
    pub fn largest_free_block(&self) -> usize { self.free.values().copied().max().unwrap_or(0) }
    pub fn internal_fragmentation(&self) -> usize {
        self.allocated.values().map(|a| (a.total - HEADER) - a.requested).sum()
    }

    pub fn alloc(&mut self, size: usize) -> Result<usize, AllocError> {
        if size == 0 { return Err(AllocError::InvalidSize); }
        let total = block_total(size);
        // first-fit: lowest-address free block that fits (BTreeMap iterates ascending)
        let found = self.free.iter().find(|(_, &sz)| sz >= total).map(|(&s, &sz)| (s, sz));
        let (start, fsz) = match found { Some(v) => v, None => return Err(AllocError::OutOfMemory) };
        self.free.remove(&start);
        let alloc_total = if fsz - total >= MIN_BLOCK {
            self.free.insert(start + total, fsz - total);
            total
        } else { fsz }; // remainder too small to split: internal fragmentation
        // callers see the payload pointer (malloc-style), block start is 8B earlier
        self.allocated.insert(start + HEADER, AllocInfo { total: alloc_total, requested: size });
        Ok(start + HEADER)
    }

    pub fn free(&mut self, offset: usize) -> Result<(), AllocError> {
        let info = self.allocated.remove(&offset).ok_or(AllocError::InvalidFree(offset))?;
        // coalesce with next neighbour (block starts are payload - HEADER)
        let mut start = offset - HEADER;
        let mut total = info.total;
        if let Some(&next_sz) = self.free.get(&(start + total)) {
            self.free.remove(&(start + total));
            total += next_sz;
        }
        // coalesce with previous neighbour
        if let Some((&prev_start, &prev_sz)) = self.free.iter().rev().find(|(&s, _)| s + self.free[&s] == start) {
            self.free.remove(&prev_start);
            start = prev_start;
            total += prev_sz;
        }
        self.free.insert(start, total);
        Ok(())
    }

    fn usable_range(&self, offset: usize, len: usize) -> Result<usize, AllocError> {
        // range must lie within one allocation's payload [payload, payload+usable)
        for (&s, a) in &self.allocated {
            let lo = s;
            let hi = s + (a.total - HEADER);
            if offset >= lo && offset.saturating_add(len) <= hi { return Ok(offset); }
        }
        Err(AllocError::OutOfBounds { offset, len })
    }

    pub fn write(&mut self, offset: usize, data: &[u8]) -> Result<(), AllocError> {
        self.usable_range(offset, data.len())?;
        self.heap[offset..offset + data.len()].copy_from_slice(data);
        Ok(())
    }
    pub fn read(&self, offset: usize, len: usize) -> Result<Vec<u8>, AllocError> {
        self.usable_range(offset, len)?;
        Ok(self.heap[offset..offset + len].to_vec())
    }
}

// ---------- Tri-color mark-sweep GC over the allocator ----------
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Color { White, Gray, Black }

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum GcError {
    UnknownObject(usize),
    InvalidField { object: usize, field: usize },
    Alloc(AllocError),
}
impl fmt::Display for GcError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            GcError::UnknownObject(id) => write!(f, "unknown object {id}"),
            GcError::InvalidField { object, field } => write!(f, "object {object} has no field {field}"),
            GcError::Alloc(e) => write!(f, "allocation failed: {e}"),
        }
    }
}
impl std::error::Error for GcError {
    fn source(&self) -> Option<&(dyn std::error::Error + 'static)> {
        match self { GcError::Alloc(e) => Some(e), _ => None }
    }
}
impl From<AllocError> for GcError { fn from(e: AllocError) -> Self { GcError::Alloc(e) } }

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
    pub fn new(capacity_bytes: usize) -> Self {
        Self { allocator: Allocator::new(capacity_bytes), objects: BTreeMap::new(), roots: BTreeSet::new(), next_id: 0 }
    }
    pub fn allocator(&self) -> &Allocator { &self.allocator }
    pub fn len(&self) -> usize { self.objects.len() }
    pub fn is_empty(&self) -> bool { self.objects.is_empty() }
    pub fn contains(&self, id: usize) -> bool { self.objects.contains_key(&id) }

    pub fn alloc(&mut self, value: i64, num_fields: usize) -> Result<usize, GcError> {
        let bytes = 8 + 8 * num_fields;
        let offset = self.allocator.alloc(bytes)?;
        let id = self.next_id;
        self.next_id += 1;
        self.objects.insert(id, Object { value, fields: vec![None; num_fields], color: Color::White, offset });
        Ok(id)
    }
    fn obj(&self, id: usize) -> Result<&Object, GcError> {
        self.objects.get(&id).ok_or(GcError::UnknownObject(id))
    }
    pub fn value(&self, id: usize) -> Result<i64, GcError> { Ok(self.obj(id)?.value) }
    pub fn field_count(&self, id: usize) -> Result<usize, GcError> { Ok(self.obj(id)?.fields.len()) }
    pub fn get_field(&self, id: usize, field: usize) -> Result<Option<usize>, GcError> {
        let o = self.obj(id)?;
        o.fields.get(field).copied().ok_or(GcError::InvalidField { object: id, field })
    }
    pub fn set_field(&mut self, id: usize, field: usize, target: Option<usize>) -> Result<(), GcError> {
        if !self.objects.contains_key(&id) { return Err(GcError::UnknownObject(id)); }
        if let Some(t) = target { if !self.objects.contains_key(&t) { return Err(GcError::UnknownObject(t)); } }
        let o = self.objects.get_mut(&id).unwrap();
        if field >= o.fields.len() { return Err(GcError::InvalidField { object: id, field }); }
        o.fields[field] = target;
        Ok(())
    }
    pub fn add_root(&mut self, id: usize) -> Result<(), GcError> {
        if !self.objects.contains_key(&id) { return Err(GcError::UnknownObject(id)); }
        self.roots.insert(id);
        Ok(())
    }
    pub fn remove_root(&mut self, id: usize) -> bool { self.roots.remove(&id) }
    pub fn is_root(&self, id: usize) -> bool { self.roots.contains(&id) }
    pub fn roots(&self) -> Vec<usize> { self.roots.iter().copied().collect() }
    pub fn color_of(&self, id: usize) -> Result<Color, GcError> { Ok(self.obj(id)?.color) }

    /// Reachable count from roots, without mutating colors or sweeping.
    pub fn mark_count(&self) -> usize {
        let mut seen: BTreeSet<usize> = BTreeSet::new();
        let mut stack: Vec<usize> = self.roots.iter().copied().collect();
        while let Some(id) = stack.pop() {
            if !seen.insert(id) { continue; }
            if let Some(o) = self.objects.get(&id) {
                for &f in &o.fields { if let Some(t) = f { stack.push(t); } }
            }
        }
        seen.iter().filter(|id| self.objects.contains_key(id)).count()
    }

    pub fn collect(&mut self) -> GcReport {
        for o in self.objects.values_mut() { o.color = Color::White; }
        // Iterative tri-color marking: push Gray, blacken on pop (no recursion:
        // arbitrarily deep chains cannot overflow the call stack).
        let mut stack: Vec<usize> = Vec::new();
        for &r in &self.roots {
            if let Some(o) = self.objects.get_mut(&r) { if o.color == Color::White { o.color = Color::Gray; stack.push(r); } }
        }
        while let Some(id) = stack.pop() {
            let children: Vec<usize> = match self.objects.get_mut(&id) {
                Some(o) if o.color == Color::Gray => {
                    o.color = Color::Black;
                    o.fields.iter().filter_map(|&f| f).collect()
                }
                _ => continue,
            };
            for t in children {
                if let Some(o) = self.objects.get_mut(&t) {
                    if o.color == Color::White { o.color = Color::Gray; stack.push(t); }
                }
            }
        }
        let mut swept_ids: Vec<usize> = Vec::new();
        let mut marked = 0usize;
        for (&id, o) in &self.objects {
            if o.color == Color::Black { marked += 1; } else { swept_ids.push(id); }
        }
        for id in &swept_ids {
            if let Some(o) = self.objects.remove(id) {
                let _ = self.allocator.free(o.offset);
            }
        }
        GcReport { marked, swept: swept_ids.len(), remaining: self.objects.len() }
    }
}
