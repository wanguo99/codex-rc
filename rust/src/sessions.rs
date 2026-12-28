//! Bounded projections for one target and one connection epoch. Unknown
//! notifications are never sufficient evidence of access to a thread.
use crate::{interaction::Request, rpc::NATIVE, web::Api};
use serde_json::{Value, json};
use std::collections::{BTreeMap, HashMap, VecDeque};

mod attachment;
mod preview;

pub fn ident(v: &Value) -> Api<&str> {
    v.as_str()
        .filter(|v| {
            !v.is_empty()
                && v.chars().count() <= 128
                && v.trim() == *v
                && !v.chars().any(char::is_control)
        })
        .ok_or(NATIVE)
}
/// Thread ids are opaque native keys. The length bound is in Unicode
/// characters, including when a directory row references another thread.
pub fn thread_id(v: &Value) -> Api<&str> {
    v.as_str()
        .filter(|s| !s.is_empty() && s.trim() == *s && s.chars().count() <= 128)
        .ok_or(NATIVE)
}

pub fn metadata(row: &Value) -> bool {
    let valid_id = |v: &Value| thread_id(v).is_ok();
    let status = &row["status"];
    let source = &row["source"];
    let git = &row["gitInfo"];
    valid_id(&row["id"])
        && matches!(
            status["type"].as_str(),
            Some("idle" | "active" | "notLoaded" | "systemError")
        )
        && status.get("activeFlags").is_none_or(|flags| {
            flags.as_array().is_some_and(|items| {
                items
                    .iter()
                    .all(|v| v.as_str().is_some_and(|s| !s.is_empty()))
            })
        })
        && (matches!(
            source.as_str(),
            Some("cli" | "vscode" | "exec" | "appServer" | "unknown")
        ) || source.get("subAgent").is_some()
            || source["custom"].is_string())
        && row.get("ephemeral").is_none_or(Value::is_boolean)
        && (row["canAcceptDirectInput"].is_null() || row["canAcceptDirectInput"].is_boolean())
        && ["parentThreadId", "attachedToThreadId", "forkedFromId"]
            .iter()
            .all(|&k| row[k].is_null() || valid_id(&row[k]))
        && [
            "model",
            "modelProvider",
            "reasoningEffort",
            "cwd",
            "name",
            "preview",
        ]
        .iter()
        .all(|&k| row[k].is_null() || row[k].is_string())
        && ["updatedAt", "recencyAt"]
            .iter()
            .all(|&k| row[k].is_null() || row[k].is_i64() || row[k].is_f64())
        && (git.is_null()
            || (git.is_object() && (git["branch"].is_null() || git["branch"].is_string())))
}

/// Selection happens after metadata validation, even for excluded children.
pub fn root(v: &Value) -> bool {
    v["parentThreadId"].is_null()
        && v["attachedToThreadId"].is_null()
        && v["source"].get("subAgent").is_none()
        && v["ephemeral"] != true
        && v["archived"] != true
}

pub fn valid(v: &Value, id: &str) -> bool {
    v["id"] == id && metadata(v) && root(v)
}

fn cropped(text: &str, max: usize) -> String {
    text[..text.floor_char_boundary(text.len().min(max))].to_owned()
}

/// A small allowlist prevents forwarding raw tool payloads, images, URLs,
/// local file references, private reasoning or provider credentials.
pub fn item(row: &Value) -> Option<Value> {
    let id = ident(&row["id"]).ok()?;
    let kind = row["type"].as_str()?;
    let text = match kind {
        "userMessage" => row["content"]
            .as_array()?
            .iter()
            .filter_map(|c| {
                if c["type"] == "text" {
                    c["text"].as_str()
                } else if c["type"] == "image" || c["type"] == "localImage" {
                    Some("[图片]")
                } else {
                    None
                }
            })
            .collect::<Vec<_>>()
            .join("\n"),
        "agentMessage" | "plan" => row["text"].as_str()?.to_owned(),
        "commandExecution" => row["command"].as_str().unwrap_or("").to_owned(),
        "fileChange" => row["changes"]
            .as_array()?
            .iter()
            .filter_map(|r| r["path"].as_str())
            .collect::<Vec<_>>()
            .join("\n"),
        _ => return None,
    };
    let mut value = json!({"id":id,"type":kind,"text":cropped(&text,60000),"truncatedText":text.len()>60000,
        "status":row["status"].as_str(),"startedAtMs":row["startedAtMs"].as_i64(),"completedAtMs":row["completedAtMs"].as_i64()});
    if kind == "userMessage" {
        value["clientId"] = json!(
            row["clientId"]
                .as_str()
                .or(row["clientUserMessageId"].as_str())
        );
    }
    Some(value)
}

pub fn turn(row: &Value) -> Api<Value> {
    let mut result = json!({"id":ident(&row["id"])?,"status":row["status"].as_str().ok_or(NATIVE)?,
        "startedAt":row["startedAt"].as_i64(),"completedAt":row["completedAt"].as_i64(),
        "durationMs":row["durationMs"].as_i64(),"items":[]});
    if let Some(items) = row["items"].as_array() {
        result["items"] = json!(items.iter().filter_map(item).collect::<Vec<_>>());
    }
    Ok(result)
}

