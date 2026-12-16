//! TODO: implement the SPSC ring. See README for the exact API and ordering rules.
use std::cell::UnsafeCell;
use std::mem::MaybeUninit;
use std::sync::atomic::AtomicUsize;
use std::sync::Arc;

pub const CACHE_LINE_BYTES: usize = 64;

#[repr(align(64))]
pub struct PaddedAtomicUsize {
    inner: AtomicUsize,
    _padding: [u8; 56],
}
impl PaddedAtomicUsize {
    pub fn new(_value: usize) -> Self { todo!("implement PaddedAtomicUsize::new") }
    pub fn load(&self) -> usize { todo!("implement PaddedAtomicUsize::load") }
    pub fn store(&self, _value: usize) { todo!("implement PaddedAtomicUsize::store") }
    pub fn fetch_add(&self, _value: usize) -> usize { todo!("implement PaddedAtomicUsize::fetch_add") }
}

#[repr(C)]
pub struct UnpaddedCounters {
    pub a: AtomicUsize,
    pub b: AtomicUsize,
}
impl UnpaddedCounters {
    pub fn new() -> Self { todo!("implement UnpaddedCounters::new") }
    pub fn inc_a(&self) -> usize { todo!("implement UnpaddedCounters::inc_a") }
    pub fn inc_b(&self) -> usize { todo!("implement UnpaddedCounters::inc_b") }
    pub fn get_a(&self) -> usize { todo!("implement UnpaddedCounters::get_a") }
    pub fn get_b(&self) -> usize { todo!("implement UnpaddedCounters::get_b") }
}

#[repr(C)]
pub struct PaddedCounters {
    pub a: PaddedAtomicUsize,
    pub b: PaddedAtomicUsize,
}
impl PaddedCounters {
    pub fn new() -> Self { todo!("implement PaddedCounters::new") }
    pub fn inc_a(&self) -> usize { todo!("implement PaddedCounters::inc_a") }
    pub fn inc_b(&self) -> usize { todo!("implement PaddedCounters::inc_b") }
    pub fn get_a(&self) -> usize { todo!("implement PaddedCounters::get_a") }
    pub fn get_b(&self) -> usize { todo!("implement PaddedCounters::get_b") }
}

pub fn cache_line_index(address: usize) -> usize { todo!("implement cache_line_index") }
pub fn same_cache_line(a: usize, b: usize) -> bool { todo!("implement same_cache_line") }
pub fn unpadded_counter_distance() -> usize { todo!("implement unpadded_counter_distance") }
pub fn padded_counter_distance() -> usize { todo!("implement padded_counter_distance") }
pub fn hammer_counters(_padded: bool, _increments: u64) -> (u64, u64) { todo!("implement hammer_counters") }

pub struct SpscRing<T> {
    pub(crate) slots: Box<[UnsafeCell<MaybeUninit<T>>]>,
    pub(crate) capacity: usize,
    pub(crate) mask: usize,
    pub(crate) head: PaddedAtomicUsize,
    pub(crate) tail: PaddedAtomicUsize,
}
unsafe impl<T: Send> Send for SpscRing<T> {}
unsafe impl<T: Send> Sync for SpscRing<T> {}
impl<T> SpscRing<T> {
    pub fn new(_capacity: usize) -> Self { todo!("implement SpscRing::new") }
    pub fn capacity(&self) -> usize { todo!("implement SpscRing::capacity") }
    pub fn len(&self) -> usize { todo!("implement SpscRing::len") }
    pub fn is_empty(&self) -> bool { todo!("implement SpscRing::is_empty") }
    pub fn is_full(&self) -> bool { todo!("implement SpscRing::is_full") }
    pub fn head_index(&self) -> usize { todo!("implement SpscRing::head_index") }
    pub fn tail_index(&self) -> usize { todo!("implement SpscRing::tail_index") }
    pub fn head_tail_distance_bytes(&self) -> usize { todo!("implement SpscRing::head_tail_distance_bytes") }
}

pub struct Producer<T> {
    pub(crate) ring: Arc<SpscRing<T>>,
    pub(crate) cached_tail: usize,
    pub(crate) cached_head: usize,
}
impl<T> Producer<T> {
    pub fn try_push(&mut self, _value: T) -> Result<(), T> { todo!("implement Producer::try_push") }
    pub fn capacity(&self) -> usize { todo!("implement Producer::capacity") }
    pub fn cached_tail(&self) -> usize { todo!("implement Producer::cached_tail") }
    pub fn cached_head(&self) -> usize { todo!("implement Producer::cached_head") }
    pub fn ring(&self) -> &SpscRing<T> { todo!("implement Producer::ring") }
}

pub struct Consumer<T> {
    pub(crate) ring: Arc<SpscRing<T>>,
    pub(crate) cached_head: usize,
    pub(crate) cached_tail: usize,
}
impl<T> Consumer<T> {
    pub fn try_pop(&mut self) -> Option<T> { todo!("implement Consumer::try_pop") }
    pub fn capacity(&self) -> usize { todo!("implement Consumer::capacity") }
    pub fn cached_head(&self) -> usize { todo!("implement Consumer::cached_head") }
    pub fn cached_tail(&self) -> usize { todo!("implement Consumer::cached_tail") }
    pub fn ring(&self) -> &SpscRing<T> { todo!("implement Consumer::ring") }
}

pub fn spsc_channel<T>(_capacity: usize) -> (Producer<T>, Consumer<T>) { todo!("implement spsc_channel") }
pub fn run_spsc_transfer(_capacity: usize, _n: u64) -> (u64, u128) { todo!("implement run_spsc_transfer") }
