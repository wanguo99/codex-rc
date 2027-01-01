use super::*;

fn request(method: &str, extra: Value) -> Request {
    let mut p = json!({"threadId":"root","turnId":"t","itemId":"i"});
    p.as_object_mut()
        .unwrap()
        .extend(extra.as_object().unwrap().clone());
    Request::parse(&json!({"id":42,"method":method,"params":p})).unwrap()
}

fn decide(r: &Request, choice: &str) -> Api<Value> {
    let v = r.view(None, Some("t"));
    r.reply(
        &v,
        v["contextVersion"].as_str().unwrap(),
        Some(choice),
        &Value::Null,
    )
}

#[test]
fn callbacks_require_exact_context_and_explicit_scope() {
    let parent = json!({"type":"commandExecution","command":"run","cwd":"/parent"});
    for kind in ["writeStdin", "humanCommand"] {
        let mut r = request(COMMAND, json!({"command":"run","kind":kind}));
        assert_eq!(
            r.view(Some(&parent), None)["options"],
            json!(["decline", "cancel"])
        );
        r.params["cwd"] = json!("/own");
        assert!(decide(&r, "acceptForSession").is_err());
        r.params["availableDecisions"] = json!(["decline", "acceptAlways", "acceptForSession"]);
        assert_eq!(decide(&r, "acceptForSession").is_ok(), kind == "writeStdin");
        assert!(decide(&r, "accept").is_err());
        assert_eq!(r.view(None, None)["options"][0], "decline");
    }
    for kind in [json!("other"), json!(false), Value::Null] {
        let r = request(COMMAND, json!({"command":"run","cwd":"/a","kind":kind}));
        assert_eq!(r.view(None, None)["contextIssue"], "unsupported");
        assert!(decide(&r, "accept").is_err());
    }
}

#[test]
fn approval_limits_use_characters_and_utf8_bytes() {
    for key in ["cwd", "grantRoot"] {
        let mut r = request(COMMAND, json!({"command":"run","cwd":"/a"}));
        r.params[key] = json!("字".repeat(4096));
        assert!(decide(&r, "accept").is_ok());
        r.params[key] = json!("字".repeat(4097));
        assert_eq!(r.view(None, None)["contextIssue"], "oversize");
        assert!(decide(&r, "accept").is_err());
    }
    let r = request(COMMAND, json!({"command":"字".repeat(90_000),"cwd":"/a"}));
    let v = r.view(None, None);
    assert_eq!(v["contextIssue"], "oversize");
    assert_eq!(v["command"].as_str().unwrap().chars().count(), 6000);
}

#[test]
fn permissions_only_echo_requested_turn_grants() {
    let mut r = request(
        PERMISSION,
        json!({"permissions":{"network":{"enabled":true},"extra":true}}),
    );
    assert_eq!(r.view(None, None)["permissions"]["extra"], true);
    assert_eq!(
        decide(&r, "accept").unwrap(),
        json!({"permissions":{"network":{"enabled":true}},"scope":"turn"})
    );
    assert_eq!(
        decide(&r, "decline").unwrap(),
        json!({"permissions":{},"scope":"turn"})
    );
    assert!(decide(&r, "acceptForSession").is_err());
    r.params["permissions"] = json!({});
    assert_eq!(
        decide(&r, "accept").unwrap(),
        json!({"permissions":{},"scope":"turn"})
    );
    for (key, limit) in [("cwd", 1000), ("reason", 4000)] {
        r.params[key] = json!("界".repeat(limit + 1));
        assert_eq!(r.view(None, None)["contextIncomplete"], true);
        assert!(decide(&r, "accept").is_err());
        r.params[key] = json!("界".repeat(limit));
        assert!(decide(&r, "accept").is_ok());
    }
}

#[test]
fn opaque_question_keys_require_one_exact_answer_each() {
    for id in ["题".repeat(50), "字".repeat(128), " \t ".to_owned()] {
        let r = request(
            QUESTION,
            json!({"isBlocking":false,"questions":[{"id":"q","question":"Pick?","options":[{"label":"A"}]},{"id":id,"question":"Why?"}]}),
        );
        let v = r.view(None, Some("t"));
        assert_eq!(v["blocking"], false);
        let answer = |a: Value| r.reply(&v, v["contextVersion"].as_str().unwrap(), None, &a);
        let text = "字".repeat(8000);
        assert_eq!(
            answer(json!({"q":["A"],(id.clone()):[text]})).unwrap(),
            json!({"answers":{"q":{"answers":["A"]},(id.clone()):{"answers":[text]}}})
        );
        for invalid in [
            json!({"q":["A"]}),
            json!({"q":["A"],"x":["B"]}),
            json!({"q":["B"],(id.clone()):["ok"]}),
            json!({"q":["A"],(id.clone()):["  "]}),
            json!({"q":["A"],(id.clone()):["a","b"]}),
            json!({"q":["A"],(id.clone()):["字".repeat(8001)]}),
        ] {
            assert!(answer(invalid).is_err());
        }
    }
    for bad in ["".to_owned(), "q".to_owned(), "字".repeat(129)] {
        let r = request(
            QUESTION,
            json!({"questions":[{"id":"q","question":"A"},{"id":bad,"question":"B"}]}),
        );
        assert_eq!(r.view(None, None)["contextIncomplete"], true);
    }
}

#[test]
fn projected_tool_limits_and_explicit_scope() {
    let mut r = request(
        MCP,
        json!({"mode":"form","serverName":"demo","message":"Allow?","requestedSchema":{"type":"object","properties":{}},"_meta":{"codex_approval_kind":"mcp_tool_call","tool_name":"run","persist":"always","tool_params":{"detail":"hidden"},"tool_params_display":[{"name":"profile","value":{"a":[1,2]}}]}}),
    );
    let v = r.view(None, Some("t"));
    assert_eq!(v["reason"], "Allow?\nprofile: {\"a\": [1, 2]}");
    assert!(decide(&r, "acceptForSession").is_err());
    assert_eq!(
        decide(&r, "acceptAlways").unwrap(),
        json!({"action":"accept","content":null,"_meta":{"persist":"always"}})
    );
    assert!(
        r.reply(
            &v,
            v["contextVersion"].as_str().unwrap(),
            Some("accept"),
            &json!({})
        )
        .is_err()
    );
    let suffix = v["reason"].as_str().unwrap().chars().count() - 6;
    r.params["message"] = json!("界".repeat(16_000 - suffix));
    assert!(decide(&r, "accept").is_ok());
    r.params["message"] = json!("界".repeat(16_001 - suffix));
    assert!(decide(&r, "accept").is_err());
    r.params["message"] = json!("Allow?");
    r.params["_meta"]["tool_params_display"][0]["display_name"] = json!("  ");
    assert!(decide(&r, "accept").is_err());
}
