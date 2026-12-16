use devtool::{apply_edits, fix, lint, EditError, Span, TextEdit};

#[test]
fn apply_edits_validates_bounds_char_boundaries_and_overlaps() {
    let src = "let α = 1 + 2;";
    // Disjoint unsorted edits + adjacent edits
    let e2 = TextEdit::new(Span::new(src.find("2").unwrap(), src.len()), "9;");
    let e1 = TextEdit::new(Span::new(src.find("1").unwrap(), src.find("1").unwrap() + 1), "5");
    let out = apply_edits(src, &[e2, e1]).unwrap();
    assert_eq!(out, "let α = 5 + 9;");

    // Adjacent edits at exact boundary succeed
    let adj = apply_edits(
        "abcdef",
        &[
            TextEdit::new(Span::new(0, 3), "X"),
            TextEdit::new(Span::new(3, 6), "Y"),
        ],
    )
    .unwrap();
    assert_eq!(adj, "XY");

    // Overlapping edits rejected
    let overlap = apply_edits(
        "abcdef",
        &[
            TextEdit::new(Span::new(1, 4), "x"),
            TextEdit::new(Span::new(3, 5), "y"),
        ],
    );
    assert_eq!(overlap, Err(EditError::OverlappingEdits));

    // Duplicate zero-width insertion at same point is overlapping
    let dup_insert = apply_edits(
        "abc",
        &[
            TextEdit::new(Span::new(1, 1), "x"),
            TextEdit::new(Span::new(1, 1), "y"),
        ],
    );
    assert_eq!(dup_insert, Err(EditError::OverlappingEdits));

    // Out of bounds rejected
    let oob = apply_edits("abc", &[TextEdit::new(Span::new(1, 9), "z")]);
    assert!(matches!(oob, Err(EditError::OutOfBounds { .. })));

    // Mid-UTF-8 character boundary rejected (α is 2 bytes at 4..6)
    let bad_utf8 = apply_edits(src, &[TextEdit::new(Span::new(5, 6), "x")]);
    assert!(matches!(bad_utf8, Err(EditError::InvalidCharBoundary { .. })));
}

#[test]
fn lint_unused_let_handles_shadowing_underscore_and_purity() {
    let src = "\
let x = 1;
let x = 2;
let _ignored = 3;
let impure = side_effect();
return x;
";
    let diags = lint(src).unwrap();
    let unused: Vec<_> = diags.iter().filter(|d| d.code == "unused-let").collect();
    // First `x` (shadowed before use) and `impure` are flagged; `_ignored` and second `x` are not.
    assert_eq!(unused.len(), 2, "unexpected unused-let diags: {unused:?}");
    assert!(unused[0].message.contains("`x`"));
    assert!(!unused[0].edits.is_empty(), "pure unused let gets autofix");
    assert!(unused[1].message.contains("`impure`"));
    assert!(
        unused[1].edits.is_empty(),
        "impure unused let must NOT delete side-effecting call"
    );
}

#[test]
fn lint_identity_arithmetic_and_double_negation() {
    let src = "\
let a = 0 + x;
let b = a - 0;
let c = b * 1;
let d = c / 1;
let e = d * 0;
let f = side() * 0;
let g = !!flag;
let h = -(-e);
return a + b + c + d + e + f + g + h;
";
    let diags = lint(src).unwrap();
    let id_count = diags
        .iter()
        .filter(|d| d.code == "identity-arithmetic")
        .count();
    // `0 + x`, `a - 0`, `b * 1`, `c / 1`, `d * 0` -> 5 (`side() * 0` is impure so not folded)
    assert_eq!(id_count, 5, "diags: {diags:?}");

    let dbl_count = diags.iter().filter(|d| d.code == "double-negation").count();
    assert_eq!(dbl_count, 2);

    let fixed = fix(src).unwrap();
    assert!(fixed.contains("let a = x;"));
    assert!(fixed.contains("let b = a;"));
    assert!(fixed.contains("let c = b;"));
    assert!(fixed.contains("let d = c;"));
    assert!(fixed.contains("let e = 0;"));
    assert!(fixed.contains("let f = side() * 0;"));
    assert!(fixed.contains("let g = flag;"));
    assert!(fixed.contains("let h = e;"));
}

#[test]
fn lint_redundant_parens_preserves_required_grouping() {
    let src = "\
let keep1 = a - (b + c);
let keep2 = a - (b - c);
let keep3 = (a + b) * c;
let keep4 = -(a + b);
let drop1 = (a * b) + c;
let drop2 = (a + b) + c;
let drop3 = (42);
let drop4 = ((keep1));
return keep1 + keep2 + keep3 + keep4 + drop1 + drop2 + drop3 + drop4;
";
    let fixed = fix(src).unwrap();
    assert!(fixed.contains("let keep1 = a - (b + c);"));
    assert!(fixed.contains("let keep2 = a - (b - c);"));
    assert!(fixed.contains("let keep3 = (a + b) * c;"));
    assert!(fixed.contains("let keep4 = -(a + b);"));
    assert!(fixed.contains("let drop1 = a * b + c;"));
    assert!(fixed.contains("let drop2 = a + b + c;"));
    assert!(fixed.contains("let drop3 = 42;"));
    assert!(fixed.contains("let drop4 = keep1;"));
}

#[test]
fn lint_unreachable_code_and_non_overlapping_compound_autofixes() {
    let src = "\
fn f(x: Int) -> Int {
  let dead = (1 + 0);
  if x > 0 {
    return (x + 0);
  } else {
    return !!x;
  }
  let never = 99;
  return never;
}
";
    let diags = lint(src).unwrap();
    assert!(diags.iter().any(|d| d.code == "unused-let"));
    assert!(diags.iter().any(|d| d.code == "unreachable-code"));
    assert!(diags.iter().any(|d| d.code == "identity-arithmetic"));
    assert!(diags.iter().any(|d| d.code == "redundant-parens"));
    assert!(diags.iter().any(|d| d.code == "double-negation"));

    // Applying all edits returned by a single `lint` call must NEVER fail with OverlappingEdits!
    let all_edits: Vec<TextEdit> = diags.into_iter().flat_map(|d| d.edits).collect();
    assert!(!all_edits.is_empty());
    let single_pass = apply_edits(src, &all_edits).expect("edits must be non-overlapping");
    assert!(!single_pass.contains("dead"));
    assert!(!single_pass.contains("never"));

    // Fixed-point `fix` leaves zero remaining lint issues.
    let fixed = fix(src).unwrap();
    assert!(
        lint(&fixed).unwrap().is_empty(),
        "expected clean code after fix, got:\n{fixed}"
    );
}
