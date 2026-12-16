use event_runtime::*;
use std::io::{Read, Write};
use std::net::{TcpListener, TcpStream};
use std::sync::{Arc, Mutex};
use std::time::Duration;

#[test]
fn reactor_level_reports_all_ready_sorted() {
    let mut r = Reactor::new(TriggerMode::Level);
    assert!(r.is_empty());
    assert!(r.register(5)); assert!(r.register(2)); assert!(!r.register(5));
    assert_eq!(r.len(), 2);
    assert!(r.set_ready(5, true)); assert!(r.set_ready(2, true));
    assert_eq!(r.poll_ready(), vec![2, 5]);
    // level-triggered: still ready on next poll
    assert_eq!(r.poll_ready(), vec![2, 5]);
    assert!(r.set_ready(2, false));
    assert_eq!(r.poll_ready(), vec![5]);
    assert!(!r.set_ready(99, true)); // unregistered
    assert!(r.unregister(5)); assert!(!r.unregister(5));
    assert_eq!(r.poll_ready(), Vec::<usize>::new());
}

#[test]
fn reactor_edge_only_newly_ready() {
    let mut r = Reactor::new(TriggerMode::Edge);
    r.register(1); r.register(2);
    r.set_ready(1, true);
    assert_eq!(r.poll_ready(), vec![1]);
    assert_eq!(r.poll_ready(), Vec::<usize>::new()); // no new edge
    r.set_ready(2, true);
    assert_eq!(r.poll_ready(), vec![2]);
    r.set_ready(1, false);
    assert_eq!(r.poll_ready(), Vec::<usize>::new());
    r.set_ready(1, true); // re-edge after a not-ready poll
    assert_eq!(r.poll_ready(), vec![1]);
    r.unregister(1); r.set_ready(2, false);
    assert_eq!(r.poll_ready(), Vec::<usize>::new());
    r.set_ready(2, true);
    assert_eq!(r.poll_ready(), vec![2]);
}

#[test]
fn timer_wheel_ordering_cancel_and_wrap() {
    let mut w = TimerWheel::new(8);
    assert!(w.is_empty()); assert_eq!(w.next_deadline(), None);
    w.schedule(30, 3); w.schedule(10, 1); w.schedule(10, 2); w.schedule(100, 4);
    assert_eq!(w.len(), 4); assert_eq!(w.next_deadline(), Some(10));
    assert_eq!(w.advance(9), Vec::<u64>::new()); assert_eq!(w.now_ms(), 9);
    assert_eq!(w.advance(1), vec![1, 2]); // same deadline: insertion order
    assert!(w.contains(3)); assert!(!w.contains(1));
    assert!(w.cancel(3)); assert!(!w.cancel(3)); assert!(!w.cancel(999));
    assert_eq!(w.advance(200), vec![4]);
    assert!(w.is_empty()); assert_eq!(w.now_ms(), 210);
}

#[test]
fn timer_wheel_zero_delay_and_many_slots() {
    let mut w = TimerWheel::new(0); // treated as 1 slot
    w.schedule(0, 7);
    assert_eq!(w.advance(0), vec![7]);
    let mut w2 = TimerWheel::new(1024);
    for i in 0..50u64 { w2.schedule(50 - i, i); } // deadlines 50..1 reversed
    let due = w2.advance(50);
    let mut expect: Vec<u64> = (0..50).collect();
    expect.reverse(); // earliest deadline (delay 1, id 49) first
    assert_eq!(due, expect);
}

#[test]
fn block_on_ready_and_yield() {
    assert_eq!(block_on(async { 42 }), 42);
    let out = block_on(async {
        yield_now().await;
        yield_now().await;
        "done"
    });
    assert_eq!(out, "done");
    assert_eq!(block_on(std::future::ready(vec![1, 2, 3])), vec![1, 2, 3]);
}

#[test]
fn executor_runs_tasks_and_sleepers_in_deadline_order() {
    let mut ex = Executor::new();
    let clock = ex.clock();
    let log = Arc::new(Mutex::new(Vec::new()));
    for (delay, label) in [(30u64, "c"), (10, "a"), (20, "b")] {
        let (clk, lg) = (clock.clone(), log.clone());
        ex.spawn(async move {
            clk.sleep(delay).await;
            lg.lock().unwrap().push(label);
        });
    }
    assert_eq!(ex.pending_tasks(), 3);
    assert_eq!(ex.run(), 3);
    assert_eq!(*log.lock().unwrap(), vec!["a", "b", "c"]);
    assert_eq!(ex.now_ms(), 30);
    assert_eq!(ex.pending_tasks(), 0);
    assert_eq!(ex.run(), 0); // empty run is a no-op
}

