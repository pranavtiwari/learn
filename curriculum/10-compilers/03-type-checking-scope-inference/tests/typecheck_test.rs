use std::sync::atomic::{AtomicUsize, Ordering};
use typecheck::*;

static NEXT: AtomicUsize = AtomicUsize::new(1);
fn sp() -> Span {
    let n = NEXT.fetch_add(1, Ordering::SeqCst);
    Span { start: n, end: n + 1, line: 1, col: n }
}
fn sp_at(start: usize, line: usize, col: usize) -> Span { Span { start, end: start + 1, line, col } }

fn i(v: i64) -> Expr { Expr::Int { span: sp(), value: v } }
fn b(v: bool) -> Expr { Expr::Bool { span: sp(), value: v } }
fn s(v: &str) -> Expr { Expr::Str { span: sp(), value: v.to_string() } }
fn var(name: &str) -> Expr { Expr::Var { span: sp(), name: name.to_string() } }
fn var_sp(name: &str) -> (Expr, Span) { let span = sp(); (Expr::Var { span, name: name.to_string() }, span) }
fn bin(op: BinOp, l: Expr, r: Expr) -> Expr { Expr::Binary { span: sp(), op, left: Box::new(l), right: Box::new(r) } }
fn let_(name: &str, val: Expr, body: Expr) -> Expr {
    Expr::Let { span: sp(), name: name.to_string(), name_span: sp(), value: Box::new(val), body: Box::new(body) }
}
fn fn_(params: &[&str], body: Expr) -> Expr {
    Expr::Fn { span: sp(), params: params.iter().map(|p| Param { name: p.to_string(), span: sp() }).collect(), body: Box::new(body) }
}
fn call(f: Expr, args: Vec<Expr>) -> Expr { Expr::Call { span: sp(), func: Box::new(f), args } }
fn if_(c: Expr, t: Expr, e: Expr) -> Expr { Expr::If { span: sp(), cond: Box::new(c), then_branch: Box::new(t), else_branch: Box::new(e) } }
fn tup(elems: Vec<Expr>) -> Expr { Expr::Tuple { span: sp(), elements: elems } }

fn infer_str(e: &Expr) -> String {
    match infer(e) { Ok(t) => format_type(&t, &Substitution::new()), Err(ds) => panic!("infer failed: {ds:?}") }
}
fn err_code(e: &Expr) -> (String, String) {
    let ds = infer(e).unwrap_err();
    assert!(!ds.is_empty());
    (ds[0].code.clone(), ds[0].to_string())
}

#[test]
fn literals_and_tuples() {
    assert_eq!(infer_str(&i(3)), "int");
    assert_eq!(infer_str(&b(true)), "bool");
    assert_eq!(infer_str(&s("x")), "string");
    assert_eq!(infer_str(&tup(vec![i(1), b(false), s("y")])), "(int, bool, string)");
}

#[test]
fn identity_and_function_types() {
    assert_eq!(infer_str(&fn_(&["x"], var("x"))), "fn(a) -> a");
    assert_eq!(infer_str(&fn_(&["x", "y"], var("x"))), "fn(a, b) -> a");
    assert_eq!(infer_str(&fn_(&["x"], bin(BinOp::Add, var("x"), i(1)))), "fn(int) -> int");
    assert_eq!(infer_str(&fn_(&["f", "x"], call(var("f"), vec![var("x")]))), "fn(fn(a) -> b, a) -> b");
}

#[test]
fn let_polymorphism_id_applied_twice() {
    let e = let_("id", fn_(&["x"], var("x")),
        tup(vec![call(var("id"), vec![i(1)]), call(var("id"), vec![b(true)]), call(var("id"), vec![s("s")])]));
    assert_eq!(infer_str(&e), "(int, bool, string)");
}

#[test]
fn generalization_does_not_quantify_env_vars() {
    // fn(x) { let id = fn(y){y}; id(x) } must keep x's type shared: fn(a) -> a
    // (and applying id to x must not let x be used at two types afterwards)
    let e = fn_(&["x"], let_("id", fn_(&["y"], var("y")), call(var("id"), vec![var("x")])));
    assert_eq!(infer_str(&e), "fn(a) -> a");
    // let-bound value mentioning a param is NOT generalized over that param:
    // fn(x){ let g = fn(y){ x }; (g(1), g(true)) } -> fn(int) -> (int, int) is
    // wrong (g's result is x's type); correct synth is fn(a) -> (a, a).
    let e2 = fn_(&["x"], let_("g", fn_(&["y"], var("x")),
        tup(vec![call(var("g"), vec![i(1)]), call(var("g"), vec![b(true)])])));
    assert_eq!(infer_str(&e2), "fn(a) -> (a, a)");
}

#[test]
fn shadowing_takes_innermost_binding() {
    let e = let_("x", i(1), let_("x", b(true), var("x")));
    assert_eq!(infer_str(&e), "bool");
    // value of inner let sees outer x
    let e2 = let_("x", i(10), let_("x", bin(BinOp::Add, var("x"), i(1)), var("x")));
    assert_eq!(infer_str(&e2), "int");
}

