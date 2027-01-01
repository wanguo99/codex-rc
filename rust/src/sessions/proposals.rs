//! Final proposal text comes from a complete native item, never a concatenated delta.
use super::{Snapshot, ident};
use crate::crypto::{ascii_json, sha256};
use icu_properties::{
    CodePointMapData,
    props::{GeneralCategory, GeneralCategoryGroup as G},
};
use serde::Serialize;
use serde_json::{Value, json};

#[derive(Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub(crate) struct Proposal {
    turn_id: String,
    item_id: String,
    text: String,
    truncated: bool,
    revision: Option<String>,
}

#[derive(Default)]
pub(super) struct Proposals {
    accepted: Option<Proposal>,
    adopted: Option<(String, Proposal)>,
    live: Option<Proposal>,
    next_page: Option<String>,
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

// A present but invalid candidate stops the walk. Never fall through to
// an older plan just because the latest item was malformed.
#[derive(Clone)]
pub(crate) struct Historical(Option<Proposal>);
impl std::fmt::Debug for Historical {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str("Historical")
    }
}
impl Historical {
    pub(crate) fn new(thread: &str, turn: &str, item: &Value) -> Self {
        Self(snapshot(&json!(thread), turn, item))
    }
}
impl super::Thread {
    pub(crate) fn current_proposal(&self, revision: &str) -> Option<&Proposal> {
        let p = &self.checklist.proposals;
        p.shown().filter(|_| p.revision() == Some(revision))
    }

    pub(crate) fn bind_proposal(&mut self, frozen: Option<Proposal>, goal: &Value) {
        let adopted = frozen.and_then(|p| self.goal_identity(goal).map(|key| (key, p)));
        if adopted.is_some() || self.checklist.proposals.adopted.is_some() {
            self.checklist.proposals.adopted = adopted;
            self.checklist.refresh();
            self.version += 1;
        }
    }

    pub(crate) fn reconcile_proposal(&mut self, identity: Option<&str>) -> bool {
        if self
            .checklist
            .proposals
            .adopted
            .as_ref()
            .is_some_and(|(key, _)| Some(key.as_str()) != identity)
        {
            self.bind_proposal(None, &Value::Null);
            return true;
        }
        false
    }

    pub(crate) fn adopted_proposal(&self) -> Value {
        json!(self.checklist.proposals.adopted.as_ref().map(|(_, p)| p))
    }

    pub(crate) fn restore_proposal(
        &mut self,
        cursor: Option<&str>,
        next: Option<&str>,
        candidate: Option<Historical>,
    ) -> bool {
        let p = &mut self.checklist.proposals;
        if !self.attached
            || p.shown().is_some()
            || (cursor.is_some() && p.next_page != cursor.map(|s| digest((s,))))
        {
            return false;
        }
        p.next_page = next.filter(|_| candidate.is_none()).map(|s| digest((s,)));
        let Some(Historical(Some(v))) = candidate else {
            return false;
        };
        if p.pending
            .as_ref()
            .is_some_and(|(turn, _)| turn == &v.turn_id)
        {
            return false;
        }
        p.accepted = Some(v);
        self.checklist.refresh();
        self.version += 1;
        true
    }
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
        let adopted = self
            .adopted
            .as_ref()
            .and_then(|(_, p)| p.revision.as_deref());
        if self.shown().is_some() || adopted.is_some() {
            Some(digest((steps, self.shown(), adopted)))
        } else {
            steps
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
