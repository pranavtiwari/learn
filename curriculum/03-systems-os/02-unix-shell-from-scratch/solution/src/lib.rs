//! A minimal POSIX-style shell: quoting-aware parser, pipelines,
//! file-descriptor redirections, builtins, and background jobs.
//!
//! The kernel concepts map onto `std::process` as follows:
//! `fork`+`execve` -> `Command::spawn`, `dup2` wiring for pipes and
//! redirects -> `Stdio` configuration on the child, `waitpid` ->
//! `Child::wait` / `Child::try_wait`.

use std::fmt;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdout, Command as ProcCommand, ExitStatus, Stdio};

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

/// A background pipeline. `pid` is the last stage's pid (the pid a
/// shell conventionally reports for the job); `children` holds every
/// stage so each one can be reaped (no zombies).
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

// ---------------------------------------------------------------------
// Lexer + parser
// ---------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq)]
enum Token {
    Word(String),
    Pipe,
    Gt,
    GtGt,
    Lt,
    Amp,
}

fn is_name_start(c: char) -> bool {
    c.is_ascii_alphabetic() || c == '_'
}

fn is_name_char(c: char) -> bool {
    c.is_ascii_alphanumeric() || c == '_'
}

fn lex(line: &str) -> Result<Vec<Token>, ParseError> {
    let chars: Vec<char> = line.chars().collect();
    let n = chars.len();
    let mut tokens = Vec::new();
    let mut i = 0usize;
    while i < n {
        let c = chars[i];
        if c.is_whitespace() {
            i += 1;
        } else if c == '#' {
            // Comment at word start: skip to end of line.
            break;
        } else if c == '|' {
            tokens.push(Token::Pipe);
            i += 1;
        } else if c == '>' {
            if i + 1 < n && chars[i + 1] == '>' {
                tokens.push(Token::GtGt);
                i += 2;
            } else {
                tokens.push(Token::Gt);
                i += 1;
            }
        } else if c == '<' {
            tokens.push(Token::Lt);
            i += 1;
        } else if c == '&' {
            tokens.push(Token::Amp);
            i += 1;
        } else {
            // Parse one word: unquoted / single-quoted / double-quoted
            // fragments concatenate (e.g. a'b'c -> abc).
            let mut word = String::new();
            while i < n {
                let c = chars[i];
                if c.is_whitespace() || c == '|' || c == '>' || c == '<' || c == '&' {
                    break;
                } else if c == '\'' {
                    i += 1;
                    let mut closed = false;
                    while i < n {
                        if chars[i] == '\'' {
                            closed = true;
                            i += 1;
                            break;
                        }
                        word.push(chars[i]);
                        i += 1;
                    }
                    if !closed {
                        return Err(ParseError::UnterminatedQuote);
                    }
                } else if c == '"' {
                    i += 1;
                    let mut closed = false;
                    while i < n {
                        let d = chars[i];
                        if d == '"' {
                            closed = true;
                            i += 1;
                            break;
                        } else if d == '\\' && i + 1 < n && (chars[i + 1] == '"' || chars[i + 1] == '\\') {
                            word.push(chars[i + 1]);
                            i += 2;
                        } else {
                            word.push(d);
                            i += 1;
                        }
                    }
                    if !closed {
                        return Err(ParseError::UnterminatedQuote);
                    }
                } else if c == '\\' {
                    if i + 1 < n {
                        word.push(chars[i + 1]);
                        i += 2;
                    } else {
                        word.push('\\');
                        i += 1;
                    }
                } else {
                    // Includes '#': mid-word it is an ordinary char.
                    word.push(c);
                    i += 1;
                }
            }
            tokens.push(Token::Word(word));
        }
    }
    Ok(tokens)
}

