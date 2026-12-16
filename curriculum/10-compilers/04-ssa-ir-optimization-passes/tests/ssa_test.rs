use ssair::*;
use std::collections::HashMap;

fn i(v: i64) -> Expr { Expr::Int(v) }
fn v(n: &str) -> Expr { Expr::Var(n.to_string()) }
fn bin(op: BinOp, l: Expr, r: Expr) -> Expr { Expr::Binary { op, left: Box::new(l), right: Box::new(r) } }
fn if_(c: Expr, t: Expr, e: Expr) -> Expr { Expr::If { cond: Box::new(c), then_branch: Box::new(t), else_branch: Box::new(e) } }
fn let_(n: &str, val: Expr, body: Expr) -> Expr { Expr::Let { name: n.to_string(), value: Box::new(val), body: Box::new(body) } }
fn env_of(pairs: &[(&str, i64)]) -> HashMap<String, i64> {
    pairs.iter().map(|(k, val)| (k.to_string(), *val)).collect()
}

/// Full parity: AST == lowered IR == optimized IR for these args.
fn parity(name: &str, params: &[&str], body: &Expr, args: &[i64]) {
    let env = params.iter().zip(args.iter()).map(|(p, a)| (p.to_string(), *a)).collect();
    let expected = eval_expr(body, &env);
    let ir = lower(name, params, body).unwrap();
    let got_ir = eval_ir(&ir, args);
    assert_eq!(got_ir, expected, "lowered mismatch for {name} args {args:?}");
    let opt = optimize(&ir);
    let got_opt = eval_ir(&opt, args);
    assert_eq!(got_opt, expected, "optimized mismatch for {name} args {args:?}");
}

#[test]
fn constant_folding_to_single_const() {
    let body = bin(BinOp::Multiply, bin(BinOp::Add, i(2), i(3)), i(4));
    parity("f", &[], &body, &[]);
    assert_eq!(eval_ir(&lower("f", &[], &body).unwrap(), &[]), Ok(20));
    let opt = optimize(&lower("f", &[], &body).unwrap());
    assert_eq!(opt.instruction_count(), 1, "ir: {opt:?}");
    assert_eq!(opt.blocks.len(), 1);
    match &opt.blocks[0].instructions[0] {
        Instruction::Const { value, .. } => assert_eq!(*value, 20),
        other => panic!("expected Const, got {other:?}"),
    }
}

#[test]
fn if_phi_and_parity_over_range() {
    // fn(x) if x < 10 { x + 1 } else { x - 1 }
    let body = if_(bin(BinOp::Less, v("x"), i(10)),
        bin(BinOp::Add, v("x"), i(1)),
        bin(BinOp::Subtract, v("x"), i(1)));
    let ir = lower("f", &["x"], &body).unwrap();
    assert!(ir.phi_count() >= 1, "expected a phi at merge: {ir:?}");
    assert_eq!(ir.params, vec![("x".to_string(), 0)]);
    for x in -5..20 { parity("f", &["x"], &body, &[x]); }
    assert_eq!(eval_ir(&ir, &[9]), Ok(10));
    assert_eq!(eval_ir(&ir, &[10]), Ok(9));
}

#[test]
fn nested_if_clamp_parity() {
    // fn(x) if x < 0 { 0 } else if x > 10 { 10 } else { x }
    let body = if_(bin(BinOp::Less, v("x"), i(0)), i(0),
        if_(bin(BinOp::Greater, v("x"), i(10)), i(10), v("x")));
    for x in -3..15 { parity("clamp", &["x"], &body, &[x]); }
    let ir = lower("clamp", &["x"], &body).unwrap();
    assert_eq!(eval_ir(&optimize(&ir), &[-1]), Ok(0));
    assert_eq!(eval_ir(&optimize(&ir), &[99]), Ok(10));
    assert_eq!(eval_ir(&optimize(&ir), &[7]), Ok(7));
}

#[test]
fn max_of_two_via_if() {
    let body = if_(bin(BinOp::Greater, v("a"), v("b")), v("a"), v("b"));
    for (a, b) in [(1, 2), (5, 3), (4, 4), (-1, -9)] { parity("max", &["a", "b"], &body, &[a, b]); }
}

