use bytecodevm::*;

fn i(v: i64) -> Expr { Expr::Int(v) }
fn v(n: &str) -> Expr { Expr::Var(n.to_string()) }
fn bin(op: BinOp, l: Expr, r: Expr) -> Expr { Expr::Binary { op, left: Box::new(l), right: Box::new(r) } }
fn assign(n: &str, val: Expr) -> Expr { Expr::Assign { name: n.to_string(), value: Box::new(val) } }
fn call(c: Expr, args: Vec<Expr>) -> Expr { Expr::Call { callee: Box::new(c), args } }
fn run(prog: &[Stmt]) -> Result<Value, VmError> { let mut vm = Vm::new(); interpret(prog, &mut vm) }
fn run_int(prog: &[Stmt]) -> i64 {
    match run(prog) { Ok(Value::Int(n)) => n, other => panic!("expected Int, got {:?}", other.map(|x| format_value(&x))) }
}
fn expr_prog(e: Expr) -> Vec<Stmt> { vec![Stmt::Return(Some(e))] }
fn letg(name: &str, val: Expr) -> Stmt { Stmt::Let { name: name.into(), initializer: Some(val) } }

#[test]
fn arithmetic_precedence_from_ast_shape() {
    assert_eq!(run_int(&expr_prog(bin(BinOp::Add, i(1), bin(BinOp::Multiply, i(2), i(3))))), 7);
    assert_eq!(run_int(&expr_prog(bin(BinOp::Subtract, bin(BinOp::Subtract, i(10), i(3)), i(2)))), 5);
    assert_eq!(run_int(&expr_prog(bin(BinOp::Modulo, i(17), i(5)))), 2);
}

#[test]
fn wrapping_overflow_and_division_by_zero() {
    assert_eq!(run_int(&expr_prog(bin(BinOp::Add, i(i64::MAX), i(1)))), i64::MIN);
    assert_eq!(run(&expr_prog(bin(BinOp::Divide, i(1), i(0)))).unwrap_err(), VmError::DivisionByZero);
    assert_eq!(run(&expr_prog(bin(BinOp::Modulo, i(1), i(0)))).unwrap_err(), VmError::DivisionByZero);
}

#[test]
fn string_concat_and_type_errors() {
    let out = run(&expr_prog(bin(BinOp::Add, Expr::Str("ab".into()), Expr::Str("cd".into())))).unwrap();
    assert!(matches!(&out, Value::Str(s) if s == "abcd"), "got {}", format_value(&out));
    for prog in [
        expr_prog(bin(BinOp::Add, i(1), Expr::Bool(true))),
        expr_prog(bin(BinOp::Subtract, Expr::Str("a".into()), i(1))),
        expr_prog(Expr::Unary { op: UnaryOp::Negate, operand: Box::new(Expr::Bool(true)) }),
        expr_prog(bin(BinOp::Less, Expr::Bool(true), i(1))),
    ] {
        assert!(matches!(run(&prog).unwrap_err(), VmError::TypeError(_)), "prog {prog:?}");
    }
}

#[test]
fn comparisons_equality_and_not() {
    assert_eq!(run(&expr_prog(bin(BinOp::Less, i(1), i(2)))).unwrap(), Value::Bool(true));
    assert_eq!(run(&expr_prog(bin(BinOp::Equal, i(1), Expr::Str("1".into())))).unwrap(), Value::Bool(false));
    assert_eq!(run(&expr_prog(bin(BinOp::NotEqual, i(1), i(2)))).unwrap(), Value::Bool(true));
    assert_eq!(run(&expr_prog(bin(BinOp::GreaterEqual, i(2), i(2)))).unwrap(), Value::Bool(true));
    assert_eq!(run(&expr_prog(bin(BinOp::LessEqual, i(3), i(2)))).unwrap(), Value::Bool(false));
    assert_eq!(run(&expr_prog(Expr::Unary { op: UnaryOp::Not, operand: Box::new(Expr::Bool(false)) })).unwrap(), Value::Bool(true));
    assert!(matches!(run(&expr_prog(Expr::Unary { op: UnaryOp::Not, operand: Box::new(i(1)) })).unwrap_err(), VmError::TypeError(_)));
}

