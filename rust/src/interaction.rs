//! Public views and validated native replies. A submitted request stays visible
//! until the daemon resolves/cancels it, including decisions from another client.
use crate::{
    crypto,
    web::{Api, BAD, STALE},
};
use serde_json::{Value, json};
use std::collections::HashSet;

const COMMAND: &str = "item/commandExecution/requestApproval";
const FILE: &str = "item/fileChange/requestApproval";
const QUESTION: &str = "item/tool/requestUserInput";
const PERMISSION: &str = "item/permissions/requestApproval";

pub struct Submission {
    pub operation: String,
    pub executor: String,
    pub epoch: String,
}

pub struct Request {
    pub raw_id: Value,
    pub method: String,
    pub params: Value,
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
        if !(raw_id.is_i64() || string(&raw_id).is_some())
            || method.len() > 160
            || params.to_string().len() > 1024 * 1024
        {
            return None;
        }
        Some(Self {
            raw_id,
            method: method.into(),
            params: params.clone(),
            key: crate::store::id(),
            operation: None,
            sending: false,
        })
    }
    pub fn view(&self, context: Option<&Value>) -> Value {
        let p = &self.params;
        let mut view = json!({"key":self.key,"method":self.method,"title":"请在原终端处理此请求",
            "reason":p["reason"].as_str().unwrap_or(""),"options":[]});
        let mut complete = ["threadId", "turnId", "itemId"]
            .iter()
            .all(|field| crate::sessions::ident(&p[*field]).is_ok());
        match self.method.as_str() {
            FILE | COMMAND => {
                let kind = p["kind"].as_str().unwrap_or("command");
                let file = self.method == FILE;
                let network = &p["networkApprovalContext"];
                let ordinary = kind == "command" && network.is_null();
                view["title"] = json!(if file {
                    "文件修改审批"
                } else if !network.is_null() {
                    "网络访问审批"
                } else {
                    match kind {
                        "writeStdin" => "向终端输入审批",
                        "humanCommand" => "人工确认审批",
                        _ => "命令执行审批",
                    }
                });
                for key in ["command", "cwd", "reason", "grantRoot", "environmentId"] {
                    let s = p[key].as_str().unwrap_or("");
                    complete &= p[key].is_null() || p[key].is_string();
                    view[key] = json!(s);
                }
                view["networkContext"] = network.clone();
                view["permissions"] = p["additionalPermissions"].clone();
                if file {
                    let changes = context
                        .filter(|v| v["type"] == "fileChange")
                        .and_then(|v| v["changes"].as_array())
                        .filter(|rows| !rows.is_empty());
                    if let Some(changes) = changes {
                        let mut diff = String::new();
                        let mut files = Vec::new();
                        for row in changes {
                            let Some(path) = string(&row["path"]) else {
                                complete = false;
                                break;
                            };
                            let Some(text) = row["diff"].as_str() else {
                                complete = false;
                                break;
                            };
                            files.push(path);
                            diff.push_str(&format!("{path}\n{text}\n"));
                        }
                        view["fileChanges"] = json!(files.join("\n"));
                        view["diff"] = json!(diff);
                    } else {
                        complete = false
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
                let allowed = ["accept", "acceptForSession", "decline", "cancel"];
                view["options"] = json!(
                    allowed
                        .into_iter()
                        .filter(|decision| {
                            if *decision == "acceptForSession" && !ordinary {
                                return false;
                            }
                            p["availableDecisions"].is_null()
                                || p["availableDecisions"]
                                    .as_array()
                                    .is_some_and(|items| items.iter().any(|item| item == decision))
                        })
                        .collect::<Vec<_>>()
                );
            }
            PERMISSION => {
                view["title"] = json!("权限申请");
                view["cwd"] = p["cwd"].clone();
                view["permissions"] = p["permissions"].clone();
                complete &= string(&p["cwd"]).is_some()
                    && p["permissions"].as_object().is_some_and(|obj| {
                        !obj.is_empty()
                            && obj
                                .keys()
                                .all(|k| matches!(k.as_str(), "fileSystem" | "network"))
                    });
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
                            crate::sessions::ident(&q["id"])
                                .is_ok_and(|v| seen.insert(v.to_owned()))
                                && string(&q["question"]).is_some()
                                && (q["isOther"].is_null() || q["isOther"].is_boolean())
                                && (q["isSecret"].is_null() || q["isSecret"] == false)
                                && (q["options"].is_null()
                                    || q["options"].as_array().is_some_and(|opts| {
                                        opts.iter().all(|o| string(&o["label"]).is_some())
                                    }))
                        })
                });
            }
            _ => complete = false,
        }
        let big = view.to_string().len() > 256 * 1024
            || ["cwd", "grantRoot"]
                .iter()
                .any(|k| view[*k].as_str().is_some_and(|s| s.len() > 4096));
        if big || !complete {
            if big {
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
            view["contextIssue"] = json!(if big { "oversize" } else { "missing" });
            if let Some(options) = view["options"].as_array_mut() {
                options.retain(|v| v == "decline" || v == "cancel");
            }
            if self.method == QUESTION {
                view["questions"] = json!([])
            }
        }
        view["contextVersion"] = json!(crypto::sha256(view.to_string().as_bytes()));
        view["submitted"] = json!(self.operation.is_some() || self.sending);
        view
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
                let key = string(&q["id"]).ok_or(BAD)?;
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
            PERMISSION => Ok(
                json!({"permissions":if choice=="accept"{self.params["permissions"].clone()}else{json!({})},"scope":"turn"}),
            ),
            _ => Err(BAD),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn unbound_or_secret_questions_have_no_web_answer() {
        for params in [
            json!({"questions":[{"id":"test","question":"Q?"}]}),
            json!({"threadId":"sample","turnId":"t","itemId":"i","questions":[{"id":"test","question":"Q?","isSecret":true}]}),
        ] {
            let req = Request::parse(&json!({"id":1,"method":QUESTION,"params":params})).unwrap();
            let view = req.view(None);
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
        let first = r.view(None);
        assert_eq!(first["options"], json!(["decline", "cancel"]));
        let ctx = json!({"command":"pwd","type":"commandExecution","cwd":"/test"});
        let v = r.view(Some(&ctx));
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
