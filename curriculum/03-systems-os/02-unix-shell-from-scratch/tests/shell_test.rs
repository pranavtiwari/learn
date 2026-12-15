#![cfg(unix)]
//! Integration tests for the minishell lesson (03-02).
//! Unix-only: uses external commands (cat, false, true, sleep) and signals.

use minishell::{
    expand_word, parse_pipeline, ParseError, Pipeline, Redirect, RedirectKind, Shell,
};
use std::fs;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::time::{Duration, Instant};

static COUNTER: AtomicUsize = AtomicUsize::new(0);

fn temp_dir(label: &str) -> PathBuf {
    let n = COUNTER.fetch_add(1, Ordering::SeqCst);
    let dir = std::env::temp_dir().join(format!(
        "minishell_test_{}_{}_{}",
        std::process::id(),
        label,
        n
    ));
    let _ = fs::remove_dir_all(&dir);
    fs::create_dir_all(&dir).unwrap();
    dir
}

fn argv_of(p: &Pipeline, stage: usize) -> Vec<String> {
    p.stages[stage].argv.clone()
}

// ---------------------------------------------------------------------
// Parsing
// ---------------------------------------------------------------------

#[test]
fn parse_simple_command() {
    let p = parse_pipeline("ls -l /tmp").unwrap();
    assert!(!p.background);
    assert_eq!(p.stages.len(), 1);
    assert_eq!(argv_of(&p, 0), vec!["ls", "-l", "/tmp"]);
    assert!(p.stages[0].redirects.is_empty());
}

#[test]
fn parse_pipeline_three_stages() {
    let p = parse_pipeline("echo hi | cat | wc -l").unwrap();
    assert_eq!(p.stages.len(), 3);
    assert_eq!(argv_of(&p, 0), vec!["echo", "hi"]);
    assert_eq!(argv_of(&p, 1), vec!["cat"]);
    assert_eq!(argv_of(&p, 2), vec!["wc", "-l"]);
}

#[test]
fn parse_redirects() {
    let p = parse_pipeline("cat < in.txt > out.txt").unwrap();
    assert_eq!(
        p.stages[0].redirects,
        vec![
            Redirect { kind: RedirectKind::Stdin, target: "in.txt".to_string() },
            Redirect { kind: RedirectKind::Stdout, target: "out.txt".to_string() },
        ]
    );
    let p = parse_pipeline("echo x >> log.txt").unwrap();
    assert_eq!(
        p.stages[0].redirects,
        vec![Redirect { kind: RedirectKind::Append, target: "log.txt".to_string() }]
    );
}

#[test]
fn parse_operators_adjacent_to_words() {
    let p = parse_pipeline("echo hi>f").unwrap();
    assert_eq!(argv_of(&p, 0), vec!["echo", "hi"]);
    assert_eq!(
        p.stages[0].redirects,
        vec![Redirect { kind: RedirectKind::Stdout, target: "f".to_string() }]
    );
    let p = parse_pipeline("cat<in|wc -l").unwrap();
    assert_eq!(p.stages.len(), 2);
    assert_eq!(argv_of(&p, 0), vec!["cat"]);
    assert_eq!(p.stages[0].redirects[0].kind, RedirectKind::Stdin);
}