// Count only concrete native activity IDs. No tool output or approval data
// is put on the live message channel to implement this hint.
#[derive(Default)]
struct Activities {
    turn: String,
    ids: std::collections::BTreeSet<String>,
    partial: bool,
}

/// Internal attachment result. Never deserialize the provenance flag or
/// predecessor list from a native turn's optional extension fields.
pub(crate) struct Snapshot {
    pub(crate) head: Value,
    pub(crate) inline: bool,
    /// Preceding native turns, newest first.
    pub(crate) prior: Vec<Value>,
}

impl From<Value> for Snapshot {
    fn from(head: Value) -> Self {
        let inline = head["items"].as_array().is_some_and(|v| !v.is_empty());
        Self {
            head,
            inline,
            prior: Vec::new(),
        }
    }
}

pub struct Thread {
    /// A fresh attachment of the same native ID is a different input boundary.
    pub(crate) instance: uuid::Uuid,
    // The public summary omits native parent IDs and ephemeral flags.
    // Retain the result of testing the complete row before stripping them.
    native_root: bool,
    pub meta: Value,
    // An older catalog reply cannot overwrite a live settings notification.
    // Retain only metadata needed by the public thread summary.
    observed_settings: serde_json::Map<String, Value>,
    pub attached: bool,
    attachment: attachment::State,
    /// Proven by thread/start on this exact connection until the first catalog entry.
    pub created_here: bool,
    pub active: Option<String>,
    pub started: Option<i64>,
    pub pending: BTreeMap<String, Request>,
    contexts: VecDeque<(String, String, Value)>,
    turns: VecDeque<Value>,
    activities: VecDeque<Activities>,
    preview: preview::Recent,
    // Keep only the failed turn ID. Raw native error text stays out of projections.
    quota_failure_turn: Option<String>,
    pub version: u64,
    pub tokens: u64,
    pub uncertain: bool,
    pub dispatching: bool,
    // A pending replay is allowed before resume returns. A newer turn event
    // takes precedence over the older snapshot in that same response.
    observed_turn: bool,
}

impl Thread {
    pub fn new(meta: &Value) -> Self {
        let mut result = Self {
            instance: uuid::Uuid::new_v4(),
            native_root: false,
            meta: Value::Null,
            observed_settings: Default::default(),
            attached: false,
            attachment: Default::default(),
            created_here: false,
            active: None,
            started: None,
            pending: BTreeMap::new(),
            contexts: VecDeque::new(),
            turns: VecDeque::new(),
            activities: VecDeque::new(),
            preview: Default::default(),
            quota_failure_turn: None,
            version: 0,
            tokens: 0,
            uncertain: false,
            dispatching: false,
            observed_turn: false,
        };
        result.update(meta);
        result
    }
    pub fn update(&mut self, raw: &Value) {
        let mut meta = json!({});
        for key in [
            "id",
            "name",
            "cwd",
            "preview",
            "gitInfo",
            "source",
            "updatedAt",
            "createdAt",
            "recencyAt",
            "status",
            "model",
            "modelProvider",
            "reasoningEffort",
            "canAcceptDirectInput",
        ] {
            meta[key] = raw[key].clone();
        }
        if meta["status"]["type"] != "active" {
            self.active = None;
            self.started = None;
        }
        let native_root = root(raw);
        if self.meta != meta || self.native_root != native_root {
            self.version += 1;
            self.meta = meta;
            self.native_root = native_root;
        }
    }
    pub(crate) fn attached_as(&self, id: &str) -> bool {
        self.attached
            && self.native_root
            && valid(&self.meta, id)
            && self.meta["status"]["type"] != "notLoaded"
    }
    pub(crate) fn empty_history(&self) -> bool {
        self.meta["status"]["type"] == "idle"
            && self.turns.is_empty()
            && self.active.is_none()
            && self.pending.is_empty()
            && !self.uncertain
            && !self.dispatching
    }
    pub fn can_input(&self) -> bool {
        !self.dispatching && self.accepts_input()
    }
    pub(crate) fn input_mode(&self) -> Option<&str> {
        self.observed_settings
            .get("collaborationMode")
            .and_then(Value::as_str)
    }
    pub(crate) fn last_input(&self) -> Option<f64> {
        self.preview.last_input
    }
    pub(crate) fn last_turn(&self) -> Option<&str> {
        self.turns.back().and_then(|turn| turn["id"].as_str())
    }
    /// An overlapping followCurrent may reserve its place while the previous
    /// dispatch is still awaiting a reply. Sending always uses can_input.
    pub(crate) fn accepts_input(&self) -> bool {
        self.attached
            && self.pending.is_empty()
            && !self.uncertain
            && self.meta["canAcceptDirectInput"] != false
            && (self.meta["status"]["type"] == "idle"
                || (self.meta["status"]["type"] == "active" && self.active.is_some()))
            && !self.waiting()
    }
    pub fn quota_retry_turn(&self) -> Option<&str> {
        let id = self.quota_failure_turn.as_deref()?;
        let status = &self.meta["status"];
        let last = self.turns.back()?;
        (self.attached
            && status["type"] == "systemError"
            && self.meta["canAcceptDirectInput"] == true
            && self.active.is_none()
            && self.pending.is_empty()
            && !self.uncertain
            && !self.dispatching
            && (status["activeFlags"].is_null()
                || status["activeFlags"].as_array().is_some_and(Vec::is_empty))
            && last["id"] == id
            && last["status"] == "failed")
            .then_some(id)
    }

