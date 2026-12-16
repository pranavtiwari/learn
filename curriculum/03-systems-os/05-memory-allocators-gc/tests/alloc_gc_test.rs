use alloc_gc::*;

#[test]
fn size_class_powers_of_two() {
    assert_eq!(size_class(0), 16);
    assert_eq!(size_class(1), 16);
    assert_eq!(size_class(16), 16);
    assert_eq!(size_class(17), 32);
    assert_eq!(size_class(32), 32);
    assert_eq!(size_class(33), 64);
    assert_eq!(size_class(1024), 1024);
    assert_eq!(size_class(1025), 2048);
}

#[test]
fn allocator_first_fit_split_and_stats_invariant() {
    let mut a = Allocator::new(256);
    assert_eq!(a.capacity(), 256);
    assert_eq!(a.free_bytes(), 256);
    assert_eq!(a.num_free_blocks(), 1);
    let p1 = a.alloc(24).unwrap(); // block total 32 (8 hdr + 24)
    assert_eq!(p1, 8); // payload after first 8B header
    assert_eq!(a.num_allocations(), 1);
    assert_eq!(a.allocated_bytes(), 24);
    assert_eq!(a.free_bytes(), 224);
    assert_eq!(a.internal_fragmentation(), 0);
    let p2 = a.alloc(8).unwrap(); // block 16
    assert_eq!(p2, 8 + 32);
    // invariant: allocated usable + headers + free == capacity
    assert_eq!(a.allocated_bytes() + 8 * a.num_allocations() + a.free_bytes(), 256);
    assert_eq!(a.alloc(0), Err(AllocError::InvalidSize));
    assert_eq!(a.alloc(10_000), Err(AllocError::OutOfMemory));
}

#[test]
fn allocator_write_read_within_allocation_only() {
    let mut a = Allocator::new(128);
    let p = a.alloc(16).unwrap();
    a.write(p, b"hello").unwrap();
    assert_eq!(a.read(p, 5).unwrap(), b"hello".to_vec());
    a.write(p + 11, b"world").unwrap(); // exactly fills usable bytes 11..16
    assert_eq!(a.read(p, 16).unwrap()[11..], *b"world");
    assert!(matches!(a.write(p + 14, b"toolong"), Err(AllocError::OutOfBounds { .. })));
    assert!(matches!(a.read(p + 15, 2), Err(AllocError::OutOfBounds { .. })));
    assert!(matches!(a.read(0, 1), Err(AllocError::OutOfBounds { .. }))); // header / unallocated
    assert!(matches!(a.write(120, b"x"), Err(AllocError::OutOfBounds { .. }))); // free space
}

#[test]
fn allocator_free_coalesces_and_reuses_lowest_fit() {
    let mut a = Allocator::new(256);
    let p1 = a.alloc(56).unwrap(); // block 64
    let p2 = a.alloc(56).unwrap(); // block 64
    let p3 = a.alloc(56).unwrap(); // block 64
    a.free(p2).unwrap(); // hole in the middle
    assert_eq!(a.num_free_blocks(), 2);
    assert_eq!(a.largest_free_block(), 64);
    // first-fit reuses the hole for a small request
    let p4 = a.alloc(8).unwrap();
    assert_eq!(p4, p2);
    a.free(p1).unwrap(); a.free(p3).unwrap(); a.free(p4).unwrap();
    // fully coalesced back
    assert_eq!(a.num_allocations(), 0);
    assert_eq!(a.num_free_blocks(), 1);
    assert_eq!(a.free_bytes(), 256);
    assert_eq!(a.largest_free_block(), 256);
    // and reusable for one big block
    assert!(a.alloc(240).is_ok());
}

#[test]
fn allocator_double_and_interior_free_rejected() {
    let mut a = Allocator::new(128);
    let p = a.alloc(32).unwrap();
    assert_eq!(a.free(p + 8), Err(AllocError::InvalidFree(p + 8))); // interior
    assert_eq!(a.free(999), Err(AllocError::InvalidFree(999)));
    a.free(p).unwrap();
    assert_eq!(a.free(p), Err(AllocError::InvalidFree(p))); // double free
}

