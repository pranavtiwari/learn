use forensics::*;

fn sample(frames: &[&str], count: u64) -> StackSample {
    StackSample {
        frames: frames.iter().map(|s| s.to_string()).collect(),
        count,
    }
}

fn fd(pid: u32, fdnum: u32, kind: &str, target: &str) -> FdEntry {
    FdEntry {
        pid,
        fd: fdnum,
        kind: kind.to_string(),
        target: target.to_string(),
    }
}

fn thread(
    name: &str,
    state: &str,
    waiting: Option<&str>,
    holds: &[&str],
) -> ThreadInfo {
    ThreadInfo {
        name: name.to_string(),
        state: state.to_string(),
        waiting_on: waiting.map(|s| s.to_string()),
        holds: holds.iter().map(|s| s.to_string()).collect(),
    }
}

// ---------- folded stacks: parsing ----------

#[test]
fn parse_folded_ok_and_blank_lines_skipped() {
    let input = "main;foo;bar 10\n\n  main;foo;baz 5  \nmain 3\n";
    let samples = parse_folded_stacks(input).unwrap();
    assert_eq!(
        samples,
        vec![
            sample(&["main", "foo", "bar"], 10),
            sample(&["main", "foo", "baz"], 5),
            sample(&["main"], 3),
        ]
    );
}

#[test]
fn parse_folded_empty_input() {
    assert_eq!(parse_folded_stacks("").unwrap(), Vec::<StackSample>::new());
    assert_eq!(parse_folded_stacks("\n  \n").unwrap(), Vec::<StackSample>::new());
}

#[test]
fn parse_folded_splits_at_last_space() {
    // A frame name may contain a space; only the last space separates the count.
    let samples = parse_folded_stacks("main;my func 7\n").unwrap();
    assert_eq!(samples, vec![sample(&["main", "my func"], 7)]);
}

#[test]
fn parse_folded_no_count_is_malformed() {
    let err = parse_folded_stacks("main;foo\n").unwrap_err();
    assert_eq!(err, ParseError::MalformedLine("main;foo".to_string()));
}

#[test]
fn parse_folded_empty_frame_is_malformed() {
    assert!(matches!(
        parse_folded_stacks("a;;b 5\n"),
        Err(ParseError::MalformedLine(_))
    ));
    assert!(matches!(
        parse_folded_stacks("a; 5\n"),
        Err(ParseError::MalformedLine(_))
    ));
    assert!(matches!(
        parse_folded_stacks(";a 5\n"),
        Err(ParseError::MalformedLine(_))
    ));
}

#[test]
fn parse_folded_bad_counts_are_invalid_count() {
    for input in ["main 0\n", "main -1\n", "main abc\n", "main 1.5\n"] {
        assert!(
            matches!(parse_folded_stacks(input), Err(ParseError::InvalidCount(_))),
            "input {:?} should be InvalidCount",
            input
        );
    }
}

#[test]
fn parse_error_display_mentions_line() {
    let err = ParseError::MalformedLine("main;foo".to_string());
    assert!(err.to_string().contains("main;foo"));
    let err = ParseError::InvalidCount("main 0".to_string());
    assert!(err.to_string().contains("main 0"));
}

// ---------- fold_samples ----------

#[test]
fn fold_merges_and_sorts_exact_string() {
    let samples = vec![
        sample(&["main", "foo"], 2),
        sample(&["main", "bar"], 5),
        sample(&["main", "foo"], 3),
        sample(&["aaa"], 1),
    ];
    assert_eq!(fold_samples(&samples), "aaa 1\nmain;bar 5\nmain;foo 5\n");
}

#[test]
fn fold_empty_is_empty_string() {
    assert_eq!(fold_samples(&[]), "");
}

// ---------- hotspots ----------

