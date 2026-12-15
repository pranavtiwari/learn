use std::fmt;

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum ParseError {
    MalformedLine(String),
    InvalidCount(String),
}

impl fmt::Display for ParseError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            ParseError::MalformedLine(line) => write!(f, "malformed line: {line}"),
            ParseError::InvalidCount(line) => write!(f, "invalid count in line: {line}"),
        }
    }
}

impl std::error::Error for ParseError {}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct StackSample {
    pub frames: Vec<String>,
    pub count: u64,
}

pub fn parse_folded_stacks(_input: &str) -> Result<Vec<StackSample>, ParseError> {
    todo!()
}

pub fn fold_samples(_samples: &[StackSample]) -> String {
    todo!()
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Hotspot {
    pub path: String,
    pub self_count: u64,
    pub inclusive_count: u64,
}

pub fn compute_hotspots(_samples: &[StackSample]) -> Vec<Hotspot> {
    todo!()
}

pub fn top_hotspots(_samples: &[StackSample], _n: usize) -> Vec<Hotspot> {
    todo!()
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct FdEntry {
    pub pid: u32,
    pub fd: u32,
    pub kind: String,
    pub target: String,
}

pub fn parse_fd_snapshot(_input: &str) -> Result<Vec<FdEntry>, ParseError> {
    todo!()
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct LeakReport {
    pub pid: u32,
    pub total_fds: usize,
    pub socket_count: usize,
    pub file_count: usize,
    pub pipe_count: usize,
    pub other_count: usize,
}

pub fn fd_leak_report(_entries: &[FdEntry], _min_fds: usize) -> Vec<LeakReport> {
    todo!()
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ThreadInfo {
    pub name: String,
    pub state: String,
    pub waiting_on: Option<String>,
    pub holds: Vec<String>,
}

pub fn parse_thread_dump(_input: &str) -> Result<Vec<ThreadInfo>, ParseError> {
    todo!()
}

pub fn detect_deadlocks(_threads: &[ThreadInfo]) -> Vec<Vec<String>> {
    todo!()
}

pub fn blocked_threads(_threads: &[ThreadInfo]) -> Vec<String> {
    todo!()
}