pub fn parse_pipeline(line: &str) -> Result<Pipeline, ParseError> {
    let mut tokens = lex(line)?;
    if tokens.is_empty() {
        return Err(ParseError::EmptyInput);
    }
    // A trailing '&' marks the whole pipeline as background.
    let mut background = false;
    if tokens.last() == Some(&Token::Amp) {
        background = true;
        tokens.pop();
    }
    if tokens.iter().any(|t| *t == Token::Amp) {
        return Err(ParseError::UnexpectedToken("&".to_string()));
    }
    if tokens.is_empty() {
        return Err(ParseError::EmptyInput);
    }

    // Split into stages on '|'.
    let mut stage_tokens: Vec<Vec<Token>> = vec![Vec::new()];
    for tok in tokens {
        if tok == Token::Pipe {
            stage_tokens.push(Vec::new());
        } else {
            stage_tokens.last_mut().expect("stage exists").push(tok);
        }
    }

    let mut stages = Vec::with_capacity(stage_tokens.len());
    for toks in stage_tokens {
        let mut cmd = Command {
            argv: Vec::new(),
            redirects: Vec::new(),
        };
        let mut j = 0usize;
        while j < toks.len() {
            match &toks[j] {
                Token::Word(w) => {
                    cmd.argv.push(w.clone());
                    j += 1;
                }
                Token::Gt | Token::GtGt | Token::Lt => {
                    let kind = match toks[j] {
                        Token::Gt => RedirectKind::Stdout,
                        Token::GtGt => RedirectKind::Append,
                        _ => RedirectKind::Stdin,
                    };
                    match toks.get(j + 1) {
                        Some(Token::Word(target)) => {
                            cmd.redirects.push(Redirect {
                                kind,
                                target: target.clone(),
                            });
                            j += 2;
                        }
                        _ => return Err(ParseError::MissingRedirectTarget),
                    }
                }
                _ => return Err(ParseError::UnexpectedToken(format!("{:?}", toks[j]))),
            }
        }
        if cmd.argv.is_empty() {
            return Err(ParseError::EmptyPipelineStage);
        }
        stages.push(cmd);
    }
    Ok(Pipeline { stages, background })
}

// ---------------------------------------------------------------------
// Variable expansion (execution time, not parse time)
// ---------------------------------------------------------------------

pub fn expand_word(word: &str, env: &dyn Fn(&str) -> Option<String>) -> String {
    let chars: Vec<char> = word.chars().collect();
    let n = chars.len();
    let mut out = String::with_capacity(word.len());
    let mut i = 0usize;
    while i < n {
        let c = chars[i];
        if c != '$' {
            out.push(c);
            i += 1;
            continue;
        }
        // c == '$'
        if i + 1 < n && chars[i + 1] == '{' {
            // Find the closing brace; name must be a valid identifier.
            let mut j = i + 2;
            while j < n && chars[j] != '}' {
                j += 1;
            }
            if j < n {
                let name: String = chars[i + 2..j].iter().collect();
                let valid = !name.is_empty()
                    && is_name_start(name.chars().next().unwrap())
                    && name.chars().all(is_name_char);
                if valid {
                    out.push_str(&env(&name).unwrap_or_default());
                    i = j + 1;
                    continue;
                }
            }
            out.push('$');
            i += 1;
        } else if i + 1 < n && is_name_start(chars[i + 1]) {
            let mut j = i + 1;
            while j < n && is_name_char(chars[j]) {
                j += 1;
            }
            let name: String = chars[i + 1..j].iter().collect();
            out.push_str(&env(&name).unwrap_or_default());
            i = j;
        } else {
            // '$' followed by a non-name char (or end): literal.
            out.push('$');
            i += 1;
        }
    }
    out
}

// ---------------------------------------------------------------------
// Shell
// ---------------------------------------------------------------------

fn status_code(status: ExitStatus) -> i32 {
    if let Some(code) = status.code() {
        return code;
    }
    #[cfg(unix)]
    {
        use std::os::unix::process::ExitStatusExt;
        if let Some(sig) = status.signal() {
            return 128 + sig;
        }
    }
    1
}

fn redirect_of<'a>(cmd: &'a Command, kind: &RedirectKind) -> Option<&'a Redirect> {
    cmd.redirects.iter().find(|r|&r.kind == kind)
}

/// Open a redirect target for writing; `append` selects O_APPEND over
/// O_TRUNC.
fn open_out(path: &Path, append: bool) -> std::io::Result<std::fs::File> {
    std::fs::OpenOptions::new()
        .create(true)
        .write(true)
        .append(append)
        .truncate(!append)
        .open(path)
        .map_err(std::io::Error::from)
}

impl Shell {
    pub fn new() -> Self {
        Shell {
            cwd: std::env::current_dir().unwrap_or_else(|_| PathBuf::from(".")),
            last_status: 0,
            should_exit: false,
            jobs: Vec::new(),
        }
    }

    pub fn cwd(&self) -> &Path {
        &self.cwd
    }

    pub fn last_status(&self) -> i32 {
        self.last_status
    }

    pub fn should_exit(&self) -> bool {
        self.should_exit
    }

    pub fn jobs(&self) -> &[Job] {
        &self.jobs
    }