#[test]
fn allocator_internal_fragmentation_when_remainder_too_small() {
    // capacity 64: alloc(40) -> block 48, remainder 16 splits (== MIN) fine.
    // alloc(48) -> block 56, remainder 8 < 16: whole block consumed, usable 56.
    let mut a = Allocator::new(64);
    let p = a.alloc(48).unwrap();
    assert_eq!(a.allocated_bytes(), 56);
    assert_eq!(a.internal_fragmentation(), 8);
    assert_eq!(a.free_bytes(), 0);
    a.free(p).unwrap();
    assert_eq!(a.free_bytes(), 64);
}

#[test]
fn allocator_fragmented_free_space_cannot_serve_big_request() {
    let mut a = Allocator::new(192);
    let p1 = a.alloc(56).unwrap();
    let keep = a.alloc(56).unwrap();
    let p3 = a.alloc(56).unwrap();
    a.free(p1).unwrap(); a.free(p3).unwrap();
    // 128 free bytes in two non-adjacent 64B blocks (+0 tail? blocks: 64+64+64=192 exactly)
    assert_eq!(a.free_bytes(), 128);
    assert_eq!(a.alloc(120), Err(AllocError::OutOfMemory));
    a.free(keep).unwrap(); // now coalesces everything
    assert!(a.alloc(120).is_ok());
}

#[test]
fn gc_reachable_survive_unreachable_swept() {
    let mut h = Heap::new(4096);
    let a = h.alloc(10, 1).unwrap();
    let b = h.alloc(20, 1).unwrap();
    let c = h.alloc(30, 0).unwrap(); // garbage
    h.set_field(a, 0, Some(b)).unwrap();
    h.add_root(a).unwrap();
    assert_eq!(h.mark_count(), 2);
    let r = h.collect();
    assert_eq!(r, GcReport { marked: 2, swept: 1, remaining: 2 });
    assert!(h.contains(a) && h.contains(b) && !h.contains(c));
    assert_eq!(h.value(b), Ok(20));
    assert_eq!(h.color_of(a), Ok(Color::Black));
    assert_eq!(h.color_of(c), Err(GcError::UnknownObject(c)));
    // allocator handed the swept bytes back
    assert_eq!(h.allocator().num_allocations(), h.len());
}

#[test]
fn gc_cycles_reachable_survive_unreachable_cycles_collected() {
    let mut h = Heap::new(8192);
    let a = h.alloc(1, 1).unwrap();
    let b = h.alloc(2, 1).unwrap();
    h.set_field(a, 0, Some(b)).unwrap();
    h.set_field(b, 0, Some(a)).unwrap(); // reachable cycle
    let x = h.alloc(3, 1).unwrap();
    let y = h.alloc(4, 1).unwrap();
    h.set_field(x, 0, Some(y)).unwrap();
    h.set_field(y, 0, Some(x)).unwrap(); // garbage cycle
    let s = h.alloc(5, 1).unwrap();
    h.set_field(s, 0, Some(s)).unwrap(); // garbage self-cycle
    h.add_root(a).unwrap();
    let r = h.collect();
    assert_eq!(r.marked, 2); assert_eq!(r.swept, 3); assert_eq!(r.remaining, 2);
    assert!(h.contains(a) && h.contains(b));
    assert!(!h.contains(x) && !h.contains(y) && !h.contains(s));
    // dropping the root frees the cycle on the next pass
    assert!(h.remove_root(a));
    let r2 = h.collect();
    assert_eq!(r2, GcReport { marked: 0, swept: 2, remaining: 0 });
    assert!(h.is_empty());
    assert_eq!(h.allocator().num_allocations(), 0);
}

