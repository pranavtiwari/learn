use std::fmt;
use std::path::{Path, PathBuf};
use std::process::Child;

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum ParseError {
    UnterminatedQuote,
    EmptyInput,
    EmptyPipelineStage,
    MissingRedirectTarget,
    UnexpectedToken(String),
}

impl fmt::Display for ParseError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            ParseError::UnterminatedQuote => f.write_str("unterminated quote"),
            ParseError::EmptyInput => f.write_str("empty input"),
            ParseError::EmptyPipelineStage => f.write_str("empty pipeline stage"),
            ParseError::MissingRedirectTarget => f.write_str("missing redirect target"),
            ParseError::UnexpectedToken(tok) => write!(f, "unexpected token: {tok}"),
        }
    }
}

impl std::error::Error for ParseError {}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum RedirectKind {
    Stdin,
    Stdout,
    Append,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Redirect {
    pub kind: RedirectKind,
    pub target: String,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Command {
    pub argv: Vec<String>,
    pub redirects: Vec<Redirect>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Pipeline {
    pub stages: Vec<Command>,
    pub background: bool,
}

#[derive(Debug)]
pub enum ShellError {
    Parse(ParseError),
    Io(std::io::Error),
}

impl fmt::Display for ShellError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            ShellError::Parse(e) => write!(f, "parse error: {e}"),
            ShellError::Io(e) => write!(f, "io error: {e}"),
        }
    }
}

impl std::error::Error for ShellError {
    fn source(&self) -> Option<&(dyn std::error::Error + 'static)> {
        match self {
            ShellError::Parse(e) => Some(e),
            ShellError::Io(e) => Some(e),
        }
    }
}

impl From<ParseError> for ShellError {
    fn from(e: ParseError) -> Self {
        ShellError::Parse(e)
    }
}

impl From<std::io::Error> for ShellError {
    fn from(e: std::io::Error) -> Self {
        ShellError::Io(e)
    }
}

#[derive(Debug)]
pub struct Job {
    pub pid: u32,
    pub command_line: String,
    children: Vec<Child>,
}

pub struct Shell {
    cwd: PathBuf,
    last_status: i32,
    should_exit: bool,
    jobs: Vec<Job>,
}

/// Parse one command line into a `Pipeline`. Pure: no `$VAR` expansion
/// and no execution. See README for the exact lexer rules.
pub fn parse_pipeline(line: &str) -> Result<Pipeline, ParseError> {
    todo!("implement parse_pipeline")
}

/// Expand `$VAR` and `${VAR}` in `word` using `env`; undefined names
/// expand to the empty string and a `$` not followed by a name is
/// left literal.
pub fn expand_word(word: &str, env: &dyn Fn(&str) -> Option<String>) -> String {
    todo!("implement expand_word")
}

impl Shell {
    pub fn new() -> Self {
        todo!("implement Shell::new")
    }

    pub fn cwd(&self) -> &Path {
        todo!("implement Shell::cwd")
    }

    pub fn last_status(&self) -> i32 {
        todo!("implement Shell::last_status")
    }

    pub fn should_exit(&self) -> bool {
        todo!("implement Shell::should_exit")
    }

    pub fn jobs(&self) -> &[Job] {
        todo!("implement Shell::jobs")
    }

    /// Reap finished background jobs (non-blocking). Returns the
    /// `(pid, status)` of every job that completed; jobs still
    /// running are kept.
    pub fn reap_jobs(&mut self) -> Vec<(u32, i32)> {
        todo!("implement Shell::reap_jobs")
    }

    /// Parse and execute one line. `Err` only for parse errors;
    /// runtime failures (command not found, `cd` failure, ...) are
    /// reported as `Ok(status)` with `last_status` updated.
    pub fn execute_line(&mut self, line: &str) -> Result<i32, ShellError> {
        todo!("implement Shell::execute_line")
    }
}
