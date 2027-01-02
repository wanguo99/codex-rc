//! Approval evidence is independent of transcript retention. A recent item can
//! bind a new request. Once bound, each pending request owns its own reference
//! until a revision replaces it or the native request is resolved.
use crate::sessions::{Thread, ident};
use serde_json::{Value, json};
use std::sync::Arc;

const RECENT: usize = 4;
const APPROVAL_BYTES: usize = 256 * 1024;

fn evidence(row: &Value) -> Option<Value> {
    let kind = row["type"].as_str()?;
    let mut context = match kind {
        "commandExecution" => {
            let text = |key: &str| row[key].as_str().filter(|s| !s.trim().is_empty());
            json!({"command":text("command")?,"cwd":text("cwd")?})
        }
        "fileChange" => {
            let changes = row["changes"].as_array().filter(|v| !v.is_empty())?;
            let mut labels = Vec::new();
            let mut diffs = Vec::new();
            for change in changes {
                let path = change["path"].as_str().filter(|s| !s.trim().is_empty())?;
                let diff = change["diff"].as_str()?;
                let kind = &change["kind"];
                let action = match kind["type"].as_str()? {
                    "add" => "新增",
                    "delete" => "删除",
                    "update" => "修改",
                    _ => return None,
                };
                let mut label = format!("{action} {path}");
                if !kind["move_path"].is_null() {
                    if kind["type"] != "update" {
                        return None;
                    }
                    label.push_str(" → ");
                    label.push_str(
                        kind["move_path"]
                            .as_str()
                            .filter(|s| !s.trim().is_empty())?,
                    );
                }
                diffs.push(format!("{label}\n{diff}"));
                labels.push(label);
            }
            json!({"fileChanges":labels.join("\n"),"diff":diffs.join("\n\n")})
        }
        _ => return None,
    };
    if super::encoded(&context) > APPROVAL_BYTES {
        context = json!({"oversize":true});
    }
    context["type"] = json!(kind);
    if kind == "fileChange" {
        // Distinct changes may join into identical display strings. Bind the
        // original ordered list as well, without storing another full patch.
        context["sourceDigest"] =
            json!(crate::crypto::sha256(row["changes"].to_string().as_bytes()));
    }
    Some(context)
}

impl Thread {
    pub(in crate::sessions) fn recent_context(&self, p: &Value) -> Option<&Arc<Value>> {
        self.contexts
            .iter()
            .rev()
            .find(|(source, turn, item, _)| {
                p["threadId"] == *source && p["turnId"] == *turn && p["itemId"] == *item
            })
            .map(|(_, _, _, value)| value)
    }

    pub(in crate::sessions) fn remember_context(&mut self, turn: &str, row: &Value) {
        let Some(source) = self.meta["id"].as_str().map(str::to_owned) else {
            return;
        };
        self.remember_source(&source, turn, row);
    }

    pub(in crate::sessions) fn remember_source(&mut self, source: &str, turn: &str, row: &Value) {
        let Ok(id) = ident(&row["id"]) else {
            return;
        };
        // Even a malformed revision supersedes its predecessor. No
        // historical item can establish that it contains this revision.
        let context = evidence(row)
            .or_else(|| (row["type"] == "fileChange").then(|| json!({"invalid":true})))
            .map(Arc::new);
        self.contexts
            .retain(|(s, t, i, _)| s != source || t != turn || i != id);
        if let Some(value) = &context {
            if self.contexts.len() == RECENT {
                self.contexts.pop_front();
            }
            self.contexts
                .push_back((source.into(), turn.into(), id.into(), Arc::clone(value)));
        }
        for request in self.pending.values_mut() {
            let p = &request.params;
            if p["threadId"] == source
                && p["turnId"] == turn
                && p["itemId"] == id
                && request.item_context != context
            {
                // A resolution of the revised request cannot verify an older
                // submission. Keep its sent flag so it cannot be replayed.
                if request.operation.take().is_some() {
                    request.sending = true;
                }
                request.item_context.clone_from(&context);
                request.context_retry = None;
            }
        }
    }
}

impl crate::sessions::Book {
    pub(crate) fn missing_contexts(&self, id: &str) -> Vec<String> {
        let Some(t) = self.attached_root(id).filter(|t| !t.uncertain) else {
            return vec![];
        };
        let mut requests: Vec<_> = t
            .pending
            .values()
            .filter(|r| {
                r.missing_evidence().is_some()
                    && (r.approval_path.is_empty() || self.current_path(&r.approval_path))
                    && t.context(r)["contextIssue"] == "missing"
            })
            .collect();
        requests.sort_by_key(|r| r.position);
        requests
            .into_iter()
            .take(4)
            .map(|r| r.key.clone())
            .collect()
    }
}

impl Thread {
    pub(crate) fn fill_context(
        &mut self,
        key: &str,
        retry: tokio::time::Instant,
        row: &Value,
    ) -> bool {
        let Some(req) = self.pending.get_mut(key) else {
            return false;
        };
        if req.context_retry != Some(retry) || req.submitted() || self.uncertain {
            return false;
        }
        let Some(ctx) = evidence(row) else {
            return false;
        };
        if ctx["type"] == "commandExecution" && ctx["command"] != req.params["command"] {
            return false;
        }
        req.item_context = Some(Arc::new(ctx));
        self.version += 1;
        true
    }
}
