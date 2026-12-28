//! Only a complete loaded, current-account membership pass can join a spawn
//! chain. A child never gets a chat entry or access to the root transcript.
use super::*;
use crate::sessions::Book;
use std::collections::HashMap;
mod replay;

const MAX_DEPTH: usize = 100;
pub(crate) type Paths = HashMap<String, Vec<String>>;

fn parent(row: &Value) -> Option<&str> {
    let spawn = &row["source"]["subAgent"]["thread_spawn"];
    let parent = sessions::thread_id(&spawn["parent_thread_id"]).ok()?;
    (spawn["depth"].as_u64()? > 0
        && parent != row["id"]
        && (row["parentThreadId"].is_null() || row["parentThreadId"] == parent)
        && row["ephemeral"] != true
        && row["archived"] != true
        && row["attachedToThreadId"].is_null()
        && matches!(row["status"]["type"].as_str(), Some("idle" | "active")))
    .then_some(parent)
}

pub(crate) fn waiting(row: &Value) -> bool {
    row["status"]["type"] == "active"
        && row["status"]["activeFlags"]
            .as_array()
            .is_some_and(|flags| flags.iter().any(|flag| flag == "waitingOnApproval"))
}

#[derive(Default)]
pub(super) struct Spawns {
    parents: HashMap<String, Option<String>>,
    waiting: HashSet<String>,
}

impl Spawns {
    pub(super) fn observe(&mut self, id: &str, row: &Value) {
        let source = parent(row).map(str::to_owned);
        if source.is_some() && waiting(row) {
            self.waiting.insert(id.to_owned());
        }
        self.parents
            .entry(id.to_owned())
            .and_modify(|prior| {
                if prior != &source {
                    *prior = None;
                }
            })
            .or_insert(source);
    }

    pub(super) fn paths(&self, book: &Book, roots: &HashSet<String>, removals: u64) -> Paths {
        let mut paths = Paths::new();
        for (id, first) in &self.parents {
            if first.is_none() || roots.contains(id) {
                continue;
            }
            let mut path = vec![id.clone()];
            while let Some(Some(next)) = self.parents.get(path.last().unwrap()) {
                if path.len() > MAX_DEPTH || path.contains(next) {
                    break;
                }
                path.push(next.clone());
                if roots.contains(next) {
                    if book.attached_root(next).is_some()
                        && !path.iter().any(|key| book.removed_after(key, removals))
                        && self.parents.get(next).is_none_or(Option::is_none)
                    {
                        paths.insert(id.clone(), path);
                    }
                    break;
                }
            }
        }
        paths
    }
}

pub(crate) async fn verify(l: &Live, path: &[String], loaded: &[String]) -> Api<()> {
    let (root, children) = path.split_last().ok_or(STALE)?;
    if children.is_empty()
        || children.len() > MAX_DEPTH
        || !path
            .iter()
            .all(|id| l.thread_scope.allows(id) && loaded.contains(id))
        || !l.book()?.current_path(path)
    {
        return Err(STALE);
    }
    let mut params = listing(MAX_DEPTH, None);
    params["ancestorThreadId"] = json!(root);
    params["includedThreadIds"] = json!(children);
    params["sourceKinds"] = json!(["subAgentThreadSpawn"]);
    let mut seen = HashSet::new();
    let mut found = HashSet::new();
    loop {
        let page = l.rpc.call("thread/list", params.clone()).await?;
        let (rows, next) = catalog_page(&page)?;
        if rows.len() > MAX_DEPTH || !l.book()?.current_path(path) {
            return Err(STALE);
        }
        for row in rows {
            let id = sessions::thread_id(&row["id"])?;
            let index = children.iter().position(|child| child == id).ok_or(STALE)?;
            if parent(row) != Some(path[index + 1].as_str()) || (index == 0 && !waiting(row)) {
                return Err(STALE);
            }
            found.insert(index);
        }
        let Some(cursor) = next else { break };
        if seen.len() >= MAX_DEPTH {
            return Err(STALE);
        }
        params["cursor"] = json!(advance(&mut seen, cursor)?);
    }
    if found.len() != children.len() {
        return Err(STALE);
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn spawn(id: &str, parent: &str) -> Value {
        json!({"id":id, "status":{"type":"active","activeFlags":["waitingOnApproval"]},
            "source":{"subAgent":{"thread_spawn":{"parent_thread_id":parent,"depth":1}}}})
    }

    #[test]
    fn verified_lineage_only_and_no_revival_after_removal() {
        let mut b = Book::default();
        let mut t = Thread::new(&json!({"id":"r","source":"cli","status":{"type":"idle"}}));
        t.attached = true;
        b.threads.insert("r".into(), t);
        let mut links = Spawns::default();
        let roots = HashSet::from(["r".to_owned()]);
        for (child, upper) in [
            ("child", "r"),
            ("grand", "child"),
            ("a", "b"),
            ("b", "a"),
            ("dangling", "missing"),
        ] {
            links.observe(child, &spawn(child, upper));
        }
        for (key, value) in [
            ("ephemeral", json!(true)),
            ("parentThreadId", json!("other")),
            ("attachedToThreadId", json!("r")),
            ("archived", json!(true)),
        ] {
            let mut row = spawn(key, "r");
            row[key] = value;
            links.observe(key, &row);
        }
        let paths = links.paths(&b, &roots, 0);
        assert_eq!(paths.len(), 2);
        assert_eq!(paths["grand"], ["grand", "child", "r"]);
        b.remove_thread("child", false);
        assert!(links.paths(&b, &roots, 0).is_empty());
        links.observe("child", &spawn("child", "other"));
        assert!(links.paths(&b, &roots, b.removals).is_empty());
    }
}
