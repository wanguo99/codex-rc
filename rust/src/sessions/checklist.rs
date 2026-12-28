//! Active turn only. A native update replaces a whole checklist, never individual rows.
use crate::crypto::{ascii_json, sha256};
use serde::Serialize;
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
    current: Option<Plan>,
    last: Option<Plan>,
    pub(super) revision: Option<String>,
}

impl Checklist {
    fn refresh(&mut self) {
        self.revision = (self.current.is_some() || self.last.is_some()).then(|| {
            let data =
                serde_json::to_string(&(&self.current, &self.last)).expect("bounded checklist");
            sha256(ascii_json(&data).as_bytes())
        });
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
        let Some(rows) = p["plan"].as_array().filter(|steps| steps.len() <= 100) else {
            return false;
        };
        let mut steps = Vec::with_capacity(rows.len());
        for row in rows {
            let Some(step) = row["step"]
                .as_str()
                .filter(|s| !s.is_empty() && s.chars().take(1001).count() <= 1000)
            else {
                return false;
            };
            let Some(status @ ("pending" | "inProgress" | "completed")) = row["status"].as_str()
            else {
                return false;
            };
            steps.push(Step {
                step: step.into(),
                status: status.into(),
            });
        }
        self.current = (!steps.is_empty()).then(|| Plan {
            turn_id: turn.into(),
            steps,
            confirmed: (crate::store::now() * 1000.) as u64,
        });
        self.refresh();
        true
    }
}

impl super::Thread {
    pub(crate) fn show_steps(&self, v: &mut Value) {
        if !self.attached {
            return;
        }
        let c = &self.checklist;
        v["plan"] = json!(c.current);
        v["lastPlan"] = json!(c.last);
        v["planConfirmedAt"] = json!(c.current.as_ref().map(|p| p.confirmed));
        v["lastPlanConfirmedAt"] = json!(c.last.as_ref().map(|p| p.confirmed));
    }
}

#[cfg(test)]
mod tests {
    use super::*;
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