#[test]
fn executor_interleaves_yielding_tasks() {
    let mut ex = Executor::new();
    let log = Arc::new(Mutex::new(Vec::new()));
    for name in ["x", "y"] {
        let lg = log.clone();
        ex.spawn(async move {
            for _ in 0..3 {
                lg.lock().unwrap().push(name);
                yield_now().await;
            }
        });
    }
    assert_eq!(ex.run(), 2);
    assert_eq!(*log.lock().unwrap(), vec!["x", "y", "x", "y", "x", "y"]);
}

#[test]
fn executor_sleep_until_past_deadline_is_ready_and_chained_sleeps() {
    let mut ex = Executor::new();
    let clock = ex.clock();
    let log = Arc::new(Mutex::new(Vec::<u64>::new()));
    let lg = log.clone();
    ex.spawn(async move {
        clock.sleep_until(0).await; // already past
        lg.lock().unwrap().push(clock.now_ms());
        clock.sleep(5).await;
        lg.lock().unwrap().push(clock.now_ms());
        clock.sleep(5).await;
        lg.lock().unwrap().push(clock.now_ms());
    });
    assert_eq!(ex.run(), 1);
    assert_eq!(*log.lock().unwrap(), vec![0, 5, 10]);
}

#[test]
fn executor_deadlock_task_terminates_instead_of_hanging() {
    use std::future::Future;
    use std::pin::Pin;
    use std::task::{Context, Poll};
    struct Never;
    impl Future for Never {
        type Output = ();
        fn poll(self: Pin<&mut Self>, _cx: &mut Context<'_>) -> Poll<()> { Poll::Pending }
    }
    let mut ex = Executor::new();
    ex.spawn(Never);
    assert_eq!(ex.run(), 0); // no timer source: must not hang
    assert_eq!(ex.pending_tasks(), 1);
}

fn echo_roundtrip(payloads: &[&[u8]]) -> EchoStats {
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let addr = listener.local_addr().unwrap();
    let n = payloads.len();
    let handle = std::thread::spawn(move || {
        run_echo_server(listener, EchoConfig { max_connections: n, idle_timeout_ms: 2000 }).unwrap()
    });
    for p in payloads {
        let mut s = TcpStream::connect(addr).unwrap();
        s.set_read_timeout(Some(Duration::from_secs(3))).unwrap();
        s.write_all(p).unwrap();
        let mut got = vec![0u8; p.len()];
        s.read_exact(&mut got).unwrap();
        assert_eq!(&got, *p);
        s.shutdown(std::net::Shutdown::Write).unwrap();
        // server sees EOF and closes; drop client
    }
    handle.join().unwrap()
}

#[test]
fn echo_server_single_and_multiple_clients() {
    let st = echo_roundtrip(&[b"hello"]);
    assert_eq!(st.accepted, 1); assert_eq!(st.echoed_bytes, 5);
    let st = echo_roundtrip(&[b"abc", b"", b"longer payload here"]);
    assert_eq!(st.accepted, 3); assert_eq!(st.echoed_bytes, 3 + 19);
}

#[test]
fn echo_server_idle_timeout_closes_silent_client() {
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let addr = listener.local_addr().unwrap();
    let handle = std::thread::spawn(move || {
        run_echo_server(listener, EchoConfig { max_connections: 1, idle_timeout_ms: 60 }).unwrap()
    });
    let mut s = TcpStream::connect(addr).unwrap();
    s.set_read_timeout(Some(Duration::from_secs(3))).unwrap();
    // send nothing; server must time us out and close (read returns 0)
    let mut byte = [0u8; 1];
    let n = s.read(&mut byte).unwrap();
    assert_eq!(n, 0);
    let st = handle.join().unwrap();
    assert_eq!(st.accepted, 1); assert_eq!(st.timed_out, 1); assert_eq!(st.echoed_bytes, 0);
}

#[test]
fn echo_server_zero_connections_returns_immediately() {
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let st = run_echo_server(listener, EchoConfig { max_connections: 0, idle_timeout_ms: 10 }).unwrap();
    assert_eq!(st, EchoStats::default());
}

#[test]
fn echo_large_payload_chunked() {
    let big: Vec<u8> = (0..30_000u32).map(|i| (i % 251) as u8).collect();
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let addr = listener.local_addr().unwrap();
    let handle = std::thread::spawn(move || {
        run_echo_server(listener, EchoConfig { max_connections: 1, idle_timeout_ms: 3000 }).unwrap()
    });
    let mut s = TcpStream::connect(addr).unwrap();
    s.set_read_timeout(Some(Duration::from_secs(4))).unwrap();
    s.write_all(&big).unwrap();
    let mut got = vec![0u8; big.len()];
    s.read_exact(&mut got).unwrap();
    assert_eq!(got, big);
    s.shutdown(std::net::Shutdown::Write).unwrap();
    let st = handle.join().unwrap();
    assert_eq!(st.echoed_bytes, 30_000);
}