    pub fn reap_jobs(&mut self) -> Vec<(u32, i32)> {
        let mut finished = Vec::new();
        let mut retained: Vec<Job> = Vec::new();
        for mut job in std::mem::take(&mut self.jobs) {
            let mut all_done = true;
            let mut last: Option<ExitStatus> = None;
            let n_children = job.children.len();
            for (idx, child) in job.children.iter_mut().enumerate() {
                match child.try_wait() {
                    Ok(Some(status)) => {
                        if idx + 1 == n_children {
                            last = Some(status);
                        }
                    }
                    _ => {
                        all_done = false;
                    }
                }
            }
            if all_done {
                // `last` is Some whenever the final stage was reaped.
                let code = last.map(status_code).unwrap_or(1);
                finished.push((job.pid, code));
            } else {
                retained.push(job);
            }
        }
        self.jobs = retained;
        finished
    }

    pub fn execute_line(&mut self, line: &str) -> Result<i32, ShellError> {
        // Lazily reap finished background jobs before doing new work.
        self.reap_jobs();

        let parsed = parse_pipeline(line)?; // ParseError -> ShellError::Parse
        let pipeline = expand_pipeline(&parsed);

        let single_builtin = pipeline.stages.len() == 1 && is_builtin(&pipeline.stages[0].argv[0]);

        if pipeline.background {
            if single_builtin {
                // Limitation: builtins mutate this process, so a
                // "background" builtin runs immediately (reported 0).
                let stage = pipeline.stages[0].clone();
                let (status, output) = self.run_builtin(&stage);
                let status = self.emit_builtin_output(&stage, status, output);
                self.last_status = 0;
                let _ = status;
                return Ok(0);
            }
            return match self.spawn_pipeline(&pipeline) {
                Ok(children) => {
                    let pid = children.last().map(|c| c.id()).unwrap_or(0);
                    self.jobs.push(Job {
                        pid,
                        command_line: line.trim().trim_end_matches('&').trim().to_string(),
                        children,
                    });
                    self.last_status = 0;
                    Ok(0)
                }
                Err(status) => {
                    self.last_status = status;
                    Ok(status)
                }
            };
        }

        if single_builtin {
            let stage = pipeline.stages[0].clone();
            let (status, output) = self.run_builtin(&stage);
            let status = self.emit_builtin_output(&stage, status, output);
            self.last_status = status;
            return Ok(status);
        }

        match self.spawn_pipeline(&pipeline) {
            Ok(mut children) => {
                let mut code = 0;
                for child in children.iter_mut() {
                    match child.wait() {
                        Ok(status) => code = status_code(status),
                        Err(_) => code = 1,
                    }
                }
                // Pipeline status = last stage's exit code.
                self.last_status = code;
                Ok(code)
            }
            Err(status) => {
                self.last_status = status;
                Ok(status)
            }
        }
    }

    /// Run a builtin. Returns `(status, output)` where `output` is
    /// `Some(text)` for builtins that print (`pwd`, `echo`, `jobs`)
    /// and `None` for silent ones (`cd`, `exit`, `wait`).
    fn run_builtin(&mut self, cmd: &Command) -> (i32, Option<String>) {
        let argv = &cmd.argv;
        match argv[0].as_str() {
            "cd" => {
                let target: PathBuf = match argv.get(1) {
                    Some(dir) => {
                        let p = PathBuf::from(dir);
                        if p.is_absolute() {
                            p
                        } else {
                            self.cwd.join(p)
                        }
                    }
                    None => match std::env::var("HOME") {
                        Ok(home) => PathBuf::from(home),
                        Err(_) => return (1, None),
                    },
                };
                match std::env::set_current_dir(&target) {
                    Ok(()) => {
                        self.cwd = std::env::current_dir().unwrap_or(target);
                        (0, None)
                    }
                    Err(_) => (1, None),
                }
            }
            "pwd" => (0, Some(format!("{}\n", self.cwd.display()))),
            "echo" => (0, Some(format!("{}\n", argv[1..].join(" ")))),
            "exit" => {
                self.should_exit = true;
                let code = argv
                    .get(1)
                    .and_then(|s| s.parse::<i32>().ok())
                    .unwrap_or(self.last_status);
                (code, None)
            }
            "jobs" => {
                let mut out = String::new();
                for job in &self.jobs {
                    out.push_str(&format!("{} {}\n", job.pid, job.command_line));
                }
                (0, Some(out))
            }
            "wait" => {
                let mut code: Option<i32> = None;
                for mut job in std::mem::take(&mut self.jobs) {
                    for child in job.children.iter_mut() {
                        match child.wait() {
                            Ok(status) => code = Some(status_code(status)),
                            Err(_) => code = Some(1),
                        }
                    }
                }
                (code.unwrap_or(0), None)
            }
            _ => (127, None),
        }
    }