    fn record_quota_failure(&mut self, id: &str, native: &Value) {
        if self.turns.back().is_some_and(|turn| turn["id"] == id) {
            self.quota_failure_turn = (native["status"] == "failed"
                && native["error"]["codexErrorInfo"] == "usageLimitExceeded")
                .then(|| id.to_owned());
        }
    }

    fn waiting(&self) -> bool {
        self.meta["status"]["activeFlags"]
            .as_array()
            .is_some_and(|items| {
                items
                    .iter()
                    .any(|f| f == "waitingOnApproval" || f == "waitingOnUserInput")
            })
    }
    pub fn summary(&self) -> Value {
        let d = &self.meta;
        let setting = |key: &str| self.observed_settings.get(key).unwrap_or(&d[key]).as_str();
        let title: String = ["name", "preview"]
            .iter()
            .find_map(|key| d[key].as_str().filter(|text| !text.is_empty()))
            .unwrap_or("新会话")
            .chars()
            .take(120)
            .collect();
        let (last, at, version) = self.preview.summary();
        let keys = self.pending.keys().collect::<Vec<_>>();
        let attention = !keys.is_empty() || self.waiting() || self.uncertain;
        let cwd = d["cwd"]
            .as_str()
            .filter(|s| s.chars().count() <= 4096)
            .unwrap_or_default();
        let source = d["source"].as_str().unwrap_or("custom");
        json!({"id":d["id"],"title":title,"cwd":cwd,"source":source,
            "gitBranch":d["gitInfo"]["branch"],
            "status":if self.discovered(){d["status"]["type"].as_str().unwrap_or("notLoaded")}else{"notLoaded"},
            "flags":if self.discovered(){d["status"]["activeFlags"].as_array().cloned().unwrap_or_default()}else{vec![]},
            "updatedAt":self.preview.activity(d["updatedAt"].as_f64().unwrap_or_default()),"initialCreatedAt":d["createdAt"].as_i64(),
            "recencyAt":d["recencyAt"].as_f64(),"attached":self.attached,"attachNote":self.attach_note(),
            "activeTurnId":self.active,"activeTurnStartedAt":self.started,"canSend":self.can_input(),
            "needsAttention":attention,"blockingAttention":attention,"pendingCount":keys.len(),"pendingKeys":keys,
            "pendingUncertain":self.uncertain||(self.waiting()&&keys.is_empty()),
            "model":setting("model"),"modelProvider":setting("modelProvider"),"reasoningEffort":setting("reasoningEffort"),
            "collaborationMode":if self.attached {self.input_mode()} else {None},
            "lastInputAt":self.last_input(),
            "lastMessage":last,"lastMessageAt":at,"lastAgentVersion":version})
    }
    pub fn context(&self, r: &Request) -> Value {
        let ctx = self
            .contexts
            .iter()
            .rev()
            .find(|(turn, item, _)| r.params["turnId"] == *turn && r.params["itemId"] == *item)
            .map(|(_, _, item)| item);
        r.view(ctx)
    }
    pub(crate) fn activity_count(&self, id: &str) -> Option<(usize, bool)> {
        self.turns.iter().find(|t| t["id"] == id)?;
        let a = self.activities.iter().find(|a| a.turn == id)?;
        Some((a.ids.len(), a.partial))
    }
    fn activities(&mut self, id: &str) -> &mut Activities {
        if let Some(idx) = self.activities.iter().position(|a| a.turn == id) {
            return &mut self.activities[idx];
        }
        if self.activities.len() == 2 {
            self.activities.pop_front();
        }
        self.activities.push_back(Activities {
            turn: id.to_owned(),
            ..Default::default()
        });
        self.activities.back_mut().unwrap()
    }
    pub fn observe_item(&mut self, turn_id: &str, row: &Value) {
        if matches!(
            row["type"].as_str(),
            Some("commandExecution" | "fileChange" | "mcpToolCall")
        ) && let Ok(id) = ident(&row["id"])
        {
            let activity = self.activities(turn_id);
            if activity.ids.len() < 250 {
                activity.ids.insert(id.to_owned());
            } else if !activity.ids.contains(id) {
                activity.partial = true;
            }
        }

        if matches!(
            row["type"].as_str(),
            Some("commandExecution" | "fileChange")
        ) && let Ok(id) = ident(&row["id"])
        {
            self.contexts.retain(|(t, i, _)| t != turn_id || i != id);
            if row.to_string().len() <= 256 * 1024 {
                if self.contexts.len() == 4 {
                    self.contexts.pop_front();
                }
                self.contexts
                    .push_back((turn_id.into(), id.into(), row.clone()));
            }
        }
    }
    pub(crate) fn finish_attachment(
        &mut self,
        data: &Value,
        snapshot: Api<Option<Snapshot>>,
    ) -> Api<()> {
        if !self.observed_turn {
            self.update(data);
            match snapshot {
                Ok(Some(first)) => {
                    // The preview clock and WSS window are updated oldest
                    // first. No preceding turn may become the active turn or
                    // grant quota recovery for the current one.
                    for earlier in first.prior.iter().rev() {
                        self.seed_row(earlier, false)?;
                    }
                    self.seed(&first.head)?;
                }
                Err(_) if data["status"]["type"] == "active" => self.uncertain = true,
                _ => {}
            }
        }
        self.attached = true;
        Ok(())
    }

