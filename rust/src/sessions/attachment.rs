//! One buffer per resume attempt. Callback identities and resolutions belong
//! to the live thread, never to a snapshot that may be older than the callback.
use super::{Book, Snapshot, Thread, ident};
use crate::{
    rpc::NATIVE,
    web::{Api, STALE},
};
use serde_json::{Value, json};
use std::collections::HashMap;
use std::time::Duration;
use tokio::time::Instant;
use uuid::Uuid;

#[derive(Default)]
pub(super) struct State {
    verified: bool,
    failed: bool,
    quarantined: bool,
    retry: Option<Instant>,
    queue: Option<Queue>,
}

struct Queue {
    attempt: Uuid,
    events: Vec<(u64, Value)>,
    bytes: usize,
    overflow: bool,
}

/// Lookup against the captured page, never the live window after eviction.
/// Identical item ids in separate turns are independent.
type Covered<'a> = HashMap<&'a str, HashMap<&'a str, &'a Value>>;

fn covered(snapshot: Option<&Snapshot>) -> Covered<'_> {
    snapshot
        .into_iter()
        .flat_map(|s| std::iter::once(&s.head).chain(&s.prior))
        .filter_map(|turn| {
            let key = ident(&turn["id"]).ok()?;
            let rows = turn["items"]
                .as_array()
                .into_iter()
                .flatten()
                .filter_map(|item| Some((ident(&item["id"]).ok()?, item)))
                .collect();
            Some((key, rows))
        })
        .collect()
}

// A notification may describe a file approval item with a separate patch.
// Keep the same approval identity without retaining unrelated event data.
fn normalize_patch(frame: &mut Value) {
    if frame["method"] == "item/fileChange/patchUpdated" {
        let p = &mut frame["params"];
        let changes = p["changes"].take();
        p["item"] = json!({"type":"fileChange","id":p["itemId"],"changes":changes});
        frame["method"] = json!("item/started");
    }
    if matches!(
        frame["method"].as_str(),
        Some("item/started" | "item/completed")
    ) && frame["params"]["item"]["type"] == "fileChange"
    {
        let item = &mut frame["params"]["item"];
        let valid = item["changes"].as_array().is_some_and(|changes| {
            !changes.is_empty()
                && changes.iter().all(|change| {
                    let kind = &change["kind"];
                    let action = kind["type"].as_str();
                    matches!(action, Some("add" | "delete" | "update"))
                        && (kind["move_path"].is_null()
                            || (action == Some("update")
                                && kind["move_path"].as_str().is_some_and(|s| !s.is_empty())))
                        && change["path"].as_str().is_some_and(|s| !s.is_empty())
                        && change["diff"].is_string()
                })
        });
        if !valid {
            item["changes"] = Value::Null;
        }
    }
}

fn keep_event(
    sequence: u64,
    frame: &mut Value,
    covered: &Covered<'_>,
    resume: u64,
    turns: u64,
) -> bool {
    let method = frame["method"].as_str().unwrap();
    if matches!(method, "thread/goal/updated" | "thread/goal/cleared") {
        return true;
    }
    if matches!(
        method,
        "thread/name/updated"
            | "thread/status/changed"
            | "thread/settings/updated"
            | "thread/tokenUsage/updated"
            | "model/rerouted"
    ) {
        return sequence > resume;
    }
    if sequence > turns {
        return true;
    }
    if !method.starts_with("item/") {
        return false;
    }
    let p = &frame["params"];
    let (Ok(turn), Ok(id)) = (
        ident(&p["turnId"]),
        ident(&p["item"]["id"]).or_else(|_| ident(&p["itemId"])),
    ) else {
        return false;
    };
    let items = covered.get(turn);
    if p["item"]["type"] == "fileChange" {
        // The snapshot may not include the latest patch. If it disagrees
        // with a buffered patch, neither revision is safe to approve. A
        // later matching live update supersedes the incomplete context.
        if items.and_then(|rows| rows.get(id)).is_some_and(|item| {
            item["type"] != "fileChange" || item["changes"] != p["item"]["changes"]
        }) {
            frame["params"]["item"]["changes"] = Value::Null;
        }
        return true;
    }
    // A message omitted from the page can arrive between snapshot capture
    // and response. Never append a delta already covered by that turn.
    items.is_some_and(|rows| !rows.contains_key(id))
}

