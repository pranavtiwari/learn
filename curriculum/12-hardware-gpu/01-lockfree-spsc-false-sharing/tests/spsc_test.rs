use spsc_lab::*;
use std::mem::{align_of, size_of};

#[test]
fn padded_atomic_is_one_cache_line() {
    assert_eq!(CACHE_LINE_BYTES, 64);
    assert!(size_of::<PaddedAtomicUsize>() >= 64);
    assert!(align_of::<PaddedAtomicUsize>() >= 64);
    let p = PaddedAtomicUsize::new(7);
    assert_eq!(p.load(), 7);
    p.store(9);
    assert_eq!(p.load(), 9);
    assert_eq!(p.fetch_add(1), 9);
    assert_eq!(p.load(), 10);
}

#[test]
fn padding_distance_unpadded_vs_padded() {
    let u = unpadded_counter_distance();
    let p = padded_counter_distance();
    assert!(u > 0 && u < 64, "unpadded distance {u} must fit one line");
    assert!(p >= 64, "padded distance {p} must span at least one line");
    let c = PaddedCounters::new();
    assert!(!same_cache_line(std::ptr::addr_of!(c.a) as usize, std::ptr::addr_of!(c.b) as usize));
    let c2 = UnpaddedCounters::new();
    assert!(same_cache_line(std::ptr::addr_of!(c2.a) as usize, std::ptr::addr_of!(c2.b) as usize));
    assert_eq!(cache_line_index(0), 0);
    assert_eq!(cache_line_index(63), 0);
    assert_eq!(cache_line_index(64), 1);
    assert_eq!(cache_line_index(129), 2);
    assert!(same_cache_line(64, 127));
    assert!(!same_cache_line(63, 64));
}

#[test]
fn hammer_counters_conservation() {
    assert_eq!(hammer_counters(false, 0), (0, 0));
    assert_eq!(hammer_counters(true, 0), (0, 0));
    assert_eq!(hammer_counters(false, 20_000), (20_000, 20_000));
    assert_eq!(hammer_counters(true, 20_000), (20_000, 20_000));
}

#[test]
fn ring_layout_head_tail_padded() {
    let (prod, cons) = spsc_channel::<u64>(8);
    assert!(prod.ring().head_tail_distance_bytes() >= 64);
    assert_eq!(cons.capacity(), 8);
    assert_eq!(prod.ring().capacity(), 8);
}

#[test]
fn basic_push_pop_and_len() {
    let (mut prod, mut cons) = spsc_channel::<u64>(8);
    assert_eq!(cons.try_pop(), None);
    assert!(prod.ring().is_empty());
    assert_eq!(prod.ring().len(), 0);
    prod.try_push(10).unwrap();
    prod.try_push(20).unwrap();
    prod.try_push(30).unwrap();
    assert_eq!(prod.ring().len(), 3);
    assert!(!prod.ring().is_full());
    assert_eq!(cons.try_pop(), Some(10));
    assert_eq!(cons.try_pop(), Some(20));
    assert_eq!(prod.ring().len(), 1);
    assert_eq!(cons.try_pop(), Some(30));
    assert_eq!(cons.try_pop(), None);
    assert!(prod.ring().is_empty());
    // monotonic indices advanced past start
    assert_eq!(prod.ring().tail_index(), 3);
    assert_eq!(prod.ring().head_index(), 3);
}

#[test]
fn full_returns_value_unchanged() {
    let (mut prod, mut cons) = spsc_channel::<u64>(4);
    for i in 0..4u64 {
        prod.try_push(i).unwrap();
    }
    assert!(prod.ring().is_full());
    assert_eq!(prod.try_push(99), Err(99));
    assert_eq!(prod.try_push(100), Err(100));
    assert_eq!(cons.try_pop(), Some(0));
    prod.try_push(99).unwrap();
    assert_eq!(cons.try_pop(), Some(1));
    assert_eq!(cons.try_pop(), Some(2));
    assert_eq!(cons.try_pop(), Some(3));
    assert_eq!(cons.try_pop(), Some(99));
    assert_eq!(cons.try_pop(), None);
}

