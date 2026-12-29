//! Track native reports separately from the last complete, confirmed checklist.
use crate::crypto::{ascii_json, sha256};
use serde::Serialize;
use std::sync::Arc;
pub(crate) mod history;
use serde_json::{Value, json};

const MAX_STEPS: usize = 500;
const MAX_STEP_LENGTH: usize = 4096;
const MAX_PLAN_LENGTH: usize = 200_000;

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

// A repeated or unusable update acknowledges a native report without changing
// the content revision. This metadata belongs only to the attached turn.
struct Report {
    turn: String,
    id: String,
    issue: Option<String>,
}

#[derive(Default)]
pub(super) struct Checklist {
    current: Option<Arc<Plan>>,
    last: Option<Arc<Plan>>,
    report: Option<Report>,
    pub(super) updates: u64,
    pub(super) proposals: super::proposals::Proposals,
    pub(super) revision: Option<String>,
}

impl Plan {
    fn parse(turn: &str, raw: &Value) -> Option<Self> {
        Self::validate(turn, raw).ok()
    }

    fn validate(turn: &str, raw: &Value) -> Result<Self, String> {
        let rows = raw
            .as_array()
            .filter(|steps| !steps.is_empty())
            .ok_or("没有收到有效的阶段列表。")?;
        if rows.len() > MAX_STEPS {
            return Err(format!("清单超过 {MAX_STEPS} 个阶段，请合并相近阶段。"));
        }
        let mut steps = Vec::with_capacity(rows.len());
        let mut total = 0;
        for (offset, row) in rows.iter().enumerate() {
            let index = offset + 1;
            let step = row["step"]
                .as_str()
                .filter(|s| {
                    // Match str.strip(), including ASCII information separators.
                    !s.contains('\0')
                        && s.chars()
                            .any(|c| !c.is_whitespace() && !('\u{1c}'..='\u{1f}').contains(&c))
                })
                .ok_or_else(|| format!("阶段 {index} 缺少有效内容。"))?;
            let length = step.chars().take(MAX_STEP_LENGTH + 1).count();
            if length > MAX_STEP_LENGTH {
                return Err(format!(
                    "阶段 {index} 超过 {MAX_STEP_LENGTH} 个字符，请缩短说明。"
                ));
            }
            let status = row["status"]
                .as_str()
                .filter(|v| matches!(*v, "pending" | "inProgress" | "completed"))
                .ok_or_else(|| format!("阶段 {index} 的状态无效。"))?;
            total += length;
            if total > MAX_PLAN_LENGTH {
                return Err(format!(
                    "阶段说明合计超过 {MAX_PLAN_LENGTH} 个字符，请精简清单。"
                ));
            }
            steps.push(Step {
                step: step.into(),
                status: status.into(),
            });
        }
        Ok(Plan {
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
        if self.report.as_ref().map(|r| r.turn.as_str()) != head {
            self.report = None;
        }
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
        let result = Plan::validate(turn, &p["plan"]);
        self.report = Some(Report {
            turn: turn.into(),
            id: uuid::Uuid::new_v4().simple().to_string(),
            issue: result.as_ref().err().cloned(),
        });
        if let Ok(plan) = result {
            self.current = Some(Arc::new(plan));
            self.updates = self.updates.wrapping_add(1);
            self.refresh();
        }
        true
    }

    pub(super) fn report_id(&self) -> Option<&str> {
        self.report.as_ref().map(|r| r.id.as_str())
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
        v["planIssue"] = json!(c.report.as_ref().and_then(|r| r.issue.as_deref()));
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
    fn unicode_limits_and_error_order_match_native_reports() {
        let row = |step: &str| json!({"step":step,"status":"completed"});
        let mut rows = vec![row(&"🙂".repeat(400)); 500];
        assert!(Plan::parse("a", &json!(rows)).is_some());
        rows[499] = row(&"x".repeat(401));
        assert_eq!(
            Plan::validate("a", &json!(rows)).err().unwrap(),
            "阶段说明合计超过 200000 个字符，请精简清单。"
        );
        rows[499]["status"] = json!("invalid");
        assert_eq!(
            Plan::validate("a", &json!(rows)).err().unwrap(),
            "阶段 500 的状态无效。"
        );
        let step = "中".repeat(4096);
        assert!(Plan::parse("a", &json!([row(&step)])).is_some());
        for text in ["", "\u{1c}\u{1f}\t", "\u{3000}", "secret\0"] {
            assert_eq!(
                Plan::validate("a", &json!([row(&step), row(text)]))
                    .err()
                    .unwrap(),
                "阶段 2 缺少有效内容。"
            );
        }
    }

    #[test]
    fn rejected_first_report_invalidates_catalog_but_allows_saved_fallback() {
        let mut book = super::super::Book::default();
        let mut t = super::super::Thread::new(&json!({"id":"r","status":{"type":"idle"}}));
        t.attached = true;
        t.apply("turn/started", &json!({"turn":{"id":"a"}}));
        book.threads.insert("r".into(), t);
        let before = book.catalog;
        let frame = |turn: &str| json!({"method":"turn/plan/updated","params":{"threadId":"r","turnId":turn,"plan":[]}});
        assert!(!book.event(frame("older")));
        assert_eq!(book.catalog, before);
        assert!(book.event(frame("a")));
        assert_eq!(book.catalog, before + 1);
        let t = book.threads.get_mut("r").unwrap();
        assert!(!t.has_live_steps());
        assert!(t.summary()["planRevision"].is_null());
        let report = t.summary()["planReportId"].clone();
        assert_eq!(report.as_str().unwrap().len(), 32);
        let mut details = json!({});
        t.show_steps(&mut details);
        assert_eq!(details["planIssue"], "没有收到有效的阶段列表。");
        assert!(!t.summary().to_string().contains("阶段列表"));
        t.attached = false;
        assert!(t.summary()["planReportId"].is_null());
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
        let mut report = t.summary()["planReportId"].clone();
        let mut original = json!({});
        t.show_steps(&mut original);
        for bad in [
            json!([]),
            json!([row,{"step":"x","status":"done"}]),
            json!([{"step":"a".repeat(4097),"status":"pending"}]),
            json!(vec![row.clone(); 501]),
            Value::Null,
        ] {
            assert!(t.apply(event, &notice(bad)));
            assert_ne!(t.summary()["planReportId"], report);
            report = t.summary()["planReportId"].clone();
            assert_eq!(t.plan_updates(), 1);
            let mut details = json!({});
            t.show_steps(&mut details);
            assert!(details["planIssue"].is_string());
            assert_eq!(details["plan"], original["plan"]);
            assert_eq!(details["planConfirmedAt"], original["planConfirmedAt"]);
        }
        let mut stale = notice(json!([]));
        stale["threadId"] = json!("other");
        assert!(!t.apply(event, &stale));
        assert_eq!(t.summary()["planReportId"], report);
        assert_eq!(t.summary()["planRevision"], before);
        let mut next = notice(json!([row]));
        assert!(t.apply(event, &next));
        let second = t.summary()["planRevision"].clone();
        assert_ne!(second, before);
        report = t.summary()["planReportId"].clone();
        assert!(t.apply(event, &next));
        assert_eq!(t.summary()["planRevision"], second);
        assert_ne!(t.summary()["planReportId"], report);
        let mut v = json!({});
        t.show_steps(&mut v);
        assert!(v["planIssue"].is_null());
        assert_eq!(
            v["plan"]["steps"],
            json!([{"step":"验证🙂","status":"pending"}])
        );
        assert!(!t.summary().to_string().contains("验证"));
        t.apply("turn/completed", &json!({"turn":{"id":"a"}}));
        assert!(!t.apply(event, &notice(json!([]))));
        t.apply("turn/started", &json!({"turn":{"id":"b"}}));
        assert!(t.summary()["planReportId"].is_null());
        let mut after = json!({});
        t.show_steps(&mut after);
        assert_eq!(after["lastPlan"], v["plan"]);
        assert_eq!(after["lastPlanConfirmedAt"], v["planConfirmedAt"]);
        assert!(after["plan"].is_null());
        let archived = t.summary()["planRevision"].clone();
        next["turnId"] = json!("b");
        assert!(t.apply(event, &next));
        let accepted = t.summary()["planRevision"].clone();
        assert_ne!(accepted, archived);
        t.show_steps(&mut after);
        let at = after["planConfirmedAt"].clone();
        next["plan"] = json!([]);
        assert!(t.apply(event, &next));
        assert_eq!(t.summary()["planRevision"], accepted);
        t.show_steps(&mut after);
        assert_eq!(after["plan"]["turnId"], "b");
        assert_eq!(after["planConfirmedAt"], at);
        assert_eq!(after["planIssue"], "没有收到有效的阶段列表。");
        assert_eq!(after["lastPlan"], v["plan"]);
    }
}
