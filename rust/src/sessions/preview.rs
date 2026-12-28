//! Chat metadata lives longer than the two-turn WebSocket window. Retain
//! bounded snippets and opaque versions, never a second copy of the transcript.
use super::ident;
use blake2::{Blake2s, Digest, digest::consts::U12};
use serde_json::{Value, json};
use std::collections::VecDeque;

const MAX_ITEMS: usize = 1000;
const MAX_TURN_ITEMS: usize = 250;

#[derive(Default)]
pub(super) struct Recent {
    turns: VecDeque<Turn>,
    count: usize,
    pub(super) last_input: Option<f64>,
}

struct Turn {
    id: String,
    started: Option<f64>,
    completed: Option<f64>,
    messages: VecDeque<Message>,
    closed: bool,
}

#[derive(Default)]
struct Message {
    id: String,
    version: Option<String>,
    preview: String,
    chars: usize,
    space: bool,
    length: usize,
    started: Option<u64>,
    completed: Option<u64>,
    closed: bool,
}

fn timestamp(value: &Value) -> Option<u64> {
    value.as_u64().filter(|v| *v <= 8_640_000_000_000_000)
}

pub(crate) fn content_version(previous: &str, text: &str) -> String {
    let mut hash = Blake2s::<U12>::new();
    hash.update(previous.as_bytes());
    hash.update([0]);
    hash.update(text.as_bytes());
    crate::crypto::hex(&hash.finalize())
}

impl Message {
    fn append(&mut self, text: &str, agent: bool) {
        if agent {
            self.version = Some(content_version(
                self.version.as_ref().unwrap_or(&self.id),
                text,
            ));
        }
        // Python's " ".join(text[:30000].split())[:160], including a space
        // across delta boundaries, without scanning an unbounded suffix.
        for c in text.chars() {
            if self.length == 30000 || self.chars == 160 {
                break;
            }
            self.length += 1;
            if c.is_whitespace() || ('\u{1c}'..='\u{1f}').contains(&c) {
                self.space = self.chars > 0;
                continue;
            }
            if self.space {
                self.preview.push(' ');
                self.space = false;
                self.chars += 1;
                if self.chars == 160 {
                    break;
                }
            }
            self.preview.push(c);
            self.chars += 1;
        }
    }

    fn time(&self) -> Option<f64> {
        let ms = if self.version.is_some() {
            self.completed.or(self.started)
        } else {
            self.started.or(self.completed)
        };
        ms.map(|v| v as f64 / 1000.0)
    }
}

impl Recent {
    pub(super) fn reset_window(&mut self) {
        self.turns.clear();
        self.count = 0;
    }

    fn turn(&mut self, id: &str) -> &mut Turn {
        if let Some(index) = self.turns.iter().rposition(|t| t.id == id) {
            return &mut self.turns[index];
        }
        // Empty turns still establish ordering for late notifications.
        if self.turns.len() == MAX_ITEMS {
            self.count -= self.turns.pop_front().unwrap().messages.len();
        }
        self.turns.push_back(Turn {
            id: id.into(),
            started: None,
            completed: None,
            messages: VecDeque::new(),
            closed: false,
        });
        self.turns.back_mut().unwrap()
    }

    fn message(&mut self, turn: &str, id: &str) -> &mut Message {
        let items = &mut self.turn(turn).messages;
        if let Some(index) = items.iter().rposition(|m| m.id == id) {
            return &mut self.turn(turn).messages[index];
        }
        if items.len() == MAX_TURN_ITEMS {
            items.pop_front();
        } else if self.count == MAX_ITEMS {
            self.turns
                .iter_mut()
                .find(|t| !t.messages.is_empty())
                .unwrap()
                .messages
                .pop_front();
        } else {
            self.count += 1;
        }
        let items = &mut self.turn(turn).messages;
        items.push_back(Message {
            id: id.into(),
            ..Default::default()
        });
        items.back_mut().unwrap()
    }

