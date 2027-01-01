//! Retain display items independently of the live two-turn projection.
use super::{Thread, cache, content_version, failure, ident, notice};
use crate::catalog::history::projection::{self, timestamp};
use serde_json::{Value, json};

const TEXT_LIMIT: usize = 30_000;

fn terminal(status: &Value) -> bool {
    matches!(
        status.as_str(),
        Some("completed" | "failed" | "interrupted")
    )
}

// Optional native strings are not permitted to dominate protected entries.
fn cached(raw: &Value) -> Option<Value> {
    let mut row = projection::cached(raw).ok()??;
    for key in ["clientId", "status"] {
        if row[key]
            .as_str()
            .is_some_and(|text| text.chars().count() > 256)
        {
            row.as_object_mut().unwrap().remove(key);
        }
    }
    Some(row)
}

fn put(old: &mut Value, mut row: Value, start: bool) -> bool {
    if old.is_null() {
        *old = row;
        return true;
    }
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

    pub(super) fn absorb(&mut self, id: &str, native: &Value, status: &str, discover: bool) {
        self.preview.observe_turn(id, native);
        let reorder =
            self.cached_turn(id).is_none() || self.turns.back().is_some_and(|t| t["id"] == id);
        let items = native["items"].as_array().map_or(&[][..], Vec::as_slice);
        for raw in items {
            self.observe_item(id, raw);
            if let Some(thread) = self.meta["id"].as_str() {
                self.questions
                    .observe_ordered(thread, raw, discover, reorder);
            }
        }
        self.turns.edit(id, |turn| {
            let status = if status.len() <= 128 {
                status
            } else {
                "unknown"
            };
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
                turn["failureMessage"] = json!(failure(native));
            } else {
                turn.as_object_mut().unwrap().remove("failureMessage");
            }
            for raw in items {
                let Some(row) = cached(raw) else {
                    continue;
                };
                let rows = turn["items"].as_array_mut().unwrap();
                if let Some(old) = rows.iter_mut().find(|old| old["id"] == row["id"]) {
                    put(old, row, false);
                } else {
                    rows.push(row);
                    if rows.len() > cache::PER_TURN {
                        cache::discard(turn, &self.pending);
                    }
                }
            }
            if terminal(&turn["status"]) {
                for item in turn["items"].as_array_mut().unwrap() {
                    if matches!(item["type"].as_str(), Some("agentMessage" | "plan"))
                        && (item["status"].is_null() || item["status"] == "inProgress")
                    {
                        item["status"] = json!(status);
                    }
                }
            }
        });
        self.prune_cache(id);
    }

    pub(super) fn received_item(&mut self, p: &Value, complete: bool) -> bool {
        let raw = &p["item"];
        let Ok(turn) = ident(&p["turnId"]) else {
            return false;
        };
        let Ok(id) = ident(&raw["id"]) else {
            return false;
        };
        if raw["type"] == "plan" && p["threadId"] != self.meta["id"] {
            return false;
        }
        self.observe_item(turn, raw);
        if let Some(thread) = self.meta["id"].as_str() {
            self.questions.observe(thread, raw, complete);
        }
        let Some(mut row) = cached(raw) else {
            return raw["type"] == "fileChange"
                || raw["type"] == "userMessage"
                || (complete && raw["delivery"] == "async");
        };
        if raw["type"] == "plan" && self.live_current.as_deref() == Some(turn) {
            let repeated = self
                .cached_turn(turn)
                .and_then(|t| t["items"].as_array())
                .is_some_and(|rows| {
                    rows.iter()
                        .any(|i| i["id"] == id && i["status"] == "completed")
                });
            if complete {
                if self
                    .checklist
                    .proposals
                    .complete(&self.meta["id"], turn, raw, repeated)
                {
                    self.checklist.refresh();
                }
            } else if !repeated {
                self.checklist.proposals.start(turn, id);
            }
        }
        if matches!(raw["type"].as_str(), Some("agentMessage" | "plan")) {
            row["status"] = json!(if complete { "completed" } else { "inProgress" });
        }
        for key in ["startedAtMs", "completedAtMs"] {
            if let Some(value) = timestamp(&p[key]) {
                row[key] = json!(value);
            }
        }
        if self.turns.item(turn, id, |old| put(old, row, !complete)) {
            self.preview.notify(turn, raw, p, complete);
        }
        self.prune_cache(turn);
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
        if field == "text"
            && self
                .cached_turn(turn)
                .is_some_and(|live| terminal(&live["status"]))
        {
            return false;
        }
        let changed = self.turns.item(turn, id, |row| {
            if row.is_null() {
                *row = json!({"id":id,"type":kind,"text":"","status":"inProgress"});
            }
            if row["type"] != kind
                || !row["completedAtMs"].is_null()
                || row["status"] == "completed"
            {
                return false;
            }
            // Snapshots may omit status. Only an accepted text delta can
            // establish that the reply or plan is streaming. Never infer
            // a command's lifecycle from its output.
            if field == "text" && row["status"] != "inProgress" {
                row["status"] = json!("inProgress");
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
                let version = content_version(row["contentVersion"].as_str().unwrap_or(id), delta);
                row["contentVersion"] = json!(version);
            }
            true
        });
        if changed {
            if kind == "plan" && self.live_current.as_deref() == Some(turn) {
                self.checklist.proposals.start(turn, id)
            }
            self.prune_cache(turn);
            if kind == "agentMessage" {
                self.preview.delta(turn, id, delta);
            }
        }
        changed
    }
}