    /// Deliver a builtin's output: to its Stdout/Append redirect file
    /// if present, else to this process's stdout. Returns the status
    /// (1 if a redirect file could not be opened/written).
    fn emit_builtin_output(&self, cmd: &Command, status: i32, output: Option<String>) -> i32 {
        let text = match output {
            Some(t) => t,
            None => return status,
        };
        if let Some(r) = redirect_of(cmd, &RedirectKind::Stdout) {
            return match std::fs::write(&r.target, &text) {
                Ok(()) => status,
                Err(_) => 1,
            };
        }
        if let Some(r) = redirect_of(cmd, &RedirectKind::Append) {
            return match std::fs::OpenOptions::new().create(true).append(true).open(&r.target)
                .and_then(|mut f| f.write_all(text.as_bytes()))
            {
                Ok(()) => status,
                Err(_) => 1,
            };
        }
        let _ = std::io::stdout().lock().write_all(text.as_bytes());
        status
    }

    /// Spawn every stage of `pipeline`, wiring pipes and redirects.
    /// On failure, already-spawned stages are killed and reaped and
    /// `Err(status)` is returned (127 = spawn failure / command not
    /// found, 1 = redirect file could not be opened).
    fn spawn_pipeline(&self, pipeline: &Pipeline) -> Result<Vec<Child>, i32> {
        let last_idx = pipeline.stages.len() - 1;
        let mut children: Vec<Child> = Vec::new();
        let mut prev_stdout: Option<ChildStdout> = None;

        for (idx, stage) in pipeline.stages.iter().enumerate() {
            // --- stdin: explicit redirect wins, else previous pipe,
            // else inherit.
            let stdin_cfg: Stdio = if let Some(r) = redirect_of(stage, &RedirectKind::Stdin) {
                match std::fs::File::open(&r.target) {
                    Ok(f) => {
                        // Drop the pipe read-end so the previous stage
                        // sees SIGPIPE/EPIPE instead of blocking.
                        drop(prev_stdout.take());
                        Stdio::from(f)
                    }
                    Err(_) => {
                        kill_all(&mut children);
                        return Err(1);
                    }
                }
            } else if let Some(out) = prev_stdout.take() {
                Stdio::from(out)
            } else {
                Stdio::inherit()
            };

            // --- stdout: explicit redirect wins, else pipe to next
            // stage, else (last stage) inherit.
            let file_stdout = redirect_of(stage, &RedirectKind::Stdout)
                .map(|r| (r.target.clone(), false))
                .or_else(|| {
                    redirect_of(stage, &RedirectKind::Append)
                        .map(|r| (r.target.clone(), true))
                });
            let stdout_cfg: Stdio = if let Some((target, append)) = file_stdout {
                match open_out(Path::new(&target), append) {
                    Ok(f) => Stdio::from(f),
                    Err(_) => {
                        kill_all(&mut children);
                        return Err(1);
                    }
                }
            } else if idx != last_idx {
                Stdio::piped()
            } else {
                Stdio::inherit()
            };

            let spawned = ProcCommand::new(&stage.argv[0])
                .args(&stage.argv[1..])
                .stdin(stdin_cfg)
                .stdout(stdout_cfg)
                .stderr(Stdio::inherit())
                .current_dir(&self.cwd)
                .spawn();
            match spawned {
                Ok(mut child) => {
                    prev_stdout = child.stdout.take();
                    children.push(child);
                }
                Err(_) => {
                    kill_all(&mut children);
                    return Err(127);
                }
            }
        }
        Ok(children)
    }
}

fn is_builtin(name: &str) -> bool {
    matches!(name, "cd" | "pwd" | "echo" | "exit" | "jobs" | "wait")
}

fn kill_all(children: &mut Vec<Child>) {
    for child in children.iter_mut() {
        let _ = child.kill();
    }
    for child in children.iter_mut() {
        let _ = child.wait();
    }
}

/// Expand `$VAR`/`${VAR}` in every argv word and redirect target
/// using the process environment.
fn expand_pipeline(p: &Pipeline) -> Pipeline {
    let env = |name: &str| std::env::var(name).ok();
    Pipeline {
        background: p.background,
        stages: p
            .stages
            .iter()
            .map(|stage| Command {
                argv: stage.argv.iter().map(|w| expand_word(w, &env)).collect(),
                redirects: stage
                    .redirects
                    .iter()
                    .map(|r| Redirect {
                        kind: r.kind.clone(),
                        target: expand_word(&r.target, &env),
                    })
                    .collect(),
            })
            .collect(),
    }
}