    pub(super) fn observe_turn(&mut self, id: &str, native: &Value) {
        let turn = self.turn(id);
        turn.started = native["startedAt"]
            .as_f64()
            .filter(|v| *v >= 0.0 && v.is_finite())
            .or(turn.started);
        turn.completed = native["completedAt"]
            .as_f64()
            .filter(|v| *v >= 0.0 && v.is_finite())
            .or(turn.completed);
        turn.closed = matches!(
            native["status"].as_str(),
            Some("completed" | "failed" | "interrupted")
        );
        if let Some(items) = native["items"].as_array() {
            for item in items {
                self.observe(id, item, false);
            }
        }
    }

    pub(super) fn observe(&mut self, turn: &str, row: &Value, closed: bool) {
        self.notify(turn, row, &Value::Null, closed)
    }

    pub(super) fn notify(&mut self, turn: &str, row: &Value, envelope: &Value, closed: bool) {
        let Ok(id) = ident(&row["id"]) else { return };
        let agent = row["type"] == "agentMessage";
        if !agent && row["type"] != "userMessage" {
            return;
        }
        let start = self.turn(turn).started;
        let timing = |field: &str| timestamp(&envelope[field]).or_else(|| timestamp(&row[field]));
        let m = self.message(turn, id);
        // A replay of an existing id can fill a gap, never replace a
        // producer timestamp with a later completion or a turn fallback.
        m.started = m.started.or_else(|| timing("startedAtMs"));
        m.completed = m.completed.or_else(|| timing("completedAtMs"));
        m.closed = closed || row["status"] == "completed";
        m.preview.clear();
        m.space = false;
        m.chars = 0;
        m.length = 0;
        m.version = None;
        if agent {
            m.append(row["text"].as_str().unwrap_or_default(), true);
        } else if let Some(answer) = super::answer_preview(row) {
            m.append(&answer, false);
        } else if let Some(parts) = row["content"].as_array() {
            for (index, part) in parts.iter().enumerate() {
                if index > 0 {
                    m.append("\n", false);
                }
                match part["type"].as_str() {
                    Some("text") => m.append(part["text"].as_str().unwrap_or_default(), false),
                    Some("image") => m.append("[image]", false),
                    Some("localImage") => m.append("[localImage]", false),
                    _ => m.append("[附件]", false),
                }
            }
        }
        if !agent && let Some(at) = m.time().or(start) {
            self.last_input = Some(self.last_input.unwrap_or(0.0).max(at));
        }
    }

    pub(super) fn activity(&self, mut updated: f64) -> f64 {
        for turn in self.turns.iter().rev() {
            updated = updated
                .max(turn.started.unwrap_or_default())
                .max(turn.completed.unwrap_or_default());
            if turn
                .messages
                .iter()
                .any(|m| m.version.is_some() && m.length > 0)
            {
                break;
            }
        }
        updated
    }

    pub(super) fn delta(&mut self, turn: &str, id: &str, delta: &str) -> bool {
        if self.turn(turn).closed {
            return false;
        }
        let m = self.message(turn, id);
        if m.closed || m.completed.is_some() || (m.length != 0 && m.version.is_none()) {
            return false;
        }
        m.append(delta, true);
        true
    }