    pub fn seed(&mut self, first: &Value) -> Api<()> {
        self.seed_row(first, true)
    }

    fn seed_row(&mut self, first: &Value, latest: bool) -> Api<()> {
        let turn_id = ident(&first["id"])?;
        // A resume snapshot can carry an in-progress head just before
        // the buffered thread/status/changed event turns the thread active.
        if latest
            && first["status"] == "inProgress"
            && (!self.attached || self.meta["status"]["type"] == "active")
        {
            self.active = Some(turn_id.to_owned());
            self.started = first["startedAt"].as_i64();
        }
        self.activities(turn_id).partial = first["truncatedItems"] == true;
        if let Some(items) = first["items"].as_array() {
            for row in items {
                self.observe_item(turn_id, row);
            }
        }
        let mut live = turn(first)?;
        if !self.turns.iter().any(|t| t["id"] == turn_id) {
            self.preview.observe_turn(turn_id, first);
        }
        let rows = live["items"].as_array_mut().unwrap();
        rows.retain(|item| item["type"] == "agentMessage" || item["type"] == "userMessage");
        rows.drain(0..rows.len().saturating_sub(15));
        if let Some(existing) = self.turns.iter_mut().find(|t| t["id"] == turn_id) {
            existing["status"] = live["status"].take();
        } else {
            *self.current(turn_id) = live;
        }
        if latest {
            self.record_quota_failure(turn_id, first);
        }
        Ok(())
    }
    fn current(&mut self, id: &str) -> &mut Value {
        if let Some(idx) = self.turns.iter().position(|t| t["id"] == id) {
            return &mut self.turns[idx];
        }
        if self.turns.len() >= 2 {
            self.turns.pop_front();
        }
        self.turns
            .push_back(json!({"id":id,"status":"inProgress","items":[]}));
        self.turns.back_mut().unwrap()
    }
    pub fn live_turns(&self) -> Vec<Value> {
        self.turns.iter().cloned().collect()
    }
    fn apply(&mut self, method: &str, p: &Value) -> bool {
        match method {
            "thread/name/updated" => {
                let name = p["threadName"]
                    .as_str()
                    .filter(|s| !s.is_empty())
                    .or_else(|| p["name"].as_str());
                if self.meta["name"].as_str() == name {
                    return false;
                }
                self.meta["name"] = json!(name);
            }
            "thread/settings/updated" => {
                if p["threadId"] != self.meta["id"] {
                    return false;
                }
                let Some(settings) = p["threadSettings"].as_object() else {
                    return false;
                };
                let mut changed = false;
                for (native, field) in [
                    ("model", "model"),
                    ("modelProvider", "modelProvider"),
                    ("effort", "reasoningEffort"),
                ] {
                    if let Some(value) = settings.get(native)
                        && (value.is_string() || value.is_null())
                        && self.observed_settings.get(field) != Some(value)
                    {
                        self.observed_settings.insert(field.into(), value.clone());
                        changed = true;
                    }
                }
                if let Some(mode) = settings.get("collaborationMode") {
                    let name = mode["mode"]
                        .as_str()
                        .filter(|v| matches!(*v, "default" | "plan"));
                    let value = json!(name);
                    if self.observed_settings.get("collaborationMode") != Some(&value) {
                        self.observed_settings
                            .insert("collaborationMode".into(), value);
                        changed = true;
                    }
                }
                if !changed {
                    return false;
                }
            }
            "thread/status/changed" => {
                if !matches!(
                    p["status"]["type"].as_str(),
                    Some("active" | "idle" | "systemError")
                ) {
                    return false;
                }
                self.meta["status"] = p["status"].clone();
                if self.meta["status"]["type"] != "active" {
                    self.active = None;
                    self.started = None;
                }
            }
            "turn/started" | "turn/completed" => {
                let t = &p["turn"];
                let Ok(id) = ident(&t["id"]) else {
                    return false;
                };
                self.observed_turn = true;
                let opening = method == "turn/started";
                if opening {
                    self.quota_failure_turn = None;
                    self.active = Some(id.into());
                    self.started = t["startedAt"].as_i64();
                    self.meta["status"] = json!({"type":"active","activeFlags":[]});
                } else if self.active.as_deref().is_none_or(|v| v == id) {
                    self.active = None;
                    self.started = None;
                    // Native systemError can arrive before turn/completed.
                    if self.meta["status"]["type"] != "systemError" {
                        self.meta["status"] = json!({"type":"idle"});
                    }
                }
                self.dispatching = false;
                self.preview.observe_turn(id, t);
                let live = self.current(id);
                live["status"] = json!(t["status"].as_str().unwrap_or(if opening {
                    "inProgress"
                } else {
                    "completed"
                }));
                for key in ["startedAt", "completedAt", "durationMs"] {
                    if t[key].is_i64() {
                        live[key] = t[key].clone();
                    }
                }
                if !opening {
                    self.record_quota_failure(id, t);
                }
            }
            "item/started" | "item/completed" => {
                let Ok(id) = ident(&p["turnId"]) else {
                    return false;
                };
                self.observe_item(id, &p["item"]);
                if matches!(
                    p["item"]["type"].as_str(),
                    Some("agentMessage" | "userMessage")
                ) && let Some(row) = item(&p["item"])
                {
                    self.preview
                        .notify(id, &p["item"], p, method == "item/completed");
                    let items = self.current(id)["items"].as_array_mut().unwrap();
                    if let Some(old) = items.iter_mut().find(|v| v["id"] == row["id"]) {
                        *old = row;
                    } else {
                        if items.len() >= 15 {
                            items.remove(0);
                        }
                        items.push(row);
                    }
                }
            }
            "item/agentMessage/delta" => {
                let (Ok(id), Ok(item_id), Some(delta)) = (
                    ident(&p["turnId"]),
                    ident(&p["itemId"]),
                    p["delta"].as_str(),
                ) else {
                    return false;
                };
                if !self.preview.delta(id, item_id, delta) {
                    return false;
                }
                let items = self.current(id)["items"].as_array_mut().unwrap();
                if !items.iter().any(|v| v["id"] == item_id) {
                    if items.len() >= 15 {
                        items.remove(0);
                    }
                    items.push(json!({"type":"agentMessage","id":item_id,"text":""}));
                }
                if let Some(entry) = items
                    .iter_mut()
                    .find(|v| v["id"] == item_id && v["type"] == "agentMessage")
                    && let Value::String(text) = &mut entry["text"]
                {
                    let count = (60000 - text.len()).min(delta.len());
                    text.push_str(&delta[..delta.floor_char_boundary(count)]);
                    if count < delta.len() {
                        entry["truncatedText"] = json!(true);
                    }
                }
                self.tokens += 1;
                return true;
            }
            _ => return false,
        }
        self.tokens += 1;
        self.version += 1;
        true
    }
}