impl Thread {
    /// A scan-verified loaded row is visible during replay. An explicit
    /// restore of saved history isn't a loaded row until it succeeds.
    pub(crate) fn discovered(&self) -> bool {
        self.attached || self.releasing || self.attachment.verified
    }

    pub(crate) fn attachment_pending(&self) -> bool {
        self.attachment.queue.is_some()
    }

    pub(super) fn abandon_attachment(&mut self) {
        self.attachment.queue = None;
        self.attachment.quarantined = true;
    }

    pub(super) fn can_inherit_facts(&self) -> bool {
        // The caller holds the same Live book and verified attempt. A closed
        // thread gets a new instance; a temporarily hidden one can still
        // correlate pending requests, but cannot contribute display facts.
        !self.attachment.quarantined
            && (self.attached
                || (self.attachment.failed
                    && self.attachment.verified
                    && self.attachment_pending()))
    }

    pub(super) fn attach_note(&self) -> &'static str {
        if self.releasing {
            return "正在等待 Codex 卸载会话。请确认其他终端已退出同一会话，卸载后点「恢复会话」。约 75 秒后若仍未卸载，RC 会恢复监控。";
        }
        if self.attachment.failed {
            "尚未能订阅实时记录；新会话首次消息落盘后会自动重试。"
        } else {
            ""
        }
    }

    pub(crate) fn begin_release(&mut self) {
        self.releasing = true;
        self.attached = false;
        self.mode_activity();
        self.version += 1;
    }

    pub(crate) fn finish_release(&mut self) {
        self.releasing = false;
        self.attachment.retry = None;
        self.version += 1;
    }

    pub(crate) fn quiet_release(&self) -> bool {
        self.releasing
            && self.meta["status"]["type"] == "idle"
            && self.meta["status"]["activeFlags"]
                .as_array()
                .is_none_or(Vec::is_empty)
            && !self.has_attention()
            && !self.uncertain
            && !self.dispatching
            && self.active.is_none()
    }

    pub(crate) fn retry_ready(&self) -> bool {
        !self.attached
            && !self.releasing
            && !self.attachment_pending()
            && self.attachment.retry.is_none_or(|at| at <= Instant::now())
    }

    pub(crate) fn start_attachment(&mut self, automatic: bool) -> Api<Uuid> {
        if self.releasing
            || self.attached
            || self.attachment_pending()
            || (automatic && !self.retry_ready())
        {
            return Err(STALE);
        }
        self.attachment.verified |= automatic;
        self.attachment.retry = Some(Instant::now() + Duration::from_secs(5));
        let attempt = Uuid::new_v4();
        self.attachment.queue = Some(Queue {
            attempt,
            events: Vec::new(),
            bytes: 0,
            overflow: false,
        });
        Ok(attempt)
    }

    pub(crate) fn owns_attachment(&self, attempt: Uuid) -> bool {
        self.attachment
            .queue
            .as_ref()
            .is_some_and(|q| q.attempt == attempt)
    }

    pub(super) fn buffer(&mut self, sequence: u64, mut frame: Value) {
        let Some(queue) = &mut self.attachment.queue else {
            return;
        };
        if queue.overflow {
            return;
        }
        normalize_patch(&mut frame);
        if !matches!(
            frame["method"].as_str(),
            Some(
                "thread/name/updated"
                    | "thread/settings/updated"
                    | "thread/tokenUsage/updated"
                    | "thread/goal/updated"
                    | "thread/goal/cleared"
                    | "turn/plan/updated"
                    | "thread/status/changed"
                    | "turn/started"
                    | "turn/completed"
                    | "item/started"
                    | "item/completed"
                    | "item/agentMessage/delta"
                    | "item/commandExecution/outputDelta"
                    | "item/plan/delta"
                    | "model/rerouted"
                    | "error"
                    | "item/reasoning/textDelta"
                    | "item/reasoning/summaryTextDelta"
                    | "item/reasoning/summaryPartAdded"
            )
        ) {
            return;
        }
        // A busy or malicious peer cannot pin a whole transcript while the
        // history page is outstanding. Never publish a truncated replay.
        queue.bytes += frame.to_string().len();
        if queue.events.len() == 1024 || queue.bytes > 2 * 1024 * 1024 {
            queue.events.clear();
            queue.overflow = true;
            return;
        }
        queue.events.push((sequence, frame));
    }

    pub(crate) fn refuse_attachment(&mut self) -> Api<()> {
        let queue = self.attachment.queue.take().ok_or(STALE)?;
        self.attachment.failed = true;
        if queue.overflow {
            return Err(NATIVE);
        }
        for (_, event) in queue.events {
            self.apply(event["method"].as_str().unwrap(), &event["params"]);
        }
        Ok(())
    }

    pub(crate) fn complete_attachment(
        &mut self,
        data: &Value,
        settings: &Value,
        first: Api<Option<Snapshot>>,
        resume_seq: u64,
        turns_seq: u64,
    ) -> Api<()> {
        // The initial turn snapshot can arrive after its last checklist.
        // A completion already seen on the wire closes that earlier window.
        let head = first
            .as_ref()
            .ok()
            .and_then(Option::as_ref)
            .map(|s| &s.head);
        let active = head
            .filter(|h| h["status"] == "inProgress")
            .and_then(|h| h["id"].as_str());
        let mut steps = head
            .filter(|h| {
                matches!(
                    h["status"].as_str(),
                    Some("inProgress" | "completed" | "failed" | "interrupted")
                )
            })
            .and_then(|h| h["id"].as_str())
            .filter(|id| {
                !self.cached_turn(id).is_some_and(|t| {
                    matches!(
                        t["status"].as_str(),
                        Some("completed" | "failed" | "interrupted")
                    )
                })
            });
        let queue = self.attachment.queue.as_mut().ok_or(STALE)?;
        if queue.overflow {
            return Err(NATIVE);
        }
        let mut captured = Vec::new();
        if !queue.events.is_empty() {
            let covered = covered(first.as_ref().ok().and_then(Option::as_ref));
            captured.extend(covered.keys().map(|key| (*key).to_owned()));
            queue.events.retain_mut(|(seq, frame)| {
                if *seq <= turns_seq && frame["params"]["threadId"] == data["id"] {
                    let p = &frame["params"];
                    match frame["method"].as_str() {
                        Some("turn/completed") if steps.is_some_and(|id| p["turn"]["id"] == id) => {
                            steps = None
                        }
                        Some("turn/plan/updated") => {
                            return steps.is_some_and(|id| p["turnId"] == id);
                        }
                        Some("item/completed")
                            if p["item"]["type"] == "plan"
                                && active.is_some_and(|id| p["turnId"] == id) =>
                        {
                            return true;
                        }
                        _ => (),
                    }
                }
                keep_event(*seq, frame, &covered, resume_seq, turns_seq)
            });
        }
        // Prior callbacks belong to the verified instance, but precede
        // this new snapshot. Only this attempt's queue gets replayed below.
        if self.attachment.failed {
            self.observed_turn = false;
        }
        self.finish_attachment(data, first)?;
        // MCP requests replayed before resume have no turnId. Pin them to this
        // snapshot before applying any following turn/started notification.
        for req in self.pending.values_mut() {
            req.bind_turn(self.active.as_deref());
        }
        self.observe_settings(settings, true);
        self.tokens += 1;
        let queue = self.attachment.queue.take().ok_or(STALE)?;
        self.attachment = State::default();
        for (seq, event) in queue.events {
            let method = event["method"].as_str().unwrap();
            let p = &event["params"];
            if seq <= turns_seq && method == "turn/plan/updated" {
                self.checklist
                    .observe(&self.meta["id"], p["turnId"].as_str(), p);
                continue;
            }
            // Older prefetched turns still contribute to the input clock,
            // but replay must not recreate evicted entries as the latest turn.
            if let Some(id) = p["turnId"].as_str()
                && captured.iter().any(|t| t == id)
                && self.cached_turn(id).is_none()
            {
                match method {
                    "item/started" | "item/completed"
                        if matches!(
                            p["item"]["type"].as_str(),
                            Some("userMessage" | "agentMessage")
                        ) =>
                    {
                        if let Some(thread) = self.meta["id"].as_str() {
                            self.questions
                                .observe(thread, &p["item"], method == "item/completed");
                        }
                        self.preview
                            .notify(id, &p["item"], p, method == "item/completed");
                        continue;
                    }
                    "item/agentMessage/delta" => {
                        if let (Ok(key), Some(delta)) = (ident(&p["itemId"]), p["delta"].as_str()) {
                            self.preview.delta(id, key, delta);
                        }
                        continue;
                    }
                    "item/started" | "item/completed" => self.observe_item(id, &p["item"]),
                    _ => {}
                }
                continue;
            }
            self.apply(method, p);
        }
        Ok(())
    }
}