#[test]
fn wrap_around_many_cycles() {
    let (mut prod, mut cons) = spsc_channel::<u64>(8);
    // interleaved push/pop wraps slots many times
    let mut next_push = 0u64;
    let mut next_expect = 0u64;
    for _round in 0..2000 {
        for _ in 0..5 {
            prod.try_push(next_push).unwrap();
            next_push += 1;
        }
        for _ in 0..5 {
            assert_eq!(cons.try_pop(), Some(next_expect));
            next_expect += 1;
        }
    }
    assert_eq!(next_push, 10_000);
    assert_eq!(prod.ring().tail_index(), 10_000);
    assert_eq!(prod.ring().head_index(), 10_000);
    // fill exactly to capacity at a wrapped phase, drain
    for i in 0..8u64 {
        prod.try_push(100_000 + i).unwrap();
    }
    assert!(prod.ring().is_full());
    for i in 0..8u64 {
        assert_eq!(cons.try_pop(), Some(100_000 + i));
    }
}

#[test]
fn cached_shadows_track_publication() {
    let (mut prod, mut cons) = spsc_channel::<u64>(8);
    assert_eq!(prod.cached_tail(), 0);
    assert_eq!(cons.cached_head(), 0);
    prod.try_push(1).unwrap();
    prod.try_push(2).unwrap();
    assert_eq!(prod.cached_tail(), 2);
    // consumer shadow still stale until it pops (refreshes on empty shadow)
    assert_eq!(cons.try_pop(), Some(1));
    assert_eq!(cons.cached_head(), 1);
    assert_eq!(cons.cached_tail(), 2);
    assert_eq!(cons.try_pop(), Some(2));
    assert_eq!(cons.try_pop(), None);
    assert_eq!(cons.cached_tail(), 2);
}

#[test]
#[should_panic]
fn capacity_zero_panics() {
    let _ = spsc_channel::<u64>(0);
}
#[test]
#[should_panic]
fn capacity_one_panics() {
    let _ = spsc_channel::<u64>(1);
}
#[test]
#[should_panic]
fn capacity_three_panics() {
    let _ = spsc_channel::<u64>(3);
}
#[test]
#[should_panic]
fn capacity_six_panics() {
    let _ring = SpscRing::<u64>::new(6);
}

#[test]
fn concurrent_transfer_order_and_conservation() {
    let (count, sum) = run_spsc_transfer(16, 50_000);
    assert_eq!(count, 50_000);
    assert_eq!(sum, (50_000u128 * 49_999) / 2);
    let (count, sum) = run_spsc_transfer(2, 1_000);
    assert_eq!(count, 1_000);
    assert_eq!(sum, (1_000u128 * 999) / 2);
    let (count, sum) = run_spsc_transfer(1024, 0);
    assert_eq!((count, sum), (0, 0));
}

#[test]
fn threaded_fifo_order_exact() {
    let (mut prod, mut cons) = spsc_channel::<u64>(64);
    let handle = std::thread::spawn(move || {
        for i in 0..20_000u64 {
            let mut v = i;
            loop {
                match prod.try_push(v) {
                    Ok(()) => break,
                    Err(ret) => {
                        v = ret;
                        std::thread::yield_now();
                    }
                }
            }
        }
        prod
    });
    for expected in 0..20_000u64 {
        loop {
            match cons.try_pop() {
                Some(v) => {
                    assert_eq!(v, expected);
                    break;
                }
                None => std::thread::yield_now(),
            }
        }
    }
    let _ = handle.join().unwrap();
}

#[test]
fn string_values_move_through_ring() {
    let (mut prod, mut cons) = spsc_channel::<String>(4);
    prod.try_push("alpha".to_string()).unwrap();
    prod.try_push("beta".to_string()).unwrap();
    assert_eq!(cons.try_pop().unwrap(), "alpha");
    assert_eq!(cons.try_pop().unwrap(), "beta");
    assert_eq!(cons.try_pop(), None);
}
