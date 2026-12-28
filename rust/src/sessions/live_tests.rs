use super::{Thread, notice};
use serde_json::{Value, json};

fn meta() -> Value {
    json!({"id":"thread","cwd":"/demo","createdAt":12,"source":"cli","status":{"type":"idle"}})
}

fn attached() -> Thread {
    let mut t = Thread::new(&meta());
    t.attached = true;
    t
}

#[test]
fn only_confirmed_empty_creation_has_a_clock() {
    let mut t = attached();
    assert!(t.summary()["initialCreatedAt"].is_null());
    let before = crate::store::now();
    t.confirm_creation();
    let stamp = t.summary()["initialCreatedAt"].as_f64().unwrap();
    assert!((before..=crate::store::now()).contains(&stamp));
    t.update(&meta());
    t.confirm_creation();
    assert_eq!(t.summary()["initialCreatedAt"], stamp);
    t.apply(
        "turn/started",
        &json!({"turn":{"id":"turn","status":"inProgress","items":[]}}),
    );
    t.confirm_creation();
    assert!(t.summary()["initialCreatedAt"].is_null());
    let mut direct = attached();
    direct.confirm_creation();
    direct.apply(
        "item/started",
        &json!({"turnId":"turn","startedAtMs":1234,
        "item":{"type":"userMessage","id":"q","content":[{"type":"text","text":"fixture"}]}}),
    );
    assert!(direct.summary()["initialCreatedAt"].is_null());
    assert_eq!(direct.last_input(), Some(1.234));
}

#[test]
fn turns_retain_safe_items_and_ignore_late_stream_replays() {
    let mut t = attached();
    assert!(t.apply(
        "turn/started",
        &json!({"turn":{"id":"a","status":"inProgress","startedAt":1,
        "items":[{"id":"u","type":"userMessage","content":[{"type":"text","text":"ask"}]},
                 {"id":"cmd","type":"commandExecution","command":"fixture","env":"private"}]}})
    ));
    let delta = json!({"threadId":"thread","turnId":"a","itemId":"cmd","delta":"out"});
    assert!(t.apply("item/commandExecution/outputDelta", &delta));
    assert!(!t.apply("item/agentMessage/delta", &delta));
    let plan = json!({"threadId":"thread","turnId":"a","itemId":"plan","delta":"outline"});
    assert!(t.apply("item/plan/delta", &plan));
    t.apply(
        "model/rerouted",
        &json!({"turnId":"a","toModel":"live-model"}),
    );
    assert_eq!(t.summary()["actualModel"], "live-model");
    t.apply(
        "turn/completed",
        &json!({"turn":{"id":"a","status":"completed","durationMs":500,
       "items":[{"id":"final","type":"agentMessage","text":"answer"}]}}),
    );
    assert!(t.summary()["actualModel"].is_null());
    t.apply(
        "item/started",
        &json!({"turnId":"a","item":{"type":"agentMessage","id":"final","text":""}}),
    );
    assert!(!t.apply("item/plan/delta", &plan));
    let row = t.recent_turns().next_back().unwrap();
    assert_eq!(row["actualModel"], "live-model");
    assert_eq!(row["items"][1]["output"], "out");
    assert_eq!(row["items"][2]["type"], "plan");
    assert_eq!(row["items"][2]["status"], "completed");
    assert_eq!(row["items"][3]["text"], "answer");
    assert_eq!(row["durationMs"], 500);
    assert!(!row.to_string().contains("private"));
    assert_eq!(t.summary()["lastMessage"]["preview"], "answer");
    assert_eq!(t.activity_count("a"), Some((1, false)));
}

