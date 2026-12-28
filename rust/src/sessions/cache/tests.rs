use super::*;
use crate::sessions::{Snapshot, content_version};

fn thread() -> Thread {
    Thread::new(&json!({"id":"thread","status":{"type":"idle"}}))
}

// Reference serialization uses a complete dictionary rather than the
// incremental estimator, including the empty dictionary and empty arrays.
fn exact(t: &Thread) -> usize {
    let cache = &t.turns;
    let all: BTreeMap<_, _> = cache
        .iter()
        .map(|turn| (turn["id"].as_str().unwrap(), turn))
        .collect();
    assert_eq!(all.len(), cache.entries.len());
    assert_eq!(all.len(), cache.order.len());
    let bytes = serde_json::to_vec(&all).unwrap().len();
    assert_eq!(cache.usage().1, bytes);
    assert!(bytes <= BYTES);
    let mut count = 0;
    for (id, turn) in all {
        let entry = &cache.entries[id];
        let singleton = BTreeMap::from([(id, turn)]);
        assert_eq!(
            entry.size + 2,
            serde_json::to_vec(&singleton).unwrap().len()
        );
        assert!(entry.items().len() <= PER_TURN);
        count += entry.items().len();
    }
    assert_eq!(cache.count, count);
    assert!(count <= ITEMS);
    bytes
}

#[test]
fn escaped_empty_turns_match_the_exact_last_byte_including_all_separators() {
    let mut t = thread();
    assert_eq!(exact(&t), 2);
    for key in ["a\\\"b", "汉字", "🙂"] {
        t.seed(&json!({"id":key,"status":"completed","startedAt":123,"items":[]}))
            .unwrap();
        exact(&t);
    }
    let size = exact(&t);
    t.turns.prune("🙂", [None, None], &t.pending, size);
    assert_eq!(t.turns.order.len(), 3);
    t.turns.prune("🙂", [None, None], &t.pending, size - 1);
    assert_eq!(t.turns.order, ["汉字", "🙂"]);
    exact(&t);
    t.turns.remove(1);
    exact(&t);
    t.turns.remove(0);
    assert_eq!(exact(&t), 2);
}

#[test]
fn forty_five_short_turns_stay_available_without_moving_an_old_edit_to_the_tail() {
    let mut t = thread();
    for i in 0..45 {
        assert!(t.apply(
            "turn/completed",
            &json!({"turn":{"id":format!("短轮-\"{i}"),"status":"completed",
        "items":[{"id":"answer","type":"agentMessage","text":"短回复"}]}})
        ));
    }
    assert_eq!(t.recent_turns().count(), 45);
    assert_eq!(t.live_turns()[0]["id"], "短轮-\"43");
    assert_eq!(
        t.cached_turn("短轮-\"0").unwrap()["items"][0]["text"],
        "短回复"
    );
    assert!(t.apply(
        "model/rerouted",
        &json!({"turnId":"短轮-\"0","toModel":"fixture"})
    ));
    assert_eq!(t.last_turn(), Some("短轮-\"44"));
    assert_eq!(t.cached_turn("短轮-\"0").unwrap()["actualModel"], "fixture");
    exact(&t);
}

#[test]
fn delta_encodes_only_its_own_item_and_keeps_the_uncropped_version_chain() {
    let mut t = thread();
    t.seed(&json!({"id":"a","status":"inProgress",
        "items":[{"id":"neighbor","type":"agentMessage","text":"字".repeat(30000)}]}))
        .unwrap();
    exact(&t);
    for (method, id) in [
        ("item/agentMessage/delta", "agent"),
        ("item/commandExecution/outputDelta", "cmd"),
        ("item/plan/delta", "plan"),
    ] {
        let mut version = id.to_owned();
        let mut before = 0;
        for delta in [
            "ab",
            "汉🙂",
            "\"\n\u{0}\\",
            "🙂".repeat(30000).as_str(),
            "tail",
        ] {
            MEASURED.with(|n| n.set(0));
            assert!(t.apply(
                method,
                &json!({"threadId":"thread","turnId":"a","itemId":id,"delta":delta})
            ));
            let last = t.cached_turn("a").unwrap()["items"]
                .as_array()
                .unwrap()
                .last()
                .unwrap();
            let after = serde_json::to_vec(last).unwrap().len();
            assert_eq!(MEASURED.with(|n| n.get()), before + after);
            before = after;
            if id == "agent" {
                version = content_version(&version, delta);
                assert_eq!(last["contentVersion"], version);
                assert_eq!(t.summary()["lastAgentVersion"], version);
            }
            if delta == "tail" {
                assert_eq!(last["truncated"], true);
                let key = if id == "cmd" { "output" } else { "text" };
                assert_eq!(last[key].as_str().unwrap().chars().count(), 30000);
            }
            exact(&t);
        }
    }
    for text in ["done", "done", "x"] {
        t.apply(
            "item/completed",
            &json!({"turnId":"a","item":{"id":"agent","type":"agentMessage","text":text}}),
        );
        assert_eq!(t.turns.count, 4);
        exact(&t);
    }
    assert!(!t.apply(
        "item/agentMessage/delta",
        &json!({"turnId":"a","itemId":"agent","delta":"late"})
    ));
    exact(&t);
}