#[test]
fn resolution_depth_index_and_lookup() {
    // fn(a) { fn(b) { a + b } } : `a` reference has depth 1 (captures one fn),
    // `b` reference depth 0; both are index 0 in their own function.
    let (a_ref, a_span) = var_sp("a");
    let inner = fn_(&["b"], bin(BinOp::Add, a_ref, var("b")));
    let e = fn_(&["a"], inner);
    let table = resolve(&e).unwrap();
    let ra = table.lookup(a_span).expect("a reference");
    assert_eq!(ra.depth, 1);
    assert_eq!(ra.index, 0);
    let b_ref = table.references.iter().find(|r| r.name == "b").unwrap();
    assert_eq!((b_ref.depth, b_ref.index), (0, 0));
    // bindings: a param (fn depth 1), b param (fn depth 2)
    assert_eq!(table.bindings.len(), 2);
    assert!(table.bindings.iter().all(|b| b.kind == BindingKind::Param));
    assert_eq!(table.lookup_by_start(a_span.start).unwrap().binding_id, ra.binding_id);
}

#[test]
fn resolution_let_slots_and_shadowing_ids() {
    let (x1, _s1) = var_sp("x"); // inner x value reference if used below
    let _ = x1;
    let (first_ref, first_span) = var_sp("x");
    // let x = 1; let y = x; let x = true; x
    let e = let_("x", i(1),
        let_("y", first_ref,
            let_("x", b(true), tup(vec![var("y"), var("x")]))));
    let table = resolve(&e).unwrap();
    let r = table.lookup(first_span).unwrap();
    // first let x is at index 0 of outermost function
    assert_eq!((r.depth, r.index), (0, 0));
    let xs: Vec<_> = table.bindings.iter().filter(|b| b.name == "x").collect();
    assert_eq!(xs.len(), 2);
    assert_ne!(xs[0].id, xs[1].id);
    assert_eq!(xs[1].index, 2); // x=0, y=1, x=2
    assert_eq!(infer_str(&e), "(int, bool)");
}

#[test]
fn unused_let_warns_unused_param_does_not() {
    let e = let_("unused", i(1), i(2));
    let table = resolve(&e).unwrap();
    assert_eq!(table.warnings.len(), 1);
    assert_eq!(table.warnings[0].code, "unused-variable");
    assert_eq!(table.warnings[0].severity, Severity::Warning);
    let e2 = fn_(&["p"], i(3));
    let t2 = resolve(&e2).unwrap();
    assert!(t2.warnings.is_empty(), "params must not warn: {:?}", t2.warnings);
    // check() surfaces the same warnings via resolutions
    let prog = check(&e).unwrap();
    assert_eq!(prog.resolutions.warnings.len(), 1);
}

#[test]
fn unbound_variables_collected_with_spans() {
    let e = tup(vec![var("nope"), i(1), var("also_nope")]);
    let ds = resolve(&e).unwrap_err();
    assert_eq!(ds.len(), 2);
    assert!(ds.iter().all(|d| d.code == "unbound-variable"));
    assert!(ds[0].message.contains("nope"));
    let ds2 = infer(&e).unwrap_err();
    assert_eq!(ds2[0].code, "unbound-variable");
    assert!(format!("{}", ds2[0]).contains("nope"));
}

#[test]
fn occurs_check_rejects_infinite_type() {
    // fn(x) { x(x) } would give x : x -> a, i.e. a = a -> a
    let e = fn_(&["x"], call(var("x"), vec![var("x")]));
    let (code, msg) = err_code(&e);
    assert_eq!(code, "infinite-type", "msg: {msg}");
    assert!(msg.contains("occurs") || msg.contains("infinite"), "msg: {msg}");
}

#[test]
fn bidirectional_check_against_function_type() {
    let e = fn_(&["x"], bin(BinOp::Add, var("x"), i(1)));
    let ok = check_with_expected(&e, &Type::Fn { params: vec![Type::Int], ret: Box::new(Type::Int) }).unwrap();
    assert_eq!(ok.type_string(), "fn(int) -> int");
    // same body against bool param must fail at the `+`
    let bad = fn_(&["x"], bin(BinOp::Add, var("x"), i(1)));
    let ds = check_with_expected(&bad, &Type::Fn { params: vec![Type::Bool], ret: Box::new(Type::Int) }).unwrap_err();
    assert_eq!(ds[0].code, "type-mismatch", "{ds:?}");
    // identity body checks against fn(a) -> a with a caller-chosen var
    let id = fn_(&["x"], var("x"));
    let prog = check_with_expected(&id, &Type::Fn { params: vec![Type::Var(77)], ret: Box::new(Type::Var(77)) }).unwrap();
    assert_eq!(prog.type_string(), "fn(int) -> int".replace("int", "a"));
}

