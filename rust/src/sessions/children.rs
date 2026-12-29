//! Project only verified approvals. Native request IDs can be reused by
//! siblings. Every lookup and resolution remains bound to its actual source.
use super::*;
use crate::catalog::children::Paths;

impl Book {
    pub(crate) fn current_path(&self, path: &[String]) -> bool {
        path.len() >= 2
            && self
                .paths
                .get(&path[0])
                .is_some_and(|current| current == path)
            && self.attached_root(path.last().unwrap()).is_some()
    }

    pub(crate) fn replace_paths(&mut self, paths: Paths) -> bool {
        if self.paths == paths {
            return false;
        }
        for (source, path) in &self.paths {
            if paths.get(source) == Some(path) {
                continue;
            }
            let Some(id) = path.last() else { continue };
            self.replay_after.remove(source);
            self.wait_ended.remove(source);
            if let Some(t) = self
                .threads
                .get_mut(id)
                .or_else(|| self.held.get_mut(id).map(|(_, t)| t))
            {
                t.contexts.retain(|(s, _, _, _)| s != source);
                t.waiting_children.remove(source);
                t.pending.retain(|_, r| &r.approval_path != path);
                t.version += 1;
            }
        }
        self.paths = paths;
        self.changed();
        true
    }

    pub(crate) fn forget_children(&mut self, id: &str) -> bool {
        if !self.paths.values().any(|p| p.iter().any(|k| k == id)) {
            return false;
        }
        let mut retained = self.paths.clone();
        retained.retain(|_, p| !p.iter().any(|k| k == id));
        self.replace_paths(retained)
    }

    pub(crate) fn missing_child(&self, path: &[String]) -> bool {
        self.current_path(path)
            && self.threads[path.last().unwrap()]
                .pending
                .values()
                .all(|r| r.approval_path != path)
    }

    pub(crate) fn child_hint(&mut self, source: &str, waiting: bool) -> bool {
        if !waiting {
            self.replay_after.remove(source);
        }
        let Some(t) = self
            .paths
            .get(source)
            .and_then(|p| p.last())
            .and_then(|root| self.threads.get_mut(root))
        else {
            return false;
        };
        let changed = if waiting {
            t.waiting_children.insert(source.into())
        } else {
            t.waiting_children.remove(source)
        };
        if changed {
            t.version += 1;
            self.changed();
        }
        changed
    }

    pub(crate) fn needs_child_scan(&self, frame: &Value) -> bool {
        let p = &frame["params"];
        let Ok(id) = thread_id(&p["threadId"]) else {
            return false;
        };
        if self.threads.contains_key(id) {
            return false;
        }
        let released = self
            .paths
            .get(id)
            .and_then(|p| p.last())
            .is_some_and(|r| self.releases.contains_key(r));
        let method = frame["method"].as_str().unwrap_or_default();
        if frame.get("id").is_some() {
            return crate::interaction::child_approval(method)
                && (released || !self.paths.contains_key(id));
        }
        method == "thread/status/changed"
            && crate::catalog::children::waiting(p)
            && (released || self.paths.get(id).is_none_or(|p| self.missing_child(p)))
    }

    pub(super) fn child_event(&mut self, source: &str, frame: &Value) -> bool {
        let Some(path) = self.paths.get(source).filter(|p| self.current_path(p)) else {
            return false;
        };
        let root = path.last().unwrap();
        let t = self.threads.get_mut(root).unwrap();
        let params = &frame["params"];
        if params["threadId"] != source {
            return false;
        }
        let method = frame["method"].as_str().unwrap_or_default();
        if frame.get("id").is_some() {
            if !crate::interaction::child_approval(method) || !t.record_request(frame, path) {
                return false;
            }
            t.waiting_children.remove(source);
            self.replay_after.remove(source);
        } else if method == "thread/status/changed" {
            if crate::catalog::children::waiting(params) {
                return false;
            }
            // A status event cannot resolve a request, but does invalidate
            // a proof of the wait obtained before this event.
            self.wait_ended.insert(source.into(), self.last_seq);
            return self.child_hint(source, false);
        } else if method == "serverRequest/resolved" {
            self.replay_after.remove(source);
            let had_hint = t.waiting_children.remove(source);
            let Some(key) = t
                .pending
                .iter()
                .find(|(_, r)| &r.approval_path == path && r.raw_id == params["requestId"])
                .map(|(k, _)| k.clone())
            else {
                if had_hint {
                    t.version += 1;
                    self.changed();
                }
                return had_hint;
            };
            self.metrics.resolved_requests.inc();
            if let Some(entry) = t.pending.remove(&key)
                && let Some(op) = entry.operation
            {
                self.resolved.push((root.clone(), op));
            }
        } else {
            let Ok(turn) = ident(&params["turnId"]) else {
                return false;
            };
            match method {
                "item/fileChange/patchUpdated" => t.remember_source(
                    source,
                    turn,
                    &json!({"type":"fileChange","id":params["itemId"],"changes":params["changes"]}),
                ),
                "item/started" | "item/completed"
                    if matches!(
                        params["item"]["type"].as_str(),
                        Some("fileChange" | "commandExecution")
                    ) =>
                {
                    t.remember_source(source, turn, &params["item"])
                }
                _ => return false,
            }
            if !t.pending.values().any(|r| &r.approval_path == path) {
                return false;
            }
        }
        t.version += 1;
        self.changed();
        true
    }
}

impl Thread {
    pub(super) fn record_request(&mut self, frame: &Value, path: &[String]) -> bool {
        let params = &frame["params"];
        let bound = self.recent_context(params).cloned();
        let mut request = Request::parse(frame);
        if let Some(req) = &mut request {
            req.bind_turn(self.active.as_deref());
            req.item_context = bound;
            req.approval_path = path.to_vec();
        }
        let local = path.is_empty();
        if let Some(old) = self
            .pending
            .values_mut()
            .find(|v| v.raw_id == frame["id"] && v.approval_path == path)
        {
            if (local && params["threadId"] != self.meta["id"])
                || (old.method == frame["method"] && old.params == *params)
            {
                return false;
            }
            let submitted = old.sending || old.operation.take().is_some();
            old.sending = submitted;
            if let Some(mut request) = request {
                request.key.clone_from(&old.key);
                request.position = old.position;
                request.sending = submitted;
                *old = request;
            } else {
                old.sending = true;
                self.uncertain = true;
            }
        } else if (!local || params["threadId"] == self.meta["id"])
            && self.pending.len() < 32
            && let Some(mut request) = request
        {
            request.position = self.version;
            self.pending.insert(request.key.clone(), request);
        } else {
            self.uncertain = true;
        }
        true
    }
}