#[test]
fn short_protected_prefixes_stay_frozen_while_the_answer_version_advances() {
    for (kind, method, field, marker) in [
        (
            "agentMessage",
            "item/agentMessage/delta",
            "text",
            "truncatedText",
        ),
        ("plan", "item/plan/delta", "text", "truncatedText"),
        (
            "commandExecution",
            "item/commandExecution/outputDelta",
            "output",
            "truncatedOutput",
        ),
    ] {
        let mut t = thread();
        let text = "字🙂".repeat(900);
        let mut raw = json!({"id":"i","type":kind});
        if field == "text" {
            raw["text"] = json!(text);
        } else {
            raw["command"] = json!("fixture");
            raw["aggregatedOutput"] = json!(text);
        }
        t.seed(&json!({"id":"a","status":"inProgress","items":[raw]}))
            .unwrap();
        t.turns.prune("a", [Some("a"), None], &t.pending, 1024);
        assert!(exact(&t) <= 1024);
        let before = t.cached_turn("a").unwrap()["items"][0].clone();
        let short = before[field].as_str().unwrap();
        assert!(text.starts_with(short) && !short.is_empty() && short.len() < text.len());
        assert_eq!(before[marker], true);
        let mut version = content_version("i", &text);
        for delta in ["omitted", "late tail"] {
            assert!(t.apply(
                method,
                &json!({
                    "threadId":"thread","turnId":"a","itemId":"i","delta":delta
                })
            ));
            let after = &t.cached_turn("a").unwrap()["items"][0];
            assert_eq!(after[field], short);
            assert_eq!(after[marker], true);
            if field == "text" {
                assert_eq!(after["status"], "inProgress");
            } else {
                assert_eq!(after["status"], before["status"]);
            }
            if kind == "agentMessage" {
                version = content_version(&version, delta);
                assert_eq!(after["contentVersion"], version);
                assert_eq!(t.summary()["lastAgentVersion"], version);
            }
            exact(&t);
        }
    }
}

#[test]
fn mixed_edits_balance_after_old_turns_leave_and_return() {
    let mut t = thread();
    // Cycle turns and IDs independently. Exercise both punctuation changes
    // and updates to an existing item with a smaller encoded representation.
    for step in 0..192 {
        let id = format!("轮\\\"{}", step % 13);
        let item = format!("r-{}", step % 3);
        let data = ["\\", "\n", "\"🙂", "\u{0}", "\r\n\t", "e\u{301}"][step % 6];
        t.apply(
            "item/agentMessage/delta",
            &json!({"turnId":id,"itemId":item,"delta":data.repeat(1 + step % 11)}),
        );
        exact(&t);
        if step % 4 == 0 {
            let done = json!({"turnId":id, "completedAtMs":1234,
                "item":{"id":item,"type":"agentMessage","text":data}});
            t.apply("item/completed", &done);
            let measured = exact(&t);
            t.apply("item/completed", &done);
            assert_eq!(exact(&t), measured);
        }
        if step % 17 == 0 && t.turns.order.len() > 1 {
            t.turns.remove(1);
            exact(&t);
        }
    }
    t.turns.clear();
    assert_eq!(exact(&t), 2);
}

