//! Single-threaded reactor + cooperative executor (std only, deterministic).
use std::collections::{BTreeSet, VecDeque};
use std::future::Future;
use std::io::{self, Read, Write};
use std::net::TcpListener;
use std::pin::Pin;
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Mutex};
use std::task::{Context, Poll, Wake, Waker};
use std::time::{Duration, Instant};

// ---------- Reactor (level vs edge) ----------
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum TriggerMode { Level, Edge }

#[derive(Debug, Clone)]
pub struct Reactor {
    mode: TriggerMode,
    registered: BTreeSet<usize>,
    ready: BTreeSet<usize>,
    prev_ready: BTreeSet<usize>,
}
impl Reactor {
    pub fn new(mode: TriggerMode) -> Self { Self { mode, registered: BTreeSet::new(), ready: BTreeSet::new(), prev_ready: BTreeSet::new() } }
    pub fn register(&mut self, id: usize) -> bool { self.registered.insert(id) }
    pub fn unregister(&mut self, id: usize) -> bool {
        let r = self.registered.remove(&id);
        self.ready.remove(&id); self.prev_ready.remove(&id); r
    }
    pub fn set_ready(&mut self, id: usize, ready: bool) -> bool {
        if !self.registered.contains(&id) { return false; }
        if ready { self.ready.insert(id); } else { self.ready.remove(&id); }
        true
    }
    pub fn is_registered(&self, id: usize) -> bool { self.registered.contains(&id) }
    pub fn len(&self) -> usize { self.registered.len() }
    pub fn is_empty(&self) -> bool { self.registered.is_empty() }
    pub fn poll_ready(&mut self) -> Vec<usize> {
        match self.mode {
            TriggerMode::Level => self.ready.iter().copied().collect(),
            TriggerMode::Edge => {
                let out: Vec<usize> = self.ready.difference(&self.prev_ready).copied().collect();
                self.prev_ready = self.ready.clone();
                out
            }
        }
    }
}

// ---------- Timer wheel (logical clock) ----------
#[derive(Debug, Clone)]
struct TimerEntry { deadline: u64, seq: u64, id: u64 }
#[derive(Debug, Clone)]
pub struct TimerWheel {
    buckets: Vec<Vec<TimerEntry>>,
    now: u64, seq: u64, len: usize,
}
impl TimerWheel {
    pub fn new(slots: usize) -> Self {
        let n = slots.max(1);
        Self { buckets: vec![Vec::new(); n], now: 0, seq: 0, len: 0 }
    }
    fn bucket(&self, deadline: u64) -> usize { (deadline % self.buckets.len() as u64) as usize }
    pub fn schedule(&mut self, delay_ms: u64, id: u64) {
        let deadline = self.now.saturating_add(delay_ms);
        let b = self.bucket(deadline);
        self.buckets[b].push(TimerEntry { deadline, seq: self.seq, id });
        self.seq = self.seq.saturating_add(1); self.len += 1;
    }
    pub fn advance(&mut self, delta_ms: u64) -> Vec<u64> {
        self.now = self.now.saturating_add(delta_ms);
        let mut due: Vec<TimerEntry> = Vec::new();
        for bucket in &mut self.buckets {
            let mut keep = Vec::with_capacity(bucket.len());
            for e in bucket.drain(..) {
                if e.deadline <= self.now { due.push(e); } else { keep.push(e); }
            }
            *bucket = keep;
        }
        due.sort_by_key(|e| (e.deadline, e.seq));
        self.len -= due.len();
        due.into_iter().map(|e| e.id).collect()
    }
    pub fn cancel(&mut self, id: u64) -> bool {
        // Cancel the earliest-scheduled pending entry with this id.
        let mut best: Option<(usize, usize, u64)> = None; // bucket, idx, seq
        for (b, bucket) in self.buckets.iter().enumerate() {
            for (i, e) in bucket.iter().enumerate() {
                if e.id == id && best.map_or(true, |(_, _, s)| e.seq < s) { best = Some((b, i, e.seq)); }
            }
        }
        if let Some((b, i, _)) = best { self.buckets[b].remove(i); self.len -= 1; true } else { false }
    }
    pub fn contains(&self, id: u64) -> bool { self.buckets.iter().flat_map(|b| b.iter()).any(|e| e.id == id) }
    pub fn next_deadline(&self) -> Option<u64> {
        self.buckets.iter().flat_map(|b| b.iter()).map(|e| e.deadline).min()
    }
    pub fn now_ms(&self) -> u64 { self.now }
    pub fn len(&self) -> usize { self.len }
    pub fn is_empty(&self) -> bool { self.len == 0 }
}