#[test]
fn globals_let_assign_undefined() {
    let prog = vec![
        letg("x", i(40)),
        letg("y", bin(BinOp::Add, v("x"), i(2))),
        Stmt::Expr(assign("x", bin(BinOp::Add, v("x"), i(1)))),
        Stmt::Return(Some(bin(BinOp::Add, v("x"), v("y")))),
    ];
    assert_eq!(run_int(&prog), 41 + 42);
    assert_eq!(run(&expr_prog(v("nope"))).unwrap_err(), VmError::UndefinedVariable("nope".into()));
    assert_eq!(run(&expr_prog(assign("ghost", i(1)))).unwrap_err(), VmError::UndefinedVariable("ghost".into()));
}

#[test]
fn local_shadowing_assignment_and_block_scope() {
    // outer x=1 (global); block x=2 local; assign inside block hits local.
    let prog = vec![
        letg("x", i(1)),
        Stmt::Block(vec![
            letg("x", i(2)),
            Stmt::Expr(assign("x", bin(BinOp::Add, v("x"), i(10)))),
            Stmt::Expr(v("x")), // 12, popped
        ]),
        Stmt::Return(Some(v("x"))),
    ];
    assert_eq!(run_int(&prog), 1);
    // block-local read inside block captured as last value via Return
    let prog2 = vec![
        Stmt::Block(vec![
            letg("x", i(5)),
            Stmt::Return(Some(bin(BinOp::Add, v("x"), i(37)))),
        ]),
    ];
    assert_eq!(run_int(&prog2), 42);
}

#[test]
fn while_loop_sums_to_55() {
    let prog = vec![
        letg("s", i(0)),
        letg("n", i(1)),
        Stmt::While {
            cond: bin(BinOp::LessEqual, v("n"), i(10)),
            body: vec![
                Stmt::Expr(assign("s", bin(BinOp::Add, v("s"), v("n")))),
                Stmt::Expr(assign("n", bin(BinOp::Add, v("n"), i(1)))),
            ],
        },
        Stmt::Return(Some(v("s"))),
    ];
    assert_eq!(run_int(&prog), 55);
}

#[test]
fn if_else_branches() {
    let prog = vec![Stmt::If {
        cond: bin(BinOp::Less, i(1), i(2)),
        then_branch: vec![Stmt::Return(Some(i(11)))],
        else_branch: vec![Stmt::Return(Some(i(22)))],
    }];
    assert_eq!(run_int(&prog), 11);
    let prog = vec![Stmt::If {
        cond: Expr::Bool(false),
        then_branch: vec![Stmt::Return(Some(i(11)))],
        else_branch: vec![Stmt::Return(Some(i(22)))],
    }];
    assert_eq!(run_int(&prog), 22);
    // non-bool condition
    let prog = vec![Stmt::If { cond: i(1), then_branch: vec![], else_branch: vec![] }];
    assert!(matches!(run(&prog).unwrap_err(), VmError::TypeError(_)));
}

#[test]
fn recursion_fib() {
    let prog = vec![
        Stmt::FnDecl { name: "fib".into(), params: vec!["n".into()], body: vec![
            Stmt::If {
                cond: bin(BinOp::Less, v("n"), i(2)),
                then_branch: vec![Stmt::Return(Some(v("n")))],
                else_branch: vec![],
            },
            Stmt::Return(Some(bin(BinOp::Add,
                call(v("fib"), vec![bin(BinOp::Subtract, v("n"), i(1))]),
                call(v("fib"), vec![bin(BinOp::Subtract, v("n"), i(2))])))),
        ]},
        Stmt::Return(Some(call(v("fib"), vec![i(10)]))),
    ];
    assert_eq!(run_int(&prog), 55);
}

#[test]
fn local_recursive_function_in_block() {
    let prog = vec![Stmt::Block(vec![
        Stmt::FnDecl { name: "countdown".into(), params: vec!["n".into()], body: vec![
            Stmt::If {
                cond: bin(BinOp::LessEqual, v("n"), i(0)),
                then_branch: vec![Stmt::Return(Some(i(99)))],
                else_branch: vec![],
            },
            Stmt::Return(Some(call(v("countdown"), vec![bin(BinOp::Subtract, v("n"), i(1))]))),
        ]},
        Stmt::Return(Some(call(v("countdown"), vec![i(5)]))),
    ])];
    assert_eq!(run_int(&prog), 99);
}

#[test]
fn closure_counter_mutates_captured_local_after_scope_exit() {
    // global inc := nil; block { let count=40; fn bump(){ count=count+1; return count; } inc=bump; }
    // inc(); inc(); inc()  -> 43 (cell survives block pop)
    let prog = vec![
        letg("inc", Expr::Nil),
        Stmt::Block(vec![
            letg("count", i(40)),
            Stmt::FnDecl { name: "bump".into(), params: vec![], body: vec![
                Stmt::Expr(assign("count", bin(BinOp::Add, v("count"), i(1)))),
                Stmt::Return(Some(v("count"))),
            ]},
            Stmt::Expr(assign("inc", v("bump"))),
        ]),
        Stmt::Expr(call(v("inc"), vec![])),
        Stmt::Expr(call(v("inc"), vec![])),
        Stmt::Return(Some(call(v("inc"), vec![]))),
    ];
    assert_eq!(run_int(&prog), 43);
}