#[test]
fn let_shadowing_and_params_parity() {
    // fn(x) let x = x + 10; let x = x * 2; x   (outer param shadowed twice)
    let body = let_("x", bin(BinOp::Add, v("x"), i(10)),
        let_("x", bin(BinOp::Multiply, v("x"), i(2)), v("x")));
    parity("f", &["x"], &body, &[5]);
    assert_eq!(eval_expr(&body, &env_of(&[("x", 5)])), Ok(30));
    // let-bound name doesn't leak into sibling scope (lowering-level check):
    let prog = let_("y", i(1), v("y"));
    parity("g", &[], &prog, &[]);
}

#[test]
fn dead_code_elimination_removes_unused_math() {
    // fn(a, b) let dead = (a + b) * (a - b); a
    let body = let_("dead",
        bin(BinOp::Multiply, bin(BinOp::Add, v("a"), v("b")), bin(BinOp::Subtract, v("a"), v("b"))),
        v("a"));
    let ir = lower("f", &["a", "b"], &body).unwrap();
    let opt = optimize(&ir);
    assert!(opt.instruction_count() < ir.instruction_count(),
        "dce kept {} of {} instructions", opt.instruction_count(), ir.instruction_count());
    let has_mul = opt.blocks.iter().flat_map(|b| b.instructions.iter())
        .any(|ins| matches!(ins, Instruction::Binary { op: BinOp::Multiply, .. }));
    assert!(!has_mul, "dead multiply survived: {opt:?}");
    parity("f", &["a", "b"], &body, &[7, 3]);
}

#[test]
fn copy_propagation_removes_copies() {
    // fn(x) let y = x; let z = y; z + 1  -- algebraic opt turns x+... no copies left ideally
    let body = let_("y", v("x"), let_("z", v("y"), bin(BinOp::Add, v("z"), i(1))));
    let ir = lower("f", &["x"], &body).unwrap();
    let opt = optimize(&ir);
    let has_copy = opt.blocks.iter().flat_map(|b| b.instructions.iter())
        .any(|ins| matches!(ins, Instruction::Copy { .. }));
    assert!(!has_copy, "copies survived: {opt:?}");
    parity("f", &["x"], &body, &[41]);
}

#[test]
fn local_cse_in_one_block() {
    // fn(a, b) (a + b) * (a + b)
    let body = bin(BinOp::Multiply,
        bin(BinOp::Add, v("a"), v("b")),
        bin(BinOp::Add, v("a"), v("b")));
    let ir = lower("f", &["a", "b"], &body).unwrap();
    let opt = optimize(&ir);
    let adds = opt.blocks.iter().flat_map(|b| b.instructions.iter())
        .filter(|ins| matches!(ins, Instruction::Binary { op: BinOp::Add, .. })).count();
    assert_eq!(adds, 1, "expected one Add after CSE: {opt:?}");
    parity("f", &["a", "b"], &body, &[3, 4]);
}

#[test]
fn constant_branch_and_dead_else_eliminated() {
    // if 1 < 2 { 10 } else { 20 }
    let body = if_(bin(BinOp::Less, i(1), i(2)), i(10), i(20));
    let ir = lower("f", &[], &body).unwrap();
    assert_eq!(ir.blocks.len(), 4, "entry/then/else/merge: {ir:?}");
    let opt = optimize(&ir);
    assert!(opt.blocks.len() <= 3, "constant branch not simplified (else block must be gone): {opt:?}");
    assert_eq!(opt.phi_count(), 0, "{opt:?}");
    assert_eq!(eval_ir(&opt, &[]), Ok(10));
}

#[test]
fn division_by_zero_never_folded_or_deleted() {
    // let d = 10 / 0; 42  -- must still trap after optimization
    let body = let_("d", bin(BinOp::Divide, i(10), i(0)), i(42));
    let ir = lower("f", &[], &body).unwrap();
    assert_eq!(eval_ir(&ir, &[]), Err(EvalError::DivisionByZero));
    let opt = optimize(&ir);
    let has_div = opt.blocks.iter().flat_map(|b| b.instructions.iter())
        .any(|ins| matches!(ins, Instruction::Binary { op: BinOp::Divide, .. }));
    assert!(has_div, "trapping divide was deleted: {opt:?}");
    assert_eq!(eval_ir(&opt, &[]), Err(EvalError::DivisionByZero));
    assert_eq!(eval_expr(&body, &HashMap::new()), Err(EvalError::DivisionByZero));
}

#[test]
fn optimize_is_idempotent() {
    let body = if_(bin(BinOp::Less, v("x"), i(0)), i(0),
        bin(BinOp::Add, bin(BinOp::Multiply, v("x"), i(1)), bin(BinOp::Add, i(2), i(3))));
    let ir = lower("f", &["x"], &body).unwrap();
    let once = optimize(&ir);
    let twice = optimize(&once);
    assert_eq!(once, twice);
    parity("f", &["x"], &body, &[8]);
}