impl Book {
    pub(crate) fn cancel_attachment(&mut self, id: &str, attempt: Uuid) {
        if let Some(thread) = self
            .threads
            .get_mut(id)
            .filter(|t| t.owns_attachment(attempt))
        {
            if thread.attachment.failed {
                thread.attachment.queue = None;
            } else {
                self.threads.remove(id);
            }
            self.changed();
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn row() -> Value {
        json!({"id":"root","name":"now","status":{"type":"active"}})
    }

    #[test]
    fn attachment_keeps_steps_until_completion_and_only_authoritative_proposals() {
        for running in [true, false] {
            let mut t = Thread::new(&row());
            t.start_attachment(true).unwrap();
            let step = json!({"step":"核对","status":"completed"});
            let update = |steps: Value| json!({"method":"turn/plan/updated","params":{"threadId":"root","turnId":"t","plan":steps}});
            t.buffer(1, update(json!([step])));
            let mut item = json!({"id":"p","type":"plan","text":"native"});
            t.buffer(2,json!({"method":"item/completed","params":{"threadId":"root","turnId":"t","item":item}}));
            if !running {
                t.buffer(3,json!({"method":"turn/completed","params":{"threadId":"root","turn":{"id":"t","status":"completed"}}}));
                t.buffer(4, update(json!([])));
            } else {
                item["text"] = json!("partial");
            }
            let head =
                json!({"id":"t","status":if running{"inProgress"}else{"completed"},"items":[item]});
            t.complete_attachment(&row(), &Value::Null, Ok(Some(head.into())), 5, 5)
                .unwrap();
            let mut d = json!({});
            t.show_steps(&mut d);
            assert_eq!(d["plan"]["steps"], json!([step]));
            assert_eq!(d["proposal"]["text"], "native");
            assert_eq!(d["proposalPending"], false);
            assert!(t.summary()["proposalRevision"].is_string());
            assert!(!t.summary().to_string().contains("native"));
        }
    }

    #[test]
    fn expired_attempt_cannot_mutate_a_successor_or_revive_approval() {
        let mut book = Book::default();
        let mut thread = Thread::new(&row());
        let first = thread.start_attachment(true).unwrap();
        book.threads.insert("root".into(), thread);
        book.event(json!({"id":1,"method":"item/commandExecution/requestApproval","params":{"threadId":"root","turnId":"t","itemId":"command","command":"pwd"}}));
        assert_eq!(book.threads["root"].pending.len(), 1);
        book.event(
            json!({"method":"serverRequest/resolved","params":{"threadId":"root","requestId":1}}),
        );
        book.hide("root");
        let (_, mut thread) = book.held.remove("root").unwrap();
        assert!(!thread.attachment_pending());
        let second = thread.start_attachment(false).unwrap();
        book.threads.insert("root".into(), thread);
        book.cancel_attachment("root", first);
        let thread = book.threads.get_mut("root").unwrap();
        assert!(thread.owns_attachment(second));
        thread
            .complete_attachment(&row(), &Value::Null, Ok(None), 5, 5)
            .unwrap();
        assert!(thread.pending.is_empty());
        assert!(thread.attached);
    }

    #[test]
    fn resume_and_turns_use_independent_native_barriers() {
        let mut t = Thread::new(&row());
        t.start_attachment(true).unwrap();
        let event =
            |name: &str| json!({"method":"thread/name/updated","params":{"threadName":name}});
        let delta = |id: &str, text: &str| json!({"method":"item/agentMessage/delta","params":{"turnId":"t","itemId":id,"delta":text}});
        t.buffer(1, event("old"));
        t.buffer(3, event("new"));
        t.buffer(4, delta("a", "duplicate"));
        t.buffer(5, delta("b", "absent"));
        t.buffer(7, delta("b", "!"));
        let head = json!({"id":"t","status":"inProgress","items":[{"id":"a","type":"agentMessage","text":"native"}]});
        t.complete_attachment(&row(), &Value::Null, Ok(Some(head.into())), 2, 6)
            .unwrap();
        assert_eq!(t.summary()["title"], "new");
        let turns = t.live_turns();
        assert_eq!(turns[0]["items"][0]["text"], "native");
        assert_eq!(turns[0]["items"][1]["text"], "absent!");
    }

    #[test]
    fn prefetch_coverage_is_bound_to_each_turn() {
        let mut snapshot: Snapshot = json!({"id":"t","items":[{"id":"answer"}]}).into();
        snapshot.prior = vec![json!({"id":"prior","items":[{"id":"other"}]})];
        let rows = covered(Some(&snapshot));
        let delta = |turn: &str, id: &str| json!({"method":"item/agentMessage/delta","params":{"turnId":turn,"itemId":id,"delta":"x"}});
        assert!(!keep_event(2, &mut delta("t", "answer"), &rows, 1, 3));
        assert!(keep_event(2, &mut delta("prior", "answer"), &rows, 1, 3));
        assert!(!keep_event(2, &mut delta("prior", "other"), &rows, 1, 3));
        assert!(!keep_event(2, &mut delta("unknown", "answer"), &rows, 1, 3));
        assert!(keep_event(4, &mut delta("t", "answer"), &rows, 1, 3));
    }

    #[test]
    fn missing_items_from_prefetch_do_not_evict_the_live_head() {
        let mut t = Thread::new(&row());
        t.start_attachment(true).unwrap();
        let mut snapshot: Snapshot = json!({"id":"head","status":"inProgress","items":[]}).into();
        snapshot.prior = vec![
            json!({"id":"prior","status":"completed","items":[]}),
            json!({"id":"old","status":"completed","items":[]}),
        ];
        t.buffer(2,json!({"method":"item/completed","params":{"turnId":"old","item":{"type":"userMessage","id":"u","content":[{"type":"text","text":"before"}],"startedAtMs":27000}}}));
        t.complete_attachment(&row(), &Value::Null, Ok(Some(snapshot)), 1, 3)
            .unwrap();
        assert_eq!(t.last_input(), Some(27.0));
        assert_eq!(t.last_turn(), Some("head"));
        assert_eq!(t.live_turns()[0]["id"], "prior");
    }

    #[test]
    fn file_patch_conflicts_are_not_actionable() {
        let change =
            |text: &str| json!([{"path":"sample.txt","kind":{"type":"update"},"diff":text}]);
        let event = |text: &str| json!({"method":"item/fileChange/patchUpdated","params":{"threadId":"root","turnId":"t","itemId":"patch","changes":change(text)}});
        let request=crate::interaction::Request::parse(&json!({"id":5,"method":"item/fileChange/requestApproval","params":{"threadId":"root","turnId":"t","itemId":"patch"}})).unwrap();
        for (snapshot, after, expected) in [
            (None, false, Some("final")),
            (Some("final"), false, Some("final")),
            (Some("different"), false, None),
            (Some("different"), true, Some("newer")),
        ] {
            let mut t = Thread::new(&row());
            t.start_attachment(true).unwrap();
            t.buffer(1, event("first"));
            t.buffer(2, event("final"));
            if after {
                t.buffer(4, event("newer"));
            }
            let items = snapshot
                .into_iter()
                .map(|diff| json!({"type":"fileChange","id":"patch","changes":change(diff)}))
                .collect::<Vec<_>>();
            let head = json!({"id":"t","status":"inProgress","items":items});
            t.complete_attachment(&row(), &Value::Null, Ok(Some(head.into())), 1, 3)
                .unwrap();
            let view = t.context(&request);
            if let Some(text) = expected {
                assert!(view["diff"].as_str().unwrap().contains(text));
            } else {
                assert_eq!(view["contextIncomplete"], true);
                assert!(
                    !view["options"]
                        .as_array()
                        .unwrap()
                        .iter()
                        .any(|v| v == "accept")
                );
            }
        }
    }

    #[test]
    fn retry_floor_and_replay_overflow_fail_closed() {
        let mut thread = Thread::new(&row());
        let start = Instant::now();
        thread.start_attachment(true).unwrap();
        assert!(thread.attachment.retry.unwrap() >= start + Duration::from_secs(5));
        thread.refuse_attachment().unwrap();
        assert!(thread.start_attachment(true).is_err());
        assert!(!thread.can_input());
        thread.attachment.retry = Some(Instant::now());
        thread.start_attachment(true).unwrap();
        for seq in 1..=1025 {
            thread.buffer(
                seq,
                json!({"method":"thread/name/updated","params":{"threadName":"skip"}}),
            );
        }
        assert!(
            thread
                .complete_attachment(&row(), &Value::Null, Ok(None), 1, 1)
                .is_err()
        );
        assert!(!thread.attached);
        assert_eq!(thread.summary()["title"], "now");
    }

    #[test]
    fn input_clock_survives_eviction_fallback_and_newer_tool_times() {
        let mut t = Thread::new(&row());
        t.apply("turn/started",&json!({"turn":{"id":"one","startedAt":44.5,"items":[{"id":"a","type":"userMessage","content":[]}]}}));
        assert_eq!(t.last_input(), Some(44.5));
        t.apply("item/started",&json!({"turnId":"one","item":{"id":"b","type":"userMessage","content":[],"startedAtMs":54000},"startedAtMs":55000}));
        t.apply("item/completed",&json!({"turnId":"one","item":{"id":"b","type":"userMessage","content":[]},"completedAtMs":65000}));
        for id in 0..1001 {
            t.apply(
                "turn/started",
                &json!({"turn":{"id":id.to_string(),"startedAt":id+100,"items":[]}}),
            );
        }
        t.apply("item/completed",&json!({"turnId":"1000","item":{"id":"tool","type":"commandExecution","completedAtMs":1800000}}));
        t.update(&json!({"id":"root","updatedAt":3000}));
        assert_eq!(t.last_input(), Some(55.0));
        assert_eq!(t.summary()["updatedAt"].as_f64(), Some(3000.0));
    }
}
