//! Explicit lifecycle changes and account-scoped deletion diagnostics.
use super::*;
use crate::reads::{self, Kind};
use crate::web::INVALID_BODY;
use axum::{extract::Query, routing::delete};
use std::collections::{HashSet, VecDeque};
use std::sync::Mutex;
mod cleanup;
mod inspection;
pub(crate) use cleanup::{Cleanup, Enqueue, start_cleanup, subscribe};
use inspection::{Block, Inspection};
#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
pub(super) struct Delete {
    confirm_id: String,
    #[serde(default)]
    archived: bool,
    #[serde(default)]
    saved_side_chat_ids: Vec<String>,
}
#[derive(Serialize)]
#[serde(untagged)]
pub(super) enum Form {
    Rename(Rename),
    Archive {},
    Unarchive {},
    Delete(Delete),
}
#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Rename {
    name: String,
    #[serde(default)]
    archived: bool,
}
pub(super) fn parse(action: &str, fields: Value) -> Api<Form> {
    match action {
        "rename" => {
            let mut body: Rename = serde_json::from_value(fields).map_err(|_| INVALID_BODY)?;
            body.name = body.name.trim().to_owned();
            if !(1..=120).contains(&body.name.chars().count()) {
                return Err(INVALID_BODY);
            }
            Ok(Form::Rename(body))
        }
        "archive" if fields == json!({}) => Ok(Form::Archive {}),
        "unarchive" if fields == json!({}) => Ok(Form::Unarchive {}),
        "delete" => {
            let body: Delete = serde_json::from_value(fields).map_err(|_| INVALID_BODY)?;
            let ids = &body.saved_side_chat_ids;
            if (1..=128).contains(&body.confirm_id.chars().count())
                && ids.len() <= 20
                && ids
                    .iter()
                    .all(|id| id != &body.confirm_id && (1..=128).contains(&id.chars().count()))
                && ids.iter().collect::<HashSet<_>>().len() == ids.len()
            {
                Ok(Form::Delete(body))
            } else {
                Err(INVALID_BODY)
            }
        }
        _ => Err(INVALID_BODY),
    }
}
impl Form {
    pub(super) fn confirm(&self, thread: &str) -> Api<()> {
        if matches!(self, Self::Delete(body) if body.confirm_id != thread) {
            return Err(Fault(
                StatusCode::UNPROCESSABLE_ENTITY,
                "WRITE_REJECTED",
                "删除确认与会话 ID 不一致。",
            ));
        }
        Ok(())
    }
}
// Only a durable rejection from this exact executor may display a cached reason.
struct CachedBlock {
    target: String,
    operation: String,
    executor: String,
    block: Block,
}
#[derive(Default)]
pub(super) struct Blocks(Mutex<VecDeque<CachedBlock>>);
impl Blocks {
    fn remember(&self, d: &Dispatch, block: Block) {
        self.insert(CachedBlock {
            target: d.l.target.id.clone(),
            operation: d.op.clone(),
            executor: d.executor.clone(),
            block,
        });
    }
    fn insert(&self, entry: CachedBlock) {
        if let Ok(mut rows) = self.0.lock() {
            if rows.len() >= 1000 {
                rows.pop_front();
            }
            rows.push_back(entry);
        }
    }
    pub(super) fn view(&self, row: &SqliteRow) -> Value {
        if row.get::<&str, _>("action") != "delete" || row.get::<&str, _>("state") != "rejected" {
            return Value::Null;
        }
        let Some(executor) = row.get::<Option<&str>, _>("executor_id") else {
            return Value::Null;
        };
        let target: &str = row.get("target_id");
        let op: &str = row.get("operation_id");
        self.0
            .lock()
            .ok()
            .and_then(|rows| {
                rows.iter()
                    .rev()
                    .find(|r| r.target == target && r.operation == op && r.executor == executor)
                    .map(|r| json!(r.block))
            })
            .unwrap_or(Value::Null)
    }
}
#[cfg(test)]
#[tokio::test]
async fn only_latest_thousand_matching_rejections_have_details() {
    use sqlx::Connection;
    let mut db = SqliteConnection::connect("sqlite::memory:").await.unwrap();
    let sql =
        "SELECT 't' target_id,'0' operation_id,? executor_id,'delete' action,'rejected' state";
    let first = sqlx::query(sql)
        .bind("original")
        .fetch_one(&mut db)
        .await
        .unwrap();
    let other = sqlx::query(sql)
        .bind("replacement")
        .fetch_one(&mut db)
        .await
        .unwrap();
    let cache = Blocks::default();
    let insert = |i: usize| {
        cache.insert(CachedBlock {
            target: "t".into(),
            operation: i.to_string(),
            executor: "original".into(),
            block: Block::active(2),
        })
    };
    for i in 0..1000 {
        insert(i);
    }
    assert_eq!(
        cache.view(&first),
        json!({"reason":"active_references","activeReferenceCount":2})
    );
    assert!(cache.view(&other).is_null());
    assert!(Blocks::default().view(&first).is_null());
    insert(1000);
    assert!(cache.view(&first).is_null());
    assert_eq!(first.get::<&str, _>("state"), "rejected");
}
pub(super) async fn resume(d: &Arc<Dispatch>) -> Api<Outcome> {
    let (l, thread) = (&d.l, &d.thread);
    let removed = l.book()?.removals;
    let meta = catalog::review(l, thread).await?;
    {
        let book = l.book()?;
        if book.held.contains_key(thread) || book.removed_after(thread, removed) {
            return Err(STALE);
        }
        if let Some(t) = book.threads.get(thread) {
            if t.attached && t.meta["status"]["type"] != "notLoaded" {
                return Ok(Outcome::Complete);
            }
            if !t.discovered() || t.attachment_pending() {
                return Err(STALE);
            }
        }
    }
    // A thread loaded by another client can be absent from the local Book.
    let guard = d.guard(move |current| {
        let book = current.l.book()?;
        if book.removed_after(&current.thread, removed)
            || !book
                .threads
                .get(&current.thread)
                .is_some_and(Thread::attachment_pending)
        {
            return Err(STALE);
        }
        current.mark(false)
    });
    catalog::attach(l, thread, &meta, guard).await?;
    Ok(Outcome::Complete)
}
#[derive(Deserialize)]
struct DiagnosticQuery {
    epoch: String,
    #[serde(default)]
    archived: bool,
}
async fn diagnostics(
    State(app): State<App>,
    user: User,
    Path((target, thread)): Path<(String, String)>,
    query: Result<Query<DiagnosticQuery>, axum::extract::rejection::QueryRejection>,
) -> reads::Read {
    let Query(query) = query.map_err(|_| INVALID_BODY)?;
    if !(1..=128).contains(&thread.chars().count())
        || !(1..=128).contains(&query.epoch.chars().count())
    {
        return Err(INVALID_BODY.into());
    }
    let l = crate::connections::live(&app, &user, &target, Some(&query.epoch)).await?;
    reads::run(&app, &user, &l, Kind::Native, async {
        let _serial = l.serial.write().await;
        l.recheck(&app, &user).await?;
        inspection::find(&l, &thread, query.archived).await?;
        let mut inspection = Inspection::default();
        let (result, failure) = reads::observe(inspection.check(&l, &thread, true, &[])).await;
        let block = match result {
            Ok(block) => block,
            Err(rpc::NATIVE) if failure.is_none() => Some(Block::UNKNOWN),
            Err(error) => return Err(error),
        };
        l.identity().await?;
        Ok(Json(inspection.view(&l, &thread, block)))
    })
    .await
}
pub(super) fn routes() -> Router<App> {
    let mut router = Router::new().route(
        "/targets/{target}/threads/{id}/delete-diagnostics",
        get(diagnostics),
    );
    for (path, action) in [
        ("/targets/{target}/threads/{id}/rename", "rename"),
        ("/targets/{target}/threads/{id}/archive", "archive"),
        ("/targets/{target}/threads/{id}/unarchive", "unarchive"),
        ("/targets/{target}/threads/{id}", "delete"),
    ] {
        let handle =
            move |State(app): State<App>,
                  user: User,
                  Path((target, thread)): Path<(String, String)>,
                  body: Body| submit(app, Ok(user), target, thread, action, None, body);
        router = router.route(
            path,
            if action == "delete" {
                delete(handle)
            } else {
                post(handle)
            },
        );
    }
    router
}

