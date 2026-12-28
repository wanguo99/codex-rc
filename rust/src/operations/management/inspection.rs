//! Prove the relationships before exposing titles or treating an empty set as zero.
use super::*;
use std::collections::HashMap;
const BAD: Fault = rpc::NATIVE;
#[derive(Copy, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub(super) struct Block {
    reason: &'static str,
    active_reference_count: Option<usize>,
}
impl Block {
    pub(super) const UNKNOWN: Self = Self::unverified("unverifiable");
    pub(super) const fn unverified(reason: &'static str) -> Self {
        Self {
            reason,
            active_reference_count: None,
        }
    }
    pub(super) fn active(n: usize) -> Self {
        Self {
            reason: "active_references",
            active_reference_count: Some(n),
        }
    }
}
#[derive(Default)]
pub(super) struct Inspection {
    refs: HashSet<String>,
    items: Vec<Value>,
    positions: HashMap<String, usize>,
}
fn sources() -> Value {
    json!([
        "cli",
        "vscode",
        "exec",
        "appServer",
        "unknown",
        "subAgent",
        "subAgentReview",
        "subAgentCompact",
        "subAgentThreadSpawn",
        "subAgentOther"
    ])
}
pub(super) async fn find(l: &Live, id: &str, archived: bool) -> Api<()> {
    if !archived {
        return catalog::review(l, id).await.map(drop);
    }
    l.thread_scope.require(id)?;
    l.identity().await?;
    let mut params = catalog::listing(100, None);
    params["archived"] = json!(true);
    params["includedThreadIds"] = json!([id]);
    let result = l.rpc.call("thread/list", params).await?;
    let ([row], None) = catalog::catalog_page(&result)? else {
        return Err(MISSING);
    };
    if row["id"] != id
        || row.get("archived").is_some_and(|v| v != true)
        || !row["parentThreadId"].is_null()
        || !row["attachedToThreadId"].is_null()
        || row["source"].get("subAgent").is_some()
        || row["ephemeral"] == true
    {
        return Err(MISSING);
    }
    Ok(())
}
pub(super) async fn metadata(l: &Live, id: &str) -> Api<Value> {
    l.thread_scope.require(id)?;
    let mut result = l
        .rpc
        .call("thread/read", json!({"threadId":id,"includeTurns":false}))
        .await?;
    let row = result["thread"].take();
    if row["id"] != id || !sessions::metadata(&row) {
        return Err(BAD);
    }
    Ok(row)
}
pub(super) fn local_busy(t: &Thread) -> bool {
    t.active.is_some()
        || t.has_attention()
        || t.dispatching
        || t.uncertain
        || t.attachment_pending()
        || t.meta["status"]["type"] == "active"
        || t.meta["status"]["activeFlags"]
            .as_array()
            .is_some_and(|a| !a.is_empty())
}
pub(super) fn busy(l: &Live, row: &Value) -> Api<bool> {
    let id = sessions::thread_id(&row["id"])?;
    let status = &row["status"];
    let b = l.book()?;
    if !l.thread_scope.allows(id)
        || b.held.contains_key(id)
        || !matches!(
            status["type"].as_str(),
            Some("idle" | "active" | "notLoaded")
        )
    {
        return Err(BAD);
    }
    Ok(status["type"] == "active"
        || status["activeFlags"]
            .as_array()
            .is_some_and(|a| !a.is_empty())
        || b.threads.get(id).is_some_and(local_busy))
}
fn parent(row: &Value) -> Api<&str> {
    if !row["parentThreadId"].is_null() {
        return sessions::thread_id(&row["parentThreadId"]);
    }
    let spawn = &row["source"]["subAgent"]["thread_spawn"];
    if row["ephemeral"] == true
        || !row["attachedToThreadId"].is_null()
        || spawn["depth"].as_u64().unwrap_or(0) == 0
    {
        return Err(BAD);
    }
    sessions::thread_id(&spawn["parent_thread_id"])
}
fn verify(root: &str, parents: &HashMap<String, String>) -> Api<()> {
    let mut verified = HashSet::from([root]);
    for id in parents.keys() {
        let mut cur = id.as_str();
        let mut path = HashSet::new();
        while !verified.contains(cur) {
            if !path.insert(cur) {
                return Err(BAD);
            }
            cur = parents.get(cur).ok_or(BAD)?;
        }
        verified.extend(path);
    }
    Ok(())
}
fn compact(row: &Value) -> Value {
    json!({"id":row["id"],"status":row["status"],"name":row["name"].as_str().map(|s|s.trim().chars().take(120).collect::<String>()),"parentThreadId":row["parentThreadId"],"attachedToThreadId":row["attachedToThreadId"],"ephemeral":row["ephemeral"],"forkedFromId":row["forkedFromId"],"threadSource":row["threadSource"]})
}
async fn relatives(l: &Live, root: &str, key: &str, leaf: bool) -> Api<Vec<Value>> {
    let mut rows = Vec::new();
    for archived in [false, true] {
        let limit = if leaf { 1 } else { 100 };
        let mut params = json!({(key):root,"archived":archived,"currentAccountOnly":true,"sourceKinds":sources(),"modelProviders":[],"limit":limit,"cursor":null});
        if leaf || key == "attachedToThreadId" {
            params["useStateDbOnly"] = json!(true);
        }
        let mut seen = HashSet::new();
        loop {
            let result = l.rpc.call("thread/list", params.clone()).await?;
            let (data, next) = catalog::catalog_page(&result)?;
            if data.len() > limit {
                return Err(BAD);
            }
            for row in data {
                if leaf {
                    return Ok(vec![Value::Null]);
                }
                if key == "attachedToThreadId" && row[key] != root {
                    continue;
                }
                if row["id"] == root {
                    return Err(BAD);
                }
                let mut item = compact(row);
                if key == "ancestorThreadId" {
                    item["parentThreadId"] = json!(parent(row)?);
                }
                rows.push(item);
            }
            let Some(next) = next else { break };
            if seen.len() >= 10 || !seen.insert(next.clone()) {
                return Err(BAD);
            }
            params["cursor"] = json!(next);
        }
    }
    Ok(rows)
}
fn related(
    root: &str,
    id: &str,
    loaded: &HashMap<String, Value>,
    known: &HashSet<String>,
    delete: bool,
) -> bool {
    let mut queue = vec![id];
    let mut seen = HashSet::new();
    while let Some(child) = queue.pop() {
        if child == root || (delete && known.contains(child)) {
            return true;
        }
        if !seen.insert(child) {
            continue;
        }
        if let Some(row) = loaded.get(child) {
            for key in ["parentThreadId", "attachedToThreadId", "forkedFromId"] {
                if (delete || key == "parentThreadId")
                    && let Some(p) = row[key].as_str()
                {
                    queue.push(p);
                }
            }
        }
    }
    false
}
impl Inspection {
    fn record(&mut self, row: &Value, mut relation: &str, busy: bool) -> Api<()> {
        let id = sessions::thread_id(&row["id"])?;
        let index = *self
            .positions
            .entry(id.to_owned())
            .or_insert(self.items.len());
        let prev = self.items.get(index);
        if prev.is_some_and(|p| p["relation"] == "attached") {
            relation = "attached";
        }
        let name = row["name"]
            .as_str()
            .map(str::trim)
            .filter(|n| !n.is_empty())
            .map(|s| s.chars().take(120).collect::<String>())
            .or_else(|| prev.and_then(|p| p["title"].as_str()).map(str::to_owned));
        let item = json!({"threadId":id,"title":name,"relation":relation,"status":if busy {"active"}else{row["status"]["type"].as_str().ok_or(BAD)?},"persistent":matches!(relation,"attached"|"fork") && row["ephemeral"]!=true,"canInclude":false});
        if index == self.items.len() {
            self.items.push(item);
        } else {
            self.items[index] = item;
        }
        Ok(())
    }
    pub(super) fn view(mut self, l: &Live, id: &str, blocked: Option<Block>) -> Value {
        let count = blocked.map_or(Some(0), |b| b.active_reference_count);
        if count.is_none() {
            self.items.clear();
        }
        let truncated = self.items.len() > 50;
        self.items.truncate(50);
        json!({"threadId":id,"targetId":l.target.id,"epoch":l.epoch,"reason":blocked.map(|b|b.reason),"activeReferenceCount":count,"truncated":truncated,"items":self.items})
    }
    async fn loaded(
        &mut self,
        l: &Live,
        root: &str,
        known: &HashSet<String>,
        delete: bool,
        candidates: &HashSet<String>,
    ) -> Api<Option<Block>> {
        let mut loaded = HashMap::new();
        let mut cursor = None::<String>;
        let mut seen = HashSet::new();
        loop {
            let result = l
                .rpc
                .call("thread/loaded/list", json!({"limit":100,"cursor":cursor}))
                .await?;
            let (ids, next) = catalog::page(&result)?;
            if ids.len() > 100 {
                return Err(BAD);
            }
            for raw in ids {
                let id = sessions::thread_id(raw)?;
                if id == root || loaded.contains_key(id) {
                    continue;
                }
                if loaded.len() >= 500 || !l.thread_scope.allows(id) {
                    return Err(BAD);
                }
                let row = metadata(l, id).await?;
                loaded.insert(id.to_owned(), compact(&row));
            }
            let Some(next) = next else { break };
            if seen.len() >= 10 || !seen.insert(next.clone()) {
                return Err(BAD);
            }
            cursor = Some(next);
        }
        let mut keys = loaded.keys().collect::<Vec<_>>();
        keys.sort();
        for id in keys {
            if !related(root, id, &loaded, known, delete) {
                continue;
            }
            let row = &loaded[id];
            let active = busy(l, row)?;
            if !delete {
                if active {
                    return Err(BAD);
                }
                continue;
            }
            if !active && row["status"]["type"] == "notLoaded" {
                if candidates.contains(id) {
                    return Err(BAD);
                }
                continue;
            }
            if !known.contains(id)
                && !l
                    .book()?
                    .threads
                    .get(id)
                    .is_some_and(|t| t.created_here && t.attached)
            {
                let mut params = catalog::listing(100, None);
                params["includedThreadIds"] = json!([id]);
                params["sourceKinds"] = sources();
                let result = l.rpc.call("thread/list", params).await?;
                if !catalog::catalog_page(&result)?
                    .0
                    .iter()
                    .any(|row| row["id"] == id.as_str())
                {
                    return Ok(Some(Block::unverified("occupied_elsewhere")));
                }
            }
            self.refs.insert(id.clone());
            let relation = if row["attachedToThreadId"] == root {
                "attached"
            } else if row["forkedFromId"] == root {
                "fork"
            } else {
                "descendant"
            };
            self.record(row, relation, active)?;
        }
        Ok(None)
    }
    pub(super) async fn check(
        &mut self,
        l: &Live,
        root: &str,
        delete: bool,
        selected: &[String],
    ) -> Api<Option<Block>> {
        let meta = metadata(l, root).await?;
        if busy(l, &meta)? {
            if !delete {
                return Err(BAD);
            }
            self.refs.insert(root.to_owned());
            self.record(&meta, "self", true)?;
        }
        let mut parents = HashMap::new();
        for row in relatives(l, root, "ancestorThreadId", false).await? {
            let id = sessions::thread_id(&row["id"])?;
            let p = sessions::thread_id(&row["parentThreadId"])?;
            if parents
                .insert(id.to_owned(), p.to_owned())
                .is_some_and(|prior| prior != p)
            {
                return Err(BAD);
            }
            let active = busy(l, &row)?;
            if active || (delete && row["status"]["type"] == "idle") {
                if !delete {
                    return Err(BAD);
                }
                self.refs.insert(id.to_owned());
                self.record(&row, "descendant", active)?;
            }
        }
        verify(root, &parents)?;
        let mut attached = HashSet::new();
        let mut candidates = HashSet::new();
        if delete {
            for row in relatives(l, root, "attachedToThreadId", false).await? {
                let id = sessions::thread_id(&row["id"])?;
                let active = busy(l, &row)?;
                self.record(&row, "attached", active)?;
                if active || row["status"]["type"] != "notLoaded" {
                    self.refs.insert(id.to_owned());
                }
                let first = attached.insert(id.to_owned());
                if !active
                    && row["status"]["type"] == "notLoaded"
                    && row["ephemeral"] != true
                    && row["parentThreadId"].is_null()
                    && row["forkedFromId"] == root
                    && row["threadSource"] == "tui_side_chat"
                    && !l.book()?.threads.contains_key(id)
                {
                    if first {
                        candidates.insert(id.to_owned());
                    }
                } else {
                    candidates.remove(id);
                }
            }
        }
        let known = parents.keys().chain(&attached).cloned().collect();
        if let Some(block) = self.loaded(l, root, &known, delete, &candidates).await? {
            return Ok(Some(block));
        }
        if !self.refs.is_empty() {
            return Ok(Some(Block::active(self.refs.len())));
        }
        if !selected.is_empty() && selected.iter().cloned().collect::<HashSet<_>>() != attached {
            return Err(BAD);
        }
        if attached.is_empty() {
            return Ok(None);
        }
        let blocked = Some(Block {
            reason: "attached_dependency",
            active_reference_count: Some(0),
        });
        if attached.len() <= 20 && parents.is_empty() && attached == candidates {
            for id in &attached {
                for key in ["ancestorThreadId", "attachedToThreadId"] {
                    if !relatives(l, id, key, true).await?.is_empty() {
                        return Ok(blocked);
                    }
                }
            }
            if !selected.is_empty() {
                return Ok(None);
            }
            for item in &mut self.items {
                item["canInclude"] = json!(true);
            }
        }
        Ok(blocked)
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn every_chain_must_reach_authorized_root() {
        let mut map = HashMap::from([
            ("child".to_string(), "root".to_string()),
            ("nested".to_string(), "child".to_string()),
        ]);
        verify("root", &map).unwrap();
        for invalid in ["nested", "child", "foreign"] {
            map.insert("child".into(), invalid.into());
            assert!(verify("root", &map).is_err());
        }
    }
}
