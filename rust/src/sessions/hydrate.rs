//! Refresh a single native subscription's display window. Requests and the
//! input clock survive an empty snapshot; neither is reset with the window.
use super::{Snapshot, Thread, ident};
use crate::{catalog::history::projection::timestamp, rpc::NATIVE, web::Api};
use serde_json::Value;
use std::collections::HashMap;

fn complete_items(turn: &mut Value, old: &Value) {
    let Some(items) = turn["items"].as_array_mut() else {
        return;
    };
    let observed: HashMap<_, _> = old["items"]
        .as_array()
        .into_iter()
        .flatten()
        .filter_map(|item| Some((item["id"].as_str()?, item)))
        .collect();
    for item in items {
        let Some(previous) = item["id"].as_str().and_then(|key| observed.get(key)) else {
            continue;
        };
        if item["type"] != previous["type"] {
            continue;
        }
        // The earliest observed producer clocks are authoritative (including
        // zero). Match merge_item_timing, not the turn-level time estimate.
        for field in ["startedAtMs", "completedAtMs"] {
            if timestamp(&previous[field]).is_some() {
                item[field] = previous[field].clone();
            }
        }
        if item["type"] == "userMessage"
            && ["clientId", "clientUserMessageId"]
                .iter()
                .all(|k| item[*k].as_str().is_none_or(str::is_empty))
            && previous["clientId"].as_str().is_some_and(|s| !s.is_empty())
        {
            item["clientId"] = previous["clientId"].clone();
        }
    }
}