pub(super) async fn change(d: &Arc<Dispatch>, form: &Form) -> Api<Outcome> {
    use rpc::Rejection::*;
    let (l, id) = (&d.l, &d.thread);
    let (method, archived, side) = match form {
        Form::Rename(body) => ("thread/name/set", body.archived, Vec::new()),
        Form::Archive {} => ("thread/archive", false, Vec::new()),
        Form::Unarchive {} => ("thread/unarchive", true, Vec::new()),
        Form::Delete(body) => (
            "thread/delete",
            body.archived,
            body.saved_side_chat_ids.clone(),
        ),
    };
    let deleting = matches!(form, Form::Delete(_));
    let removing = matches!(form, Form::Archive {} | Form::Delete(_));
    let reject = |block| {
        if deleting {
            d.app.journal.delete_blocks.remember(d, block);
        }
        STALE
    };
    let removed = l.book()?.removals;
    inspection::find(l, id, archived).await?;
    let (snapshot, instance) = {
        let b = l.book()?;
        (b.last_seq, b.threads.get(id).map(|t| t.instance))
    };
    if removing {
        if side
            .iter()
            .any(|s| !l.thread_scope.allows(s) || s.trim() != s)
        {
            return Err(reject(Block::UNKNOWN));
        }
        let mut inspection = Inspection::default();
        match inspection.check(l, id, deleting, &side).await {
            Ok(None) => (),
            Ok(Some(block)) => return Err(reject(block)),
            Err(_) => return Err(reject(Block::UNKNOWN)),
        }
        let latest = inspection::metadata(l, id)
            .await
            .map_err(|_| reject(Block::UNKNOWN))?;
        if inspection::busy(l, &latest).map_err(|_| reject(Block::UNKNOWN))? {
            return Err(reject(Block::active(1)));
        }
    }
    let mut args = json!({"threadId":id});
    if let Form::Rename(body) = form {
        args["name"] = json!(body.name);
    }
    if !side.is_empty() {
        args["savedSideChatIds"] = json!(side);
    }
    let children = side.clone();
    let (seq, version) = {
        let b = l.book()?;
        (
            if side.is_empty() {
                b.last_seq
            } else {
                snapshot
            },
            b.threads.get(id).map(|t| t.version),
        )
    };
    let guard = d.guard(move |current| {
        let b = current.l.book()?;
        let id = &current.thread;
        if b.removed_after(id, removed)
            || b.held.contains_key(id)
            || b.threads.get(id).map(|t| t.instance) != instance
            || (removing && b.last_seq != seq)
            || (removing
                && (b.threads.get(id).map(|t| t.version) != version
                    || b.threads.get(id).is_some_and(inspection::local_busy)))
            || children.iter().any(|s| {
                !current.l.thread_scope.allows(s)
                    || b.threads.contains_key(s)
                    || b.held.contains_key(s)
            })
        {
            return Err(STALE);
        }
        current.mark(false)
    });
    let (response, failure) = reads::observe(l.rpc.guarded(method, args, Some(guard))).await;
    if let Err(error) = response {
        if deleting && !d.sent.load(Ordering::Acquire) {
            return Err(reject(Block::UNKNOWN));
        }
        if deleting && let Some(reads::Reason::Rpc(refusal)) = failure {
            let reason = match refusal {
                WriterActive | WorkerOwned => Some("occupied_elsewhere"),
                AttachedDependency => Some("attached_dependency"),
                ForkDependency => Some("fork_dependency"),
                NotPersisted | InvalidMethodOrParams | MethodNotFound => None,
                _ => return Err(error),
            };
            // Only an explicit native pre-delete refusal proves no mutation occurred.
            d.sent.store(false, Ordering::Release);
            if let Some(reason) = reason {
                return Err(reject(Block::unverified(reason)));
            }
        }
        return Err(error);
    }
    d.current()?;
    let mut b = l.book()?;
    if removing {
        for child in &side {
            b.remove_thread(child, true);
        }
        b.remove_thread(id, deleting);
    } else {
        if let Form::Rename(body) = form
            && !body.archived
            && let Some(t) = b.threads.get_mut(id)
            && Some(t.instance) == instance
            && Some(t.version) == version
        {
            t.confirm_name(&body.name);
        }
        b.changed();
    }
    Ok(Outcome::Complete)
}