#[test]
fn two_closures_share_one_captured_cell() {
    // block { let n=0; fn inc(){n=n+1; return n;} fn get(){return n;} pair=inc; pair2=get; }
    // inc(); inc(); get() == 2
    let prog = vec![
        letg("inc_g", Expr::Nil),
        letg("get_g", Expr::Nil),
        Stmt::Block(vec![
            letg("n", i(0)),
            Stmt::FnDecl { name: "inc".into(), params: vec![], body: vec![
                Stmt::Expr(assign("n", bin(BinOp::Add, v("n"), i(1)))),
                Stmt::Return(Some(v("n"))),
            ]},
            Stmt::FnDecl { name: "get".into(), params: vec![], body: vec![Stmt::Return(Some(v("n")))] },
            Stmt::Expr(assign("inc_g", v("inc"))),
            Stmt::Expr(assign("get_g", v("get"))),
        ]),
        Stmt::Expr(call(v("inc_g"), vec![])),
        Stmt::Expr(call(v("inc_g"), vec![])),
        Stmt::Return(Some(call(v("get_g"), vec![]))),
    ];
    assert_eq!(run_int(&prog), 2);
}

#[test]
fn closure_captures_param_through_two_levels() {
    let inner = Expr::Fn { params: vec!["z".into()], body: vec![
        Stmt::Return(Some(bin(BinOp::Add, bin(BinOp::Add, v("x"), v("y")), v("z")))),
    ]};
    let middle = Expr::Fn { params: vec!["y".into()], body: vec![Stmt::Return(Some(inner))] };
    let prog = vec![
        Stmt::FnDecl { name: "adder".into(), params: vec!["x".into()], body: vec![Stmt::Return(Some(middle))] },
        Stmt::Return(Some(call(call(call(v("adder"), vec![i(10)]), vec![i(20)]), vec![i(12)]))),
    ];
    assert_eq!(run_int(&prog), 42);
}

#[test]
fn higher_order_apply_arity_and_not_callable() {
    let prog = vec![
        Stmt::FnDecl { name: "apply".into(), params: vec!["f".into(), "x".into()], body: vec![
            Stmt::Return(Some(call(v("f"), vec![v("x")]))),
        ]},
        Stmt::Return(Some(call(v("apply"), vec![
            Expr::Fn { params: vec!["n".into()], body: vec![Stmt::Return(Some(bin(BinOp::Multiply, v("n"), i(3))))] },
            i(14),
        ]))),
    ];
    assert_eq!(run_int(&prog), 42);
    assert!(matches!(run(&expr_prog(call(i(1), vec![]))).unwrap_err(), VmError::NotCallable(_)));
    let prog2 = vec![
        Stmt::FnDecl { name: "one".into(), params: vec!["a".into()], body: vec![Stmt::Return(Some(v("a")))] },
        Stmt::Expr(call(v("one"), vec![i(1), i(2)])),
    ];
    assert_eq!(run(&prog2).unwrap_err(), VmError::ArityMismatch { expected: 1, got: 2 });
}

#[test]
fn short_circuit_and_or_skip_right() {
    let div0 = bin(BinOp::Equal, bin(BinOp::Divide, i(1), i(0)), i(0));
    assert_eq!(run(&expr_prog(bin(BinOp::And, Expr::Bool(false), div0.clone()))).unwrap(), Value::Bool(false));
    assert_eq!(run(&expr_prog(bin(BinOp::Or, Expr::Bool(true), div0))).unwrap(), Value::Bool(true));
    assert!(matches!(run(&expr_prog(bin(BinOp::And, i(1), Expr::Bool(true)))).unwrap_err(), VmError::TypeError(_)));
    assert_eq!(run(&expr_prog(bin(BinOp::And, Expr::Bool(true), Expr::Bool(false)))).unwrap(), Value::Bool(false));
}