#[test]
fn lowering_errors_unbound_and_duplicate_params() {
    assert_eq!(lower("f", &[], &v("nope")), Err(LowerError::UnboundVariable("nope".into())));
    assert_eq!(lower("f", &["x", "x"], &v("x")), Err(LowerError::DuplicateParameter("x".into())));
    // unbound inside a branch also errors
    let body = if_(b_true(), i(1), v("ghost"));
    assert!(matches!(lower("f", &[], &body), Err(LowerError::UnboundVariable(_))));
}
fn b_true() -> Expr { bin(BinOp::Equal, i(1), i(1)) }

#[test]
fn eval_arity_and_undefined_value_errors() {
    let ir = lower("f", &["x"], &v("x")).unwrap();
    assert_eq!(eval_ir(&ir, &[]), Err(EvalError::ArityMismatch { expected: 1, got: 0 }));
    assert_eq!(eval_ir(&ir, &[1, 2]), Err(EvalError::ArityMismatch { expected: 1, got: 2 }));
    // hand-built IR returning an undefined value
    let bad = IrFunction {
        name: "bad".into(), params: vec![],
        blocks: vec![BasicBlock { id: 0, phis: vec![], instructions: vec![], terminator: Terminator::Return(999) }],
        entry: 0,
    };
    assert!(matches!(eval_ir(&bad, &[]), Err(EvalError::InvalidIr(_))));
    assert_eq!(eval_expr(&v("nope"), &HashMap::new()), Err(EvalError::UndefinedVariable("nope".into())));
}

#[test]
fn hand_built_infinite_loop_hits_step_limit() {
    let mk = |id, target| BasicBlock { id, phis: vec![], instructions: vec![], terminator: Terminator::Jump(target) };
    let f = IrFunction { name: "loop".into(), params: vec![], blocks: vec![mk(0, 1), mk(1, 0)], entry: 0 };
    assert_eq!(eval_ir(&f, &[]), Err(EvalError::StepLimitExceeded));
}

#[test]
fn wrapping_arithmetic_parity() {
    let body = bin(BinOp::Add, i(i64::MAX), v("x"));
    parity("f", &["x"], &body, &[1]);
    assert_eq!(eval_expr(&body, &env_of(&[("x", 1)])), Ok(i64::MIN));
    let body2 = Expr::Unary { op: UnaryOp::Negate, operand: Box::new(v("x")) };
    parity("g", &["x"], &body2, &[i64::MIN]);
    assert_eq!(eval_expr(&body2, &env_of(&[("x", i64::MIN)])), Ok(i64::MIN));
}

#[test]
fn comparisons_and_unary_not_parity() {
    let body = bin(BinOp::LessEqual, v("x"), i(10));
    for x in [9, 10, 11] { parity("f", &["x"], &body, &[x]); }
    let body2 = Expr::Unary { op: UnaryOp::Not, operand: Box::new(bin(BinOp::Equal, v("x"), i(0))) };
    for x in [0, 3] { parity("g", &["x"], &body2, &[x]); }
    assert_eq!(eval_expr(&body2, &env_of(&[("x", 0)])), Ok(0));
}

#[test]
fn ir_accessors() {
    let body = if_(bin(BinOp::Less, v("x"), i(1)), i(2), i(3));
    let ir = lower("f", &["x"], &body).unwrap();
    assert!(ir.get_block(ir.entry).is_some());
    assert!(ir.get_block(999).is_none());
    assert!(ir.instruction_count() > 0);
    let opt = optimize(&ir);
    assert!(opt.instruction_count() <= ir.instruction_count());
}

#[test]
fn algebraic_identities_simplify() {
    // fn(x) (x * 1) + (x - 0) + 0  ==  2x, with copies resolved away
    let body = bin(BinOp::Add,
        bin(BinOp::Add, bin(BinOp::Multiply, v("x"), i(1)), bin(BinOp::Subtract, v("x"), i(0))),
        i(0));
    let ir = lower("f", &["x"], &body).unwrap();
    let opt = optimize(&ir);
    let muls = opt.blocks.iter().flat_map(|b| b.instructions.iter())
        .filter(|ins| matches!(ins, Instruction::Binary { op: BinOp::Multiply, .. })).count();
    assert_eq!(muls, 0, "x*1 should simplify away: {opt:?}");
    parity("f", &["x"], &body, &[21]);
}