#[test]
fn retry_display_follows_native_lifecycle_and_never_grants_input() {
    let mut t = Thread::new(&meta());
    let head = json!({"id":"a","status":"inProgress"});
    t.finish_attachment(&meta(), Ok(Some(head.into()))).unwrap();
    t.update(&meta());
    assert!(t.active.is_none());
    assert_eq!(t.projected_active(), Some("a"));
    let error = json!({"turnId":"a","willRetry":true,"error":{"message":"Reconnecting… 2/50 private","additionalDetails":"private"}});
    let before = (t.version, t.can_input());
    assert!(t.apply("error", &error));
    assert_eq!(t.retry_progress(), Some("2/50"));
    assert!(!t.apply("error", &error));
    assert!(!t.apply("error", &json!({"turnId":"other","willRetry":false})));
    assert_eq!((t.version, t.can_input()), before);
    assert!(t.apply("item/reasoning/summaryPartAdded", &json!({"turnId":"a"})));
    assert_eq!(t.retry_progress(), None);
    assert!(t.apply("error", &json!({"turnId":"a","willRetry":true})));
    assert_eq!(t.retry_progress(), Some(""));
    assert!(t.apply("error", &json!({"turnId":"a","willRetry":false})));
    assert_eq!(t.retry_progress(), None);
    t.apply(
        "turn/completed",
        &json!({"turn":{"id":"a","status":"failed"}}),
    );
    assert!(!t.apply("error", &error));
    assert!(t.projected_active().is_none());
    assert!(!t.live_turns()[0].to_string().contains("private"));
}

#[test]
fn safe_native_quota_guidance_is_live_only() {
    let mut t = attached();
    let advice = "Try later or see https://help.openai.com/example";
    t.seed(&json!({"id":"failed","status":"failed","error":{
        "message":format!("{advice}?token=private\nX-Trace: private\nprivate"),
        "additionalDetails":"private","codexErrorInfo":"usageLimitExceeded"}}))
        .unwrap();
    let failed = &t.live_turns()[0];
    assert_eq!(failed["failureMessage"], advice);
    assert!(failed.get("error").is_none());
    for bad in ["private", "usageLimitExceeded", "additionalDetails"] {
        assert!(!failed.to_string().contains(bad));
    }
    assert!(!t.summary().to_string().contains(advice));
    assert!(t.quota_retry_turn().is_none());
    for (msg, safe) in [
        ("plain failure", "plain failure"),
        (
            "Service unavailable: <html>private</html>",
            "Service unavailable",
        ),
        (
            "first\r\nnext\r\nAuthorization: Bearer private",
            "first\nnext",
        ),
        (
            "Retry https://private.invalid/path and continue.",
            "Retry （地址已隐藏） and continue.",
        ),
        ("Authorization: Bearer private", "本轮执行失败。"),
        ("response {private}", "response"),
        ("/private/path", "本轮执行失败。"),
    ] {
        assert_eq!(notice::failure(&json!({"error":{"message":msg}})), safe);
    }
}

#[test]
fn verified_settings_rotate_and_cannot_revive_after_external_change() {
    let mut t = attached();
    let mut settings = json!({"model":"a","reasoningEffort":"low","collaborationMode":{"mode":"default",
        "settings":{"model":"a","reasoning_effort":"low","developer_instructions":null}}});
    t.observe_settings(&settings, true);
    let revision = t.live_collaboration()["revision"].clone();
    assert_eq!(revision.as_str().unwrap().len(), 32);
    t.apply(
        "turn/started",
        &json!({"turn":{"id":"a","status":"inProgress"}}),
    );
    assert_ne!(t.live_collaboration()["revision"], revision);
    let mut changed = meta();
    for model in ["b", "a"] {
        changed["model"] = json!(model);
        t.update(&changed);
        assert!(t.live_collaboration()["revision"].is_null());
        assert_eq!(t.live_collaboration()["mode"], "default");
    }
    settings["collaborationMode"]["mode"] = json!("plan");
    settings["collaborationMode"]["settings"]["developer_instructions"] = json!("private");
    t.observe_settings(&settings, true);
    assert_eq!(
        t.live_collaboration(),
        json!({"mode":"plan","revision":null})
    );
    assert!(!t.summary().to_string().contains("private"));
    settings["collaborationMode"]["settings"]["developer_instructions"] = Value::Null;
    settings["collaborationMode"]["settings"]["unrecognized"] = json!(true);
    t.observe_settings(&settings, true);
    assert!(t.live_collaboration()["revision"].is_null());
    t.attached = false;
    assert!(t.live_collaboration()["mode"].is_null());
}