#[test]
fn hotspots_prefix_inclusive_and_self() {
    let samples = vec![
        sample(&["main", "foo", "bar"], 10),
        sample(&["main", "foo", "baz"], 5),
        sample(&["main", "qux"], 3),
    ];
    let hotspots = compute_hotspots(&samples);
    let by_path: std::collections::HashMap<&str, (&str, u64, u64)> = hotspots
        .iter()
        .map(|h| (h.path.as_str(), (h.path.as_str(), h.self_count, h.inclusive_count)))
        .collect();
    assert_eq!(by_path["main"].1, 0);
    assert_eq!(by_path["main"].2, 18);
    assert_eq!(by_path["main;foo"].1, 0);
    assert_eq!(by_path["main;foo"].2, 15);
    assert_eq!(by_path["main;foo;bar"].1, 10);
    assert_eq!(by_path["main;foo;bar"].2, 10);
    assert_eq!(by_path["main;foo;baz"].1, 5);
    assert_eq!(by_path["main;qux"].1, 3);
    assert_eq!(by_path["main;qux"].2, 3);
    // Sorted order: inclusive desc, then self desc, then path asc.
    assert_eq!(hotspots[0].path, "main");
    assert_eq!(hotspots[1].path, "main;foo");
    assert_eq!(hotspots[2].path, "main;foo;bar");
}

#[test]
fn hotspot_tie_breaks_self_desc_then_path_asc() {
    let samples = vec![sample(&["b", "x"], 5), sample(&["a", "x"], 5)];
    let hotspots = compute_hotspots(&samples);
    // All inclusive == 5; leaves have self 5 > parents' 0; leaves ordered by path.
    let paths: Vec<&str> = hotspots.iter().map(|h| h.path.as_str()).collect();
    assert_eq!(paths, vec!["a;x", "b;x", "a", "b"]);
}

#[test]
fn top_hotspots_limits_and_zero() {
    let samples = vec![
        sample(&["main", "foo", "bar"], 10),
        sample(&["main", "foo", "baz"], 5),
        sample(&["main", "qux"], 3),
    ];
    assert_eq!(top_hotspots(&samples, 0), Vec::<Hotspot>::new());
    let top2 = top_hotspots(&samples, 2);
    assert_eq!(top2.len(), 2);
    assert_eq!(top2[0].path, "main");
    assert_eq!(top2[1].path, "main;foo");
    assert_eq!(top_hotspots(&samples, 100).len(), 5);
    assert_eq!(compute_hotspots(&[]), Vec::<Hotspot>::new());
}

// ---------- fd snapshot parsing ----------

#[test]
fn parse_fd_with_spaces_in_target_and_comments() {
    let input = "# snapshot\n\n123 0 file /var/log/my app.log\n123 1 socket socket:[42]\n7 3 pipe pipe:[9]\n";
    let entries = parse_fd_snapshot(input).unwrap();
    assert_eq!(
        entries,
        vec![
            fd(123, 0, "file", "/var/log/my app.log"),
            fd(123, 1, "socket", "socket:[42]"),
            fd(7, 3, "pipe", "pipe:[9]"),
        ]
    );
}

#[test]
fn parse_fd_empty_and_comment_only() {
    assert_eq!(parse_fd_snapshot("").unwrap(), Vec::<FdEntry>::new());
    assert_eq!(
        parse_fd_snapshot("# only a comment\n\n").unwrap(),
        Vec::<FdEntry>::new()
    );
}

#[test]
fn parse_fd_malformed_cases() {
    for input in [
        "123 0 file\n",          // missing target
        "123 0\n",               // missing kind and target
        "abc 0 file /tmp/x\n",   // bad pid
        "123 xyz file /tmp/x\n", // bad fd
        "123 -1 file /tmp/x\n",  // negative fd
    ] {
        assert!(
            matches!(parse_fd_snapshot(input), Err(ParseError::MalformedLine(_))),
            "input {:?} should be MalformedLine",
            input
        );
    }
}

// ---------- fd leak report ----------

