//! Only a complete loaded, current-account membership pass can join a spawn
//! chain. A child never gets a chat entry or access to the root transcript.
use super::*;
use crate::sessions::Book;
use std::collections::HashMap;
mod replay;

const MAX_DEPTH: usize = 100;
pub(crate) type Paths = HashMap<String, Vec<String>>;

pub(crate) fn sources() -> Value {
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

fn parent(row: &Value) -> Option<&str> {
    spawn_parent(row, false)
}

fn spawn_parent(row: &Value, include_saved: bool) -> Option<&str> {
    let spawn = &row["source"]["subAgent"]["thread_spawn"];
    let parent = sessions::thread_id(&spawn["parent_thread_id"]).ok()?;
    (spawn["depth"].as_u64()? > 0
        && parent != row["id"]
        && (row["parentThreadId"].is_null() || row["parentThreadId"] == parent)
        && row["ephemeral"] != true
        && row["archived"] != true
        && row["attachedToThreadId"].is_null()
        && (include_saved || matches!(row["status"]["type"].as_str(), Some("idle" | "active"))))
    .then_some(parent)
}

// For a read, allow saved descendants but still require every native
// spawn edge up to this particular root in the same authorized page.
fn descendants(scope: &ThreadScope, root: &str, data: &Value) -> Api<Value> {
    let (rows, cursor) = catalog_page(data)?;
    let mut ids = HashSet::new();
    if rows.len() > MAX_DEPTH || rows.iter().any(|row| !ids.insert(&row["id"])) {
        return Err(crate::web::Fault(
            axum::http::StatusCode::CONFLICT,
            "HTTP_409",
            "无法核对子智能体目录。",
        ));
    }
    let mut parents = HashMap::new();
    for row in rows {
        let key = sessions::thread_id(&row["id"])?;
        if key != root
            && scope.allows(key)
            && let Some(p) = spawn_parent(row, true)
        {
            parents.insert(key, p);
        }
    }
    let mut items = Vec::new();
    for row in rows {
        let key = sessions::thread_id(&row["id"])?;
        let Some(&first) = parents.get(key) else {
            continue;
        };
        let mut cur = first;
        for _ in 0..parents.len() {
            if cur == root {
                let title = ["agentNickname", "name"]
                    .iter()
                    .find_map(|k| row[*k].as_str().filter(|s| !s.is_empty()))
                    .unwrap_or("子会话");
                items.push(json!({"id":key,"parentId":first,"title":title.chars().take(120).collect::<String>(),
                    "role":row["agentRole"].as_str(),"status":row["status"]["type"]}));
                break;
            }
            let Some(next) = parents.get(cur) else { break };
            cur = next;
        }
    }
    Ok(json!({"items":items,"more":cursor.is_some()}))
}

pub(super) async fn list(l: &Live, root: &str) -> Api<Value> {
    let params = json!({"ancestorThreadId":root,"currentAccountOnly":true,"archived":false,
        "sourceKinds":sources(),"modelProviders":[],"limit":100});
    let data = l.rpc.call("thread/list", params).await?;
    descendants(&l.thread_scope, root, &data)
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
        self.paths_matching(book, roots, removals, |root| {
            book.attached_root(root).is_some()
        })
    }

    // Do not publish these paths. A waiting child may only request a fresh
    // attachment; it does not authorize response or history operations.
    pub(super) fn waiting_roots(
        &self,
        book: &Book,
        roots: &HashSet<String>,
        removals: u64,
    ) -> HashSet<String> {
        if self.waiting.is_empty() || book.releases.is_empty() {
            return HashSet::new();
        }
        self.paths_matching(book, roots, removals, |root| {
            book.releases.contains_key(root)
        })
        .into_iter()
        .filter(|(id, _)| self.waiting.contains(id))
        .filter_map(|(_, mut p)| p.pop())
        .collect()
    }

    fn paths_matching(
        &self,
        book: &Book,
        roots: &HashSet<String>,
        removals: u64,
        eligible: impl Fn(&str) -> bool,
    ) -> Paths {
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
                    if eligible(next)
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
    fn saved_children_need_a_complete_authorized_chain() {
        let mut first = spawn("a", "root");
        first["status"] = json!({"type":"notLoaded"});
        let rows =
            json!({"data":[spawn("b","a"),first,spawn("c","d"),spawn("d","c"),spawn("e","gone")]});
        let scope = |ids: &[&str]| ThreadScope::new(ids.iter().map(|s| s.to_string()).collect());
        assert_eq!(
            descendants(&scope(&[]), "root", &rows).unwrap()["items"]
                .as_array()
                .unwrap()
                .len(),
            2
        );
        assert_eq!(
            descendants(&scope(&["root", "b"]), "root", &rows).unwrap()["items"],
            json!([])
        );
        assert!(descendants(&scope(&[]), "root", &json!({"data":[first,first]})).is_err());
        assert!(parent(&first).is_none());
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
