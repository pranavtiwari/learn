use mpmc_queue::Queue;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::Arc;
use std::thread;

#[test]
fn capacity_validation_and_empty_behavior() {
    assert!(Queue::<u64>::new(0).is_none());
    assert!(Queue::<u64>::new(1).is_none());
    assert!(Queue::<u64>::new(3).is_none());
    assert!(Queue::<u64>::new(5).is_none());
    assert!(Queue::<u64>::new(6).is_none());
    assert!(Queue::<u64>::new(12).is_none());

    for cap in [2usize, 4, 8, 64] {
        let q = Queue::<u64>::new(cap).expect("power of two >= 2");
        assert_eq!(q.capacity(), cap);
        assert_eq!(q.len_approx(), 0);
        assert!(q.is_empty_approx());
        assert_eq!(q.try_pop(), None);
    }
}

#[test]
fn single_thread_fifo_full_and_wrap_around() {
    let q = Queue::new(4).unwrap();
    assert_eq!(q.try_pop(), None);

    for i in 0..4u64 {
        assert_eq!(q.try_push(i), Ok(()));
    }
    assert_eq!(q.len_approx(), 4);
    assert!(!q.is_empty_approx());

    // Full returns ownership of value untouched
    assert_eq!(q.try_push(99), Err(99));
    assert_eq!(q.try_push(100), Err(100));

    // Non-Copy Err return preserves payload
    let q_str = Queue::new(2).unwrap();
    q_str.try_push(String::from("a")).unwrap();
    q_str.try_push(String::from("b")).unwrap();
    assert_eq!(
        q_str.try_push(String::from("rejected")),
        Err(String::from("rejected"))
    );

    // Pop all in FIFO order
    for i in 0..4u64 {
        assert_eq!(q.try_pop(), Some(i));
    }
    assert_eq!(q.try_pop(), None);
    assert!(q.is_empty_approx());

    // Wrap-around across many cycles
    let mut next_in = 0u64;
    let mut next_out = 0u64;
    for _ in 0..500 {
        for _ in 0..3 {
            q.try_push(next_in).unwrap();
            next_in += 1;
        }
        for _ in 0..3 {
            assert_eq!(q.try_pop(), Some(next_out));
            next_out += 1;
        }
    }
    assert_eq!(next_in, 1500);
    assert_eq!(next_out, 1500);
    assert!(q.is_empty_approx());
}

#[derive(Debug)]
struct Tracked {
    id: usize,
    drops: Arc<AtomicUsize>,
}

impl Drop for Tracked {
    fn drop(&mut self) {
        self.drops.fetch_add(1, Ordering::Relaxed);
    }
}

#[test]
fn drop_drains_remaining_items_without_leaks_or_double_drop() {
    let drops = Arc::new(AtomicUsize::new(0));
    {
        let q = Queue::new(8).unwrap();
        for id in 0..6 {
            q.try_push(Tracked {
                id,
                drops: Arc::clone(&drops),
            })
            .unwrap();
        }
        assert_eq!(drops.load(Ordering::Relaxed), 0);

        let a = q.try_pop().unwrap();
        let b = q.try_pop().unwrap();
        assert_eq!(a.id, 0);
        assert_eq!(b.id, 1);
        drop(a);
        drop(b);
        assert_eq!(drops.load(Ordering::Relaxed), 2);
        // Remaining 4 items stay inside `q` and must be dropped when `q` drops.
    }
    assert_eq!(drops.load(Ordering::SeqCst), 6);
}

#[test]
fn mpsc_preserves_per_producer_fifo_order() {
    let q = Queue::new(8).unwrap();
    let producers = 4usize;
    let per_producer = 2_500usize;
    let total = producers * per_producer;

    thread::scope(|s| {
        for p in 0..producers {
            let q_ref = &q;
            s.spawn(move || {
                for seq in 0..per_producer {
                    let mut item = (p, seq);
                    loop {
                        match q_ref.try_push(item) {
                            Ok(()) => break,
                            Err(back) => {
                                item = back;
                                thread::yield_now();
                            }
                        }
                    }
                }
            });
        }

        let mut next_expected = vec![0usize; producers];
        let mut received = 0usize;
        while received < total {
            match q.try_pop() {
                Some((p, seq)) => {
                    assert_eq!(
                        seq, next_expected[p],
                        "FIFO violation for producer {p}: expected {}, got {seq}",
                        next_expected[p]
                    );
                    next_expected[p] += 1;
                    received += 1;
                }
                None => thread::yield_now(),
            }
        }
    });

    assert_eq!(q.try_pop(), None);
    assert!(q.is_empty_approx());
}

