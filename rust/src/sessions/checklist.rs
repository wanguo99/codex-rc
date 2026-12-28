//! Active turn only. A native update replaces a whole checklist, never individual rows.
use crate::crypto::{ascii_json, sha256};
use serde::Serialize;
use std::sync::Arc;
pub(crate) mod history;
use serde_json::{Value, json};

// Field order is the same as the compact Python plan digest. Timestamps are not identity.
#[derive(Serialize)]
struct Step {
    step: String,
    status: String,
}
#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct Plan {
    turn_id: String,
    steps: Vec<Step>,
    #[serde(skip)]
    confirmed: u64,
}

#[derive(Default)]
pub(super) struct Checklist {
    current: Option<Arc<Plan>>,
    last: Option<Arc<Plan>>,
    pub(super) updates: u64,
    pub(super) proposals: super::proposals::Proposals,
    pub(super) revision: Option<String>,
}

impl Plan {
    fn parse(turn: &str, raw: &Value) -> Option<Self> {
        let rows = raw
            .as_array()
            .filter(|steps| !steps.is_empty() && steps.len() <= 100)?;
        let mut steps = Vec::with_capacity(rows.len());
        for row in rows {
            let step = row["step"]
                .as_str()
                .filter(|s| !s.is_empty() && s.chars().take(1001).count() <= 1000)?;
            let status = row["status"]
                .as_str()
                .filter(|v| matches!(*v, "pending" | "inProgress" | "completed"))?;
            steps.push(Step {
                step: step.into(),
                status: status.into(),
            });
        }
        Some(Plan {
            turn_id: turn.into(),
            steps,
            confirmed: (crate::store::now() * 1000.) as u64,
        })
    }
}

impl Checklist {
    pub(super) fn refresh(&mut self) {
        let steps = (self.current.is_some() || self.last.is_some()).then(|| {
            let data = serde_json::to_string(&(self.current.as_deref(), self.last.as_deref()))
                .expect("bounded checklist");
            sha256(ascii_json(&data).as_bytes())
        });
        self.revision = self.proposals.combined(steps);
    }
    pub(super) fn advance(&mut self, head: Option<&str>) {
        if self
            .current
            .as_ref()
            .is_some_and(|p| Some(p.turn_id.as_str()) != head)
        {
            self.last = self.current.take();
            self.refresh();
        }
    }
    pub(super) fn observe(&mut self, thread: &Value, expected: Option<&str>, p: &Value) -> bool {
        let Some(turn) = expected.filter(|id| {
            !id.is_empty() && p["turnId"] == *id && thread.is_string() && p["threadId"] == *thread
        }) else {
            return false;
        };
        self.current = if p["plan"].as_array().is_some_and(Vec::is_empty) {
            None
        } else {
            let Some(plan) = Plan::parse(turn, &p["plan"]) else {
                return false;
            };
            Some(Arc::new(plan))
        };
        self.updates = self.updates.wrapping_add(1);
        self.refresh();
        true
    }
}