// ---------- Shared logical clock / sleepers ----------
struct Shared { now: u64, next_id: u64, sleepers: Vec<Sleeper> }
struct Sleeper { id: u64, deadline: u64, waker: Waker }
#[derive(Clone)]
pub struct ClockHandle { shared: Arc<Mutex<Shared>> }
impl std::fmt::Debug for ClockHandle {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result { write!(f, "ClockHandle(now_ms={})", self.now_ms()) }
}
impl ClockHandle {
    pub fn now_ms(&self) -> u64 { self.shared.lock().unwrap().now }
    pub fn sleep(&self, delay_ms: u64) -> SleepFuture { self.sleep_until(self.now_ms().saturating_add(delay_ms)) }
    pub fn sleep_until(&self, deadline_ms: u64) -> SleepFuture {
        let mut s = self.shared.lock().unwrap();
        let id = s.next_id; s.next_id += 1;
        SleepFuture { shared: Arc::clone(&self.shared), id, deadline: deadline_ms }
    }
}

pub struct SleepFuture { shared: Arc<Mutex<Shared>>, id: u64, deadline: u64 }
impl std::fmt::Debug for SleepFuture {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "SleepFuture(id={}, deadline={})", self.id, self.deadline)
    }
}
impl Future for SleepFuture {
    type Output = ();
    fn poll(self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<()> {
        let mut s = self.shared.lock().unwrap();
        if s.now >= self.deadline {
            s.sleepers.retain(|e| e.id != self.id);
            return Poll::Ready(());
        }
        if let Some(e) = s.sleepers.iter_mut().find(|e| e.id == self.id) {
            e.waker = cx.waker().clone(); e.deadline = self.deadline;
        } else {
            s.sleepers.push(Sleeper { id: self.id, deadline: self.deadline, waker: cx.waker().clone() });
        }
        Poll::Pending
    }
}

#[derive(Debug, Default)]
pub struct YieldNow { yielded: bool }
impl YieldNow { pub fn new() -> Self { Self::default() } }
impl Future for YieldNow {
    type Output = ();
    fn poll(mut self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<()> {
        if self.yielded { Poll::Ready(()) } else { self.yielded = true; cx.waker().wake_by_ref(); Poll::Pending }
    }
}
pub fn yield_now() -> YieldNow { YieldNow::new() }

// Counting waker for Executor (executor re-polls round-robin regardless).
struct CountingWake { count: AtomicU64 }
impl Wake for CountingWake {
    fn wake(self: Arc<Self>) { self.count.fetch_add(1, Ordering::SeqCst); }
    fn wake_by_ref(self: &Arc<Self>) { self.count.fetch_add(1, Ordering::SeqCst); }
}

// ---------- Executor ----------
pub struct Executor {
    shared: Arc<Mutex<Shared>>,
    tasks: VecDeque<Pin<Box<dyn Future<Output = ()> + Send>>>,
}
impl Executor {
    pub fn new() -> Self {
        Self { shared: Arc::new(Mutex::new(Shared { now: 0, next_id: 0, sleepers: Vec::new() })), tasks: VecDeque::new() }
    }
    pub fn clock(&self) -> ClockHandle { ClockHandle { shared: Arc::clone(&self.shared) } }
    pub fn spawn<F>(&mut self, fut: F) where F: Future<Output = ()> + Send + 'static {
        self.tasks.push_back(Box::pin(fut));
    }
    pub fn pending_tasks(&self) -> usize { self.tasks.len() }
    pub fn now_ms(&self) -> u64 { self.shared.lock().unwrap().now }
    pub fn run(&mut self) -> usize {
        let wake = Arc::new(CountingWake { count: AtomicU64::new(0) });
        let waker = Waker::from(wake.clone());
        let mut cx = Context::from_waker(&waker);
        let mut completed = 0usize;
        loop {
            if self.tasks.is_empty() { break; }
            let wakes_before = wake.count.load(Ordering::SeqCst);
            let mut progressed = false;
            let n = self.tasks.len();
            for _ in 0..n {
                let mut task = self.tasks.pop_front().unwrap();
                match task.as_mut().poll(&mut cx) {
                    Poll::Ready(()) => { completed += 1; progressed = true; }
                    Poll::Pending => self.tasks.push_back(task),
                }
            }
            if self.tasks.is_empty() { break; }
            if progressed || wake.count.load(Ordering::SeqCst) != wakes_before { continue; }
            // No progress: jump logical clock to earliest sleeper deadline.
            let (next, wakers) = {
                let mut s = self.shared.lock().unwrap();
                match s.sleepers.iter().map(|e| e.deadline).min() {
                    Some(d) if d > s.now => {
                        s.now = d;
                        let w: Vec<Waker> = s.sleepers.iter().filter(|e| e.deadline <= d).map(|e| e.waker.clone()).collect();
                        s.sleepers.retain(|e| e.deadline > d);
                        (Some(d), w)
                    }
                    Some(_) => (Some(s.now), Vec::new()), // overdue; re-poll will complete
                    None => (None, Vec::new()),
                }
            };
            if next.is_none() { break; } // deadlock: pending with no timer source
            for w in wakers { w.wake(); }
        }
        completed
    }
}
impl Default for Executor { fn default() -> Self { Self::new() } }

// ---------- block_on ----------
struct ThreadWake { thread: std::thread::Thread }
impl Wake for ThreadWake {
    fn wake(self: Arc<Self>) { self.thread.unpark(); }
    fn wake_by_ref(self: &Arc<Self>) { self.thread.unpark(); }
}
pub fn block_on<F: Future>(fut: F) -> F::Output {
    let waker = Waker::from(Arc::new(ThreadWake { thread: std::thread::current() }));
    let mut cx = Context::from_waker(&waker);
    let mut fut = Box::pin(fut);
    loop {
        match fut.as_mut().poll(&mut cx) {
            Poll::Ready(v) => return v,
            Poll::Pending => std::thread::park(),
        }
    }
}

// ---------- Non-blocking TCP echo server ----------
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct EchoConfig { pub max_connections: usize, pub idle_timeout_ms: u64 }
#[derive(Debug, Default, Clone, Copy, PartialEq, Eq)]
pub struct EchoStats { pub accepted: usize, pub echoed_bytes: usize, pub timed_out: usize, pub closed: usize }

struct Conn {
    stream: std::net::TcpStream,
    out: Vec<u8>, out_pos: usize,
    last_activity: Instant,
    read_eof: bool,
}
impl Conn {
    fn pending_out(&self) -> bool { self.out_pos < self.out.len() }
    fn flush(&mut self) -> io::Result<()> {
        while self.out_pos < self.out.len() {
            match self.stream.write(&self.out[self.out_pos..]) {
                Ok(0) => break,
                Ok(n) => self.out_pos += n,
                Err(ref e) if e.kind() == io::ErrorKind::WouldBlock => break,
                Err(e) => return Err(e),
            }
        }
        if self.out_pos == self.out.len() { self.out.clear(); self.out_pos = 0; }
        Ok(())
    }
}

pub fn run_echo_server(listener: TcpListener, config: EchoConfig) -> io::Result<EchoStats> {
    listener.set_nonblocking(true)?;
    let mut stats = EchoStats::default();
    if config.max_connections == 0 { return Ok(stats); }
    let mut conns: Vec<Conn> = Vec::new();
    let mut buf = [0u8; 8192];
    loop {
        // Accept phase
        if stats.accepted < config.max_connections {
            loop {
                match listener.accept() {
                    Ok((stream, _)) => {
                        stream.set_nonblocking(true)?;
                        conns.push(Conn { stream, out: Vec::new(), out_pos: 0, last_activity: Instant::now(), read_eof: false });
                        stats.accepted += 1;
                        if stats.accepted >= config.max_connections { break; }
                    }
                    Err(ref e) if e.kind() == io::ErrorKind::WouldBlock => break,
                    Err(e) => return Err(e),
                }
            }
        }
        // Service phase
        let mut i = 0;
        while i < conns.len() {
            let timeout = config.idle_timeout_ms;
            let idle = conns[i].last_activity.elapsed();
            if timeout > 0 && idle >= Duration::from_millis(timeout) {
                conns.remove(i); stats.timed_out += 1; continue;
            }
            let mut remove = false;
            if !conns[i].read_eof {
                match conns[i].stream.read(&mut buf) {
                    Ok(0) => { conns[i].read_eof = true; }
                    Ok(n) => {
                        stats.echoed_bytes += n;
                        conns[i].last_activity = Instant::now();
                        conns[i].out.extend_from_slice(&buf[..n]);
                    }
                    Err(ref e) if e.kind() == io::ErrorKind::WouldBlock => {}
                    Err(_) => { remove = true; } // reset/other: drop, not a timeout
                }
            }
            if !remove {
                match conns[i].flush() { Ok(()) => {}, Err(_) => { remove = true; } }
            }
            if !remove && conns[i].read_eof && !conns[i].pending_out() { remove = true; }
            if remove { conns.remove(i); stats.closed += 1; } else { i += 1; }
        }
        if stats.accepted >= config.max_connections && conns.is_empty() { break; }
        std::thread::sleep(Duration::from_millis(1));
    }
    Ok(stats)
}