impl Thread {
    pub(super) fn hydrate(&mut self, mut snapshot: Option<Snapshot>, inherit: bool) -> Api<()> {
        // Enrich the new projection before absorption, so previews and the
        // encoded cache agree. No old bodies, tool payloads or errors survive.
        let mut models = HashMap::new();
        if let Some(first) = &mut snapshot {
            for turn in first
                .prior
                .iter_mut()
                .chain(std::iter::once(&mut first.head))
            {
                let id = ident(&turn["id"])?;
                turn["status"].as_str().ok_or(NATIVE)?;
                if inherit && let Some(old) = self.cached_turn(id) {
                    if old["actualModel"].is_string() {
                        models.insert(id.to_owned(), old["actualModel"].clone());
                    }
                    complete_items(turn, old);
                }
            }
        }
        if !inherit {
            self.checklist = Default::default();
        } else {
            self.checklist
                .advance(snapshot.as_ref().and_then(|s| s.head["id"].as_str()));
        }
        if let Some(head) = &snapshot {
            self.checklist.proposals.hydrate(&self.meta["id"], head);
            self.checklist.refresh();
        }
        self.turns.clear();
        self.preview.reset_window();
        self.activities.clear();
        self.live_current = None;
        self.retry = None;
        self.active = None;
        self.started = None;
        self.quota_failure_turn = None;

        // Rebuild oldest first. Only the head can be active or establish
        // a new quota failure. Never accept an actualModel extension from RPC.
        if let Some(first) = snapshot {
            for turn in first.prior.iter().rev().chain(std::iter::once(&first.head)) {
                let id = ident(&turn["id"])?;
                let latest = turn["id"] == first.head["id"];
                self.seed_row(
                    turn,
                    latest,
                    latest
                        || first
                            .prior
                            .first()
                            .is_some_and(|row| row["id"] == turn["id"]),
                )?;
                if let Some(model) = models.remove(id) {
                    self.turns.edit(id, |entry| entry["actualModel"] = model);
                    self.prune_cache(id);
                }
            }
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn meta() -> Value {
        json!({"id":"thread","source":"cli","status":{"type":"active"}})
    }

    fn row(id: &str, active: bool) -> Value {
        json!({"id":id, "status":if active {"inProgress"} else {"completed"},
            "items":[{"type":"userMessage","id":"same","content":[{"type":"text","text":"new"}]},
                {"type":"agentMessage","id":"a","text":"new reply"}]})
    }

    fn observed(id: &str) -> Value {
        let mut turn = row(id, true);
        turn["items"][0]["clientId"] = json!("client");
        turn["items"][0]["startedAtMs"] = json!(2000);
        turn["items"][1]["text"] = json!("old reply");
        turn["items"][1]["completedAtMs"] = json!(2400);
        turn
    }

    fn exact(t: &Thread) {
        let rows: HashMap<_, _> = t
            .turns
            .iter()
            .map(|v| (v["id"].as_str().unwrap(), v))
            .collect();
        let count = rows
            .values()
            .map(|v| v["items"].as_array().unwrap().len())
            .sum::<usize>();
        assert_eq!(
            t.turns.usage(),
            (count, serde_json::to_vec(&rows).unwrap().len())
        );
    }

    #[test]
    fn rebuild_reconciles_each_turn_and_recalculates_the_exact_window() {
        let mut t = Thread::new(&meta());
        let id = "active\"🙂";
        let snapshot = |head, prior| {
            Ok(Some(Snapshot {
                head,
                prior: vec![prior],
                inline: true,
            }))
        };
        t.finish_attachment(&meta(), snapshot(observed(id), observed("removed")))
            .unwrap();
        assert!(t.apply("model/rerouted", &json!({"turnId":id,"toModel":"model"})));
        t.quota_failure_turn = Some("removed".into());
        t.retry = Some("1/3".into());
        exact(&t);
        t.finish_attachment(&meta(), snapshot(row(id, true), row("unrelated", false)))
            .unwrap();
        exact(&t);
        assert!(t.quota_failure_turn.is_none());
        assert!(t.retry_progress().is_none());
        assert_eq!(t.summary()["actualModel"], "model");
        assert_eq!(t.summary()["lastMessageAt"], 2.4);
        assert_eq!(t.last_input(), Some(2.0));
        let turns = t.live_turns();
        assert_eq!(turns.len(), 2);
        assert_eq!(turns[0]["id"], "unrelated");
        assert!(turns[0]["actualModel"].is_null());
        for i in turns[0]["items"].as_array().unwrap() {
            for key in ["startedAtMs", "completedAtMs", "clientId"] {
                assert!(i.get(key).is_none());
            }
        }
        let items = &turns[1]["items"];
        assert_eq!(items[0]["clientId"], "client");
        assert_eq!(items[0]["startedAtMs"], 2000);
        assert_eq!(items[1]["completedAtMs"], 2400);
        assert_eq!(items[1]["text"], "new reply");
        assert_eq!(
            items[1]["contentVersion"],
            crate::sessions::content_version("a", "new reply")
        );
        t.finish_attachment(&meta(), snapshot(row("new", true), row(id, false)))
            .unwrap();
        exact(&t);
        assert_eq!(t.cached_turn(id).unwrap()["actualModel"], "model");
        assert!(t.summary()["actualModel"].is_null());
        assert_eq!(t.projected_active(), Some("new"));
        assert!(t.apply(
            "model/rerouted",
            &json!({"turnId":"new","toModel":"new-model"})
        ));
        t.finish_attachment(&meta(), snapshot(row("new", true), row(id, false)))
            .unwrap();
        exact(&t);
        assert_eq!(t.summary()["actualModel"], "new-model");
        assert_eq!(t.cached_turn(id).unwrap()["actualModel"], "model");
        t.finish_attachment(&meta(), Ok(None)).unwrap();
        exact(&t);
        assert!(t.live_turns().is_empty());
        assert!(t.projected_active().is_none());
        assert!(t.active.is_none());
        assert!(t.summary()["lastMessage"].is_null());
        assert_eq!(t.last_input(), Some(2.0));
    }

    #[test]
    fn incoming_echo_wins_but_producer_clocks_are_stable_even_at_zero() {
        let mut t = Thread::new(&meta());
        let mut old = observed("t");
        old["items"][0]["startedAtMs"] = json!(0);
        t.finish_attachment(&meta(), Ok(Some(old.into()))).unwrap();
        let mut next = row("t", true);
        next["actualModel"] = json!("unverified");
        next["items"][0]["startedAtMs"] = json!(123);
        next["items"][0]["clientUserMessageId"] = json!("new-client");
        next["items"][1]["type"] = json!("plan");
        t.finish_attachment(&meta(), Ok(Some(next.into()))).unwrap();
        let result = t.cached_turn("t").unwrap();
        assert!(result["actualModel"].is_null());
        assert_eq!(result["items"][0]["startedAtMs"], 0);
        assert_eq!(result["items"][0]["clientId"], "new-client");
        assert!(result["items"][1]["completedAtMs"].is_null());
        exact(&t);
    }

    #[test]
    fn unverified_or_quarantined_instances_supply_no_old_facts() {
        for verified in [true, false] {
            let mut t = Thread::new(&meta());
            t.start_attachment(verified).unwrap();
            t.buffer(
                1,
                json!({"method":"turn/started","params":{"turn":observed("t")}}),
            );
            t.buffer(
                2,
                json!({"method":"model/rerouted","params":{"turnId":"t","toModel":"private"}}),
            );
            t.refuse_attachment().unwrap();
            if verified {
                t.abandon_attachment();
            }
            t.start_attachment(false).unwrap();
            t.complete_attachment(&meta(), &Value::Null, Ok(Some(row("t", true).into())), 3, 3)
                .unwrap();
            let head = t.cached_turn("t").unwrap();
            assert!(head["actualModel"].is_null());
            assert!(head["items"][0]["clientId"].is_null());
            assert!(head["items"][1]["completedAtMs"].is_null());
        }
    }

    #[test]
    fn failed_or_ineligible_snapshot_cannot_publish_previous_turns() {
        let mut t = Thread::new(&meta());
        t.finish_attachment(&meta(), Ok(Some(observed("t").into())))
            .unwrap();
        for (field, value) in [
            ("id", json!("other")),
            ("archived", json!(true)),
            ("status", json!({"type":"notLoaded"})),
        ] {
            let mut stale = meta();
            stale[field] = value;
            assert!(
                t.finish_attachment(&stale, Ok(Some(row("new", true).into())))
                    .is_err()
            );
            assert_eq!(t.last_turn(), Some("t"));
        }
        t.finish_attachment(&meta(), Err(NATIVE)).unwrap();
        assert!(t.uncertain);
        assert!(!t.can_input());
        assert!(t.live_turns().is_empty());
        assert_eq!(t.last_input(), Some(2.0));
        exact(&t);
    }
}
