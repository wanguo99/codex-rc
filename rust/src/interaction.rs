//! Public views and validated native replies. A submitted request stays visible
//! until the daemon resolves/cancels it, including decisions from another client.
use crate::{
    crypto,
    web::{Api, BAD, STALE},
};
use serde_json::{Value, json};
use std::collections::HashSet;
#[cfg(test)]
mod approval_tests;
mod consent;

const MCP: &str = "mcpServer/elicitation/request";
const COMMAND: &str = "item/commandExecution/requestApproval";
const FILE: &str = "item/fileChange/requestApproval";
const QUESTION: &str = "item/tool/requestUserInput";
const PERMISSION: &str = "item/permissions/requestApproval";

pub(crate) fn child_approval(method: &str) -> bool {
    matches!(method, COMMAND | FILE | PERMISSION)
}

pub struct Submission {
    pub operation: String,
    pub executor: String,
    pub epoch: String,
}

pub struct Request {
    revision: uuid::Uuid,
    pub(crate) position: u64,
    pub raw_id: Value,
    pub(crate) approval_path: Vec<String>,
    bound_turn: Option<String>,
    pub method: String,
    pub params: Value,
    pub(crate) item_context: Option<std::sync::Arc<Value>>,
    pub(crate) context_retry: Option<tokio::time::Instant>,
    pub key: String,
    pub operation: Option<Submission>,
    pub sending: bool,
}

fn string(value: &Value) -> Option<&str> {
    value.as_str().filter(|x| !x.trim().is_empty())
}

