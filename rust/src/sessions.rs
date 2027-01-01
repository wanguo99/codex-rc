//! Bounded projections for one target and one connection epoch. Unknown
//! notifications are never sufficient evidence of access to a thread.
use crate::{interaction::Request, rpc::NATIVE, web::Api};
use serde_json::{Value, json};
use std::collections::{BTreeMap, HashMap, VecDeque};

mod attachment;
mod cache;
pub(crate) mod checklist;
mod children;
mod collaboration;
pub(crate) mod dismissals;
mod goal_usage;
pub(crate) use goal_usage::revision as goal_revision;
mod hydrate;
mod live;
#[cfg(test)]
mod live_tests;
mod notice;
mod preview;
mod proposals;
pub(crate) use proposals::Historical;
mod questions;
mod usage;
pub(crate) use notice::failure;
pub(crate) use preview::content_version;
pub(crate) use questions::answer_preview;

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
    // A move back to the original cwd must not revive an upload selection.
    pub(crate) directory_revision: u64,
    // The public summary omits native parent IDs and ephemeral flags.
    // Retain the result of testing the complete row before stripping them.
    native_root: bool,
    pub meta: Value,
    // thread/list and thread/read can both lag a confirmed thread/name/set.
    // Retain this only until the matching echo or a different native title.
    pending_name: Option<(Option<String>, String)>,
    // Retain only metadata needed by the public thread summary.
    observed_settings: serde_json::Map<String, Value>,
    mode_revision: Option<String>,
    pub(crate) turn_starts: u64,
    pub(crate) event_seq: u64,
    pub(crate) settings_seq: u64,
    pub(crate) activity_seq: u64,
    pub(crate) switched_from: Option<String>,
    checklist: checklist::Checklist,
    pub(crate) goal_seq: u64,
    pub(crate) goal_notice: Option<String>,
    goal_usage: Option<goal_usage::Usage>,
    initial_created: Option<f64>,
    retry: Option<String>,
    // A metadata refresh may be older than turn/started. Keep the native
    // lifecycle for live display separate from the write admission checks.
    live_current: Option<String>,
    pub attached: bool,
    pub(crate) releasing: bool,
    attachment: attachment::State,
    /// Proven by thread/start on this exact connection until the first catalog entry.
    pub created_here: bool,
    pub active: Option<String>,
    pub started: Option<i64>,
    pub pending: BTreeMap<String, Request>,
    pub(crate) questions: questions::Questions,
    pub(crate) waiting_children: std::collections::HashSet<String>,
    contexts: VecDeque<ApprovalContext>,
    turns: cache::Cache,
    activities: VecDeque<Activities>,
    preview: preview::Recent,
    // Quota recovery requires a typed native error. Display text alone is never sufficient.
    quota_failure_turn: Option<String>,
    token_usage: Value,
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
            directory_revision: 0,
            native_root: false,
            meta: Value::Null,
            pending_name: None,
            observed_settings: Default::default(),
            mode_revision: None,
            turn_starts: 0,
            event_seq: 0,
            settings_seq: 0,
            activity_seq: 0,
            switched_from: None,
            checklist: Default::default(),
            goal_seq: 0,
            goal_notice: None,
            goal_usage: None,
            initial_created: None,
            retry: None,
            live_current: None,
            attached: false,
            releasing: false,
            attachment: Default::default(),
            created_here: false,
            active: None,
            started: None,
            pending: BTreeMap::new(),
            questions: Default::default(),
            waiting_children: Default::default(),
            contexts: VecDeque::new(),
            turns: cache::Cache::default(),
            activities: VecDeque::new(),
            preview: Default::default(),
            quota_failure_turn: None,
            token_usage: Value::Null,
            version: 0,
            tokens: 0,
            uncertain: false,
            dispatching: false,
            observed_turn: false,
        };
        result.update(meta);
        result
    }
    pub(crate) fn confirm_name(&mut self, name: &str) {
        let old = self.meta["name"].as_str().map(str::to_owned);
        self.pending_name = Some((old, name.to_owned()));
        self.meta["name"] = json!(name);
        self.version += 1;
    }

    pub(crate) fn confirmed_name(&self, observed: &Value) -> Option<&str> {
        let (old, name) = self.pending_name.as_ref()?;
        let observed = observed.as_str().filter(|s| !s.is_empty());
        (observed.is_none() || observed == old.as_deref()).then_some(name)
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
        if let Some(confirmed) = self.confirmed_name(&meta["name"]) {
            meta["name"] = json!(confirmed);
        } else {
            self.pending_name = None;
        }
        if meta["status"]["type"] != "active" {
            self.active = None;
            self.started = None;
        }
        self.metadata_settings(raw);
        let native_root = root(raw);
        if self.meta["cwd"] != meta["cwd"] {
            self.directory_revision += 1;
        }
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
    pub(crate) fn has_attention(&self) -> bool {
        !self.pending.is_empty() || !self.waiting_children.is_empty() || !self.questions.is_empty()
    }
    pub(crate) fn empty_history(&self) -> bool {
        self.meta["status"]["type"] == "idle"
            && self.turns.is_empty()
            && self.active.is_none()
            && !self.has_attention()
            && !self.uncertain
            && !self.dispatching
    }
    pub fn can_input(&self) -> bool {
        self.meta["status"]["type"] != "systemError" && self.can_submit_message()
    }
    // A system error also requires the latest persisted turn to be checked
    // by the command path. Never infer that permission from cached facts alone.
    pub(crate) fn can_submit_message(&self) -> bool {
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
        if !self.attached || self.uncertain || self.meta["canAcceptDirectInput"] != true {
            return false;
        }
        let status = &self.meta["status"];
        let flags = status["activeFlags"]
            .as_array()
            .map_or(&[][..], Vec::as_slice);
        match status["type"].as_str() {
            Some("active") if self.active.is_some() => flags
                .iter()
                .all(|f| f == "waitingOnUserInput" || f == "waitingOnApproval"),
            Some("idle" | "systemError") => {
                self.active.is_none()
                    && self.pending.is_empty()
                    && self.waiting_children.is_empty()
                    && flags.is_empty()
            }
            _ => false,
        }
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
            && self.waiting_children.is_empty()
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

    pub(crate) fn waiting(&self) -> bool {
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
        let mut keys = self
            .pending
            .iter()
            .filter_map(|(k, r)| (!r.submitted()).then_some(k))
            .chain(
                self.questions
                    .cards()
                    .filter_map(|c| (!c.submitted).then_some(&c.key)),
            )
            .collect::<Vec<_>>();
        keys.sort_unstable();
        let flags = d["status"]["activeFlags"]
            .as_array()
            .is_some_and(|v| !v.is_empty());
        // The workspace displays the native direct-input capability alongside
        // attention and activity. Dispatch still requires can_submit_message().
        let direct = self.attached && !self.releasing && d["canAcceptDirectInput"] == true;
        let blocking = !self.pending.is_empty()
            || !self.waiting_children.is_empty()
            || flags
            || self.uncertain;
        let cwd = d["cwd"]
            .as_str()
            .filter(|s| s.chars().count() <= 4096)
            .unwrap_or_default();
        let source = d["source"].as_str().unwrap_or("custom");
        json!({"id":d["id"],"title":title,"cwd":cwd,"source":source,
            "gitBranch":d["gitInfo"]["branch"],
            "status":if self.discovered(){d["status"]["type"].as_str().unwrap_or("notLoaded")}else{"notLoaded"},
            "flags":if self.discovered(){d["status"]["activeFlags"].as_array().cloned().unwrap_or_default()}else{vec![]},
            "updatedAt":self.preview.activity(d["updatedAt"].as_f64().unwrap_or_default()),"initialCreatedAt":self.initial_created,
            "recencyAt":d["recencyAt"].as_f64(),"attached":self.attached,"planReleasePending":self.releasing,"attachNote":self.attach_note(),
            "activeTurnId":self.active,"activeTurnStartedAt":self.started,"canSend":direct,
            "needsAttention":blocking||!self.questions.is_empty(),"blockingAttention":blocking,
            "pendingCount":self.pending.len()+self.questions.cards().count(),"pendingKeys":keys,
            "pendingUncertain":self.uncertain||((flags||!self.waiting_children.is_empty())&&self.pending.is_empty()),
            "model":setting("model"),"modelProvider":setting("modelProvider"),"reasoningEffort":setting("reasoningEffort"),
            "serviceTier":setting("serviceTier"),"permissionProfile":setting("permissionProfile"),
            "collaborationMode":if self.attached {self.input_mode()} else {None},
            "proposalRevision":if self.attached{self.checklist.proposals.revision()}else{None},
            "proposalPending":self.attached&&self.checklist.proposals.pending(),
            "planRevision":if self.attached {self.checklist.revision.as_deref()}else{None},
            "planReportId":if self.attached {self.checklist.report_id()}else{None},
            "tokenUsage":self.token_usage,"contextRemainingPercent":usage::remaining(&self.token_usage),
            "goalRevision":if self.attached {self.goal_seq}else{0},
            "modeRevision":if self.attached {self.mode_revision.as_deref()} else {None},
            "actualModel":self.projected_active().and_then(|id|self.cached_turn(id)).and_then(|t|t["actualModel"].as_str()),
            "lastInputAt":self.last_input(),
            "lastMessage":last,"lastMessageAt":at,"lastAgentVersion":version})
    }
    pub fn context(&self, r: &Request) -> Value {
        let bound = r
            .item_context
            .as_ref()
            .or_else(|| self.recent_context(&r.params));
        r.view(bound.map(|item| item.as_ref()), self.projected_active())
    }
    pub(crate) fn cached_turn(&self, id: &str) -> Option<&Value> {
        self.turns.get(id)
    }
    pub(crate) fn activity_count(&self, id: &str) -> Option<(usize, bool)> {
        self.cached_turn(id)?;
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

        self.remember_context(turn_id, row);
    }
    pub(crate) fn finish_attachment(
        &mut self,
        data: &Value,
        snapshot: Api<Option<Snapshot>>,
    ) -> Api<()> {
        if self.meta["id"] != data["id"] || !root(data) || data["status"]["type"] == "notLoaded" {
            return Err(NATIVE);
        }
        if !self.observed_turn {
            let inherit = self.can_inherit_facts() && self.native_root;
            let unknown = snapshot.is_err() && data["status"]["type"] == "active";
            self.update(data);
            self.hydrate(snapshot.ok().flatten(), inherit)?;
            self.uncertain |= unknown;
        }
        self.attached = true;
        Ok(())
    }

    pub fn seed(&mut self, first: &Value) -> Api<()> {
        self.seed_row(first, true, true)
    }

    fn seed_row(&mut self, first: &Value, latest: bool, discover: bool) -> Api<()> {
        let turn_id = ident(&first["id"])?;
        // A resume snapshot can carry an in-progress head just before
        // the buffered thread/status/changed event turns the thread active.
        if latest
            && first["status"] == "inProgress"
            && (!self.attached || self.meta["status"]["type"] == "active")
        {
            if self.projected_active() != Some(turn_id) {
                self.retry = None;
            }
            self.live_current = Some(turn_id.to_owned());
            self.active = Some(turn_id.to_owned());
            self.started = first["startedAt"].as_i64();
        }
        if latest && first["status"] != "inProgress" && self.projected_active() == Some(turn_id) {
            self.live_current = None;
            self.retry = None;
        }
        self.activities(turn_id).partial = first["truncatedItems"] == true;
        self.absorb(
            turn_id,
            first,
            first["status"].as_str().ok_or(NATIVE)?,
            discover,
        );
        self.tokens += 1;
        if latest {
            self.record_quota_failure(turn_id, first);
        }
        Ok(())
    }
    #[cfg(test)]
    pub fn live_turns(&self) -> Vec<Value> {
        self.turns.iter().rev().take(2).rev().cloned().collect()
    }
    pub(crate) fn goal_identity(&self, g: &Value) -> Option<String> {
        if g["threadId"] != self.meta["id"]
            || g["createdAt"].as_i64().is_none()
            || g["objective"].as_str()?.trim().is_empty()
        {
            return None;
        }
        let s = json!([self.meta["id"], g["createdAt"], g["objective"]]);
        Some(crate::crypto::sha256(
            crate::crypto::ascii_json(&s.to_string()).as_bytes(),
        ))
    }

    fn apply(&mut self, method: &str, p: &Value) -> bool {
        if p.get("threadId").is_some_and(|id| *id != self.meta["id"]) {
            return false;
        }
        let progress = self.progress(method, p);
        match method {
            "thread/name/updated" => {
                self.pending_name = None;
                let name = p["threadName"]
                    .as_str()
                    .filter(|s| !s.is_empty())
                    .or_else(|| p["name"].as_str());
                if self.meta["name"].as_str() == name {
                    return false;
                }
                self.meta["name"] = json!(name);
            }
            "thread/tokenUsage/updated" => {
                if p["threadId"] != self.meta["id"] {
                    return false;
                }
                self.token_usage = usage::observe(&p["tokenUsage"]);
            }
            "thread/settings/updated" => {
                if p["threadId"] != self.meta["id"] {
                    return false;
                }
                self.observe_settings(&p["threadSettings"], false);
            }
            "turn/plan/updated" => {
                if !self
                    .checklist
                    .observe(&self.meta["id"], self.live_current.as_deref(), p)
                {
                    return false;
                }
            }
            "thread/goal/updated" | "thread/goal/cleared" => {
                if p["threadId"] != self.meta["id"] {
                    return false;
                }
                self.goal_seq = self.goal_seq.wrapping_add(1);
                self.mode_activity();
                let key = if method == "thread/goal/updated" {
                    self.goal_identity(&p["goal"])
                } else {
                    None
                };
                self.reconcile_proposal(key.as_deref());
                self.goal_usage = if method == "thread/goal/updated" {
                    goal_usage::Usage::read(&self.meta["id"], &p["goal"])
                } else {
                    None
                };
                self.goal_notice = key;
            }
            "model/rerouted" => {
                let (Ok(id), Some(model)) = (
                    ident(&p["turnId"]),
                    p["toModel"]
                        .as_str()
                        .filter(|v| !v.is_empty() && v.chars().count() <= 256),
                ) else {
                    return false;
                };
                if self.cached_turn(id).is_none() {
                    return false;
                }
                self.turns.edit(id, |t| t["actualModel"] = json!(model));
                self.prune_cache(id);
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
                    self.retry = None;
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
                if !opening
                    && self.turns.is_empty()
                    && self.live_current.is_none()
                    && t["status"] == "completed"
                {
                    self.checklist.proposals.restore(&self.meta["id"], id, t);
                    self.checklist.refresh();
                } else if opening || self.live_current.as_deref() == Some(id) {
                    self.checklist
                        .proposals
                        .turn(&self.meta["id"], id, t, opening);
                    self.checklist.refresh();
                }
                if opening {
                    self.checklist.advance(Some(id));
                    if self.live_current.as_deref() != Some(id) {
                        self.live_current = Some(id.into());
                        self.retry = None;
                    }
                    self.turn_starts = self.turn_starts.wrapping_add(1);
                    self.mode_activity();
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
                if !opening && self.live_current.as_deref() == Some(id) {
                    self.live_current = None;
                    self.retry = None;
                }
                self.dispatching = false;
                self.absorb(
                    id,
                    t,
                    t["status"].as_str().unwrap_or(if opening {
                        "inProgress"
                    } else {
                        "completed"
                    }),
                    true,
                );
                if !opening {
                    self.record_quota_failure(id, t);
                }
            }
            "item/fileChange/patchUpdated" => {
                let (Ok(turn), Ok(id)) = (ident(&p["turnId"]), ident(&p["itemId"])) else {
                    return false;
                };
                self.remember_context(
                    turn,
                    &json!({"type":"fileChange","id":id,"changes":p["changes"]}),
                );
            }
            "item/started" | "item/completed" => {
                if !self.received_item(p, method == "item/completed") {
                    return progress;
                }
            }
            "item/agentMessage/delta" | "item/plan/delta" | "item/commandExecution/outputDelta" => {
                if !self.append_delta(method, p) {
                    return progress;
                }
                self.tokens += 1;
                return true;
            }
            _ => return progress,
        }
        self.tokens += 1;
        self.version += 1;
        true
    }
}

mod health;

type ApprovalContext = (String, String, String, std::sync::Arc<Value>);

#[derive(Default)]
pub struct Book {
    pub(crate) metrics: std::sync::Arc<crate::monitor::Counters>,
    // A catalog gap must not drop the hold or retain unverified thread data.
    pub(crate) releases: HashMap<String, (uuid::Uuid, tokio::time::Instant)>,
    pub(crate) dismissed: VecDeque<(String, dismissals::Markers)>,
    pub(crate) paths: crate::catalog::children::Paths,
    pub(crate) replay_after: HashMap<String, tokio::time::Instant>,
    pub(crate) wait_ended: HashMap<String, u64>,
    pub(crate) plans: checklist::history::Memory,
    pub(crate) terminals: crate::ssh::terminal::persistence::Memory,
    pub threads: HashMap<String, Thread>,
    // Hidden from every read, subscription and write. Keep the original
    // attachment briefly to correlate a resolution during a failed scan.
    pub(crate) held: HashMap<String, (tokio::time::Instant, Thread)>,
    pub(crate) scan: health::Scan,
    pub(crate) partial_history: u64,
    /// Fence a saved-row lookup if a native removal arrives during the read.
    pub removals: u64,
    pub(crate) removed_ids: VecDeque<String>,
    pub(crate) deleted: VecDeque<String>,
    pub(crate) cleanup: Option<crate::operations::management::Enqueue>,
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
    pub(crate) fn remove_thread(&mut self, id: &str, deleted: bool) -> bool {
        if deleted {
            self.plans.delete(id);
            self.terminals.delete(id);
            self.dismissed.retain(|(thread, _)| thread != id);
        }
        let released = self.releases.remove(id).is_some();
        let child_changed = self.forget_children(id);
        self.removals = self.removals.wrapping_add(1);
        if self.removed_ids.len() == 1024 {
            self.removed_ids.pop_front();
        }
        self.removed_ids.push_back(id.to_owned());
        let removed = released | self.threads.remove(id).is_some() | self.held.remove(id).is_some();
        if removed || deleted {
            self.changed();
        }
        if deleted && !self.deleted.iter().any(|s| s == id) {
            // Accountless observations are memory-only. Fence a late probe
            // even when there is no durable cleanup queue for this epoch.
            if self.cleanup.as_ref().is_none_or(|send| send(id)) {
                if self.deleted.len() == 1024 {
                    self.deleted.pop_front();
                }
                self.deleted.push_back(id.to_owned());
            } else {
                eprintln!("Thread preference cleanup unavailable");
            }
        }
        removed || deleted || child_changed
    }
    pub fn event(&mut self, frame: Value) -> bool {
        let p = &frame["params"];
        let Some(method) = frame["method"].as_str() else {
            return false;
        };
        if method == "account/rateLimits/updated" {
            self.changed();
            return true;
        }
        let Ok(id) = thread_id(&p["threadId"]).or_else(|_| thread_id(&p["thread"]["id"])) else {
            return false;
        };
        if matches!(
            method,
            "thread/closed" | "thread/archived" | "thread/deleted"
        ) || (method == "thread/status/changed" && p["status"]["type"] == "notLoaded")
        {
            return self.remove_thread(id, method == "thread/deleted");
        }
        if self.paths.contains_key(id) {
            return self.child_event(id, &frame);
        }
        let Some(t) = self.threads.get_mut(id).or_else(|| {
            self.held
                .get_mut(id)
                .filter(|(until, _)| *until > tokio::time::Instant::now())
                .map(|(_, t)| t)
        }) else {
            return false;
        };
        t.event_seq = t.event_seq.wrapping_add(1);
        if frame.get("id").is_some() {
            if !t.record_request(&frame, &[]) {
                return false;
            }
            if t.attachment_pending() {
                self.metrics.pending_during_attach.inc();
            }
            t.version += 1;
        } else if method == "serverRequest/resolved" {
            if p["threadId"] != id {
                return false;
            }
            let Some(key) = t
                .pending
                .iter()
                .find(|(_, r)| r.approval_path.is_empty() && r.raw_id == p["requestId"])
                .map(|(k, _)| k.clone())
            else {
                return false;
            };
            self.metrics.resolved_requests.inc();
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
            let pending = t.checklist.proposals.pending();
            let confirmed = t.plan_updates();
            if !t.apply(method, p) {
                return false;
            }
            if method == "item/plan/delta" && pending != t.checklist.proposals.pending() {
                t.version += 1;
                self.changed();
                return true;
            }
            if method == "turn/plan/updated" && t.plan_updates() != confirmed {
                self.remember_plan(id);
            }
            if matches!(
                method,
                "item/agentMessage/delta"
                    | "item/plan/delta"
                    | "item/commandExecution/outputDelta"
                    | "error"
                    | "item/reasoning/textDelta"
                    | "item/reasoning/summaryTextDelta"
                    | "item/reasoning/summaryPartAdded"
            ) {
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
    fn only_permanent_removal_notifies_cleanup_once() {
        let (send, mut receiver) = tokio::sync::mpsc::channel(1);
        let mut book = Book {
            cleanup: Some(std::sync::Arc::new(move |id| {
                send.try_send(id.to_owned()).is_ok()
            })),
            ..Book::default()
        };
        let notice = |method: &str, id: &str| json!({"method":method,"params":{"threadId":id}});
        for method in ["thread/closed", "thread/archived"] {
            book.event(notice(method, "root"));
            assert!(receiver.try_recv().is_err());
        }
        book.threads.insert(
            "root".into(),
            Thread::new(&json!({"id":"root","source":"cli","status":{"type":"idle"}})),
        );
        assert!(book.event(notice("thread/deleted", "root")));
        assert!(!book.threads.contains_key("root"));
        assert_eq!(receiver.try_recv().unwrap(), "root");
        book.remove_thread("root", true);
        assert!(receiver.try_recv().is_err());
        drop(receiver);
        let version = book.catalog;
        assert!(book.event(notice("thread/deleted", "other")));
        assert!(book.catalog > version);
        book.event(notice("thread/closed", "later"));
        assert!(book.removed_after("later", 0));
    }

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
    fn directory_revision_tracks_moves_even_when_the_path_returns() {
        let mut row = sample();
        let mut thread = Thread::new(&row);
        let revision = thread.directory_revision;
        row["status"]["type"] = json!("active");
        row["name"] = json!("new title");
        thread.update(&row);
        assert_eq!(thread.directory_revision, revision);
        row["cwd"] = json!("/other");
        thread.update(&row);
        thread.update(&row);
        assert_eq!(thread.directory_revision, revision + 1);
        thread.update(&sample());
        assert_eq!(thread.directory_revision, revision + 2);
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
        t.seed(&json!({"id":"second","status":"completed"}))
            .unwrap();
        t.seed(&json!({"id":"third","status":"completed"})).unwrap();
        assert_eq!(t.activity_count("t"), None);
    }

    fn quota_failure() -> Value {
        json!({"id":"failed","status":"failed","error":{
            "codexErrorInfo":"usageLimitExceeded","message":"Authorization: Bearer fixture-private-error"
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