#[test]
fn retry_rebuilds_usage_without_counting_failed_attempts_twice() {
    let mut t = thread();
    t.start_attachment(true).unwrap();
    t.buffer(1,json!({"method":"item/agentMessage/delta","params":{"turnId":"obsolete","itemId":"r","delta":"old"}}));
    t.refuse_attachment().unwrap();
    assert_eq!(t.turns.count, 1);
    exact(&t);
    t.start_attachment(false).unwrap();
    let mut page = Snapshot::from(json!({"id":"new","status":"inProgress","items":[]}));
    page.prior = vec![json!({"id":"previous","status":"failed","error":{"message":"retry"}})];
    t.buffer(5,json!({"method":"item/agentMessage/delta","params":{"turnId":"new","itemId":"r","delta":"kept"}}));
    t.complete_attachment(
        &json!({"id":"thread","status":{"type":"active"}}),
        &Value::Null,
        Ok(Some(page)),
        2,
        4,
    )
    .unwrap();
    assert!(t.cached_turn("obsolete").is_none());
    assert_eq!(t.turns.count, 1);
    assert_eq!(t.cached_turn("new").unwrap()["items"][0]["text"], "kept");
    exact(&t);
}

#[test]
fn per_turn_and_total_item_limits_are_independent_of_the_byte_limit() {
    let mut t = thread();
    let request = Request::parse(
        &json!({"id":1,"method":"item/commandExecution/requestApproval",
        "params":{"threadId":"thread","turnId":"pending","itemId":"0","command":"fixture"}}),
    )
    .unwrap();
    t.pending.insert(request.key.clone(), request);
    for i in 0..PER_TURN + 3 {
        t.apply("item/started",&json!({"turnId":"pending","item":{"id":i.to_string(),"type":"commandExecution","command":"fixture"}}));
    }
    exact(&t);
    let rows = &t.cached_turn("pending").unwrap()["items"];
    assert_eq!(rows[0]["id"], "0");
    assert_eq!(rows[1]["id"], "4");
    for i in 0..ITEMS {
        t.apply(
            "item/completed",
            &json!({"turnId":i.to_string(),"item":{"id":"r","type":"agentMessage","text":"ok"}}),
        );
    }
    assert_eq!(t.turns.count, ITEMS);
    assert!(t.cached_turn("pending").is_some());
    assert!(t.cached_turn("0").is_none());
    assert!(t.cached_turn("999").is_some());
    exact(&t);
}

#[test]
fn child_evidence_and_answered_questions_outlive_unrelated_root_turns() {
    let mut t = thread();
    let prompt = json!({"id":"q","type":"agentMessage","text":"ask","delivery":"async","questions":[{"title":"test"}]});
    t.seed(&json!({"id":"shared","status":"completed","items":[prompt]}))
        .unwrap();
    let card = t.questions.cards().next().unwrap().clone();
    let id = card.question["id"].as_str().unwrap();
    let text = card.reply(&json!({id:["done"]})).unwrap();
    t.seed(&json!({"id":"reply","status":"completed","items":[{"type":"userMessage","id":"u","content":[{"type":"text","text":text}]}]})).unwrap();
    let mut child = Request::parse(
        &json!({"id":1,"method":"item/commandExecution/requestApproval","params":{
        "threadId":"child","turnId":"shared","itemId":"q","command":"pwd"}}),
    )
    .unwrap();
    child.approval_path = vec!["child".into(), "thread".into()];
    let key = child.key.clone();
    t.pending.insert(key.clone(), child);
    t.remember_source(
        "child",
        "shared",
        &json!({"type":"commandExecution","command":"pwd","cwd":"/distinct","id":"q"}),
    );
    t.seed(&json!({"id":"latest","status":"completed","items":[]}))
        .unwrap();
    t.turns.prune("latest", [None, None], &t.pending, 1);
    assert_eq!(t.turns.order, ["latest"]);
    assert_eq!(t.context(&t.pending[&key])["cwd"], "/distinct");
    t.seed(&json!({"id":"replay","status":"completed","items":[prompt]}))
        .unwrap();
    assert!(t.questions.is_empty());
    exact(&t);
}