#[test]
fn leak_report_counts_kinds_and_threshold_is_strict() {
    let mut entries = vec![
        // pid 1: exactly 3 fds (== min should be excluded)
        fd(1, 0, "file", "/tmp/a"),
        fd(1, 1, "socket", "socket:[1]"),
        fd(1, 2, "pipe", "pipe:[2]"),
        // pid 2: 2 fds
        fd(2, 0, "file", "/tmp/b"),
        fd(2, 1, "file", "/tmp/c"),
        // pid 3: 4 fds, incl. an "other" kind
        fd(3, 0, "socket", "socket:[3]"),
        fd(3, 1, "socket", "socket:[4]"),
        fd(3, 2, "file", "/tmp/d"),
        fd(3, 3, "anon_inode", "[eventpoll]"),
    ];
    entries.push(fd(3, 4, "pipe", "pipe:[5]"));
    // pid3 now has 5 fds

    let reports = fd_leak_report(&entries, 3);
    assert_eq!(
        reports,
        vec![LeakReport {
            pid: 3,
            total_fds: 5,
            socket_count: 2,
            file_count: 1,
            pipe_count: 1,
            other_count: 1,
        }]
    );

    // Lowering the threshold to 2 admits pid 1 (3 > 2) but not pid 2 (2 == 2).
    let reports = fd_leak_report(&entries, 2);
    let pids: Vec<u32> = reports.iter().map(|r| r.pid).collect();
    assert_eq!(pids, vec![3, 1]);
    assert_eq!(reports[1].total_fds, 3);
    assert_eq!(reports[1].socket_count, 1);
    assert_eq!(reports[1].file_count, 1);
    assert_eq!(reports[1].pipe_count, 1);
    assert_eq!(reports[1].other_count, 0);
}

#[test]
fn leak_report_sort_total_desc_pid_asc_and_empty() {
    let entries = vec![
        fd(9, 0, "file", "/tmp/a"),
        fd(9, 1, "file", "/tmp/b"),
        fd(4, 0, "file", "/tmp/c"),
        fd(4, 1, "file", "/tmp/d"),
        fd(7, 0, "socket", "socket:[1]"),
        fd(7, 1, "socket", "socket:[2]"),
        fd(7, 2, "socket", "socket:[3]"),
    ];
    let reports = fd_leak_report(&entries, 0);
    let pids: Vec<u32> = reports.iter().map(|r| r.pid).collect();
    assert_eq!(pids, vec![7, 4, 9]);

    assert_eq!(fd_leak_report(&[], 0), Vec::<LeakReport>::new());
    assert_eq!(fd_leak_report(&entries, 100), Vec::<LeakReport>::new());
}

// ---------- thread dump parsing ----------

#[test]
fn parse_thread_dump_ok_defaults() {
    let input = "thread worker-1 running waiting=- holds=-\nthread worker-2 blocked waiting=db_lock holds=cache_lock,io_lock\n";
    let threads = parse_thread_dump(input).unwrap();
    assert_eq!(
        threads,
        vec![
            thread("worker-1", "running", None, &[]),
            thread(
                "worker-2",
                "blocked",
                Some("db_lock"),
                &["cache_lock", "io_lock"]
            ),
        ]
    );
}

#[test]
fn parse_thread_dump_empty_lines_skipped() {
    assert_eq!(parse_thread_dump("").unwrap(), Vec::<ThreadInfo>::new());
    assert_eq!(
        parse_thread_dump("\n\nthread a idle waiting=- holds=-\n\n")
            .unwrap()
            .len(),
        1
    );
}

#[test]
fn parse_thread_dump_malformed_cases() {
    for input in [
        "thread a idle waiting=-\n",                                  // 4 tokens
        "thread a idle waiting=- holds=- extra\n",                    // 6 tokens
        "worker a idle waiting=- holds=-\n",                          // wrong keyword
        "thread a idle wait=- holds=-\n",                             // bad waiting key
        "thread a idle waiting=- held=-\n",                           // bad holds key
        "thread a idle waiting= holds=-\n",                           // empty waiting value (4 tokens)
        "thread a idle waiting=- holds=\n",                           // empty holds value (4 tokens)
        "thread a idle waiting=- holds=lock1,,lock2\n",               // empty lock in list
        "thread a idle waiting=- holds=lock1,\n",                     // trailing comma
    ] {
        assert!(
            matches!(parse_thread_dump(input), Err(ParseError::MalformedLine(_))),
            "input {:?} should be MalformedLine",
            input
        );
    }
}

// ---------- deadlock detection ----------

#[test]
fn deadlock_two_thread_cycle() {
    let threads = vec![
        thread("A", "blocked", Some("lock_b"), &["lock_a"]),
        thread("B", "blocked", Some("lock_a"), &["lock_b"]),
    ];
    assert_eq!(detect_deadlocks(&threads), vec![vec!["A".to_string(), "B".to_string()]]);
}

