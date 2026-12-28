//! Final proposal text comes from a complete native item, never a concatenated delta.
use super::{Snapshot, ident};
use crate::crypto::{ascii_json, sha256};
use icu_properties::{
    CodePointMapData,
    props::{GeneralCategory, GeneralCategoryGroup as G},
};
use serde::Serialize;
use serde_json::{Value, json};

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct Proposal {
    turn_id: String,
    item_id: String,
    text: String,
    truncated: bool,
    revision: Option<String>,
}

#[derive(Default)]
pub(super) struct Proposals {
    accepted: Option<Proposal>,
    live: Option<Proposal>,
    pending: Option<(String, String)>,
}

fn digest(value: impl Serialize) -> String {
    sha256(ascii_json(&serde_json::to_string(&value).expect("proposal fields")).as_bytes())
}
fn valid(id: &str) -> bool {
    let m = CodePointMapData::<GeneralCategory>::new();
    !id.is_empty()
        && id.trim() == id
        && id.chars().take(129).count() <= 128
        && !id
            .chars()
            .any(|c| c != ' ' && (G::Other.contains(m.get(c)) || G::Separator.contains(m.get(c))))
}
fn last(t: &Value) -> Option<&Value> {
    if t["itemsView"] == "summary" {
        return None;
    }
    t["items"]
        .as_array()?
        .iter()
        .rev()
        .find(|i| i["type"] == "plan")
}

fn snapshot(thread: &Value, turn: &str, i: &Value) -> Option<Proposal> {
    let key = i["id"].as_str()?;
    if i["type"] != "plan"
        || (!i["status"].is_null() && i["status"] != "completed")
        || !valid(turn)
        || !valid(key)
    {
        return None;
    }
    let raw = i["text"].as_str()?;
    let text: String = raw.chars().take(30_000).collect();
    if text.trim().is_empty() || text.contains('\0') {
        return None;
    }
    let truncated = raw.len() != text.len()
        || ["truncated", "truncatedText"]
            .iter()
            .any(|&k| !matches!(i.get(k), None | Some(Value::Null | Value::Bool(false))));
    let revision = (!truncated).then(|| digest((thread, &text)));
    Some(Proposal {
        turn_id: turn.into(),
        item_id: key.into(),
        text,
        truncated,
        revision,
    })
}

impl Proposals {
    fn shown(&self) -> Option<&Proposal> {
        self.live.as_ref().or(self.accepted.as_ref())
    }
    pub(super) fn pending(&self) -> bool {
        self.pending.is_some()
    }
    pub(super) fn revision(&self) -> Option<&str> {
        if self.pending() {
            return None;
        }
        self.shown()?.revision.as_deref()
    }
    pub(super) fn combined(&self, steps: Option<String>) -> Option<String> {
        match self.shown() {
            Some(v) => Some(digest((steps, v, Value::Null))),
            None => steps,
        }
    }
    pub(super) fn show(&self, out: &mut Value) {
        out["proposal"] = json!(self.shown());
        out["proposalPending"] = json!(self.pending());
    }
    pub(super) fn start(&mut self, turn: &str, key: &str) {
        if self
            .live
            .as_ref()
            .is_some_and(|v| v.turn_id == turn && v.item_id == key)
            || self
                .pending
                .as_ref()
                .is_some_and(|(t, i)| t == turn && i == key)
        {
            return;
        }
        if valid(turn) && valid(key) {
            self.pending = Some((turn.into(), key.into()));
        }
    }
    pub(super) fn complete(&mut self, thread: &Value, turn: &str, i: &Value, repeat: bool) -> bool {
        if self
            .pending
            .as_ref()
            .is_some_and(|(t, k)| t != turn || i["id"] != k.as_str())
            || repeat
                && self
                    .live
                    .as_ref()
                    .is_some_and(|v| i["id"] != v.item_id.as_str())
        {
            return false;
        }
        let Some(v) = snapshot(thread, turn, i) else {
            return false;
        };
        self.pending = None;
        self.live = Some(v);
        true
    }
    pub(super) fn turn(&mut self, thread: &Value, id: &str, t: &Value, opening: bool) {
        if opening {
            if self.pending.as_ref().is_some_and(|(s, _)| s != id) {
                self.pending = None
            }
            if self.live.as_ref().is_some_and(|v| v.turn_id != id) {
                self.accepted = self.live.take()
            }
            if let Some(key) = last(t).and_then(|i| i["id"].as_str()) {
                self.start(id, key)
            }
            return;
        }
        if !matches!(
            t["status"].as_str(),
            Some("completed" | "failed" | "interrupted")
        ) {
            return;
        }
        if self.pending.as_ref().is_some_and(|(s, _)| s == id) {
            self.pending = None
        }
        if self.live.as_ref().is_some_and(|v| v.turn_id == id) {
            let v = self.live.take();
            if t["status"] == "completed" {
                self.accepted = v
            }
        } else if t["status"] == "completed"
            && let Some(v) = last(t).and_then(|i| snapshot(thread, id, i))
        {
            self.accepted = Some(v)
        }
    }
    pub(super) fn restore(&mut self, thread: &Value, id: &str, turn: &Value) {
        if self.shown().is_none()
            && turn["truncatedItems"] != true
            && self.pending.as_ref().is_none_or(|(s, _)| s != id)
        {
            self.accepted = last(turn).and_then(|i| snapshot(thread, id, i));
        }
    }
    pub(super) fn hydrate(&mut self, thread: &Value, s: &Snapshot) {
        if self.shown().is_some() {
            return;
        }
        for t in std::iter::once(&s.head).chain(&s.prior) {
            if t["itemsView"] == "summary" || t["truncatedItems"] == true {
                return;
            }
            let Some(i) = last(t) else { continue };
            let Ok(turn) = ident(&t["id"]) else { return };
            if t["status"] == "inProgress"
                && !self.pending()
                && let Some(key) = i["id"].as_str()
            {
                self.start(turn, key)
            }
            if t["status"] == "completed" {
                self.restore(thread, turn, t);
                return;
            }
        }
    }
}