impl Request {
    pub fn parse(frame: &Value) -> Option<Self> {
        let params = &frame["params"];
        let raw_id = frame.get("id")?.clone();
        let method = frame["method"].as_str()?;
        if !(raw_id.is_i64() || raw_id.is_u64() || string(&raw_id).is_some())
            || method.len() > 160
            || params.to_string().len() > 1024 * 1024
        {
            return None;
        }
        Some(Self {
            revision: uuid::Uuid::new_v4(),
            position: 0,
            raw_id,
            approval_path: Vec::new(),
            bound_turn: None,
            method: method.into(),
            params: params.clone(),
            item_context: None,
            context_retry: None,
            key: crate::store::id(),
            operation: None,
            sending: false,
        })
    }
    pub(crate) fn missing_evidence(&self) -> Option<&'static str> {
        let p = &self.params;
        if self.submitted()
            || self
                .item_context
                .as_ref()
                .is_some_and(|v| v["invalid"] == true)
            || self
                .context_retry
                .is_some_and(|when| when > tokio::time::Instant::now())
            || crate::sessions::ident(&p["turnId"]).is_err()
            || crate::sessions::ident(&p["itemId"]).is_err()
        {
            return None;
        }
        match self.method.as_str() {
            FILE => Some("fileChange"),
            COMMAND
                if p.get("kind").is_none_or(|v| v == "command")
                    && p["approvalId"].is_null()
                    && p["networkApprovalContext"].is_null()
                    && p["command"].is_string()
                    && p["cwd"].is_null() =>
            {
                Some("commandExecution")
            }
            _ => None,
        }
    }

    pub(crate) fn bind_turn(&mut self, active: Option<&str>) {
        if self.method == MCP && self.bound_turn.is_none() {
            self.bound_turn = active.map(str::to_owned);
        }
    }

    pub(crate) fn matches_turn(&self, active: Option<&str>) -> bool {
        if !self.approval_path.is_empty() {
            return child_approval(&self.method)
                && crate::sessions::ident(&self.params["turnId"]).is_ok();
        }
        if self.method == MCP {
            return active.is_some()
                && self.bound_turn.as_deref() == active
                && (self.params["turnId"].is_null() || self.params["turnId"].as_str() == active);
        }
        active.is_some_and(|turn| self.params["turnId"] == turn)
    }

    pub(crate) fn claim_fields(&self, active: Option<&str>) -> [Value; 3] {
        let mut keys = ["turnId", "itemId", "approvalId"].map(|name| self.params[name].clone());
        if self.method == MCP {
            keys[0] = json!(active);
            if keys[1].is_null() {
                keys[1] = json!(["elicitation", self.raw_id]);
            }
        }
        keys
    }

    pub fn view(&self, context: Option<&Value>, active: Option<&str>) -> Value {
        let p = &self.params;
        let mut view = json!({"key":self.key,"method":self.method,"title":"请在原终端处理此请求",
            "reason":p["reason"].as_str().unwrap_or(""),"options":[]});
        let mut complete = ["threadId", "turnId", "itemId"]
            .iter()
            .all(|field| crate::sessions::ident(&p[*field]).is_ok());
        match self.method.as_str() {
            MCP => {
                complete = true;
                if let Some(form) = consent::form(p) {
                    view.as_object_mut()
                        .unwrap()
                        .extend(form.as_object().unwrap().clone());
                } else {
                    view["title"] = json!("MCP 交互");
                    view["reason"] = json!("请在原 Codex 客户端核对并处理。");
                    view["contextIssue"] = json!("unsupported");
                }
            }
            FILE | COMMAND => {
                let kind = match p.get("kind") {
                    None => "command",
                    Some(v) => v
                        .as_str()
                        .filter(|k| matches!(*k, "command" | "writeStdin" | "humanCommand"))
                        .unwrap_or("unknown"),
                };
                let file = self.method == FILE;
                let network = &p["networkApprovalContext"];
                let ordinary = kind == "command" && network.is_null();
                view["title"] = json!(match kind {
                    _ if file => "文件修改审批",
                    "writeStdin" => "向终端输入审批",
                    "humanCommand" => "人工确认审批",
                    _ if !network.is_null() => "网络访问审批",
                    _ => "命令执行审批",
                });
                for key in ["command", "cwd", "reason", "grantRoot", "environmentId"] {
                    let s = p[key].as_str().unwrap_or("");
                    complete &= p[key].is_null() || p[key].is_string();
                    view[key] = if matches!(key, "grantRoot" | "environmentId") && p[key].is_null()
                    {
                        Value::Null
                    } else {
                        json!(s)
                    };
                }
                view["networkContext"] = network.clone();
                view["permissions"] = p["additionalPermissions"].clone();
                if file {
                    if let Some(item) = context.filter(|v| {
                        v["type"] == "fileChange"
                            && v["diff"].is_string()
                            && v["fileChanges"].is_string()
                    }) {
                        view["fileChanges"] = item["fileChanges"].clone();
                        view["diff"] = item["diff"].clone();
                    } else {
                        complete = false;
                    }
                } else {
                    view["approvalKind"] = json!(kind);
                    complete &= matches!(kind, "command" | "writeStdin" | "humanCommand");
                    if !network.is_null() {
                        complete &= kind == "command"
                            && string(&network["host"]).is_some()
                            && matches!(
                                network["protocol"].as_str(),
                                Some("http" | "https" | "socks5Tcp" | "socks5Udp")
                            );
                    } else {
                        if ordinary
                            && p["cwd"].is_null()
                            && p["approvalId"].is_null()
                            && let Some(ctx) = context.filter(|c| {
                                c["type"] == "commandExecution" && c["command"] == p["command"]
                            })
                        {
                            view["cwd"] = ctx["cwd"].clone();
                        }
                        complete &=
                            string(&view["command"]).is_some() && string(&view["cwd"]).is_some();
                    }
                }
                let defaults = json!(["accept", "acceptForSession", "decline", "cancel"]);
                let implicit = p["availableDecisions"].is_null();
                let choices = if implicit {
                    &defaults
                } else {
                    &p["availableDecisions"]
                };
                view["options"] = Value::Array(
                    choices
                        .as_array()
                        .into_iter()
                        .flatten()
                        .filter(|v| match v.as_str() {
                            Some("accept" | "decline" | "cancel") => true,
                            Some("acceptForSession") => {
                                ordinary || (kind == "writeStdin" && !implicit && network.is_null())
                            }
                            _ => false,
                        })
                        .cloned()
                        .collect(),
                );
            }
            PERMISSION => {
                view["title"] = json!("权限申请");
                view["permissions"] = p["permissions"].clone();
                complete &= p["permissions"].is_object();
                for (key, limit) in [("cwd", 1000), ("reason", 4000)] {
                    let text = p[key].as_str().unwrap_or_default();
                    let shown: String = text.chars().take(limit).collect();
                    complete &= (p[key].is_null() || p[key].is_string()) && text == shown;
                    view[key] = Value::String(shown);
                }
                view["options"] = json!(["accept", "decline"]);
            }
            QUESTION => {
                view["title"] = json!("Codex 提问");
                view["questions"] = p["questions"].clone();
                view["blocking"] = json!(p["isBlocking"].as_bool().unwrap_or(true));
                let mut seen = HashSet::new();
                complete &= p["questions"].as_array().is_some_and(|rows| {
                    (1..=32).contains(&rows.len())
                        && rows.iter().all(|q| {
                            q["id"].as_str().is_some_and(|id| {
                                (1..=128).contains(&id.chars().count())
                                    && seen.insert(id.to_owned())
                            }) && string(&q["question"]).is_some()
                                && (q["isOther"].is_null() || q["isOther"].is_boolean())
                                && (q["isSecret"].is_null()
                                    || q["isSecret"] == false
                                    || (q["isSecret"] == true && self.matches_turn(active)))
                                && (q["options"].is_null()
                                    || q["options"].as_array().is_some_and(|opts| {
                                        opts.iter().all(|o| string(&o["label"]).is_some())
                                    }))
                        })
                });
            }
            _ => complete = false,
        }
        let missing_large_context = !complete
            && matches!(self.method.as_str(), FILE | COMMAND)
            && context.is_some_and(|c| c["oversize"] == true);
        view["submitted"] = json!(self.submitted());
        let big = view.to_string().len() > 256 * 1024
            || ["cwd", "grantRoot"]
                .iter()
                .any(|k| view[*k].as_str().is_some_and(|s| s.chars().count() > 4096));
        if big || !complete {
            if big && matches!(self.method.as_str(), COMMAND | FILE) {
                for (key, limit) in [
                    ("command", 6000),
                    ("reason", 4000),
                    ("cwd", 1000),
                    ("grantRoot", 1000),
                    ("environmentId", 1000),
                    ("fileChanges", 6000),
                    ("diff", 6000),
                ] {
                    if let Some(text) = view[key].as_str() {
                        view[key] = Value::String(text.chars().take(limit).collect());
                    }
                }
                for key in ["networkContext", "permissions"] {
                    if view[key].to_string().len() > 8192 {
                        view[key] = Value::Null;
                    }
                }
            } else if big {
                for key in [
                    "command",
                    "reason",
                    "cwd",
                    "grantRoot",
                    "environmentId",
                    "permissions",
                    "networkContext",
                    "fileChanges",
                    "diff",
                    "questions",
                ] {
                    view.as_object_mut().unwrap().remove(key);
                }
                view["reason"] = json!("审批上下文过长，请在原终端核对。");
            }
            view["contextIncomplete"] = json!(true);
            view["contextIssue"] = json!(if big || missing_large_context {
                "oversize"
            } else if view["approvalKind"] == "unknown" {
                "unsupported"
            } else {
                "missing"
            });
            if let Some(options) = view["options"].as_array_mut() {
                options.retain(|v| v == "decline" || v == "cancel");
            }
            if self.method == QUESTION {
                view["questions"] = json!([])
            }
        }
        if !self.approval_path.is_empty() {
            view["approvalSource"] = json!("subAgent");
            view["title"] = json!(format!(
                "子代理 · {}",
                view["title"].as_str().unwrap_or_default()
            ));
        }
        let binding = (
            &self.approval_path,
            self.revision,
            active,
            &self.raw_id,
            &self.params,
            context,
            &view,
        );
        let version = crypto::sha256(&serde_json::to_vec(&binding).expect("JSON request context"));
        view["contextVersion"] = json!(version);
        view
    }

    pub(crate) fn submitted(&self) -> bool {
        self.operation.is_some() || self.sending
    }

    pub(crate) fn for_device(
        &self,
        app: &crate::web::App,
        user: &crate::auth::User,
        live: &crate::connections::Live,
        thread: &crate::sessions::Thread,
    ) -> Value {
        let mut view = thread.context(self);
        let usable = match self.method.as_str() {
            FILE | COMMAND => {
                view["options"].as_array().is_some_and(|o| !o.is_empty())
                    && view["contextIssue"] != "oversize"
                    && (view["contextIncomplete"] != true
                        || (self.method == COMMAND
                            && matches!(
                                view["approvalKind"].as_str(),
                                Some("command" | "writeStdin" | "humanCommand")
                            )))
            }
            PERMISSION | QUESTION => view["contextIncomplete"] != true,
            MCP => view["approvalKind"] == "mcpTool" && self.matches_turn(thread.active.as_deref()),
            _ => false,
        };
        if !usable
            || self.submitted()
            || thread.uncertain
            || !thread.attached
            // A replayed approval may reach the view before its active turn.
            // Bind that exact snapshot (including None). Dispatch still requires
            // a matching active turn both at preflight and on the wire.
            || (!self.matches_turn(thread.active.as_deref())
                && (thread.active.is_some() || !matches!(self.method.as_str(),FILE | COMMAND)))
            || !self.belongs_to(&thread.meta["id"])
        {
            view["contextVersion"] = Value::Null;
        } else {
            let scope = json!([
                user.workspace,
                user.id,
                user.device,
                live.target.id,
                live.revision(),
                live.operation_scope,
                live.epoch,
                thread.instance,
                thread.active,
                view["contextVersion"]
            ]);
            view["contextVersion"] = json!(
                app.store
                    .keys
                    .digest("interaction-version", &scope.to_string())
            );
        }
        view
    }

    fn belongs_to(&self, root: &Value) -> bool {
        match self.approval_path.as_slice() {
            [] => self.params["threadId"] == *root,
            [source, .., end] => {
                child_approval(&self.method)
                    && self.params["threadId"] == source.as_str()
                    && root == end.as_str()
            }
            _ => false,
        }
    }

    pub fn reply(
        &self,
        view: &Value,
        version: &str,
        choice: Option<&str>,
        answers: &Value,
    ) -> Api<Value> {
        if self.sending || self.operation.is_some() || view["contextVersion"] != version {
            return Err(STALE);
        }
        if self.method == QUESTION {
            if choice.is_some() || view["contextIncomplete"] == true {
                return Err(BAD);
            }
            let questions = view["questions"].as_array().ok_or(BAD)?;
            let given = answers.as_object().ok_or(BAD)?;
            if given.len() != questions.len() || questions.is_empty() {
                return Err(BAD);
            }
            let mut result = json!({});
            for q in questions {
                let key = q["id"].as_str().ok_or(BAD)?;
                let values = given
                    .get(key)
                    .and_then(Value::as_array)
                    .filter(|v| v.len() == 1)
                    .ok_or(BAD)?;
                let answer = string(&values[0])
                    .filter(|s| s.chars().count() <= 8000)
                    .ok_or(BAD)?;
                if let Some(options) = q["options"].as_array().filter(|opts| !opts.is_empty())
                    && q["isOther"] != true
                    && !options.iter().any(|o| o["label"] == answer)
                {
                    return Err(BAD);
                }
                result[key] = json!({"answers":[answer]});
            }
            return Ok(json!({"answers":result}));
        }
        let choice = choice.ok_or(BAD)?;
        if !answers.is_null()
            || !view["options"]
                .as_array()
                .is_some_and(|values| values.iter().any(|c| c == choice))
        {
            return Err(BAD);
        }
        match self.method.as_str() {
            FILE | COMMAND => Ok(json!({"decision":choice})),
            MCP => consent::response(choice),
            PERMISSION => {
                let mut granted = json!({});
                if choice == "accept" {
                    for field in ["fileSystem", "network"] {
                        if let Some(value) = self.params["permissions"].get(field) {
                            granted[field] = value.clone();
                        }
                    }
                }
                Ok(json!({"permissions":granted,"scope":"turn"}))
            }
            _ => Err(BAD),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn revised_question_cannot_redeem_an_older_reply() {
        use crate::sessions::{Book, Thread};
        let mut book = Book::default();
        book.threads.insert(
            "root".into(),
            Thread::new(&json!({"id":"root","source":"cli","status":{"type":"active"}})),
        );
        let frame = |item: &str| json!({"id":3,"method":QUESTION,"params":{"threadId":"root","turnId":"turn","itemId":item,"questions":[{"id":"q","question":"Test?"}]}});
        let card = |book: &Book| {
            let t = &book.threads["root"];
            assert_eq!(t.pending.len(), 1);
            t.context(t.pending.values().next().unwrap())
        };
        assert!(book.event(frame("a")));
        let first = card(&book);
        assert!(!book.event(frame("a")));
        assert_eq!(card(&book), first);
        for item in ["b", "a"] {
            assert!(book.event(frame(item)));
            let next = card(&book);
            assert_eq!(first["key"], next["key"]);
            assert_eq!(first["questions"], next["questions"]);
            assert_ne!(first["contextVersion"], next["contextVersion"]);
        }
        let t = book.threads.get_mut("root").unwrap();
        t.pending.values_mut().next().unwrap().sending = true;
        let summary = t.summary();
        assert_eq!(summary["pendingCount"], 1);
        assert_eq!(summary["pendingKeys"], json!([]));
        assert_eq!(summary["needsAttention"], true);
        assert!(book.event(frame("c")));
        assert_eq!(card(&book)["submitted"], true);
    }

    #[test]
    fn unbound_or_secret_questions_have_no_web_answer() {
        for params in [
            json!({"questions":[{"id":"test","question":"Q?"}]}),
            json!({"threadId":"sample","turnId":"t","itemId":"i","questions":[{"id":"test","question":"Q?","isSecret":true}]}),
        ] {
            let req = Request::parse(&json!({"id":1,"method":QUESTION,"params":params})).unwrap();
            let view = req.view(None, None);
            assert_eq!(view["questions"], json!([]));
            assert!(
                req.reply(
                    &view,
                    view["contextVersion"].as_str().unwrap(),
                    None,
                    &json!({"test":["x"]})
                )
                .is_err()
            );
        }
    }
    #[test]
    fn incomplete_commands_cannot_be_approved_and_context_is_exact() {
        let mut r =
            Request::parse(&json!({"id":1,"method":COMMAND,"params":{"threadId":"sample","turnId":"t","itemId":"i","command":"pwd"}})).unwrap();
        let first = r.view(None, None);
        assert_eq!(first["options"], json!(["decline", "cancel"]));
        let ctx = json!({"command":"pwd","type":"commandExecution","cwd":"/test"});
        let v = r.view(Some(&ctx), None);
        assert!(
            r.reply(
                &v,
                first["contextVersion"].as_str().unwrap(),
                Some("accept"),
                &Value::Null
            )
            .is_err()
        );
        let version = v["contextVersion"].as_str().unwrap();
        assert_eq!(
            r.reply(&v, version, Some("accept"), &Value::Null).unwrap(),
            json!({"decision":"accept"})
        );
        r.sending = true;
        assert!(r.reply(&v, version, Some("accept"), &Value::Null).is_err());
    }
}
