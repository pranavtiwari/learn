use minilang::{
    eval_program, parse_program, print_program, tokenize, BinOp, Expr, Program, RuntimeError, Stmt,
    TokenKind, Value,
};

fn toks(src: &str) -> Vec<minilang::Token> {
    tokenize(src).expect("tokenize should succeed")
}
fn kinds(src: &str) -> Vec<TokenKind> {
    toks(src).into_iter().map(|t| t.kind).collect()
}
fn eval(src: &str) -> Value {
    let program = parse_program(src).expect("parse should succeed");
    eval_program(&program).expect("eval should succeed")
}
fn eval_err(src: &str) -> RuntimeError {
    let program = parse_program(src).expect("parse should succeed");
    eval_program(&program).expect_err("eval should fail")
}
fn parse_errs(src: &str) -> Vec<minilang::ParseError> {
    parse_program(src).expect_err("parse should fail")
}

// ------------------------------------------------------------- lexer

#[test]
fn lexer_keywords_vs_idents() {
    assert_eq!(
        kinds("let letter = true;"),
        vec![
            TokenKind::Let,
            TokenKind::Ident("letter".to_string()),
            TokenKind::Assign,
            TokenKind::True,
            TokenKind::Semicolon,
        ]
    );
    assert_eq!(
        kinds("fn return if else while false"),
        vec![
            TokenKind::Fn,
            TokenKind::Return,
            TokenKind::If,
            TokenKind::Else,
            TokenKind::While,
            TokenKind::False,
        ]
    );
}

#[test]
fn lexer_spans_line2_and_cols() {
    let src = "let x = 42;\nlet yy = 7;";
    let tokens = toks(src);
    assert_eq!(tokens[0].span.start, 0);
    assert_eq!(tokens[0].span.line, 1);
    assert_eq!(tokens[0].span.col, 1);
    assert_eq!(tokens[0].span.end, 3);
    // `42` starts after "let x = " (8 bytes), col 9.
    let int_tok = tokens
        .iter()
        .find(|t| t.kind == TokenKind::Int(42))
        .unwrap();
    assert_eq!(int_tok.span.start, 8);
    assert_eq!(int_tok.span.col, 9);
    assert_eq!(int_tok.span.end, 10);
    let yy = tokens
        .iter()
        .find(|t| t.kind == TokenKind::Ident("yy".to_string()))
        .unwrap();
    assert_eq!(yy.span.start, src.find("yy").unwrap());
    assert_eq!(yy.span.end, yy.span.start + 2);
    assert_eq!(yy.span.line, 2);
    assert_eq!(yy.span.col, 5);
}

#[test]
fn lexer_longest_match_operators() {
    assert_eq!(
        kinds("a==b<=c>=d!=e&&f||g;"),
        vec![
            TokenKind::Ident("a".into()),
            TokenKind::EqEq,
            TokenKind::Ident("b".into()),
            TokenKind::LtEq,
            TokenKind::Ident("c".into()),
            TokenKind::GtEq,
            TokenKind::Ident("d".into()),
            TokenKind::NotEq,
            TokenKind::Ident("e".into()),
            TokenKind::AndAnd,
            TokenKind::Ident("f".into()),
            TokenKind::OrOr,
            TokenKind::Ident("g".into()),
            TokenKind::Semicolon,
        ]
    );
    // `=` alone is Assign, `==` is EqEq.
    assert_eq!(
        kinds("a=b==c;"),
        vec![
            TokenKind::Ident("a".into()),
            TokenKind::Assign,
            TokenKind::Ident("b".into()),
            TokenKind::EqEq,
            TokenKind::Ident("c".into()),
            TokenKind::Semicolon,
        ]
    );
    assert_eq!(
        kinds("+-*/%!<>"),
        vec![
            TokenKind::Plus,
            TokenKind::Minus,
            TokenKind::Star,
            TokenKind::Slash,
            TokenKind::Percent,
            TokenKind::Bang,
            TokenKind::Lt,
            TokenKind::Gt,
        ]
    );
}

