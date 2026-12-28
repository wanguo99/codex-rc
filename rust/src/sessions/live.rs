//! Keep two bounded, display-only windows. Projection on each selected
//! socket controls whether activity and text are actually transmitted.
use super::{Thread, ident, notice};
use crate::catalog::history::projection::{cached, timestamp};
use serde_json::{Value, json};

const PER_TURN: usize = 250;
const TEXT_LIMIT: usize = 30_000;

fn terminal(status: &Value) -> bool {
    matches!(
        status.as_str(),
        Some("completed" | "failed" | "interrupted")
    )
}

fn insert(turn: &mut Value, item: Value) {
    let rows = turn["items"].as_array_mut().unwrap();
    if rows.len() == PER_TURN {
        rows.remove(0);
        turn["truncatedItems"] = json!(true);
    }
    turn["items"].as_array_mut().unwrap().push(item);
}

fn put(turn: &mut Value, mut row: Value, start: bool) -> bool {
    let Some(old) = turn["items"]
        .as_array_mut()
        .unwrap()
        .iter_mut()
        .find(|v| v["id"] == row["id"])
    else {
        insert(turn, row);
        return true;
    };
    if old["type"] != row["type"] {
        return false;
    }
    let late = start
        && (!old["completedAtMs"].is_null()
            || old["status"] == "completed"
            || old["text"].as_str().unwrap_or_default().len()
                > row["text"].as_str().unwrap_or_default().len());
    for key in ["startedAtMs", "completedAtMs", "clientId"] {
        if !old[key].is_null() {
            row[key] = old[key].clone();
        }
        if late && !row[key].is_null() {
            old[key] = row[key].clone();
        }
    }
    if !late {
        *old = row;
    }
    !late
}

impl Thread {
    pub(crate) fn recent_turns(&self) -> impl DoubleEndedIterator<Item = &Value> {
        self.turns.iter()
    }

    pub(crate) fn confirm_creation(&mut self) {
        if self.turns.is_empty() && self.last_input().is_none() {
            self.initial_created.get_or_insert_with(crate::store::now);
        }
    }

    pub(crate) fn projected_active(&self) -> Option<&str> {
        self.live_current.as_deref()
    }

    pub(crate) fn retry_progress(&self) -> Option<&str> {
        self.retry.as_deref()
    }

    pub(super) fn progress(&mut self, method: &str, p: &Value) -> bool {
        if self.projected_active().is_none_or(|id| p["turnId"] != id) {
            return false;
        }
        let next = if method == "error" {
            match p["willRetry"].as_bool() {
                Some(true) => Some(notice::retry(&p["error"]["message"])),
                Some(false) => None,
                None => return false,
            }
        } else if matches!(
            method,
            "item/agentMessage/delta"
                | "item/plan/delta"
                | "item/reasoning/textDelta"
                | "item/reasoning/summaryTextDelta"
                | "item/reasoning/summaryPartAdded"
        ) || (matches!(method, "item/started" | "item/completed")
            && matches!(
                p["item"]["type"].as_str(),
                Some("agentMessage" | "reasoning" | "plan")
            ))
        {
            None
        } else {
            return false;
        };
        if self.retry == next {
            return false;
        }
        self.retry = next;
        self.tokens += 1;
        true
    }

    pub(super) fn absorb(&mut self, id: &str, native: &Value, status: &str) {
        self.preview.observe_turn(id, native);
        let turn = self.current(id);
        turn["status"] = json!(status);
        for key in ["startedAt", "completedAt", "durationMs"] {
            if native[key].is_i64() {
                turn[key] = native[key].clone();
            }
        }
        if native["truncatedItems"] == true {
            turn["truncatedItems"] = json!(true);
        }
        if status == "failed" {
            turn["failureMessage"] = json!(notice::failure(native));
        } else {
            turn.as_object_mut().unwrap().remove("failureMessage");
        }
        if let Some(items) = native["items"].as_array() {
            for raw in items {
                self.observe_item(id, raw);
                if ident(&raw["id"]).is_ok()
                    && let Ok(Some(mut row)) = cached(raw)
                {
                    row.as_object_mut().unwrap().remove("contentVersion");
                    put(self.current(id), row, false);
                }
            }
        }
        let turn = self.current(id);
        if terminal(&turn["status"]) {
            for item in turn["items"].as_array_mut().unwrap() {
                if matches!(item["type"].as_str(), Some("agentMessage" | "plan"))
                    && (item["status"].is_null() || item["status"] == "inProgress")
                {
                    item["status"] = json!(status);
                }
            }
        }
    }

    pub(super) fn received_item(&mut self, p: &Value, complete: bool) -> bool {
        let raw = &p["item"];
        let Ok(turn) = ident(&p["turnId"]) else {
            return false;
        };
        if ident(&raw["id"]).is_err() || (raw["type"] == "plan" && p["threadId"] != self.meta["id"])
        {
            return false;
        }
        self.observe_item(turn, raw);
        let Ok(Some(mut row)) = cached(raw) else {
            return raw["type"] == "fileChange";
        };
        row.as_object_mut().unwrap().remove("contentVersion");
        if matches!(raw["type"].as_str(), Some("agentMessage" | "plan")) {
            row["status"] = json!(if complete { "completed" } else { "inProgress" });
        }
        for key in ["startedAtMs", "completedAtMs"] {
            if let Some(value) = timestamp(&p[key]) {
                row[key] = json!(value);
            }
        }
        if put(self.current(turn), row, !complete) {
            self.preview.notify(turn, raw, p, complete);
        }
        true
    }

    pub(super) fn append_delta(&mut self, method: &str, p: &Value) -> bool {
        let (Ok(turn), Ok(id), Some(delta)) = (
            ident(&p["turnId"]),
            ident(&p["itemId"]),
            p["delta"].as_str(),
        ) else {
            return false;
        };
        let (kind, field, trunc) = match method {
            "item/agentMessage/delta" => ("agentMessage", "text", "truncatedText"),
            "item/plan/delta" if p["threadId"] == self.meta["id"] => {
                ("plan", "text", "truncatedText")
            }
            "item/commandExecution/outputDelta" => {
                ("commandExecution", "output", "truncatedOutput")
            }
            _ => return false,
        };
        let live = self.current(turn);
        if field == "text" && terminal(&live["status"]) {
            return false;
        }
        let pos = live["items"]
            .as_array()
            .unwrap()
            .iter()
            .position(|v| v["id"] == id);
        let index = match pos {
            Some(i) => i,
            None => {
                insert(
                    live,
                    json!({"id":id,"type":kind,"text":"","status":"inProgress"}),
                );
                live["items"].as_array().unwrap().len() - 1
            }
        };
        let row = &mut live["items"][index];
        if row["type"] != kind || !row["completedAtMs"].is_null() || row["status"] == "completed" {
            return false;
        }
        if row[trunc] != true {
            let mut text = match row[field].take() {
                Value::String(text) => text,
                _ => String::new(),
            };
            let room = TEXT_LIMIT.saturating_sub(text.chars().count());
            if let Some((end, _)) = delta.char_indices().nth(room) {
                text.push_str(&delta[..end]);
                row[trunc] = json!(true);
                row["truncated"] = json!(true);
            } else {
                text.push_str(delta);
            }
            row[field] = Value::String(text);
        }
        if kind == "agentMessage" {
            self.preview.delta(turn, id, delta);
        }
        true
    }
}