#[test]
fn byte_pressure_preserves_active_waiting_latest_and_their_final_items() {
    let mut t = thread();
    t.seed(&json!({"id":"waiting","status":"completed","items":[
        {"id":"protected","type":"commandExecution","command":"fixture","cwd":"/fixture"},
        {"id":"remove","type":"agentMessage","text":"stale"},
        {"id":"tail","type":"agentMessage","text":"newest in waiting"}
    ]}))
    .unwrap();
    let mut req=Request::parse(&json!({"id":41,"method":"item/commandExecution/requestApproval",
        "params":{"threadId":"thread","turnId":"waiting","itemId":"protected","command":"fixture"}})).unwrap();
    req.item_context = t.recent_context(&req.params).cloned();
    t.pending.insert(req.key.clone(), req);
    t.seed(&json!({"id":"old","status":"completed","items":[]}))
        .unwrap();
    t.seed(&json!({"id":"running","status":"inProgress","items":[
        {"id":"r","type":"agentMessage","text":"active"}]}))
        .unwrap();
    t.seed(&json!({"id":"latest","status":"completed","items":[
        {"id":"last","type":"agentMessage","text":"latest"}]}))
        .unwrap();
    let limit = exact(&t) - 1;
    let active = [Some("running"), None];
    t.turns.prune("latest", active, &t.pending, limit);
    assert!(t.cached_turn("old").is_none());
    assert_eq!(
        t.cached_turn("waiting").unwrap()["items"]
            .as_array()
            .unwrap()
            .len(),
        3
    );
    let limit = exact(&t) - 1;
    t.turns.prune("latest", active, &t.pending, limit);
    assert!(exact(&t) <= limit);
    assert_eq!(t.turns.order, ["waiting", "running", "latest"]);
    let waiting = t.cached_turn("waiting").unwrap();
    assert_eq!(waiting["truncatedItems"], true);
    let ids: Vec<_> = waiting["items"]
        .as_array()
        .unwrap()
        .iter()
        .map(|row| row["id"].as_str().unwrap())
        .collect();
    assert_eq!(ids, ["protected", "tail"]);
    assert_eq!(
        t.context(t.pending.values().next().unwrap())["cwd"],
        "/fixture"
    );
}

#[test]
fn protected_command_preview_fits_escaped_bytes_without_touching_the_request() {
    let mut t = thread();
    let command = "fixture ".to_owned() + &"汉".repeat(500);
    let output = "\u{1}\"🙂".repeat(1024);
    t.seed(&json!({"id":"waiting","status":"inProgress","items":[
        {"id":"job","type":"commandExecution","command":command,"cwd":"/fixture","aggregatedOutput":output}
    ]})).unwrap();
    let mut req = Request::parse(
        &json!({"id":42,"method":"item/commandExecution/requestApproval",
        "params":{"threadId":"thread","turnId":"waiting","itemId":"job","command":command}}),
    )
    .unwrap();
    req.item_context = t.recent_context(&req.params).cloned();
    let before = t.context(&req);
    t.pending.insert(req.key.clone(), req);
    t.turns
        .prune("waiting", [Some("waiting"), None], &t.pending, 1100);
    let shown = &t.cached_turn("waiting").unwrap()["items"][0];
    assert_eq!(shown["id"], "job");
    for (field, marker, original) in [
        ("text", "truncatedText", &command),
        ("output", "truncatedOutput", &output),
    ] {
        assert_eq!(shown[marker], true);
        let text = shown[field].as_str().unwrap();
        assert!(!text.is_empty() && original.starts_with(text) && text.len() < original.len());
    }
    assert!(exact(&t) <= 1100);
    let after = t.context(t.pending.values().next().unwrap());
    assert_eq!(after, before);
    assert_eq!(after["command"], command);
    assert_eq!(after["cwd"], "/fixture");
}

#[test]
fn real_two_mib_threshold_evicts_by_escapes_with_exact_usage() {
    let mut t = thread();
    let output = "汉🙂\"\n".repeat(7500);
    let items = (0..32)
        .map(|index| {
            json!({"id":index.to_string(),"type":"commandExecution",
        "command":"fixture","aggregatedOutput":output})
        })
        .collect::<Vec<_>>();
    t.seed(&json!({"id":"turn","status":"completed","items":items}))
        .unwrap();
    let size = exact(&t);
    let turn = t.cached_turn("turn").unwrap();
    let kept = turn["items"].as_array().unwrap();
    assert_eq!(turn["truncatedItems"], true);
    let start = kept[0]["id"].as_str().unwrap().parse::<usize>().unwrap();
    assert!(start > 0 && kept.len() + start == 32);
    for (index, item) in kept.iter().enumerate() {
        assert_eq!(item["id"], (index + start).to_string());
        assert_eq!(item["output"], output);
    }
    assert!(size + serde_json::to_vec(&kept[0]).unwrap().len() > BYTES);
}