    pub(super) fn summary(&self) -> (Value, Option<f64>, Option<&str>) {
        let mut items = self
            .turns
            .iter()
            .rev()
            .flat_map(|t| t.messages.iter().rev())
            .filter(|m| m.length > 0);
        let Some(last) = items.next() else {
            return (Value::Null, None, None);
        };
        let version = last
            .version
            .as_deref()
            .or_else(|| items.find_map(|m| m.version.as_deref()));
        (
            json!({"role":if last.version.is_some() {"agent"}else{"user"},"preview":last.preview}),
            last.time(),
            version,
        )
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::sessions::Thread;

    #[test]
    fn index_is_a_title_fallback_not_a_message() {
        let mut thread = Thread::new(&json!({"id":"s","preview":"old\nindex"}));
        let summary = thread.summary();
        assert_eq!(summary["title"], "old\nindex");
        for key in ["lastMessage", "lastAgentVersion", "lastMessageAt"] {
            assert!(summary[key].is_null());
        }
        let name = "项目".repeat(61);
        assert!(thread.apply(
            "thread/name/updated",
            &json!({"threadId":"s","threadName":name})
        ));
        assert_eq!(thread.summary()["title"], "项目".repeat(60));
        thread.update(&json!({"id":"s","name":""}));
        assert_eq!(thread.summary()["title"], "新会话");
    }

    #[test]
    fn reference_versions_and_timestamps_survive_user_and_tool_items() {
        let mut thread = Thread::new(&json!({"id":"s"}));
        thread
            .seed(&json!({"id":"turn","status":"inProgress","items":[
                {"id":"message","type":"agentMessage","text":"Initial","startedAtMs":20001}
            ]}))
            .unwrap();
        // Reference vectors from hashlib.blake2s with a 12-byte digest.
        assert_eq!(
            thread.summary()["lastAgentVersion"],
            "abb7f5ec09411831279b6aed"
        );
        assert_eq!(thread.summary()["lastMessageAt"], 20.001);
        let delta = json!({"turnId":"turn","itemId":"message","delta":" update"});
        assert!(thread.apply("item/agentMessage/delta", &delta));
        let view = thread.summary();
        assert_eq!(view["lastMessage"]["preview"], "Initial update");
        assert_eq!(view["lastAgentVersion"], "c3a240469608ad7663380099");
        assert!(thread.apply(
            "item/completed",
            &json!({"turnId":"turn","item":{
            "id":"message","type":"agentMessage","text":"Final","completedAtMs":21001}})
        ));
        assert!(!thread.apply("item/agentMessage/delta", &delta));
        assert!(thread.apply(
            "item/completed",
            &json!({"turnId":"turn","item":{
            "id":"cmd","type":"commandExecution","command":"no","completedAtMs":99000}})
        ));
        let version = "c0b214644eb81ee1199e8b95";
        let view = thread.summary();
        assert_eq!(
            view["lastMessage"],
            json!({"role":"agent","preview":"Final"})
        );
        assert_eq!(view["lastAgentVersion"], version);
        assert_eq!(view["lastMessageAt"], 21.001);
        for i in 0..20 {
            assert!(thread.apply("item/completed",&json!({"turnId":"turn","item":{
                "id":format!("u{i}"),"type":"userMessage","startedAtMs":32001,"completedAtMs":33000,
                "content":[{"type":"text","text":"  一\n\n  二 "},{"type":"image","url":"hidden"}]}})));
        }
        let view = thread.summary();
        assert_eq!(
            view["lastMessage"],
            json!({"role":"user","preview":"一 二 [image]"})
        );
        assert_eq!(view["lastMessageAt"], 32.001);
        assert_eq!(view["lastAgentVersion"], version);
        assert_eq!(
            thread.cached_turn("turn").unwrap()["items"][0]["contentVersion"],
            version
        );
    }

    #[test]
    fn snippets_follow_native_order_and_hash_the_uncropped_body() {
        let mut recent = Recent::default();
        recent.observe(
            "one",
            &json!({"id":"message","type":"agentMessage","text":"汉".repeat(30001)}),
            false,
        );
        let (view, at, version) = recent.summary();
        assert_eq!(view["preview"], "汉".repeat(160));
        assert_eq!(version, Some("9a6ad0072a9b9d67eeac6770"));
        assert_eq!(at, None);
        recent.observe("two",&json!({"id":"user","type":"userMessage","startedAtMs":-1,"completedAtMs":8640000000000001_u64,"content":[{"type":"text","text":"next"}]}),true);
        recent.observe(
            "one",
            &json!({"id":"message","type":"agentMessage","text":"Final"}),
            true,
        );
        let (view, at, version) = recent.summary();
        assert_eq!(view["preview"], "next");
        assert_eq!(at, None);
        assert_eq!(version, Some("c0b214644eb81ee1199e8b95"));
        assert!(recent.delta("three", "a", " 一  "));
        assert!(recent.delta("three", "a", "\t二"));
        assert_eq!(recent.summary().0["preview"], "一 二");
    }
}
