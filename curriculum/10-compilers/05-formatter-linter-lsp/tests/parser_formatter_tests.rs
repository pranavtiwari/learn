use devtool::{format, parse, parse_lossy, Doc, ExprKind, LineIndex, Position, Range, Span, StmtKind};

#[test]
fn line_index_handles_ascii_crlf_and_utf16_surrogates() {
    let src = "let a = 1; // 😀\r\nlet b = 2;";
    let idx = LineIndex::new(src);
    assert_eq!(idx.line_count(), 2);

    // Line 0: "let a = 1; // 😀" -> 14 ASCII chars + 1 emoji (4 UTF-8 bytes, 2 UTF-16 units)
    let emoji_byte = src.find('😀').unwrap();
    assert_eq!(idx.position(emoji_byte), Position::new(0, 14));
    assert_eq!(idx.position(emoji_byte + 4), Position::new(0, 16));
    assert_eq!(idx.offset(Position::new(0, 14)), Some(emoji_byte));
    assert_eq!(idx.offset(Position::new(0, 16)), Some(emoji_byte + 4));
    // Splitting the surrogate pair at UTF-16 col 15 must fail cleanly.
    assert_eq!(idx.offset(Position::new(0, 15)), None);

    // Line 1 starts after "\r\n"
    let b_line_byte = src.find("let b").unwrap();
    assert_eq!(idx.position(b_line_byte), Position::new(1, 0));
    assert_eq!(idx.offset(Position::new(1, 0)), Some(b_line_byte));
    assert_eq!(idx.offset(Position::new(2, 0)), None);

    let span = Span::new(b_line_byte, b_line_byte + 3);
    let range = idx.range(span);
    assert_eq!(range, Range::new(Position::new(1, 0), Position::new(1, 3)));
    assert_eq!(idx.span(range), Some(span));
}

#[test]
fn parser_precedence_parens_comments_and_error_recovery() {
    let src = r#"
// top comment
fn add(a: Int, b: Int) -> Int {
  let x = (1 + 2) * -3; // trailing
  return x;
}
"#;
    let prog = parse(src).expect("should parse");
    assert_eq!(prog.comments.len(), 2);
    assert_eq!(prog.comments[0].text, "// top comment");
    assert_eq!(prog.comments[1].text, "// trailing");
    assert_eq!(prog.stmts.len(), 1);

    match &prog.stmts[0].kind {
        StmtKind::Fn { name, params, ret_ty, body, .. } => {
            assert_eq!(name, "add");
            assert_eq!(params.len(), 2);
            assert_eq!(ret_ty.as_deref(), Some("Int"));
            assert_eq!(body.stmts.len(), 2);
            match &body.stmts[0].kind {
                StmtKind::Let { value, .. } => match &value.kind {
                    ExprKind::Binary { left, right, .. } => {
                        assert!(matches!(left.kind, ExprKind::Paren(_)));
                        assert!(matches!(right.kind, ExprKind::Unary { .. }));
                    }
                    other => panic!("expected Binary, got {other:?}"),
                },
                other => panic!("expected Let, got {other:?}"),
            }
        }
        other => panic!("expected Fn, got {other:?}"),
    }

    // Multiple syntax errors + recovery in parse_lossy
    let bad = "let x = ;\nlet y = 1 + 2;\nfn broken( { }\nreturn y;\n";
    let err = parse(bad).unwrap_err();
    assert!(err.len() >= 2, "expected multiple errors, got {err:?}");
    let (partial, lossy_errs) = parse_lossy(bad);
    assert_eq!(err.len(), lossy_errs.len());
    assert!(
        partial
            .stmts
            .iter()
            .any(|s| matches!(&s.kind, StmtKind::Let { name, .. } if name == "y")),
        "expected parser to recover `let y = 1 + 2;`"
    );
    assert!(
        partial
            .stmts
            .iter()
            .any(|s| matches!(&s.kind, StmtKind::Return { .. })),
        "expected parser to recover `return y;`"
    );
}

#[test]
fn wadler_doc_render_fits_and_breaks_correctly() {
    let doc = Doc::group(Doc::concat(vec![
        Doc::text("fn("),
        Doc::nest(
            2,
            Doc::concat(vec![
                Doc::softline(),
                Doc::text("alpha,"),
                Doc::line(),
                Doc::text("beta"),
            ]),
        ),
        Doc::softline(),
        Doc::text(")"),
    ]));

    // Fits within 20 columns -> flat
    assert_eq!(doc.render(20), "fn(alpha, beta)");
    // Exactly 15 chars -> fits
    assert_eq!(doc.render(15), "fn(alpha, beta)");
    // 14 chars -> must break cleanly with 2-space indent
    assert_eq!(doc.render(14), "fn(\n  alpha,\n  beta\n)");

    // HardLine forces enclosing Group to break regardless of max_width
    let forced = Doc::group(Doc::concat(vec![
        Doc::text("a"),
        Doc::line(),
        Doc::hardline(),
        Doc::text("b"),
    ]));
    assert_eq!(forced.render(200), "a\n\nb");
}

#[test]
fn formatter_preserves_comments_and_is_idempotent_across_widths() {
    let messy = r#"
// Header comment
fn   compute( alpha : Int , beta : Int , gamma : Int ) -> Int { // open brace note
let total=alpha+beta*gamma+10; // inline calc
if total>0 {
return total; // positive
} else {
// zero or negative
return 0;
}
}
fn empty_with_note() {
// TODO later
}
let top = 1 + 2 + 3 + 4;
// trailing eof
"#;

    for &width in &[20usize, 28, 40, 80] {
        let once = format(messy, width).expect("format pass 1");
        let twice = format(&once, width).expect("format pass 2");
        assert_eq!(
            once, twice,
            "formatter must be idempotent at width={width}:\n--- once ---\n{once}\n--- twice ---\n{twice}"
        );

        // Comments must all survive intact.
        for expected_comment in [
            "// Header comment",
            "// open brace note",
            "// inline calc",
            "// positive",
            "// zero or negative",
            "// TODO later",
            "// trailing eof",
        ] {
            assert!(
                once.contains(expected_comment),
                "missing comment `{expected_comment}` at width={width}:\n{once}"
            );
        }

        // No trailing whitespace on any line.
        for (i, line) in once.lines().enumerate() {
            assert_eq!(
                line.trim_end_matches(&[' ', '\t'][..]),
                line,
                "trailing whitespace on line {i} at width={width}: {line:?}"
            );
        }
    }

    // Narrow width wraps params and chained binary expressions without staircase indent.
    let narrow24 = format(messy, 24).unwrap();
    assert!(narrow24.contains("fn compute(\n  alpha: Int,\n  beta: Int,\n  gamma: Int\n) -> Int"));
    let narrow20 = format(messy, 20).unwrap();
    assert!(narrow20.contains("let top =\n  1 + 2 + 3 + 4;"));
    let chain = format("let s = alpha + beta + gamma + delta;", 16).unwrap();
    assert_eq!(chain, "let s =\n  alpha + beta\n    + gamma\n    + delta;\n");
    assert_eq!(format(&chain, 16).unwrap(), chain);

    // Empty input formats to empty output.
    assert_eq!(format("", 80).unwrap(), "");
    // Comment-only input preserves comment + newline.
    assert_eq!(format("  // only comment\n", 80).unwrap(), "// only comment\n");
    // Invalid syntax yields Err.
    assert!(format("let = ;", 80).is_err());
}