#[test]
fn parse_quoting() {
    // Single quotes: literal, $ preserved, spaces preserved.
    let p = parse_pipeline("echo 'a $HOME b'").unwrap();
    assert_eq!(argv_of(&p, 0), vec!["echo", "a $HOME b"]);
    // Double quotes: \" and \\ escapes.
    let p = parse_pipeline(r#"echo "a \"b\" c""#).unwrap();
    assert_eq!(argv_of(&p, 0), vec!["echo", r#"a "b" c"#]);
    let p = parse_pipeline(r#"echo "a\\b""#).unwrap();
    assert_eq!(argv_of(&p, 0), vec!["echo", r"a\b"]);
    // Backslash outside quotes escapes the next char (space joins word).
    let p = parse_pipeline(r"echo a\ b").unwrap();
    assert_eq!(argv_of(&p, 0), vec!["echo", "a b"]);
    // Adjacent fragments concatenate.
    let p = parse_pipeline("echo a'b'c").unwrap();
    assert_eq!(argv_of(&p, 0), vec!["echo", "abc"]);
    // Operators inside quotes are literal.
    let p = parse_pipeline("echo 'a|b>c'").unwrap();
    assert_eq!(argv_of(&p, 0), vec!["echo", "a|b>c"]);
    assert!(p.stages[0].redirects.is_empty());
}

#[test]
fn parse_preserves_dollar_for_execution_time_expansion() {
    let p = parse_pipeline("echo $HOME ${USER}").unwrap();
    assert_eq!(argv_of(&p, 0), vec!["echo", "$HOME", "${USER}"]);
}

#[test]
fn parse_background_and_comment() {
    let p = parse_pipeline("sleep 5 &").unwrap();
    assert!(p.background);
    assert_eq!(argv_of(&p, 0), vec!["sleep", "5"]);

    let p = parse_pipeline("echo hi # a comment | cat").unwrap();
    assert!(!p.background);
    assert_eq!(p.stages.len(), 1);
    assert_eq!(argv_of(&p, 0), vec!["echo", "hi"]);

    // '#' mid-word is literal.
    let p = parse_pipeline("echo a#b").unwrap();
    assert_eq!(argv_of(&p, 0), vec!["echo", "a#b"]);
}

#[test]
fn parse_errors() {
    assert_eq!(parse_pipeline("").unwrap_err(), ParseError::EmptyInput);
    assert_eq!(parse_pipeline("   \t ").unwrap_err(), ParseError::EmptyInput);
    assert_eq!(parse_pipeline("# only a comment").unwrap_err(), ParseError::EmptyInput);

    assert_eq!(parse_pipeline("| cat").unwrap_err(), ParseError::EmptyPipelineStage);
    assert_eq!(parse_pipeline("echo |").unwrap_err(), ParseError::EmptyPipelineStage);
    assert_eq!(parse_pipeline("echo || cat").unwrap_err(), ParseError::EmptyPipelineStage);
    assert_eq!(parse_pipeline("echo | | cat").unwrap_err(), ParseError::EmptyPipelineStage);

    assert_eq!(parse_pipeline("echo >").unwrap_err(), ParseError::MissingRedirectTarget);
    assert_eq!(parse_pipeline("echo > | cat").unwrap_err(), ParseError::MissingRedirectTarget);
    assert_eq!(parse_pipeline("cat <").unwrap_err(), ParseError::MissingRedirectTarget);
    assert_eq!(parse_pipeline("echo hi >>").unwrap_err(), ParseError::MissingRedirectTarget);

    assert_eq!(parse_pipeline("echo 'oops").unwrap_err(), ParseError::UnterminatedQuote);
    assert_eq!(parse_pipeline(r#"echo "oops"#).unwrap_err(), ParseError::UnterminatedQuote);
}

// ---------------------------------------------------------------------
// expand_word
// ---------------------------------------------------------------------

#[test]
fn expand_word_cases() {
    let env = |name: &str| -> Option<String> {
        match name {
            "HOME" => Some("/home/test".to_string()),
            "USER" => Some("bob".to_string()),
            _ => None,
        }
    };
    assert_eq!(expand_word("$HOME/x", &env), "/home/test/x");
    assert_eq!(expand_word("${USER}!", &env), "bob!");
    assert_eq!(expand_word("a${HOME}b", &env), "a/home/testb");
    assert_eq!(expand_word("${UNDEFINED}x", &env), "x");
    assert_eq!(expand_word("$UNDEFINED-x", &env), "-x");
    // $ followed by a non-name char stays literal.
    assert_eq!(expand_word("$-foo", &env), "$-foo");
    assert_eq!(expand_word("$1abc", &env), "$1abc");
    assert_eq!(expand_word("price: $", &env), "price: $");
    assert_eq!(expand_word("no vars", &env), "no vars");
}

// ---------------------------------------------------------------------
// Execution
// ---------------------------------------------------------------------

#[test]
fn execute_echo_redirect() {
    let dir = temp_dir("echo_redir");
    let out = dir.join("out.txt");
    let mut sh = Shell::new();
    let status = sh.execute_line(&format!("echo hello world > {}", out.display())).unwrap();
    assert_eq!(status, 0);
    assert_eq!(sh.last_status(), 0);
    assert_eq!(fs::read_to_string(&out).unwrap(), "hello world\n");
}

#[test]
fn execute_pipeline_and_stdin_redirect() {
    let dir = temp_dir("pipe");
    let input = dir.join("in.txt");
    let out = dir.join("out.txt");
    let out2 = dir.join("out2.txt");
    fs::write(&input, "abc\n").unwrap();
    let mut sh = Shell::new();

    let s = sh.execute_line(&format!("echo hello | cat > {}", out.display())).unwrap();
    assert_eq!(s, 0);
    assert_eq!(fs::read_to_string(&out).unwrap(), "hello\n");

    let s = sh.execute_line(&format!("cat < {} > {}", input.display(), out2.display())).unwrap();
    assert_eq!(s, 0);
    assert_eq!(fs::read_to_string(&out2).unwrap(), "abc\n");

    // Three-stage pipeline.
    let out3 = dir.join("out3.txt");
    let s = sh
        .execute_line(&format!("echo hi | cat | cat > {}", out3.display()))
        .unwrap();
    assert_eq!(s, 0);
    assert_eq!(fs::read_to_string(&out3).unwrap(), "hi\n");
}

#[test]
fn execute_append_redirect() {
    let dir = temp_dir("append");
    let f = dir.join("log.txt");
    let mut sh = Shell::new();
    sh.execute_line(&format!("echo one > {}", f.display())).unwrap();
    sh.execute_line(&format!("echo two >> {}", f.display())).unwrap();
    assert_eq!(fs::read_to_string(&f).unwrap(), "one\ntwo\n");
}

#[test]
fn execute_statuses() {
    let mut sh = Shell::new();
    assert_eq!(sh.execute_line("false").unwrap(), 1);
    assert_eq!(sh.last_status(), 1);
    assert_eq!(sh.execute_line("true").unwrap(), 0);
    assert_eq!(sh.last_status(), 0);
    // Command not found -> 127, not a panic / Err.
    assert_eq!(sh.execute_line("definitely_not_a_real_cmd_xyz123").unwrap(), 127);
    assert_eq!(sh.last_status(), 127);
    // Parse errors are Err.
    assert!(matches!(
        sh.execute_line("echo 'unterminated"),
        Err(minishell::ShellError::Parse(ParseError::UnterminatedQuote))
    ));
    assert!(matches!(
        sh.execute_line(""),
        Err(minishell::ShellError::Parse(ParseError::EmptyInput))
    ));
}

#[test]
fn execute_expands_env_at_execution() {
    let dir = temp_dir("expand");
    let out = dir.join("out.txt");
    std::env::set_var("MINISHELL_TEST_VAR", "expanded-value");
    let mut sh = Shell::new();
    let s = sh.execute_line(&format!("echo $MINISHELL_TEST_VAR > {}", out.display())).unwrap();
    std::env::remove_var("MINISHELL_TEST_VAR");
    assert_eq!(s, 0);
    assert_eq!(fs::read_to_string(&out).unwrap(), "expanded-value\n");
}

#[test]
fn execute_exit_builtin() {
    let mut sh = Shell::new();
    assert_eq!(sh.execute_line("exit 3").unwrap(), 3);
    assert!(sh.should_exit());
    assert_eq!(sh.last_status(), 3);

    let mut sh = Shell::new();
    sh.execute_line("false").unwrap();
    assert_eq!(sh.execute_line("exit").unwrap(), 1);
    assert!(sh.should_exit());
}

#[test]
fn execute_cd_and_pwd() {
    // NOTE: `cd` changes the process-global cwd; this test saves and
    // restores it, and all cases live in this single test function.
    let original = std::env::current_dir().unwrap();
    let dir = temp_dir("cd");
    fs::create_dir_all(dir.join("sub")).unwrap();
    let canon_dir = dir.canonicalize().unwrap();
    let canon_sub = dir.join("sub").canonicalize().unwrap();

    let mut sh = Shell::new();
    let out = dir.join("pwd.txt");

    assert_eq!(sh.execute_line(&format!("cd {}", dir.display())).unwrap(), 0);
    assert_eq!(sh.cwd(), canon_dir.as_path());
    assert_eq!(sh.execute_line(&format!("pwd > {}", out.display())).unwrap(), 0);
    assert_eq!(fs::read_to_string(&out).unwrap().trim(), canon_dir.to_string_lossy());

    // Relative cd resolves against the shell's cwd.
    assert_eq!(sh.execute_line("cd sub").unwrap(), 0);
    assert_eq!(sh.cwd(), canon_sub.as_path());

    // Failed cd: status 1, cwd unchanged, not fatal.
    assert_eq!(sh.execute_line("cd /definitely/not/a/real/path_xyz123").unwrap(), 1);
    assert_eq!(sh.cwd(), canon_sub.as_path());

    // Restore process + shell cwd before other tests judge us.
    assert_eq!(sh.execute_line(&format!("cd {}", original.display())).unwrap(), 0);
    std::env::set_current_dir(&original).unwrap();
    assert_eq!(sh.cwd(), original.as_path());
}

#[test]
fn background_true_and_reap() {
    let mut sh = Shell::new();
    assert_eq!(sh.execute_line("true &").unwrap(), 0);
    assert_eq!(sh.last_status(), 0);
    assert_eq!(sh.jobs().len(), 1);
    let pid = sh.jobs()[0].pid;
    assert!(pid > 0);
    assert!(sh.jobs()[0].command_line.contains("true"));

    let deadline = Instant::now() + Duration::from_secs(2);
    let mut reaped: Vec<(u32, i32)> = Vec::new();
    while Instant::now() < deadline {
        reaped.extend(sh.reap_jobs());
        if !reaped.is_empty() {
            break;
        }
        std::thread::sleep(Duration::from_millis(10));
    }
    assert_eq!(reaped, vec![(pid, 0)]);
    assert!(sh.jobs().is_empty());
}

#[test]
fn background_sleep_jobs_and_wait() {
    let dir = temp_dir("jobs");
    let jobs_out = dir.join("jobs.txt");
    let mut sh = Shell::new();

    assert_eq!(sh.execute_line("sleep 1 &").unwrap(), 0);
    assert_eq!(sh.jobs().len(), 1);
    let pid = sh.jobs()[0].pid;

    // `jobs` builtin lists the running job, honoring redirects.
    assert_eq!(sh.execute_line(&format!("jobs > {}", jobs_out.display())).unwrap(), 0);
    let text = fs::read_to_string(&jobs_out).unwrap();
    assert!(text.contains(&pid.to_string()), "jobs output missing pid: {text}");
    assert!(text.contains("sleep 1"), "jobs output missing command: {text}");

    // `wait` blocks until the background job finishes and reaps it.
    assert_eq!(sh.execute_line("wait").unwrap(), 0);
    assert!(sh.jobs().is_empty());
}

fn _unused(_p: &Path) {}