#[test]
fn deadlock_three_thread_cycle() {
    let threads = vec![
        thread("A", "blocked", Some("lock_b"), &["lock_a"]),
        thread("B", "blocked", Some("lock_c"), &["lock_b"]),
        thread("C", "blocked", Some("lock_a"), &["lock_c"]),
    ];
    assert_eq!(
        detect_deadlocks(&threads),
        vec![vec!["A".to_string(), "B".to_string(), "C".to_string()]]
    );
}

#[test]
fn deadlock_none_for_plain_wait_chain() {
    let threads = vec![
        thread("A", "blocked", Some("lock_b"), &["lock_a"]),
        thread("B", "running", None, &["lock_b"]),
        thread("C", "blocked", Some("lock_a"), &[]),
    ];
    assert_eq!(detect_deadlocks(&threads), Vec::<Vec<String>>::new());
    assert_eq!(detect_deadlocks(&[]), Vec::<Vec<String>>::new());
}

#[test]
fn deadlock_self_lock() {
    let threads = vec![thread("solo", "blocked", Some("lock_a"), &["lock_a"])];
    assert_eq!(
        detect_deadlocks(&threads),
        vec![vec!["solo".to_string()]]
    );
}

#[test]
fn deadlock_cycle_normalized_rotation_and_sorted() {
    // entry -> c_thread -> b_thread -> c_thread: raw cycle [c_thread, b_thread]
    // must rotate so the smallest name (b_thread) comes first.
    let threads = vec![
        thread("entry", "blocked", Some("lock_c"), &[]),
        thread("c_thread", "blocked", Some("lock_b"), &["lock_c"]),
        thread("b_thread", "blocked", Some("lock_c"), &["lock_b"]),
    ];
    assert_eq!(
        detect_deadlocks(&threads),
        vec![vec!["b_thread".to_string(), "c_thread".to_string()]]
    );
}

#[test]
fn deadlock_multiple_disjoint_cycles_sorted() {
    let threads = vec![
        thread("X", "blocked", Some("lock_y"), &["lock_x"]),
        thread("Y", "blocked", Some("lock_x"), &["lock_y"]),
        thread("A", "blocked", Some("lock_b"), &["lock_a"]),
        thread("B", "blocked", Some("lock_a"), &["lock_b"]),
    ];
    assert_eq!(
        detect_deadlocks(&threads),
        vec![
            vec!["A".to_string(), "B".to_string()],
            vec!["X".to_string(), "Y".to_string()],
        ]
    );
}

#[test]
fn deadlock_wait_on_unheld_lock_is_not_a_cycle() {
    let threads = vec![thread("A", "blocked", Some("no_such_lock"), &["lock_a"])];
    assert_eq!(detect_deadlocks(&threads), Vec::<Vec<String>>::new());
}

// ---------- blocked threads ----------

#[test]
fn blocked_threads_sorted_waiting_only() {
    let threads = vec![
        thread("zeta", "running", None, &[]),
        thread("mid", "blocked", Some("lock_a"), &[]),
        thread("alpha", "blocked", Some("lock_b"), &["lock_c"]),
        thread("beta", "idle", None, &[]),
    ];
    assert_eq!(
        blocked_threads(&threads),
        vec!["alpha".to_string(), "mid".to_string()]
    );
    assert_eq!(blocked_threads(&[]), Vec::<String>::new());
}

// ---------- end-to-end (text in, reports out) ----------

#[test]
fn end_to_end_from_text_snapshots() {
    let folded = "main;serve;handle 12\nmain;serve;idle 4\nmain;gc 2\n";
    let samples = parse_folded_stacks(folded).unwrap();
    assert_eq!(
        fold_samples(&samples),
        "main;gc 2\nmain;serve;handle 12\nmain;serve;idle 4\n"
    );
    let top = top_hotspots(&samples, 1);
    assert_eq!(top[0].path, "main");
    assert_eq!(top[0].inclusive_count, 18);

    let dump = "thread t1 blocked waiting=lock2 holds=lock1\nthread t2 blocked waiting=lock1 holds=lock2\n";
    let threads = parse_thread_dump(dump).unwrap();
    assert_eq!(blocked_threads(&threads), vec!["t1".to_string(), "t2".to_string()]);
    assert_eq!(
        detect_deadlocks(&threads),
        vec![vec!["t1".to_string(), "t2".to_string()]]
    );
}
