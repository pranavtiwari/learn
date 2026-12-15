use std::collections::{BTreeMap, BTreeSet, HashMap};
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

pub fn parse_folded_stacks(input: &str) -> Result<Vec<StackSample>, ParseError> {
    let mut samples = Vec::new();
    for raw in input.lines() {
        let line = raw.trim();
        if line.is_empty() {
            continue;
        }
        let split_at = match line.rfind(' ') {
            Some(idx) => idx,
            None => return Err(ParseError::MalformedLine(line.to_string())),
        };
        let frames_part = line[..split_at].trim();
        let count_part = line[split_at + 1..].trim();
        if frames_part.is_empty() || count_part.is_empty() {
            return Err(ParseError::MalformedLine(line.to_string()));
        }
        let mut frames = Vec::new();
        for raw_frame in frames_part.split(';') {
            let frame = raw_frame.trim();
            if frame.is_empty() {
                return Err(ParseError::MalformedLine(line.to_string()));
            }
            frames.push(frame.to_string());
        }
        let count: u64 = match count_part.parse() {
            Ok(v) if v > 0 => v,
            _ => return Err(ParseError::InvalidCount(line.to_string())),
        };
        samples.push(StackSample { frames, count });
    }
    Ok(samples)
}

pub fn fold_samples(samples: &[StackSample]) -> String {
    let mut merged: BTreeMap<String, u64> = BTreeMap::new();
    for sample in samples {
        let path = sample.frames.join(";");
        *merged.entry(path).or_insert(0) += sample.count;
    }
    if merged.is_empty() {
        return String::new();
    }
    let mut out = String::new();
    for (path, count) in merged {
        out.push_str(&path);
        out.push(' ');
        out.push_str(&count.to_string());
        out.push('\n');
    }
    out
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Hotspot {
    pub path: String,
    pub self_count: u64,
    pub inclusive_count: u64,
}

pub fn compute_hotspots(samples: &[StackSample]) -> Vec<Hotspot> {
    let mut map: BTreeMap<String, (u64, u64)> = BTreeMap::new();
    for sample in samples {
        for i in 1..=sample.frames.len() {
            let path = sample.frames[..i].join(";");
            let entry = map.entry(path).or_insert((0, 0));
            entry.1 += sample.count;
            if i == sample.frames.len() {
                entry.0 += sample.count;
            }
        }
    }
    let mut hotspots: Vec<Hotspot> = map
        .into_iter()
        .map(|(path, (self_count, inclusive_count))| Hotspot {
            path,
            self_count,
            inclusive_count,
        })
        .collect();
    hotspots.sort_by(|a, b| {
        b.inclusive_count
            .cmp(&a.inclusive_count)
            .then_with(|| b.self_count.cmp(&a.self_count))
            .then_with(|| a.path.cmp(&b.path))
    });
    hotspots
}

pub fn top_hotspots(samples: &[StackSample], n: usize) -> Vec<Hotspot> {
    let mut hotspots = compute_hotspots(samples);
    hotspots.truncate(n);
    hotspots
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct FdEntry {
    pub pid: u32,
    pub fd: u32,
    pub kind: String,
    pub target: String,
}

fn token_ranges(s: &str) -> Vec<(usize, usize)> {
    let mut ranges = Vec::new();
    let mut start: Option<usize> = None;
    for (i, c) in s.char_indices() {
        if c.is_whitespace() {
            if let Some(st) = start.take() {
                ranges.push((st, i));
            }
        } else if start.is_none() {
            start = Some(i);
        }
    }
    if let Some(st) = start {
        ranges.push((st, s.len()));
    }
    ranges
}

pub fn parse_fd_snapshot(input: &str) -> Result<Vec<FdEntry>, ParseError> {
    let mut entries = Vec::new();
    for raw in input.lines() {
        let line = raw.trim();
        if line.is_empty() || line.starts_with('#') {
            continue;
        }
        let ranges = token_ranges(line);
        if ranges.len() < 4 {
            return Err(ParseError::MalformedLine(line.to_string()));
        }
        let tok = |i: usize| &line[ranges[i].0..ranges[i].1];
        let pid: u32 = match tok(0).parse() {
            Ok(v) => v,
            Err(_) => return Err(ParseError::MalformedLine(line.to_string())),
        };
        let fd: u32 = match tok(1).parse() {
            Ok(v) => v,
            Err(_) => return Err(ParseError::MalformedLine(line.to_string())),
        };
        let kind = tok(2).to_string();
        let target = line[ranges[2].1..].trim().to_string();
        if target.is_empty() {
            return Err(ParseError::MalformedLine(line.to_string()));
        }
        entries.push(FdEntry {
            pid,
            fd,
            kind,
            target,
        });
    }
    Ok(entries)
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

pub fn fd_leak_report(entries: &[FdEntry], min_fds: usize) -> Vec<LeakReport> {
    let mut by_pid: BTreeMap<u32, LeakReport> = BTreeMap::new();
    for e in entries {
        let report = by_pid.entry(e.pid).or_insert(LeakReport {
            pid: e.pid,
            total_fds: 0,
            socket_count: 0,
            file_count: 0,
            pipe_count: 0,
            other_count: 0,
        });
        report.total_fds += 1;
        match e.kind.as_str() {
            "socket" => report.socket_count += 1,
            "file" => report.file_count += 1,
            "pipe" => report.pipe_count += 1,
            _ => report.other_count += 1,
        }
    }
    let mut reports: Vec<LeakReport> = by_pid
        .into_values()
        .filter(|r| r.total_fds > min_fds)
        .collect();
    reports.sort_by(|a, b| b.total_fds.cmp(&a.total_fds).then_with(|| a.pid.cmp(&b.pid)));
    reports
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ThreadInfo {
    pub name: String,
    pub state: String,
    pub waiting_on: Option<String>,
    pub holds: Vec<String>,
}

pub fn parse_thread_dump(input: &str) -> Result<Vec<ThreadInfo>, ParseError> {
    let mut threads = Vec::new();
    for raw in input.lines() {
        let line = raw.trim();
        if line.is_empty() {
            continue;
        }
        let tokens: Vec<&str> = line.split_whitespace().collect();
        if tokens.len() != 5 || tokens[0] != "thread" {
            return Err(ParseError::MalformedLine(line.to_string()));
        }
        let waiting_val = match tokens[3].strip_prefix("waiting=") {
            Some(v) if !v.is_empty() => v,
            _ => return Err(ParseError::MalformedLine(line.to_string())),
        };
        let holds_val = match tokens[4].strip_prefix("holds=") {
            Some(v) if !v.is_empty() => v,
            _ => return Err(ParseError::MalformedLine(line.to_string())),
        };
        let waiting_on = if waiting_val == "-" {
            None
        } else {
            Some(waiting_val.to_string())
        };
        let mut holds = Vec::new();
        if holds_val != "-" {
            for part in holds_val.split(',') {
                let lock = part.trim();
                if lock.is_empty() {
                    return Err(ParseError::MalformedLine(line.to_string()));
                }
                holds.push(lock.to_string());
            }
        }
        threads.push(ThreadInfo {
            name: tokens[1].to_string(),
            state: tokens[2].to_string(),
            waiting_on,
            holds,
        });
    }
    Ok(threads)
}

fn normalize_cycle(cycle: Vec<String>) -> Vec<String> {
    if cycle.is_empty() {
        return cycle;
    }
    let min_idx = (0..cycle.len())
        .min_by(|&a, &b| cycle[a].cmp(&cycle[b]))
        .unwrap_or(0);
    let mut rotated = Vec::with_capacity(cycle.len());
    rotated.extend_from_slice(&cycle[min_idx..]);
    rotated.extend_from_slice(&cycle[..min_idx]);
    rotated
}

fn dfs(
    node: &str,
    graph: &BTreeMap<String, Vec<String>>,
    color: &mut HashMap<String, u8>,
    stack: &mut Vec<String>,
    cycles: &mut BTreeSet<Vec<String>>,
) {
    color.insert(node.to_string(), 1);
    stack.push(node.to_string());
    if let Some(neighbors) = graph.get(node).cloned() {
        for nb in neighbors {
            match color.get(&nb).copied().unwrap_or(0) {
                0 => dfs(&nb, graph, color, stack, cycles),
                1 => {
                    if let Some(pos) = stack.iter().position(|x| x == &nb) {
                        let cycle = stack[pos..].to_vec();
                        cycles.insert(normalize_cycle(cycle));
                    }
                }
                _ => {}
            }
        }
    }
    stack.pop();
    color.insert(node.to_string(), 2);
}

pub fn detect_deadlocks(threads: &[ThreadInfo]) -> Vec<Vec<String>> {
    let mut lock_holders: BTreeMap<String, Vec<String>> = BTreeMap::new();
    for t in threads {
        for lock in &t.holds {
            lock_holders.entry(lock.clone()).or_default().push(t.name.clone());
        }
    }

    let mut cycles: BTreeSet<Vec<String>> = BTreeSet::new();
    let mut graph: BTreeMap<String, Vec<String>> = BTreeMap::new();
    for t in threads {
        graph.entry(t.name.clone()).or_default();
    }

    for t in threads {
        if let Some(lock) = &t.waiting_on {
            if t.holds.iter().any(|held| held == lock) {
                cycles.insert(vec![t.name.clone()]);
            } else if let Some(holders) = lock_holders.get(lock) {
                for holder in holders {
                    if holder != &t.name {
                        graph
                            .entry(t.name.clone())
                            .or_default()
                            .push(holder.clone());
                    }
                }
            }
        }
    }
    for neighbors in graph.values_mut() {
        neighbors.sort();
        neighbors.dedup();
    }

    let mut color: HashMap<String, u8> = HashMap::new();
    let mut stack: Vec<String> = Vec::new();
    let nodes: Vec<String> = graph.keys().cloned().collect();
    for node in nodes {
        if color.get(&node).copied().unwrap_or(0) == 0 {
            dfs(&node, &graph, &mut color, &mut stack, &mut cycles);
        }
    }
    cycles.into_iter().collect()
}

pub fn blocked_threads(threads: &[ThreadInfo]) -> Vec<String> {
    let mut names: Vec<String> = threads
        .iter()
        .filter(|t| t.waiting_on.is_some())
        .map(|t| t.name.clone())
        .collect();
    names.sort();
    names
}
