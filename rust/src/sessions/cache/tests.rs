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
    assert_eq!(cache.size, bytes);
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