#[test]
fn stack_trace_names_inner_function() {
    let prog = vec![
        Stmt::FnDecl { name: "inner".into(), params: vec![], body: vec![
            Stmt::Return(Some(bin(BinOp::Divide, i(1), i(0)))),
        ]},
        Stmt::FnDecl { name: "outer".into(), params: vec![], body: vec![
            Stmt::Return(Some(call(v("inner"), vec![]))),
        ]},
        Stmt::Expr(call(v("outer"), vec![])),
    ];
    let mut vm = Vm::new();
    let f = compile_program(&prog).unwrap();
    assert_eq!(vm.run(f).unwrap_err(), VmError::DivisionByZero);
    let trace = vm.last_stack_trace();
    assert!(trace.iter().any(|s| s == "inner"), "trace {trace:?}");
    assert!(trace.iter().any(|s| s == "outer"), "trace {trace:?}");
}

#[test]
fn compile_errors_own_initializer_and_duplicate_param() {
    let prog = vec![Stmt::Block(vec![letg("x", v("x"))])];
    let err = compile_program(&prog).unwrap_err();
    assert!(err.message.contains("own initializer"), "got {}", err.message);
    let prog2 = vec![Stmt::FnDecl { name: "f".into(), params: vec!["a".into(), "a".into()], body: vec![] }];
    assert!(compile_program(&prog2).unwrap_err().message.contains("duplicate"));
    // duplicate let in same block scope
    let prog3 = vec![Stmt::Block(vec![letg("x", i(1)), letg("x", i(2))])];
    assert!(compile_program(&prog3).is_err());
}

#[test]
fn infinite_recursion_is_stack_overflow_not_crash() {
    let prog = vec![
        Stmt::FnDecl { name: "boom".into(), params: vec![], body: vec![
            Stmt::Return(Some(call(v("boom"), vec![]))),
        ]},
        Stmt::Expr(call(v("boom"), vec![])),
    ];
    let mut vm = Vm::new();
    let f = compile_program(&prog).unwrap();
    assert_eq!(vm.run(f).unwrap_err(), VmError::StackOverflow);
}

#[test]
fn disassembly_and_constant_dedup() {
    let mut chunk = Chunk::new();
    let a = chunk.add_constant(Value::Str("hello".into()));
    let b = chunk.add_constant(Value::Str("hello".into()));
    assert_eq!(a, b);
    assert_eq!(chunk.constants.len(), 1);
    chunk.write(Op::Constant(a));
    chunk.write(Op::Return);
    let text = chunk.disassemble("test");
    assert!(text.contains("test") && text.contains("Constant") && text.contains("hello"), "got:\n{text}");
}

#[test]
fn print_output_and_vm_globals_persist() {
    let prog = vec![
        Stmt::Print(Expr::Str("hi".into())),
        Stmt::Print(bin(BinOp::Add, i(20), i(22))),
        letg("g", i(9)),
    ];
    let mut vm = Vm::new();
    vm.run(compile_program(&prog).unwrap()).unwrap();
    assert_eq!(vm.output(), &["hi".to_string(), "42".to_string()]);
    assert_eq!(vm.get_global("g"), Some(Value::Int(9)));
    let prog2 = expr_prog(v("g"));
    assert_eq!(vm.run(compile_program(&prog2).unwrap()).unwrap(), Value::Int(9));
}

#[test]
fn invalid_chunk_bad_constant_and_empty_chunk() {
    let mut vm = Vm::new();
    let mut chunk = Chunk::new();
    chunk.write(Op::Constant(7));
    assert!(matches!(vm.run_chunk(chunk).unwrap_err(), VmError::InvalidChunk(_)));
    let mut vm2 = Vm::new();
    assert_eq!(vm2.run_chunk(Chunk::new()).unwrap(), Value::Nil);
}

#[test]
fn if_without_else_and_while_zero_iterations() {
    let prog = vec![
        Stmt::If { cond: Expr::Bool(false), then_branch: vec![Stmt::Return(Some(i(1)))], else_branch: vec![] },
        Stmt::While { cond: Expr::Bool(false), body: vec![Stmt::Return(Some(i(2)))] },
        Stmt::Return(Some(i(77))),
    ];
    assert_eq!(run_int(&prog), 77);
}

#[test]
fn falloff_function_returns_nil_and_top_return() {
    let prog = vec![
        Stmt::FnDecl { name: "noop".into(), params: vec![], body: vec![Stmt::Expr(i(5))] },
        Stmt::Return(Some(call(v("noop"), vec![]))),
    ];
    assert_eq!(run(&prog).unwrap(), Value::Nil);
    let prog2 = vec![Stmt::Return(Some(i(3))), Stmt::Expr(i(9))];
    assert_eq!(run_int(&prog2), 3);
}