#[test]
fn lexer_comments_skipped() {
    let src = "// leading comment\n1 + // mid comment\n2;";
    let tokens = toks(src);
    let got: Vec<TokenKind> = tokens.iter().map(|t| t.kind.clone()).collect();
    assert_eq!(
        got,
        vec![
            TokenKind::Int(1),
            TokenKind::Plus,
            TokenKind::Int(2),
            TokenKind::Semicolon,
        ]
    );
    assert_eq!(tokens[2].span.line, 3);
}

#[test]
fn lexer_string_escapes() {
    let tokens = toks(r#""a\nb\t\"c\\""#);
    assert_eq!(tokens.len(), 1);
    assert_eq!(tokens[0].kind, TokenKind::Str("a\nb\t\"c\\".to_string()));
}

#[test]
fn lexer_unterminated_string_at_newline() {
    let errors = tokenize("\"abc\n42").expect_err("should fail");
    assert_eq!(errors.len(), 1);
    assert!(errors[0].message.contains("unterminated"));
    assert_eq!(errors[0].span.start, 0);
    assert_eq!(errors[0].span.line, 1);
    assert_eq!(errors[0].span.col, 1);
}

#[test]
fn lexer_collects_multiple_errors() {
    let errors = tokenize("@ \"oops\n42").expect_err("should fail");
    assert!(errors.len() >= 2, "expected >=2 errors, got {:?}", errors);
    assert_eq!(errors[0].span.start, 0);
    assert!(errors[0].message.contains('@'));
    assert!(errors.iter().any(|e| e.message.contains("unterminated")));
    let unterminated = errors
        .iter()
        .find(|e| e.message.contains("unterminated"))
        .unwrap();
    assert_eq!(unterminated.span.start, 2);
}

#[test]
fn lexer_int_overflow_is_error() {
    let errors = tokenize("99999999999999999999999999;").expect_err("should fail");
    assert_eq!(errors.len(), 1);
    assert!(
        errors[0].message.contains("overflow"),
        "{}",
        errors[0].message
    );
    assert_eq!(errors[0].span.start, 0);
}

#[test]
fn lexer_empty_source() {
    assert!(toks("").is_empty());
    assert!(toks("  \n // only a comment\n").is_empty());
}

// ------------------------------------------------------------- parser: shape & precedence

#[test]
fn ast_shape_precedence() {
    let program = parse_program("1 + 2 * 3;").unwrap();
    let expected = Program {
        statements: vec![Stmt::Expr(Expr::Binary {
            op: BinOp::Add,
            left: Box::new(Expr::Int(1)),
            right: Box::new(Expr::Binary {
                op: BinOp::Mul,
                left: Box::new(Expr::Int(2)),
                right: Box::new(Expr::Int(3)),
            }),
        })],
    };
    assert_eq!(program, expected);
}

#[test]
fn precedence_eval() {
    assert_eq!(eval("1 + 2 * 3;"), Value::Int(7));
    assert_eq!(eval("(1 + 2) * 3;"), Value::Int(9));
    assert_eq!(eval("10 - 3 - 2;"), Value::Int(5)); // left-associative
    assert_eq!(eval("2 * 3 % 4;"), Value::Int(2));
    assert_eq!(eval("1 + 2 == 3 && 2 < 3;"), Value::Bool(true));
    assert_eq!(eval("-5;"), Value::Int(-5));
    assert_eq!(eval("- -3;"), Value::Int(3));
    assert_eq!(eval("!true;"), Value::Bool(false));
    assert_eq!(eval("!false == true;"), Value::Bool(true));
}

#[test]
fn assignment_is_lowest_and_right_associative() {
    assert_eq!(eval("let a; let b; a = b = 7; a + b;"), Value::Int(14));
    // Assignment inside a larger expression binds loosest.
    assert_eq!(eval("let a; let b = (a = 3) + 1; b;"), Value::Int(4));
}

#[test]
fn comparison_chain_parses_left_associatively() {
    let program = parse_program("1 < 2 < 3;").expect("chain should parse");
    assert_eq!(print_program(&program), "((1 < 2) < 3);");
}

// ------------------------------------------------------------- evaluator: programs

#[test]
fn let_no_init_is_nil_and_assign_existing() {
    assert_eq!(eval("let x; x;"), Value::Nil);
    assert_eq!(eval("let x = 1; x = x + 41; x;"), Value::Int(42));
}

#[test]
fn while_sum_1_to_10() {
    let src = "let i = 1; let s = 0; while (i <= 10) { s = s + i; i = i + 1; } s;";
    assert_eq!(eval(src), Value::Int(55));
}

#[test]
fn if_else_branches() {
    assert_eq!(
        eval("let x = 0; if (1 < 2) { x = 5; } else { x = 9; } x;"),
        Value::Int(5)
    );
    assert_eq!(
        eval("let x = 0; if (1 > 2) { x = 5; } else { x = 9; } x;"),
        Value::Int(9)
    );
    assert_eq!(eval("let x = 7; if (false) { x = 9; } x;"), Value::Int(7));
}

#[test]
fn block_scoping() {
    // Inner `let` shadows; outer assignment from a block hits the outer var.
    assert_eq!(eval("let x = 1; { let x = 2; } x;"), Value::Int(1));
    assert_eq!(eval("let x = 1; { x = 2; } x;"), Value::Int(2));
}

#[test]
fn fib_recursion() {
    let src = "fn fib(n) { if (n < 2) { return n; } return fib(n - 1) + fib(n - 2); } fib(10);";
    assert_eq!(eval(src), Value::Int(55));
}

#[test]
fn factorial_recursion() {
    let src = "fn fact(n) { if (n <= 1) { return 1; } return n * fact(n - 1); } fact(6);";
    assert_eq!(eval(src), Value::Int(720));
}

#[test]
fn functions_see_globals_but_capture_no_locals() {
    assert_eq!(
        eval("let g = 10; fn f() { return g; } f();"),
        Value::Int(10)
    );
    // A caller block's local `x = 99` is NOT captured by f: it sees the global.
    let src = "let x = 1; fn f() { return x; } { let x = 99; } f();";
    assert_eq!(eval(src), Value::Int(1));
    // Params are locals.
    assert_eq!(
        eval("fn add(a, b) { return a + b; } add(3, 4);"),
        Value::Int(7)
    );
}

#[test]
fn return_early_and_falloff() {
    assert_eq!(eval("fn f() { return 1; return 2; } f();"), Value::Int(1));
    assert_eq!(eval("fn f() { 42; } f();"), Value::Nil);
    assert_eq!(eval("fn f() { return; } f();"), Value::Nil);
}

#[test]
fn top_level_return_stops_program() {
    assert_eq!(eval("1; return 42; 2;"), Value::Int(42));
}

#[test]
fn empty_program_is_nil() {
    assert_eq!(eval(""), Value::Nil);
}

#[test]
fn string_concat_and_equality() {
    assert_eq!(eval("\"foo\" + \"bar\";"), Value::Str("foobar".to_string()));
    assert_eq!(eval("\"a\" == \"a\";"), Value::Bool(true));
    assert_eq!(eval("\"a\" != \"b\";"), Value::Bool(true));
}

#[test]
fn mixed_type_equality_is_false_not_error() {
    assert_eq!(eval("1 == true;"), Value::Bool(false));
    assert_eq!(eval("1 != true;"), Value::Bool(true));
}

#[test]
fn short_circuit_avoids_division_by_zero() {
    assert_eq!(eval("false && (1 / 0 == 0);"), Value::Bool(false));
    assert_eq!(eval("true || (1 / 0 == 0);"), Value::Bool(true));
}

#[test]
fn int_overflow_wraps() {
    assert_eq!(eval("9223372036854775807 + 1;"), Value::Int(i64::MIN));
}

// ------------------------------------------------------------- evaluator: errors

#[test]
fn runtime_division_by_zero() {
    assert_eq!(eval_err("1 / 0;"), RuntimeError::DivisionByZero);
    assert_eq!(eval_err("1 % 0;"), RuntimeError::DivisionByZero);
}

#[test]
fn runtime_undefined_variable() {
    assert_eq!(
        eval_err("nope;"),
        RuntimeError::UndefinedVariable("nope".to_string())
    );
    assert_eq!(
        eval_err("nope = 1;"),
        RuntimeError::UndefinedVariable("nope".to_string())
    );
}

#[test]
fn runtime_type_errors() {
    assert!(matches!(eval_err("\"a\" + 1;"), RuntimeError::TypeError(_)));
    assert!(matches!(eval_err("-true;"), RuntimeError::TypeError(_)));
    assert!(matches!(eval_err("!1;"), RuntimeError::TypeError(_)));
    assert!(matches!(
        eval_err("if (1) { 1; }"),
        RuntimeError::TypeError(_)
    ));
    assert!(matches!(
        eval_err("let x = 1; x();"),
        RuntimeError::TypeError(_)
    ));
    assert!(matches!(
        eval_err("fn f(a, b) { return a; } f(1);"),
        RuntimeError::TypeError(_)
    ));
    assert!(matches!(
        eval_err("\"a\" < \"b\";"),
        RuntimeError::TypeError(_)
    ));
}

// ------------------------------------------------------------- parse errors & recovery

#[test]
fn missing_semicolon_is_error_at_offending_token() {
    let errors = parse_errs("let x = 1\nx;");
    assert!(!errors.is_empty());
    assert!(errors.iter().any(|e| e.message.contains(';')));
    // The offending token is `x` on line 2.
    assert!(errors.iter().any(|e| e.span.line == 2 && e.span.col == 1));
}

#[test]
fn missing_rparen_is_error() {
    let errors = parse_errs("let x = (1 + 2;\nlet y = 3;");
    assert!(errors.iter().any(|e| e.message.contains(')')));
}

#[test]
fn fn_missing_body_is_error() {
    let errors = parse_errs("fn f() 1;");
    assert!(errors.iter().any(|e| e.message.contains('{')));
}

#[test]
fn multiple_parse_errors_recovered() {
    let errors = parse_errs("let = 1;\nlet = 2;\nlet z = 3;");
    assert!(errors.len() >= 2, "expected >=2 errors, got {:?}", errors);
}

#[test]
fn invalid_assignment_target_is_parse_error() {
    let errors = parse_errs("1 = 2;");
    assert!(errors.iter().any(|e| e.message.contains("assignment")));
}

#[test]
fn lex_errors_become_parse_errors() {
    let errors = parse_errs("let x = @;");
    assert!(!errors.is_empty());
    assert!(errors.iter().any(|e| e.message.contains('@')));
    // Display format is `line:col: message`.
    let rendered = errors[0].to_string();
    assert!(rendered.contains(&format!("{}:{}:", errors[0].span.line, errors[0].span.col)));
}

// ------------------------------------------------------------- printing & roundtrip

#[test]
fn print_specific_canonical_string() {
    let program = parse_program("let x = 1 + 2 * 3;\nx + 1;").unwrap();
    assert_eq!(print_program(&program), "let x = (1 + (2 * 3));\n(x + 1);");
}

#[test]
fn print_roundtrip_eval_equal_and_idempotent() {
    let src = "fn fib(n) { if (n < 2) { return n; } return fib(n - 1) + fib(n - 2); }\n\
               let s = \"a\\n\" + \"b\";\n\
               let i = 0; let total = 0;\n\
               while (i < 5) { total = total + fib(i); i = i + 1; }\n\
               if (total == 7) { total = total + 100; } else { total = 0; }\n\
               total;";
    let p1 = parse_program(src).unwrap();
    let expected = eval_program(&p1).unwrap();
    assert_eq!(expected, Value::Int(107));
    let printed1 = print_program(&p1);
    let p2 = parse_program(&printed1).unwrap();
    assert_eq!(eval_program(&p2).unwrap(), expected);
    let printed2 = print_program(&p2);
    assert_eq!(printed1, printed2, "printing must be idempotent");
}

#[test]
fn print_string_escapes_roundtrip() {
    let src = r#""a\"b\nc\\";"#;
    let program = parse_program(src).unwrap();
    assert_eq!(
        eval_program(&program).unwrap(),
        Value::Str("a\"b\nc\\".to_string())
    );
    let printed = print_program(&program);
    let reparsed = parse_program(&printed).unwrap();
    assert_eq!(
        eval_program(&reparsed).unwrap(),
        Value::Str("a\"b\nc\\".to_string())
    );
    assert_eq!(print_program(&reparsed), printed);
}

#[test]
fn print_empty_program() {
    assert_eq!(print_program(&Program { statements: vec![] }), "");
}