#[test]
fn gc_root_removal_and_multiple_roots() {
    let mut h = Heap::new(4096);
    let a = h.alloc(1, 1).unwrap();
    let b = h.alloc(2, 0).unwrap();
    let c = h.alloc(3, 0).unwrap();
    h.set_field(a, 0, Some(c)).unwrap();
    h.add_root(a).unwrap(); h.add_root(b).unwrap(); h.add_root(b).unwrap(); // idempotent
    assert_eq!(h.roots(), vec![a, b]);
    assert!(h.is_root(a));
    assert_eq!(h.collect().marked, 3);
    h.remove_root(a);
    let r = h.collect();
    assert_eq!(r.marked, 1); assert_eq!(r.swept, 2);
    assert!(h.contains(b));
    // new allocations are White until the next collect blackens them if rooted
    let d = h.alloc(4, 0).unwrap();
    assert_eq!(h.color_of(d), Ok(Color::White));
    h.add_root(d).unwrap();
    assert_eq!(h.collect(), GcReport { marked: 2, swept: 0, remaining: 2 });
}

#[test]
fn gc_errors_for_unknown_and_bad_fields() {
    let mut h = Heap::new(1024);
    let a = h.alloc(7, 1).unwrap();
    assert_eq!(h.value(999), Err(GcError::UnknownObject(999)));
    assert_eq!(h.set_field(999, 0, None), Err(GcError::UnknownObject(999)));
    assert_eq!(h.set_field(a, 5, None), Err(GcError::InvalidField { object: a, field: 5 }));
    assert_eq!(h.set_field(a, 0, Some(999)), Err(GcError::UnknownObject(999)));
    assert_eq!(h.get_field(a, 5), Err(GcError::InvalidField { object: a, field: 5 }));
    assert_eq!(h.add_root(999), Err(GcError::UnknownObject(999)));
    assert_eq!(h.get_field(a, 0), Ok(None));
    h.set_field(a, 0, Some(a)).unwrap();
    assert_eq!(h.get_field(a, 0), Ok(Some(a)));
    h.set_field(a, 0, None).unwrap();
    assert_eq!(h.get_field(a, 0), Ok(None));
    assert_eq!(h.field_count(a), Ok(1));
}

#[test]
fn gc_deep_chain_does_not_recurse() {
    let mut h = Heap::new(1 << 20);
    let n = 5000;
    let mut prev = h.alloc(0, 1).unwrap();
    h.add_root(prev).unwrap();
    for i in 1..n {
        let cur = h.alloc(i as i64, 1).unwrap();
        h.set_field(prev, 0, Some(cur)).unwrap();
        prev = cur;
    }
    assert_eq!(h.mark_count(), n);
    let r = h.collect();
    assert_eq!(r.marked, n); assert_eq!(r.swept, 0);
}

#[test]
fn gc_out_of_memory_when_heap_exhausted_and_recovers_after_collect() {
    let mut h = Heap::new(256);
    let mut keep = Vec::new();
    loop {
        match h.alloc(1, 4) {
            Ok(id) => keep.push(id),
            Err(GcError::Alloc(AllocError::OutOfMemory)) => break,
            Err(e) => panic!("unexpected error: {e}"),
        }
    }
    assert!(!keep.is_empty());
    // nothing rooted: collect frees everything, allocation works again
    let r = h.collect();
    assert_eq!(r.swept, keep.len());
    assert!(h.alloc(1, 4).is_ok());
}

#[test]
fn gc_diamond_sharing_marked_once() {
    let mut h = Heap::new(4096);
    let root = h.alloc(0, 2).unwrap();
    let l = h.alloc(1, 1).unwrap();
    let r_ = h.alloc(2, 1).unwrap();
    let shared = h.alloc(3, 0).unwrap();
    h.set_field(root, 0, Some(l)).unwrap();
    h.set_field(root, 1, Some(r_)).unwrap();
    h.set_field(l, 0, Some(shared)).unwrap();
    h.set_field(r_, 0, Some(shared)).unwrap();
    h.add_root(root).unwrap();
    assert_eq!(h.mark_count(), 4);
    assert_eq!(h.collect(), GcReport { marked: 4, swept: 0, remaining: 4 });
}
