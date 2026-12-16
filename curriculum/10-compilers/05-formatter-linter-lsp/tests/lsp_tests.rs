use std::io::Cursor;

use devtool::{decode_lsp_message, encode_lsp_message, parse_json, JsonValue, LspServer, ProtocolError};

fn frame_msgs(msgs: &[&str]) -> Vec<u8> {
    let mut buf = Vec::new();
    for m in msgs {
        buf.extend_from_slice(&encode_lsp_message(m));
    }
    buf
}

fn read_all_framed(bytes: &[u8]) -> Vec<JsonValue> {
    let mut cursor = Cursor::new(bytes);
    let mut out = Vec::new();
    while let Some(body) = decode_lsp_message(&mut cursor).expect("decode framed response") {
        out.push(parse_json(&body).expect("valid response JSON"));
    }
    out
}

#[test]
fn json_parser_and_serializer_roundtrip_and_errors() {
    let raw = r#" { "b": [1, -2.5, true, false, null], "emoji": "\uD83D\uDE00", "a": "hi\n\"x\"" } "#;
    let val = parse_json(raw).unwrap();
    assert_eq!(val.get("emoji").unwrap().as_str(), Some("😀"));
    assert_eq!(val.get("a").unwrap().as_str(), Some("hi\n\"x\""));
    assert_eq!(val.get("b").unwrap().as_array().unwrap()[0].as_i64(), Some(1));

    // Deterministic sorted keys on output
    let serialized = val.to_json();
    assert_eq!(
        serialized,
        r#"{"a":"hi\n\"x\"","b":[1,-2.5,true,false,null],"emoji":"😀"}"#
    );
    assert_eq!(parse_json(&serialized).unwrap(), val);

    // Rejects malformed JSON cleanly
    assert!(parse_json(r#"{"a": 1,}"#).is_err());
    assert!(parse_json(r#"[1, 2] extra"#).is_err());
    assert!(parse_json("\"raw\nnewline\"").is_err());
    assert!(parse_json(r#"{"a": "\uD800"}"#).is_err());
}

#[test]
fn stdio_framing_handles_headers_utf8_and_errors() {
    let payload = r#"{"msg":"héllo 😀"}"#;
    let framed = encode_lsp_message(payload);
    let expected_len = payload.len(); // UTF-8 byte length, not char count!
    let header_prefix = format!("Content-Length: {expected_len}\r\n\r\n");
    assert!(framed.starts_with(header_prefix.as_bytes()));

    let mut cur = Cursor::new(framed);
    assert_eq!(decode_lsp_message(&mut cur).unwrap().as_deref(), Some(payload));
    assert_eq!(decode_lsp_message(&mut cur).unwrap(), None);

    // Case-insensitive Content-Length + extra Content-Type header
    let alt = b"Content-Type: application/vscode-jsonrpc; charset=utf-8\r\ncontent-length: 2\r\n\r\n{}";
    let mut alt_cur = Cursor::new(&alt[..]);
    assert_eq!(decode_lsp_message(&mut alt_cur).unwrap().as_deref(), Some("{}"));

    // Missing Content-Length
    let mut no_len = Cursor::new(b"Content-Type: text/plain\r\n\r\n{}");
    assert!(matches!(
        decode_lsp_message(&mut no_len),
        Err(ProtocolError::MissingContentLength)
    ));

    // Truncated body
    let mut trunc = Cursor::new(b"Content-Length: 10\r\n\r\n{}");
    assert!(matches!(decode_lsp_message(&mut trunc), Err(ProtocolError::Io(_))));
}

#[test]
fn lsp_end_to_end_session_diagnostics_incremental_edit_hover_and_definition() {
    let uri = "file:///workspace/main.ml";
    let initial_src = concat!(
        "fn add(a: Int, b: Int) -> Int {\n", // line 0
        "  let sum = a + b;\n",               // line 1
        "  return sum;\n",                    // line 2
        "}\n",                                // line 3
        "let unused = 5;\n",                  // line 4
        "let out = add(1, 2);\n",             // line 5
    );

    let init_req = r#"{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"processId":null,"rootUri":null,"capabilities":{}}}"#;
    let initialized_notif = r#"{"jsonrpc":"2.0","method":"initialized","params":{}}"#;
    let did_open = format!(
        r#"{{"jsonrpc":"2.0","method":"textDocument/didOpen","params":{{"textDocument":{{"uri":"{uri}","languageId":"minilang","version":1,"text":{}}}}}}}"#,
        JsonValue::String(initial_src.to_string()).to_json()
    );
    // Incremental didChange 1: introduce syntax error by replacing `5;` with `;` on line 4
    let did_change_bad = format!(
        r#"{{"jsonrpc":"2.0","method":"textDocument/didChange","params":{{"textDocument":{{"uri":"{uri}","version":2}},"contentChanges":[{{"range":{{"start":{{"line":4,"character":13}},"end":{{"line":4,"character":15}}}},"text":";"}}]}}}}"#
    );
    // Incremental didChange 2: fix line 4 to `let used = 5;` AND change line 5 `2` -> `used` in two sequential changes
    let did_change_fix = format!(
        r#"{{"jsonrpc":"2.0","method":"textDocument/didChange","params":{{"textDocument":{{"uri":"{uri}","version":3}},"contentChanges":[{{"range":{{"start":{{"line":4,"character":4}},"end":{{"line":4,"character":14}}}},"text":"used = 5;"}},{{"range":{{"start":{{"line":5,"character":17}},"end":{{"line":5,"character":18}}}},"text":"used"}}]}}}}"#
    );
    // Hover on `sum` in `return sum;` (line 2, char 10)
    let hover_sum = format!(
        r#"{{"jsonrpc":"2.0","id":2,"method":"textDocument/hover","params":{{"textDocument":{{"uri":"{uri}"}},"position":{{"line":2,"character":10}}}}}}"#
    );
    // Hover on `add` in `add(1, used)` (line 5, char 11)
    let hover_add = format!(
        r#"{{"jsonrpc":"2.0","id":3,"method":"textDocument/hover","params":{{"textDocument":{{"uri":"{uri}"}},"position":{{"line":5,"character":11}}}}}}"#
    );
    // Goto definition on `sum` in `return sum;` (line 2, char 10) -> line 1, chars 6..9
    let def_sum = format!(
        r#"{{"jsonrpc":"2.0","id":4,"method":"textDocument/definition","params":{{"textDocument":{{"uri":"{uri}"}},"position":{{"line":2,"character":10}}}}}}"#
    );
    // Goto definition on `add` in `add(1, used)` (line 5, char 11) -> line 0, chars 3..6
    let def_add = format!(
        r#"{{"jsonrpc":"2.0","id":5,"method":"textDocument/definition","params":{{"textDocument":{{"uri":"{uri}"}},"position":{{"line":5,"character":11}}}}}}"#
    );
    // Goto definition on `used` in `add(1, used)` (line 5, char 18) -> line 4, chars 4..8
    let def_used = format!(
        r#"{{"jsonrpc":"2.0","id":6,"method":"textDocument/definition","params":{{"textDocument":{{"uri":"{uri}"}},"position":{{"line":5,"character":18}}}}}}"#
    );
    let did_close = format!(
        r#"{{"jsonrpc":"2.0","method":"textDocument/didClose","params":{{"textDocument":{{"uri":"{uri}"}}}}}}"#
    );
    let shutdown_req = r#"{"jsonrpc":"2.0","id":7,"method":"shutdown"}"#;
    let exit_notif = r#"{"jsonrpc":"2.0","method":"exit"}"#;

    let input = frame_msgs(&[
        init_req,
        initialized_notif,
        &did_open,
        &did_change_bad,
        &did_change_fix,
        &hover_sum,
        &hover_add,
        &def_sum,
        &def_add,
        &def_used,
        &did_close,
        shutdown_req,
        exit_notif,
    ]);

    let mut server = LspServer::new();
    let mut reader = Cursor::new(input);
    let mut output = Vec::new();
    server.run_stdio(&mut reader, &mut output).unwrap();
    assert!(server.is_shutdown());
    assert!(server.should_exit());
    assert!(server.open_documents().is_empty());

    let msgs = read_all_framed(&output);
    // Expected outbound messages:
    // 0: initialize result (id 1)
    // 1: publishDiagnostics after didOpen (unused-let on `unused` + `out`)
    // 2: publishDiagnostics after didChange_bad (syntax-error)
    // 3: publishDiagnostics after didChange_fix (unused-let on `out` only)
    // 4: hover sum (id 2)
    // 5: hover add (id 3)
    // 6: def sum (id 4)
    // 7: def add (id 5)
    // 8: def used (id 6)
    // 9: publishDiagnostics after didClose (empty)
    // 10: shutdown result (id 7)
    assert_eq!(msgs.len(), 11, "messages: {msgs:#?}");

    // 0: initialize capabilities
    assert_eq!(msgs[0].get("id").unwrap().as_i64(), Some(1));
    let caps = msgs[0].get("result").unwrap().get("capabilities").unwrap();
    assert_eq!(caps.get("textDocumentSync").unwrap().as_i64(), Some(2));
    assert_eq!(caps.get("hoverProvider").unwrap().as_bool(), Some(true));
    assert_eq!(caps.get("definitionProvider").unwrap().as_bool(), Some(true));

    // 1: didOpen diagnostics
    assert_eq!(msgs[1].get("method").unwrap().as_str(), Some("textDocument/publishDiagnostics"));
    let open_diags = msgs[1].get("params").unwrap().get("diagnostics").unwrap().as_array().unwrap();
    assert!(open_diags.iter().any(|d| d.get("code").unwrap().as_str() == Some("unused-let")));

    // 2: didChange_bad diagnostics
    let bad_diags = msgs[2].get("params").unwrap().get("diagnostics").unwrap().as_array().unwrap();
    assert!(bad_diags.iter().any(|d| {
        d.get("code").unwrap().as_str() == Some("syntax-error")
            && d.get("severity").unwrap().as_i64() == Some(1)
    }));

    // 3: didChange_fix diagnostics (syntax error cleared, `used` is now used!)
    let fix_diags = msgs[3].get("params").unwrap().get("diagnostics").unwrap().as_array().unwrap();
    assert!(!fix_diags.iter().any(|d| d.get("code").unwrap().as_str() == Some("syntax-error")));
    assert_eq!(fix_diags.len(), 1); // only `out` is unused

    // 4: hover sum -> inferred Int!
    let hover_sum_val = msgs[4].get("result").unwrap().get("contents").unwrap().get("value").unwrap().as_str().unwrap();
    assert!(hover_sum_val.contains("let sum: Int"), "got {hover_sum_val}");

    // 5: hover add -> full signature!
    let hover_add_val = msgs[5].get("result").unwrap().get("contents").unwrap().get("value").unwrap().as_str().unwrap();
    assert!(hover_add_val.contains("fn add(a: Int, b: Int) -> Int"), "got {hover_add_val}");

    // 6: def sum -> line 1, chars 6..9
    let sum_range = msgs[6].get("result").unwrap().get("range").unwrap();
    assert_eq!(sum_range.get("start").unwrap().get("line").unwrap().as_i64(), Some(1));
    assert_eq!(sum_range.get("start").unwrap().get("character").unwrap().as_i64(), Some(6));
    assert_eq!(sum_range.get("end").unwrap().get("character").unwrap().as_i64(), Some(9));

    // 7: def add -> line 0, chars 3..6
    let add_range = msgs[7].get("result").unwrap().get("range").unwrap();
    assert_eq!(add_range.get("start").unwrap().get("line").unwrap().as_i64(), Some(0));
    assert_eq!(add_range.get("start").unwrap().get("character").unwrap().as_i64(), Some(3));
    assert_eq!(add_range.get("end").unwrap().get("character").unwrap().as_i64(), Some(6));

    // 8: def used -> line 4, chars 4..8
    let used_range = msgs[8].get("result").unwrap().get("range").unwrap();
    assert_eq!(used_range.get("start").unwrap().get("line").unwrap().as_i64(), Some(4));
    assert_eq!(used_range.get("start").unwrap().get("character").unwrap().as_i64(), Some(4));
    assert_eq!(used_range.get("end").unwrap().get("character").unwrap().as_i64(), Some(8));

    // 9: didClose clears diagnostics
    let close_diags = msgs[9].get("params").unwrap().get("diagnostics").unwrap().as_array().unwrap();
    assert!(close_diags.is_empty());

    // 10: shutdown result
    assert_eq!(msgs[10].get("id").unwrap().as_i64(), Some(7));
    assert_eq!(msgs[10].get("result").unwrap(), &JsonValue::Null);
}

#[test]
fn lsp_handles_forward_calls_shadowing_utf16_offsets_and_jsonrpc_errors() {
    let mut server = LspServer::new();
    let uri = "file:///test.ml";
    let src = "// 😀 emoji\nlet x = helper(1);\nfn helper(n: Int) -> Int {\n  let x = n + 1;\n  return x;\n}\n";

    let open = format!(
        r#"{{"jsonrpc":"2.0","method":"textDocument/didOpen","params":{{"textDocument":{{"uri":"{uri}","version":1,"text":{}}}}}}}"#,
        JsonValue::String(src.to_string()).to_json()
    );
    server.handle_raw(&open);

    // Forward call `helper` at line 1, col 10 -> jumps to `fn helper` at line 2, chars 3..9
    let def_helper = server.handle_raw(&format!(
        r#"{{"jsonrpc":"2.0","id":10,"method":"textDocument/definition","params":{{"textDocument":{{"uri":"{uri}"}},"position":{{"line":1,"character":10}}}}}}"#
    ));
    let helper_range = def_helper[0].get("result").unwrap().get("range").unwrap();
    assert_eq!(helper_range.get("start").unwrap().get("line").unwrap().as_i64(), Some(2));
    assert_eq!(helper_range.get("start").unwrap().get("character").unwrap().as_i64(), Some(3));

    // Shadowed `x` inside `helper` at line 4, col 9 -> resolves to inner `let x` on line 3 (not outer line 1!)
    let def_inner_x = server.handle_raw(&format!(
        r#"{{"jsonrpc":"2.0","id":11,"method":"textDocument/definition","params":{{"textDocument":{{"uri":"{uri}"}},"position":{{"line":4,"character":9}}}}}}"#
    ));
    let inner_x_range = def_inner_x[0].get("result").unwrap().get("range").unwrap();
    assert_eq!(inner_x_range.get("start").unwrap().get("line").unwrap().as_i64(), Some(3));

    // Hover on whitespace returns null
    let hover_ws = server.handle_raw(&format!(
        r#"{{"jsonrpc":"2.0","id":12,"method":"textDocument/hover","params":{{"textDocument":{{"uri":"{uri}"}},"position":{{"line":0,"character":2}}}}}}"#
    ));
    assert_eq!(hover_ws[0].get("result").unwrap(), &JsonValue::Null);

    // Unknown method returns -32601
    let unknown = server.handle_raw(r#"{"jsonrpc":"2.0","id":13,"method":"textDocument/unknown"}"#);
    assert_eq!(unknown[0].get("error").unwrap().get("code").unwrap().as_i64(), Some(-32601));

    // Invalid JSON returns -32700
    let bad_json = server.handle_raw("{not json");
    assert_eq!(bad_json[0].get("error").unwrap().get("code").unwrap().as_i64(), Some(-32700));
}
