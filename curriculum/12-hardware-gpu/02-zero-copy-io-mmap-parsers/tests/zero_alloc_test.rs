use std::alloc::{GlobalAlloc, Layout, System};
use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering};
use zero_copy_lab::*;

struct CountingAllocator;

static COUNTING_ENABLED: AtomicBool = AtomicBool::new(false);
static ALLOC_COUNT: AtomicUsize = AtomicUsize::new(0);

unsafe impl GlobalAlloc for CountingAllocator {
    unsafe fn alloc(&self, layout: Layout) -> *mut u8 {
        if COUNTING_ENABLED.load(Ordering::Relaxed) {
            ALLOC_COUNT.fetch_add(1, Ordering::Relaxed);
        }
        unsafe { System.alloc(layout) }
    }

    unsafe fn dealloc(&self, ptr: *mut u8, layout: Layout) {
        unsafe { System.dealloc(ptr, layout) }
    }
}

#[global_allocator]
static GLOBAL: CountingAllocator = CountingAllocator;

#[test]
fn hot_path_performs_zero_heap_allocations() {
    let mut buf = Vec::new();
    for i in 0..64u8 {
        let payload = [i; 37];
        write_record(&mut buf, i % 5, &payload).expect("encode");
    }
    let parts = [&buf[..17], &buf[17..113], &buf[113..]];

    ALLOC_COUNT.store(0, Ordering::SeqCst);
    COUNTING_ENABLED.store(true, Ordering::SeqCst);

    let count = count_records(&buf).unwrap();
    let total = sum_payload_len(&buf).unwrap();
    let found = find_kind(&buf, 4).unwrap().unwrap();
    let p_count = count_parts(&parts).unwrap();
    let p_scan = scan_parts(&parts, 4).unwrap();

    let mut cur = Cursor::new(&buf);
    let mut seen = 0usize;
    let mut bytes = 0usize;
    while let Some(rec) = cur.next_record().unwrap() {
        seen += 1;
        bytes += rec.payload.len();
    }

    COUNTING_ENABLED.store(false, Ordering::SeqCst);
    let allocs = ALLOC_COUNT.load(Ordering::SeqCst);

    assert_eq!(allocs, 0, "expected 0 heap allocations on parse hot path, observed {allocs}");
    assert_eq!(count, 64);
    assert_eq!(total, 64 * 37);
    assert_eq!(found.kind, 4);
    assert_eq!(p_count, 64);
    assert!(p_scan.is_some());
    assert_eq!(seen, 64);
    assert_eq!(bytes, 64 * 37);
}
