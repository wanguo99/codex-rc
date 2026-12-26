//! Bounded projections for one target and one connection epoch. Unknown
//! notifications are never sufficient evidence of access to a thread.
use crate::{interaction::Request, rpc::NATIVE, web::Api};
use serde_json::{Value, json};
use std::collections::{BTreeMap, HashMap, VecDeque};

pub fn ident(v: &Value) -> Api<&str> {
    v.as_str()
        .filter(|v| {
            !v.is_empty() && v.len() <= 128 && v.trim() == *v && !v.chars().any(char::is_control)
        })
        .ok_or(NATIVE)
}
pub fn root(v: &Value) -> bool {
    matches!(
        v["source"].as_str(),
        Some("cli" | "vscode" | "exec" | "appServer" | "unknown")
    ) && v["parentThreadId"].is_null()
        && v["attachedToThreadId"].is_null()
        && !v["ephemeral"]
            .as_bool()
            .unwrap_or(!v["ephemeral"].is_null())
        && v["archived"] != true
}
pub fn valid(v: &Value, id: &str) -> bool {
    root(v)
        && v["id"] == id
        && matches!(
            v["status"]["type"].as_str(),
            Some("idle" | "active" | "notLoaded" | "systemError")
        )
        && v["cwd"]
            .as_str()
            .is_some_and(|s| !s.is_empty() && s.len() <= 16384)
        && (v["canAcceptDirectInput"].is_null() || v["canAcceptDirectInput"].is_boolean())
        && (v["status"]["activeFlags"].is_null()
            || v["status"]["activeFlags"]
                .as_array()
                .is_some_and(|items| items.iter().all(Value::is_string)))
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

pub struct Thread {
    pub meta: Value,
    pub attached: bool,
    /// Proven by thread/start on this exact connection until the first catalog entry.
    pub created_here: bool,
    pub active: Option<String>,
    pub started: Option<i64>,
    pub pending: BTreeMap<String, Request>,
    contexts: VecDeque<(String, String, Value)>,
    turns: VecDeque<Value>,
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
            meta: Value::Null,
            attached: false,
            created_here: false,
            active: None,
            started: None,
            pending: BTreeMap::new(),
            contexts: VecDeque::new(),
            turns: VecDeque::new(),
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
        if self.meta != meta {
            self.version += 1;
            self.meta = meta;
        }
    }
    pub fn fresh_empty(&self) -> bool {
        self.created_here
            && self.attached
            && self.meta["status"]["type"] == "idle"
            && self.turns.is_empty()
            && self.active.is_none()
            && self.pending.is_empty()
            && !self.uncertain
            && !self.dispatching
    }
    pub fn can_input(&self) -> bool {
        self.attached
            && self.pending.is_empty()
            && !self.uncertain
            && !self.dispatching
            && self.meta["canAcceptDirectInput"] != false
            && (self.meta["status"]["type"] == "idle"
                || (self.meta["status"]["type"] == "active" && self.active.is_some()))
            && !self.waiting()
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
        let preview = d["preview"].as_str().unwrap_or("");
        let title = d["name"]
            .as_str()
            .filter(|v| !v.trim().is_empty())
            .or_else(|| preview.lines().find(|s| !s.trim().is_empty()))
            .unwrap_or("未命名会话");
        let keys = self.pending.keys().collect::<Vec<_>>();
        let attention = !keys.is_empty() || self.waiting() || self.uncertain;
        json!({"id":d["id"],"title":cropped(title,240),"cwd":d["cwd"],"source":d["source"],
            "status":if self.attached{d["status"]["type"].as_str().unwrap_or("notLoaded")}else{"notLoaded"},
            "flags":if self.attached{d["status"]["activeFlags"].as_array().cloned().unwrap_or_default()}else{vec![]},
            "updatedAt":d["updatedAt"].as_f64().unwrap_or_default(),"initialCreatedAt":d["createdAt"].as_i64(),
            "recencyAt":d["recencyAt"].as_f64(),"attached":self.attached,"attachNote":"",
            "activeTurnId":self.active,"activeTurnStartedAt":self.started,"canSend":self.can_input(),
            "needsAttention":attention,"blockingAttention":attention,"pendingCount":keys.len(),"pendingKeys":keys,
            "pendingUncertain":self.uncertain||(self.waiting()&&keys.is_empty()),
            "model":d["model"].as_str(),"modelProvider":d["modelProvider"].as_str(),"reasoningEffort":d["reasoningEffort"].as_str(),
            "lastMessage":if preview.is_empty(){Value::Null}else{json!({"role":"user","preview":cropped(preview,500)})}})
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
    pub fn observe_item(&mut self, turn_id: &str, row: &Value) {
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
    pub fn finish_attachment(&mut self, data: &Value, snapshot: Api<Option<Value>>) -> Api<()> {
        if !self.observed_turn {
            self.update(data);
            match snapshot {
                Ok(Some(first)) => self.seed(&first)?,
                Err(_) if data["status"]["type"] == "active" => self.uncertain = true,
                _ => {}
            }
        }
        self.attached = true;
        Ok(())
    }

    pub fn seed(&mut self, first: &Value) -> Api<()> {
        let turn_id = ident(&first["id"])?;
        if self.meta["status"]["type"] == "active" && first["status"] == "inProgress" {
            self.active = Some(turn_id.to_owned());
            self.started = first["startedAt"].as_i64();
        }
        if let Some(items) = first["items"].as_array() {
            for row in items {
                self.observe_item(turn_id, row);
            }
        }
        let mut live = turn(first)?;
        let rows = live["items"].as_array_mut().unwrap();
        rows.retain(|item| item["type"] == "agentMessage" || item["type"] == "userMessage");
        rows.drain(0..rows.len().saturating_sub(15));
        if !self.turns.iter().any(|t| t["id"] == turn_id) {
            self.turns.push_front(live);
            self.turns.truncate(2);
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
                    self.active = Some(id.into());
                    self.started = t["startedAt"].as_i64();
                    self.meta["status"] = json!({"type":"active","activeFlags":[]});
                } else if self.active.as_deref().is_none_or(|v| v == id) {
                    self.active = None;
                    self.started = None;
                    self.meta["status"] = json!({"type":"idle"});
                }
                self.dispatching = false;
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

#[derive(Default)]
pub struct Book {
    pub threads: HashMap<String, Thread>,
    pub revision: u64,
    pub catalog: u64,
    pub preferences: u64,
    pub resolved: Vec<(String, String)>,
}
impl Book {
    pub fn changed(&mut self) {
        self.revision += 1;
        self.catalog += 1;
    }
    pub fn event(&mut self, frame: Value) -> bool {
        let p = &frame["params"];
        let Some(method) = frame["method"].as_str() else {
            return false;
        };
        let Ok(id) = ident(&p["threadId"]).or_else(|_| ident(&p["thread"]["id"])) else {
            return false;
        };
        if matches!(
            method,
            "thread/closed" | "thread/archived" | "thread/deleted"
        ) || (method == "thread/status/changed" && p["status"]["type"] == "notLoaded")
        {
            if self.threads.remove(id).is_some() {
                self.changed();
                return true;
            }
            return false;
        }
        let Some(t) = self.threads.get_mut(id) else {
            return false;
        };
        if frame.get("id").is_some() {
            if t.pending.values().any(|v| v.raw_id == frame["id"]) {
                return false;
            }
            if p["threadId"] == id
                && t.pending.len() < 32
                && let Some(request) = Request::parse(&frame)
            {
                t.pending.insert(request.key.clone(), request);
            } else {
                t.uncertain = true
            }
            t.version += 1;
        } else if method == "serverRequest/resolved" {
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
    fn sample() -> Value {
        json!({"id":"sample","cwd":"/project","source":"cli","status":{"type":"idle"}})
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
            Ok(Some(json!({"id":"old","status":"completed","items":[]}))),
        )
        .unwrap();
        assert_eq!(t.active.as_deref(), Some("new"));
        assert_eq!(t.meta["status"]["type"], "active");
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
