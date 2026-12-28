//! One buffer per resume attempt. Callback identities and resolutions belong
//! to the live thread, never to a snapshot that may be older than the callback.
use super::{Book, Thread, ident};
use crate::{
    rpc::NATIVE,
    web::{Api, STALE},
};
use serde_json::Value;
use std::time::Duration;
use tokio::time::Instant;
use uuid::Uuid;

#[derive(Default)]
pub(super) struct State {
    verified: bool,
    failed: bool,
    retry: Option<Instant>,
    queue: Option<Queue>,
}

struct Queue {
    attempt: Uuid,
    events: Vec<(u64, Value)>,
    bytes: usize,
    overflow: bool,
}

impl Thread {
    /// A scan-verified loaded row is visible during replay. An explicit
    /// restore of saved history isn't a loaded row until it succeeds.
    pub(crate) fn discovered(&self) -> bool {
        self.attached || self.attachment.verified
    }

    pub(crate) fn attachment_pending(&self) -> bool {
        self.attachment.queue.is_some()
    }

    pub(super) fn abandon_attachment(&mut self) {
        self.attachment.queue = None;
    }

    pub(super) fn attach_note(&self) -> &'static str {
        if self.attachment.failed {
            "尚未能订阅实时记录；新会话首次消息落盘后会自动重试。"
        } else {
            ""
        }
    }

    pub(crate) fn retry_ready(&self) -> bool {
        !self.attached
            && !self.attachment_pending()
            && self.attachment.retry.is_none_or(|at| at <= Instant::now())
    }

    pub(crate) fn start_attachment(&mut self, automatic: bool) -> Api<Uuid> {
        if self.attached || self.attachment_pending() || (automatic && !self.retry_ready()) {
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

    pub(super) fn buffer(&mut self, sequence: u64, frame: Value) {
        let Some(queue) = &mut self.attachment.queue else {
            return;
        };
        if queue.overflow
            || !matches!(
                frame["method"].as_str(),
                Some(
                    "thread/name/updated"
                        | "thread/settings/updated"
                        | "thread/status/changed"
                        | "turn/started"
                        | "turn/completed"
                        | "item/started"
                        | "item/completed"
                        | "item/agentMessage/delta"
                )
            )
        {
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
        first: Api<Option<Value>>,
        resume_seq: u64,
        turns_seq: u64,
    ) -> Api<()> {
        let queue = self.attachment.queue.as_mut().ok_or(STALE)?;
        if queue.overflow {
            return Err(NATIVE);
        }
        let head = first.as_ref().ok().and_then(Option::as_ref);
        queue.events.retain(|(seq, frame)| {
            let method = frame["method"].as_str().unwrap();
            if method.starts_with("thread/") {
                return *seq > resume_seq;
            }
            if *seq > turns_seq {
                return true;
            }
            // A message missing from the history page can arrive between
            // its capture and its response. Never append a duplicate delta.
            let p = &frame["params"];
            if !method.starts_with("item/") || p["item"]["type"] == "fileChange" {
                return false;
            }
            let Ok(id) = ident(&p["itemId"]).or_else(|_| ident(&p["item"]["id"])) else {
                return false;
            };
            head.is_some_and(|t| {
                t["id"] == p["turnId"]
                    && t["items"]
                        .as_array()
                        .is_none_or(|items| !items.iter().any(|item| item["id"] == id))
            })
        });
        // An earlier failed subscription may have delivered live items.
        // Rebuild the bounded window, but do not reset the input clock.
        if self.attachment.failed {
            self.turns.clear();
            self.active = None;
            self.started = None;
            self.quota_failure_turn = None;
            self.observed_turn = false;
            self.preview.reset_window();
        }
        self.finish_attachment(data, first)?;
        let queue = self.attachment.queue.take().ok_or(STALE)?;
        self.attachment = State::default();
        for (_, event) in queue.events {
            self.apply(event["method"].as_str().unwrap(), &event["params"]);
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
        thread.complete_attachment(&row(), Ok(None), 5, 5).unwrap();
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
        t.complete_attachment(&row(), Ok(Some(head)), 2, 6).unwrap();
        assert_eq!(t.summary()["title"], "new");
        let turns = t.live_turns();
        assert_eq!(turns[0]["items"][0]["text"], "native");
        assert_eq!(turns[0]["items"][1]["text"], "absent!");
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
        assert!(thread.complete_attachment(&row(), Ok(None), 1, 1).is_err());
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