#[test]
fn replacing_or_resolving_a_pending_request_releases_its_own_context() {
    use crate::sessions::Book;
    use std::sync::Arc;
    let mut b = Book::default();
    b.threads.insert("thread".into(), thread());
    let command = |id: &str| {
        json!({"method":"item/started","params":{"threadId":"thread","turnId":"t",
        "item":{"type":"commandExecution","id":id,"command":"fixture","cwd":"/workspace"}}})
    };
    let request = |id: &str| {
        json!({"id":10,"method":"item/commandExecution/requestApproval",
        "params":{"threadId":"thread","turnId":"t","itemId":id,"command":"fixture"}})
    };
    assert!(b.event(command("old")));
    assert!(b.event(request("old")));
    let current = |book: &Book| {
        let t = &book.threads["thread"];
        let req = t.pending.values().next().unwrap();
        (
            t.context(req),
            Arc::downgrade(req.item_context.as_ref().unwrap()),
        )
    };
    let (before, weak) = current(&b);
    for id in ["a", "b", "c", "new"] {
        assert!(b.event(command(id)));
    }
    assert_eq!(b.threads["thread"].contexts.len(), 4);
    assert_eq!(current(&b).0, before);
    assert!(b.event(request("new")));
    assert!(weak.upgrade().is_none());
    let (after, weak) = current(&b);
    assert_eq!(after["key"], before["key"]);
    assert_ne!(after["contextVersion"], before["contextVersion"]);
    assert_eq!(after["cwd"], "/workspace");
    for id in ["a", "b", "c", "d"] {
        assert!(b.event(command(id)));
    }
    assert!(b.event(
        json!({"method":"serverRequest/resolved","params":{"threadId":"thread","requestId":10}})
    ));
    assert!(weak.upgrade().is_none());
    assert!(b.threads["thread"].pending.is_empty());
}

#[test]
fn file_context_binds_original_changes_and_never_confirms_a_superseded_submission() {
    use crate::{interaction::Submission, sessions::Book};
    let mut b = Book::default();
    b.threads.insert("thread".into(), thread());
    let update = |kind: Value| {
        json!({"method":"item/fileChange/patchUpdated","params":{
            "threadId":"thread","turnId":"t","itemId":"f","changes":[{"path":"fixture","diff":"line","kind":kind}]
        }})
    };
    let request = json!({"id":5,"method":"item/fileChange/requestApproval",
        "params":{"threadId":"thread","turnId":"t","itemId":"f"}});
    b.event(request);
    let view = |book: &Book| {
        let t = &book.threads["thread"];
        t.context(t.pending.values().next().unwrap())
    };
    assert_eq!(view(&b)["contextIncomplete"], true);
    b.event(update(json!({"type":"update"})));
    let initial = view(&b);
    b.event(update(json!({"type":"update","move_path":null})));
    let current = view(&b);
    assert_eq!(current["diff"], initial["diff"]);
    assert_ne!(current["contextVersion"], initial["contextVersion"]);
    assert!(current.get("sourceDigest").is_none());
    let req = b
        .threads
        .get_mut("thread")
        .unwrap()
        .pending
        .values_mut()
        .next()
        .unwrap();
    req.operation = Some(Submission {
        operation: "old".into(),
        executor: "fixture".into(),
        epoch: "first".into(),
    });
    b.event(update(json!({"type":"unknown"})));
    let invalid = view(&b);
    assert_eq!(invalid["submitted"], true);
    assert_eq!(invalid["contextIncomplete"], true);
    assert!(invalid.get("diff").is_none());
    assert_eq!(invalid["options"], json!(["decline", "cancel"]));
    b.event(
        json!({"method":"serverRequest/resolved","params":{"threadId":"thread","requestId":5}}),
    );
    assert!(b.resolved.is_empty());
}