#[test]
fn spmc_preserves_monotonicity_and_conservation() {
    let q = Queue::new(8).unwrap();
    let total = 10_000usize;
    let consumers = 4usize;
    let remaining = AtomicUsize::new(total);

    let per_consumer_lists = thread::scope(|s| {
        let q_ref = &q;
        let rem_ref = &remaining;

        s.spawn(move || {
            for i in 0..total {
                let mut v = i;
                loop {
                    match q_ref.try_push(v) {
                        Ok(()) => break,
                        Err(back) => {
                            v = back;
                            thread::yield_now();
                        }
                    }
                }
            }
        });

        let mut handles = Vec::with_capacity(consumers);
        for _ in 0..consumers {
            handles.push(s.spawn(move || {
                let mut got = Vec::new();
                loop {
                    if let Some(v) = q_ref.try_pop() {
                        got.push(v);
                        rem_ref.fetch_sub(1, Ordering::Release);
                    } else if rem_ref.load(Ordering::Acquire) == 0 {
                        break;
                    } else {
                        thread::yield_now();
                    }
                }
                got
            }));
        }
        handles.into_iter().map(|h| h.join().unwrap()).collect::<Vec<_>>()
    });

    let mut seen = vec![false; total];
    for list in per_consumer_lists {
        for win in list.windows(2) {
            assert!(win[0] < win[1], "consumer observed out-of-order pair: {:?}", win);
        }
        for v in list {
            assert!(!seen[v], "duplicate item {v}");
            seen[v] = true;
        }
    }
    assert!(seen.into_iter().all(|x| x));
}

#[test]
fn mpmc_high_contention_conservation_and_drop_stress() {
    // 4 producers x 4 consumers on tight 4-slot queue
    let q = Queue::new(4).unwrap();
    let producers = 4usize;
    let consumers = 4usize;
    let per_producer = 5_000usize;
    let total = producers * per_producer;
    let remaining = AtomicUsize::new(total);

    let consumer_results = thread::scope(|s| {
        let q_ref = &q;
        let rem_ref = &remaining;

        for p in 0..producers {
            s.spawn(move || {
                for seq in 0..per_producer {
                    let mut val = (p, seq);
                    loop {
                        match q_ref.try_push(val) {
                            Ok(()) => break,
                            Err(back) => {
                                val = back;
                                thread::yield_now();
                            }
                        }
                    }
                }
            });
        }

        let mut handles = Vec::with_capacity(consumers);
        for _ in 0..consumers {
            handles.push(s.spawn(move || {
                let mut local = Vec::new();
                loop {
                    if let Some(v) = q_ref.try_pop() {
                        local.push(v);
                        rem_ref.fetch_sub(1, Ordering::Release);
                    } else if rem_ref.load(Ordering::Acquire) == 0 {
                        break;
                    } else {
                        thread::yield_now();
                    }
                }
                local
            }));
        }

        handles.into_iter().map(|h| h.join().unwrap()).collect::<Vec<_>>()
    });

    let mut seen = vec![false; total];
    let mut count = 0usize;
    for list in consumer_results {
        for (p, seq) in list {
            let idx = p * per_producer + seq;
            assert!(!seen[idx], "duplicate item ({p}, {seq})");
            seen[idx] = true;
            count += 1;
        }
    }
    assert_eq!(count, total);
    assert!(seen.into_iter().all(|x| x));
    assert_eq!(q.try_pop(), None);
    assert!(q.is_empty_approx());

    // Non-Copy Tracked drop conservation under MPMC contention
    let drops = Arc::new(AtomicUsize::new(0));
    let drop_total = 4 * 1_000;
    let rem_drop = AtomicUsize::new(drop_total);
    {
        let q_drop = Queue::new(8).unwrap();
        thread::scope(|s| {
            let q_ref = &q_drop;
            let rem_ref = &rem_drop;
            for p in 0..4usize {
                let d_ref = Arc::clone(&drops);
                s.spawn(move || {
                    for seq in 0..1_000usize {
                        let mut item = Tracked {
                            id: p * 1_000 + seq,
                            drops: Arc::clone(&d_ref),
                        };
                        loop {
                            match q_ref.try_push(item) {
                                Ok(()) => break,
                                Err(back) => {
                                    item = back;
                                    thread::yield_now();
                                }
                            }
                        }
                    }
                });
            }
            for _ in 0..4usize {
                s.spawn(move || loop {
                    if let Some(item) = q_ref.try_pop() {
                        drop(item);
                        rem_ref.fetch_sub(1, Ordering::Release);
                    } else if rem_ref.load(Ordering::Acquire) == 0 {
                        break;
                    } else {
                        thread::yield_now();
                    }
                });
            }
        });
    }
    assert_eq!(drops.load(Ordering::SeqCst), drop_total);
}