impl super::Thread {
    pub(crate) fn plan_updates(&self) -> u64 {
        self.checklist.updates
    }
    pub(crate) fn has_live_steps(&self) -> bool {
        self.plan_updates() != 0
            || self.checklist.current.is_some()
            || self.checklist.last.is_some()
    }
    pub(crate) fn show_steps(&self, v: &mut Value) {
        if !self.attached {
            return;
        }
        let c = &self.checklist;
        c.proposals.show(v);
        v["plan"] = json!(c.current.as_deref());
        v["lastPlan"] = json!(c.last.as_deref());
        v["planConfirmedAt"] = json!(c.current.as_ref().map(|p| p.confirmed));
        v["lastPlanConfirmedAt"] = json!(c.last.as_ref().map(|p| p.confirmed));
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn missing_start_never_allows_a_late_or_partial_proposal_to_replace_the_newest() {
        let terminal = |id: &str, text: &str| json!({"turn":{"id":id,"status":"completed","items":[{"type":"plan","id":"p","text":text}]}});
        for (field, flag) in [
            ("truncatedItems", json!(true)),
            ("itemsView", json!("summary")),
            ("itemsView", json!("full")),
        ] {
            let mut t = super::super::Thread::new(&json!({"id":"root","status":{"type":"idle"}}));
            t.attached = true;
            let mut first = terminal("new", "完整");
            first["turn"][field] = flag.clone();
            t.apply("turn/completed", &first);
            t.apply("turn/completed", &terminal("older", "stale"));
            let mut details = json!({});
            t.show_steps(&mut details);
            if flag == "full" {
                assert_eq!(details["proposal"]["text"], "完整");
                assert!(t.summary()["planRevision"].is_string());
            } else {
                assert!(details["proposal"].is_null());
            }
        }
    }

    #[test]
    fn only_first_pending_delta_invalidates_the_catalog_and_failure_discards_provisional_text() {
        let mut book = super::super::Book::default();
        let mut t = super::super::Thread::new(&json!({"id":"r","status":{"type":"idle"}}));
        t.attached = true;
        book.threads.insert("r".into(), t);
        let send = |method: &str, mut data: Value| {
            data["threadId"] = json!("r");
            json!({"method":method,"params":data})
        };
        book.event(send(
            "turn/started",
            json!({"turn":{"id":"live","status":"inProgress"}}),
        ));
        let before = book.catalog;
        let delta = send(
            "item/plan/delta",
            json!({"turnId":"live","itemId":"p","delta":"fragment"}),
        );
        assert!(book.event(delta.clone()));
        assert!(book.event(delta));
        assert_eq!(book.catalog, before + 1);
        assert_eq!(book.threads["r"].summary()["proposalPending"], true);
        assert!(book.event(send(
            "item/completed",
            json!({"turnId":"live","item":{"type":"plan","id":"p","text":"native"}})
        )));
        assert!(book.threads["r"].summary()["proposalRevision"].is_string());
        assert!(book.event(send(
            "turn/completed",
            json!({"turn":{"id":"live","status":"failed"}})
        )));
        assert!(book.threads["r"].summary()["proposalRevision"].is_null());
    }

    #[test]
    fn atomic_replacements_and_scoped_rollover() {
        let mut t =
            super::super::Thread::new(&json!({"id":"r","status":{"type":"active"},"source":"cli"}));
        t.attached = true;
        let event = "turn/plan/updated";
        let notice = |steps: Value| json!({"threadId":"r","turnId":"a","plan":steps});
        let row = json!({"step":"验证🙂","status":"pending","private":"hidden"});
        let first = notice(json!([row, row]));
        assert!(!t.apply(event, &first));
        t.apply("turn/started", &json!({"turn":{"id":"a"}}));
        assert!(t.apply(event, &first));
        let before = t.summary()["planRevision"].clone();
        for bad in [
            json!([row,{"step":"x","status":"done"}]),
            json!([{"step":"a".repeat(1001),"status":"pending"}]),
            json!(vec![row.clone(); 101]),
            Value::Null,
        ] {
            assert!(!t.apply(event, &notice(bad)));
        }
        let mut stale = notice(json!([]));
        stale["threadId"] = json!("other");
        assert!(!t.apply(event, &stale));
        assert_eq!(t.summary()["planRevision"], before);
        let mut next = notice(json!([row]));
        assert!(t.apply(event, &next));
        let second = t.summary()["planRevision"].clone();
        assert_ne!(second, before);
        assert!(t.apply(event, &next));
        assert_eq!(t.summary()["planRevision"], second);
        let mut v = json!({});
        t.show_steps(&mut v);
        assert_eq!(
            v["plan"]["steps"],
            json!([{"step":"验证🙂","status":"pending"}])
        );
        assert!(!t.summary().to_string().contains("验证"));
        t.apply("turn/completed", &json!({"turn":{"id":"a"}}));
        assert!(!t.apply(event, &notice(json!([]))));
        t.apply("turn/started", &json!({"turn":{"id":"b"}}));
        let mut after = json!({});
        t.show_steps(&mut after);
        assert_eq!(after["lastPlan"], v["plan"]);
        assert_eq!(after["lastPlanConfirmedAt"], v["planConfirmedAt"]);
        assert!(after["plan"].is_null());
        let archived = t.summary()["planRevision"].clone();
        next["turnId"] = json!("b");
        assert!(t.apply(event, &next));
        next["plan"] = json!([]);
        assert!(t.apply(event, &next));
        assert_eq!(t.summary()["planRevision"], archived);
        t.show_steps(&mut after);
        assert!(after["plan"].is_null() && after["planConfirmedAt"].is_null());
        assert_eq!(after["lastPlan"], v["plan"]);
    }
}