#[test]
fn bidirectional_if_and_tuple_against_expected() {
    let e = if_(b(true), i(1), i(2));
    assert_eq!(check_with_expected(&e, &Type::Int).unwrap().type_string(), "int");
    let ds = check_with_expected(&if_(b(true), i(1), i(2)), &Type::Bool).unwrap_err();
    assert_eq!(ds[0].code, "type-mismatch");
    let t = tup(vec![i(1), b(false)]);
    assert_eq!(check_with_expected(&t, &Type::Tuple(vec![Type::Int, Type::Bool])).unwrap().type_string(), "(int, bool)");
    let ds = check_with_expected(&tup(vec![i(1)]), &Type::Tuple(vec![Type::Int, Type::Bool])).unwrap_err();
    assert_eq!(ds[0].code, "arity-mismatch", "{ds:?}");
}

#[test]
fn call_arity_and_nonfunction_errors() {
    let e = call(fn_(&["x"], var("x")), vec![i(1), i(2)]);
    assert_eq!(err_code(&e).0, "arity-mismatch");
    let e2 = call(i(1), vec![i(2)]);
    assert_eq!(err_code(&e2).0, "type-mismatch");
    let e3 = call(fn_(&["x", "y"], var("x")), vec![i(1)]);
    assert_eq!(err_code(&e3).0, "arity-mismatch");
}

#[test]
fn type_mismatches_operators_and_if() {
    assert_eq!(err_code(&bin(BinOp::Add, s("a"), i(1))).0, "type-mismatch");
    assert_eq!(err_code(&bin(BinOp::Add, i(1), b(true))).0, "type-mismatch");
    assert_eq!(err_code(&if_(i(1), i(2), i(3))).0, "type-mismatch");
    assert_eq!(err_code(&if_(b(true), i(1), b(false))).0, "type-mismatch");
    assert_eq!(err_code(&Expr::Unary { span: sp(), op: UnaryOp::Not, operand: Box::new(i(1)) }).0, "type-mismatch");
    assert_eq!(err_code(&Expr::Unary { span: sp(), op: UnaryOp::Negate, operand: Box::new(b(true)) }).0, "type-mismatch");
    assert_eq!(err_code(&bin(BinOp::And, b(true), i(1))).0, "type-mismatch");
    assert_eq!(err_code(&bin(BinOp::Less, s("a"), s("b"))).0, "type-mismatch");
}

#[test]
fn equality_is_polymorphic() {
    assert_eq!(infer_str(&fn_(&["x"], bin(BinOp::Equal, var("x"), var("x")))), "fn(a) -> bool");
    assert_eq!(infer_str(&bin(BinOp::Equal, s("a"), s("b"))), "bool");
    assert_eq!(err_code(&bin(BinOp::Equal, i(1), b(true))).0, "type-mismatch");
}

#[test]
fn diagnostic_display_includes_position_and_code() {
    let span = sp_at(40, 7, 13);
    let d = Diagnostic::error(span, "type-mismatch", "expected int, found bool");
    let text = format!("{d}");
    assert!(text.contains("7:13"), "got {text}");
    assert!(text.contains("type-mismatch"), "got {text}");
    assert!(text.contains("expected int, found bool"), "got {text}");
}

#[test]
fn format_type_applies_substitution_and_renames_vars() {
    let mut subst = Substitution::new();
    subst.map.insert(9, Type::Int);
    subst.map.insert(3, Type::Var(9)); // chain 3 -> 9 -> int
    assert_eq!(format_type(&Type::Var(3), &subst), "int");
    assert_eq!(format_type(&Type::Tuple(vec![Type::Var(9), Type::Var(42)]), &subst), "(int, a)");
    let nested = Type::Fn { params: vec![Type::Fn { params: vec![Type::Int], ret: Box::new(Type::Bool) }], ret: Box::new(Type::Int) };
    assert_eq!(format_type(&nested, &Substitution::new()), "fn(fn(int) -> bool) -> int");
}

#[test]
fn check_program_exposes_pruned_type_and_substitutions() {
    let e = fn_(&["x", "y"], tup(vec![var("y"), var("x")]));
    let prog = check(&e).unwrap();
    assert_eq!(prog.type_string(), "fn(a, b) -> (b, a)");
    // infer() agrees with check().ty under canonical rendering
    assert_eq!(format_type(&infer(&e).unwrap(), &Substitution::new()), prog.type_string());
}

#[test]
fn error_span_points_at_offending_operand() {
    // let x = true; x + 1 — error span must be x's occurrence span
    let (xref, xspan) = var_sp("x");
    let span_line_ok = xspan.line == 1;
    assert!(span_line_ok);
    let e = let_("x", b(true), bin(BinOp::Add, xref, i(1)));
    let ds = infer(&e).unwrap_err();
    assert_eq!(ds[0].span.start, xspan.start, "diag {ds:?} vs var span {xspan:?}");
}