// Each Live constructs a fresh Book. No observations cross connection epochs.
pub(crate) type QuotaCache = tokio::sync::Mutex<Option<(std::time::Instant, &'static str)>>;

mod health;

#[derive(Default)]
pub struct Book {
    pub(crate) quota: std::sync::Arc<QuotaCache>,
    pub threads: HashMap<String, Thread>,
    // Hidden from every read, subscription and write. Keep the original
    // attachment briefly to correlate a resolution during a failed scan.
    pub(crate) held: HashMap<String, (tokio::time::Instant, Thread)>,
    pub(crate) scan: health::Scan,
    pub(crate) partial_history: u64,
    /// Fence a saved-row lookup if a native removal arrives during the read.
    pub removals: u64,
    pub(crate) removed_ids: VecDeque<String>,
    pub revision: u64,
    // Transport order is scoped to this Book and differs from cache revisions.
    pub last_seq: u64,
    pub last_control_seq: u64,
    pub catalog: u64,
    pub preferences: u64,
    pub resolved: Vec<(String, crate::interaction::Submission)>,
}
impl Book {
    /// Only the current, verified map supplies a transcript or a reusable
    /// pinned summary. Quarantined threads and pending restores stay private.
    pub(crate) fn attached_root(&self, id: &str) -> Option<&Thread> {
        self.threads.get(id).filter(|thread| thread.attached_as(id))
    }

    /// A burst longer than the bounded window requires a new read. No
    /// removed identifier is retained for the lifetime of a busy daemon.
    pub(crate) fn removed_after(&self, id: &str, before: u64) -> bool {
        let distance = self.removals.wrapping_sub(before);
        distance > self.removed_ids.len() as u64
            || self
                .removed_ids
                .iter()
                .rev()
                .take(distance as usize)
                .any(|key| key == id)
    }
    pub(crate) fn hide(&mut self, id: &str) {
        if let Some(mut thread) = self.threads.remove(id) {
            thread.abandon_attachment();
            let until = tokio::time::Instant::now() + std::time::Duration::from_secs(30);
            self.held.insert(id.to_owned(), (until, thread));
        }
    }
    pub fn changed(&mut self) {
        self.revision += 1;
        self.catalog += 1;
    }
    /// RPC results occupy sequence numbers too. A gap is valid, an earlier or
    /// repeated event must not rescan, invalidate an account or settle a receipt.
    pub fn accept(&mut self, frame: &Value, sequence: u64) -> bool {
        if sequence <= self.last_seq {
            return false;
        }
        self.last_seq = sequence;
        if crate::rpc::routing_ready(frame) {
            return false;
        }
        if !matches!(
            frame["method"].as_str(),
            Some(
                "item/agentMessage/delta" | "item/plan/delta" | "item/commandExecution/outputDelta"
            )
        ) {
            self.last_control_seq = sequence;
        }
        true
    }
    pub fn event(&mut self, frame: Value) -> bool {
        let p = &frame["params"];
        let Some(method) = frame["method"].as_str() else {
            return false;
        };
        let Ok(id) = thread_id(&p["threadId"]).or_else(|_| thread_id(&p["thread"]["id"])) else {
            return false;
        };
        if matches!(
            method,
            "thread/closed" | "thread/archived" | "thread/deleted"
        ) || (method == "thread/status/changed" && p["status"]["type"] == "notLoaded")
        {
            self.removals = self.removals.wrapping_add(1);
            if self.removed_ids.len() == 1024 {
                self.removed_ids.pop_front();
            }
            self.removed_ids.push_back(id.to_owned());
            if self.threads.remove(id).is_some() || self.held.remove(id).is_some() {
                self.changed();
                return true;
            }
            return false;
        }
        let Some(t) = self.threads.get_mut(id).or_else(|| {
            self.held
                .get_mut(id)
                .filter(|(until, _)| *until > tokio::time::Instant::now())
                .map(|(_, t)| t)
        }) else {
            return false;
        };
        if frame.get("id").is_some() {
            if let Some(old) = t.pending.values_mut().find(|v| v.raw_id == frame["id"]) {
                if p["threadId"] != id || (old.method == method && old.params == *p) {
                    return false;
                }
                // A replacement retains the public key and the submitted
                // flag, but cannot confirm the previous native request.
                let submitted = old.sending || old.operation.take().is_some();
                old.sending = submitted;
                if let Some(mut request) = Request::parse(&frame) {
                    request.key.clone_from(&old.key);
                    request.sending = submitted;
                    *old = request;
                } else {
                    old.sending = true;
                    t.uncertain = true;
                }
            } else if p["threadId"] == id
                && t.pending.len() < 32
                && let Some(request) = Request::parse(&frame)
            {
                t.pending.insert(request.key.clone(), request);
            } else {
                t.uncertain = true
            }
            t.version += 1;
        } else if method == "serverRequest/resolved" {
            if p["threadId"] != id {
                return false;
            }
            let Some(key) = t
                .pending
                .iter()
                .find(|(_, r)| r.raw_id == p["requestId"])
                .map(|(k, _)| k.clone())
            else {
                return false;
            };
            if let Some(r) = t.pending.remove(&key)
                && let Some(op) = r.operation
            {
                self.resolved.push((id.to_owned(), op));
            }
            t.version += 1;
        } else if t.attachment_pending() {
            t.buffer(self.last_seq, frame);
            return false;
        } else {
            if !t.apply(method, p) {
                return false;
            }
            if method == "item/agentMessage/delta" {
                return true;
            }
        }
        self.changed();
        true
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn removal_during_a_read_is_thread_local_until_the_history_is_lost() {
        let mut book = Book::default();
        book.event(json!({"method":"thread/archived","params":{"threadId":"first"}}));
        assert!(book.removed_after("first", 0));
        assert!(!book.removed_after("second", 0));
        for _ in 0..1024 {
            book.event(json!({"method":"thread/closed","params":{"threadId":"third"}}));
        }
        assert!(book.removed_after("second", 0));
        assert!(!book.removed_after("first", 1));
        assert!(book.removed_after("third", 1));
        assert!(!book.removed_after("third", book.removals));
    }
    fn sample() -> Value {
        json!({"id":"sample","cwd":"/project","source":"cli","status":{"type":"idle"}})
    }
    #[test]
    fn prior_turns_seed_in_order_without_selecting_an_older_active_turn() {
        let mut t = Thread::new(&sample());
        let mut snapshot = Snapshot::from(json!({"id":"latest","status":"completed","items":[]}));
        snapshot.prior = vec![
            json!({"id":"previous","status":"inProgress","truncatedItems":true}),
            json!({"id":"oldest","status":"completed","items":[{"type":"userMessage","id":"q","startedAtMs":1000,"content":[{"type":"text","text":"question"}]}]}),
        ];
        t.finish_attachment(&sample(), Ok(Some(snapshot))).unwrap();
        assert_eq!(
            t.live_turns()
                .iter()
                .map(|v| v["id"].clone())
                .collect::<Vec<_>>(),
            vec![json!("previous"), json!("latest")]
        );
        assert_eq!(t.last_input(), Some(1.0));
        assert_eq!(t.active, None);
        assert_eq!(t.activity_count("previous"), Some((0, true)));

        let mut active = Thread::new(&sample());
        let snapshot = Snapshot::from(json!({"id":"running","status":"inProgress","startedAt":5}));
        active
            .finish_attachment(&sample(), Ok(Some(snapshot)))
            .unwrap();
        active.apply(
            "thread/status/changed",
            &json!({"status":{"type":"active"}}),
        );
        assert_eq!(active.active.as_deref(), Some("running"));
        assert_eq!(active.started, Some(5));
    }

    #[test]
    fn tool_hints_are_distinct_bounded_and_not_live_chat() {
        let mut t = Thread::new(&sample());
        let item = json!({"id":"i","type":"mcpToolCall","arguments":"private"});
        t.seed(&json!({"id":"t","status":"completed","items":[item],"truncatedItems":true}))
            .unwrap();
        assert_eq!(t.activity_count("t"), Some((1, true)));
        t.observe_item("t", &item);
        assert_eq!(t.activity_count("t"), Some((1, true)));
        assert!(!json!(t.live_turns()).to_string().contains("private"));
        assert_eq!(t.activity_count("absent"), None);
        for id in 0..260 {
            t.observe_item("t", &json!({"id":id.to_string(),"type":"mcpToolCall"}));
        }
        assert_eq!(t.activity_count("t"), Some((250, true)));
        t.current("second");
        t.current("third");
        assert_eq!(t.activity_count("t"), None);
    }

    fn quota_failure() -> Value {
        json!({"id":"failed","status":"failed","error":{
            "codexErrorInfo":"usageLimitExceeded","message":"fixture-private-error"
        }})
    }

    fn system_error() -> Value {
        let mut meta = sample();
        meta["status"] = json!({"type":"systemError"});
        meta["canAcceptDirectInput"] = json!(true);
        meta
    }

    #[test]
    fn quota_requires_exact_failure_and_explicit_direct_input() {
        let meta = system_error();
        let mut failed = quota_failure();
        let mut thread = Thread::new(&meta);
        for other in [
            Value::Null,
            json!("other"),
            json!({"usageLimitExceeded":{}}),
        ] {
            failed["error"]["codexErrorInfo"] = other;
            failed["error"]["message"] = json!("usageLimitExceeded");
            thread
                .finish_attachment(&meta, Ok(Some(failed.clone().into())))
                .unwrap();
            assert_eq!(thread.quota_retry_turn(), None);
        }
        thread
            .finish_attachment(&meta, Ok(Some(quota_failure().into())))
            .unwrap();
        assert_eq!(thread.quota_retry_turn(), Some("failed"));
        let public = json!([thread.summary(), thread.live_turns()]).to_string();
        assert!(
            !public.contains("fixture-private-error") && !public.contains("usageLimitExceeded")
        );
        assert!(!thread.can_input());
        for input in [Value::Null, json!(false)] {
            thread.meta["canAcceptDirectInput"] = input;
            assert_eq!(thread.quota_retry_turn(), None);
        }
        thread.update(&meta);
        thread.attached = false;
        assert_eq!(thread.quota_retry_turn(), None);
        thread.attached = true;
        thread.active = Some("other".into());
        assert_eq!(thread.quota_retry_turn(), None);
        thread.active = None;
        thread.uncertain = true;
        assert_eq!(thread.quota_retry_turn(), None);
        thread.uncertain = false;
        thread.dispatching = true;
        assert_eq!(thread.quota_retry_turn(), None);
        thread.dispatching = false;
        for flag in ["waitingOnApproval", "waitingOnUserInput", "unknown"] {
            thread.meta["status"]["activeFlags"] = json!([flag]);
            assert_eq!(thread.quota_retry_turn(), None);
        }
    }

    #[test]
    fn newer_turn_reply_supersedes_the_previous_quota_failure() {
        let meta = system_error();
        let mut thread = Thread::new(&meta);
        thread
            .finish_attachment(&meta, Ok(Some(quota_failure().into())))
            .unwrap();
        assert_eq!(thread.quota_retry_turn(), Some("failed"));
        thread.meta["status"] = json!({"type":"active"});
        thread
            .seed(&json!({"id":"next","status":"inProgress"}))
            .unwrap();
        thread.apply("thread/status/changed", &meta);
        assert_eq!(thread.quota_retry_turn(), None);
        let mut failed = quota_failure();
        failed["id"] = json!("next");
        thread.apply("turn/completed", &json!({"turn":failed}));
        assert_eq!(thread.quota_retry_turn(), Some("next"));
    }

    #[test]
    fn quota_follows_native_completion_and_pending_lifecycle() {
        let mut book = Book::default();
        let mut thread = Thread::new(&sample());
        thread.attached = true;
        thread.meta["canAcceptDirectInput"] = json!(true);
        assert!(thread.apply("turn/completed", &json!({"turn":quota_failure()})));
        assert_eq!(thread.quota_retry_turn(), None);
        assert!(thread.apply("thread/status/changed", &system_error()));
        assert_eq!(thread.quota_retry_turn(), Some("failed"));
        book.threads.insert("sample".into(), thread);
        assert!(book.event(
            json!({"method":"item/tool/requestUserInput","id":3,"params":{"threadId":"sample"}})
        ));
        assert_eq!(book.threads["sample"].quota_retry_turn(), None);
        assert!(book.event(
            json!({"method":"serverRequest/resolved","params":{"threadId":"sample","requestId":3}})
        ));
        let thread = book.threads.get_mut("sample").unwrap();
        assert_eq!(thread.quota_retry_turn(), Some("failed"));
        assert!(thread.apply("turn/started", &json!({"turn":{"id":"new"}})));
        assert!(thread.apply("thread/status/changed", &system_error()));
        assert!(thread.apply("turn/completed", &json!({"turn":quota_failure()})));
        assert_eq!(thread.quota_retry_turn(), None);
        let mut other = quota_failure();
        other["id"] = json!("new");
        assert!(thread.apply("turn/completed", &json!({"turn":other})));
        assert_eq!(thread.quota_retry_turn(), Some("new"));
        other["status"] = json!("completed");
        assert!(thread.apply("turn/completed", &json!({"turn":other})));
        assert_eq!(thread.quota_retry_turn(), None);
    }

    #[test]
    fn replay_is_idempotent_and_resolves_by_native_id() {
        let mut book = Book::default();
        let req =
            json!({"method":"item/tool/requestUserInput","id":3,"params":{"threadId":"sample"}});
        assert!(!book.event(req.clone()));
        book.threads
            .insert("sample".to_owned(), Thread::new(&sample()));
        assert!(book.event(req.clone()));
        assert!(!book.event(req));
        assert_eq!(book.threads["sample"].pending.len(), 1);
        assert!(!book.event(json!({"method":"serverRequest/resolved","params":{"threadId":"sample","requestId":"3"}})));
        assert!(book.event(
            json!({"method":"serverRequest/resolved","params":{"threadId":"sample","requestId":3}})
        ));
        assert!(book.threads["sample"].pending.is_empty());
    }
    #[test]
    fn later_turn_event_wins_over_resume_snapshot() {
        let mut t = Thread::new(&sample());
        assert!(t.apply("turn/started", &json!({"turn":{"id":"new"}})));
        t.finish_attachment(
            &sample(),
            Ok(Some(
                json!({"id":"old","status":"completed","items":[]}).into(),
            )),
        )
        .unwrap();
        assert_eq!(t.active.as_deref(), Some("new"));
        assert_eq!(t.meta["status"]["type"], "active");
    }
    #[test]
    fn transport_order_fences_settings_and_keeps_text_out_of_control_revisions() {
        let mut book = Book::default();
        let mut thread = Thread::new(&sample());
        thread.attached = true;
        book.threads.insert("sample".into(), thread);
        let settings = |mode: &str, model: &str| {
            json!({"method":"thread/settings/updated","params":{
            "threadId":"sample","threadSettings":{"model":model,"effort":"high",
            "collaborationMode":{"mode":mode,"settings":{"developerInstructions":"never-public"}}}}})
        };
        let current = settings("default", "new");
        assert!(book.accept(&current, 4));
        assert!(book.event(current));
        let late = settings("plan", "old");
        assert!(!book.accept(&late, 3));
        assert!(!book.accept(&late, 4));
        assert!(!book.accept(&json!({"method":"account/updated"}), 2));
        book.threads.get_mut("sample").unwrap().update(&sample());
        let summary = book.threads["sample"].summary();
        assert_eq!(summary["model"], "new");
        assert_eq!(summary["collaborationMode"], "default");
        assert_eq!(summary["reasoningEffort"], "high");
        assert!(!summary.to_string().contains("never-public"));
        let text = json!({"method":"item/agentMessage/delta","params":{"threadId":"sample","turnId":"t","itemId":"i","delta":"a"}});
        for seq in [9, 10] {
            assert!(book.accept(&text, seq));
            assert!(book.event(text.clone()));
            assert!(!book.accept(&text, seq));
        }
        assert_eq!(
            book.threads["sample"].live_turns()[0]["items"][0]["text"],
            "aa"
        );
        assert!(book.accept(&json!({"method":"item/plan/delta"}), 12));
        assert!(book.accept(&json!({"method":"item/commandExecution/outputDelta"}), 14));
        let ready = json!({"method":"account/updated","params":{"reason":"workspaceRoutingReady","authMode":"chatgpt"}});
        assert!(!book.accept(&ready, 16));
        assert_eq!((book.last_seq, book.last_control_seq), (16, 4));
        assert!(!book.accept(&late, 15));
        assert!(book.accept(&late, 17));
        assert!(book.event(late.clone()));
        assert_eq!(
            book.threads["sample"].summary()["collaborationMode"],
            "plan"
        );
        assert_eq!((book.last_seq, book.last_control_seq), (17, 17));
        assert!(Book::default().accept(&late, 1));
    }
    #[test]
    fn tokens_do_not_republish_the_catalog() {
        let mut book = Book::default();
        book.threads
            .insert("sample".to_owned(), Thread::new(&sample()));
        let delta = json!({"method":"item/agentMessage/delta","params":{"threadId":"sample","turnId":"a","itemId":"b","delta":"新"}});
        assert!(book.event(delta.clone()));
        assert!(book.event(delta));
        assert_eq!(book.catalog, 0);
        assert_eq!(
            book.threads["sample"].live_turns()[0]["items"][0]["text"],
            "新新"
        );
        assert!(book.event(json!({"method":"thread/closed","params":{"threadId":"sample"}})));
        assert!(book.threads.is_empty());
    }
}
