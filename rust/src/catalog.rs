//! Native membership, read-only history, and explicit attachment. A history
//! page can never be used as an instruction to load a thread.
use crate::reads::{self, Kind, Read as ReadResponse};
use crate::{
    auth::User,
    connections::{Live, live},
    rpc::{Account, Guard, HISTORY_TOO_LARGE, HistoryRead, NATIVE},
    sessions::{self, Thread, ident},
    store::now,
    web::{Api, App, BAD, MISSING, STALE},
};
use axum::{
    Json, Router,
    extract::{Path, Query, State},
    routing::{get, post},
};
use serde::Deserialize;
use serde_json::{Value, json};
use std::collections::{BTreeSet, HashSet};
mod aggregate;
mod approvals;
pub(crate) mod children;
mod control;
mod detail;
mod details;
pub(crate) mod goal;
pub(crate) mod history;
mod index;
use index::history_page;
pub(crate) mod models;
pub(crate) mod plan_release;
pub(crate) mod plan_tool;
pub(crate) mod profiles;
mod quota;
mod scan;
mod scope;
pub(crate) mod search;
mod timing;
pub(crate) mod usage;
pub use scan::{ScanSource, scan};
pub(crate) use scope::ThreadScope;

// Match Python str.strip(), including the four ASCII information separators.
pub(crate) fn whitespace(c: char) -> bool {
    c.is_whitespace() || ('\u{1c}'..='\u{1f}').contains(&c)
}

pub fn page(value: &Value) -> Api<(&[Value], Option<String>)> {
    let data = value["data"].as_array().ok_or(NATIVE)?;
    let cursor = if value["nextCursor"].is_null() {
        None
    } else {
        Some(
            value["nextCursor"]
                .as_str()
                .filter(|s| !s.trim().is_empty() && s.chars().count() <= 4096)
                .ok_or(NATIVE)?
                .to_owned(),
        )
    };
    Ok((data, cursor))
}

pub(crate) fn catalog_page(value: &Value) -> Api<(&[Value], Option<String>)> {
    let (data, cursor) = page(value)?;
    if !data.iter().all(sessions::metadata) {
        return Err(NATIVE);
    }
    Ok((data, cursor))
}

fn advance(seen: &mut HashSet<String>, next: String) -> Api<String> {
    if seen.len() >= 1024 || !seen.insert(next.clone()) {
        return Err(NATIVE);
    }
    Ok(next)
}

pub fn listing(limit: usize, position: Option<String>) -> Value {
    json!({"cursor":position,"limit":limit,"archived":false,"currentAccountOnly":true,
        "sortKey":"updated_at","sortDirection":"desc","sourceKinds":["cli","vscode","exec","appServer","unknown"],"modelProviders":[]})
}

pub async fn loaded(l: &Live) -> Api<Vec<String>> {
    // Preserve native order across pages. Sorting by ID changes which
    // thread/read reply precedes a concurrent notification.
    let mut ids = Vec::new();
    let mut distinct = HashSet::new();
    let mut seen = HashSet::new();
    let mut cursor = None;
    loop {
        let result = l
            .rpc
            .call("thread/loaded/list", json!({"limit":100,"cursor":cursor}))
            .await?;
        let (rows, next) = page(&result)?;
        if rows.len() > 100 {
            return Err(NATIVE);
        }
        for row in rows {
            let id = sessions::thread_id(row)?;
            if l.thread_scope.allows(id) && distinct.insert(id.to_owned()) {
                ids.push(id.to_owned());
            }
        }
        let Some(next) = next else { return Ok(ids) };
        cursor = Some(advance(&mut seen, next)?);
    }
}

async fn accessible(l: &Live, ids: &[&str], include_children: bool) -> Api<Vec<Value>> {
    for id in ids {
        l.thread_scope.require(id)?;
    }
    let mut params = listing(100, None);
    params["includedThreadIds"] = json!(ids);
    if include_children {
        params["sourceKinds"]
            .as_array_mut()
            .ok_or(NATIVE)?
            .push(json!("subAgentThreadSpawn"));
    }
    let mut seen = HashSet::new();
    let mut rows = Vec::new();
    loop {
        let result = l.rpc.call("thread/list", params.clone()).await?;
        let (data, next) = catalog_page(&result)?;
        if data.len() > 100 {
            return Err(NATIVE);
        }
        for row in data {
            let id = sessions::thread_id(&row["id"])?;
            if !ids.contains(&id) {
                return Err(NATIVE);
            }
            rows.push(row.clone());
        }
        let Some(next) = next else { return Ok(rows) };
        params["cursor"] = json!(advance(&mut seen, next)?);
    }
}

pub async fn review(l: &Live, id: &str) -> Api<Value> {
    l.thread_scope.require(id)?;
    l.identity().await?;
    let mut rows = accessible(l, &[id], false).await?;
    if rows.is_empty()
        && l.book()?
            .threads
            .get(id)
            .is_some_and(|t| t.created_here && t.attached)
        && loaded(l).await?.iter().any(|value| value == id)
    {
        let row = read(l, id).await?;
        if row["status"]["type"] != "notLoaded" {
            return Ok(row);
        }
    }
    if rows.len() != 1 || !sessions::root(&rows[0]) {
        return Err(MISSING);
    }
    if let Some(t) = l.book()?.threads.get_mut(id) {
        t.created_here = false;
    }
    rows.pop().ok_or(MISSING)
}

pub async fn read(l: &Live, id: &str) -> Api<Value> {
    l.thread_scope.require(id)?;
    let mut response = l
        .rpc
        .call("thread/read", json!({"threadId":id,"includeTurns":false}))
        .await?;
    if !sessions::valid(&response["thread"], id) {
        return Err(NATIVE);
    }
    Ok(response["thread"].take())
}

/// A scan deadline or a dropped request may cancel attachment at any await.
/// An old task must never clear a successor's buffer for the same native ID.
struct Attaching<'a> {
    live: &'a Live,
    id: &'a str,
    attempt: uuid::Uuid,
}
impl Attaching<'_> {
    fn refused(&self, automatic: bool) -> Api<()> {
        let mut book = self.live.book()?;
        let thread = book
            .threads
            .get_mut(self.id)
            .filter(|t| t.owns_attachment(self.attempt))
            .ok_or(STALE)?;
        if !self.live.usable() {
            return Err(STALE);
        }
        // A failed explicit restore of an unseen row must leave no phantom
        // live object. Drop removes its placeholder.
        if thread.discovered() {
            let result = thread.refuse_attachment();
            book.changed();
            result?;
        }
        if automatic { Ok(()) } else { Err(NATIVE) }
    }
}

impl Drop for Attaching<'_> {
    fn drop(&mut self) {
        if let Ok(mut book) = self.live.book() {
            book.cancel_attachment(self.id, self.attempt);
        }
        self.live.wake();
    }
}

const ATTACH_HISTORY: std::time::Duration = std::time::Duration::from_secs(2);

pub async fn attach(l: &Live, id: &str, meta: &Value, guard: Guard) -> Api<()> {
    attach_inner(l, id, meta, guard, None).await
}

async fn attach_inner(
    l: &Live,
    id: &str,
    meta: &Value,
    guard: Guard,
    scan_budget: Option<std::time::Duration>,
) -> Api<()> {
    let automatic = scan_budget.is_some();
    let history_budget = scan_budget.unwrap_or(ATTACH_HISTORY).min(ATTACH_HISTORY);
    l.thread_scope.require(id)?;
    let attempt = {
        let mut book = l.book()?;
        if book.held.contains_key(id) || book.releases.contains_key(id) {
            return Err(STALE);
        }
        let thread = book
            .threads
            .entry(id.into())
            .or_insert_with(|| Thread::new(meta));
        let attempt = thread.start_attachment(automatic)?;
        book.changed();
        attempt
    };
    let pending = Attaching {
        live: l,
        id,
        attempt,
    };
    l.wake();
    // An explicit resume refusal can also drain buffered notifications.
    // Establish the scoped filter before either outcome consumes events.
    let revision = l.revision();
    let dismissed = l.load_markers(id).await?;
    {
        let mut book = l.book()?;
        if !l.usable() || l.revision() != revision {
            return Err(STALE);
        }
        let dismissed = dismissed.filter(|_| !book.deleted.iter().any(|t| t == id));
        book.threads
            .get_mut(id)
            .filter(|t| t.owns_attachment(attempt))
            .ok_or(STALE)?
            .questions
            .restore(dismissed);
    }
    let (reply, reason) = reads::observe(l.rpc.request(
        "thread/resume",
        json!({"threadId":id,"excludeTurns":true,
        "initialTurnsPage":{"limit":1,"itemsView":"notLoaded","sortDirection":"desc"}}),
        Some(guard),
    ))
    .await;
    let refused = |reason| {
        matches!(
            reason,
            Some(reads::Reason::Rpc(_) | reads::Reason::ItemsUnavailable)
        )
    };
    let (mut response, resume_sequence) = match reply {
        Err(NATIVE) if refused(reason) => return pending.refused(automatic),
        other => other?,
    };
    let data = response.get_mut("thread").ok_or(NATIVE)?.take();
    if !sessions::valid(&data, id) || data["status"]["type"] == "notLoaded" {
        return Err(NATIVE);
    }
    if !l.usable()
        || !l
            .book()?
            .threads
            .get(id)
            .is_some_and(|t| t.owns_attachment(attempt))
    {
        return Err(STALE);
    }
    let initial = response
        .get_mut("initialTurnsPage")
        .filter(|v| !v.is_null())
        .map(Value::take);
    // Keep the nested history reader out of the scan and write futures.
    let ((mut first, turns_sequence), reason) = reads::observe(Box::pin(history::latest(
        l,
        id,
        initial,
        attempt,
        history_budget,
    )))
    .await;
    if matches!(first, Err(NATIVE)) && turns_sequence.is_none() && refused(reason) {
        // No saved history is expected for a newly created idle thread.
        // Pending work or any previous turn makes that inference unsafe.
        if reason
            == Some(reads::Reason::Rpc(
                crate::rpc::Rejection::HistoryNotMaterialized,
            ))
            && data["status"]["type"] == "idle"
            && l.book()?
                .threads
                .get(id)
                .is_some_and(|t| t.owns_attachment(attempt) && t.empty_history())
        {
            first = Ok(None);
        } else {
            return pending.refused(automatic);
        }
    }
    if let Ok(Some(snapshot)) = &mut first
        && snapshot.inline
    {
        Box::pin(timing::fill(&pending, &mut snapshot.head)).await?;
    }
    let mut book = l.book()?;
    let t = book
        .threads
        .get_mut(id)
        .filter(|t| t.owns_attachment(attempt))
        .ok_or(STALE)?;
    if !l.usable() || l.revision() != revision {
        return Err(STALE);
    }
    let before = t.plan_updates();
    t.complete_attachment(
        &data,
        &response,
        first,
        resume_sequence,
        turns_sequence.unwrap_or(resume_sequence),
    )?;
    if t.plan_updates() != before {
        book.remember_plan(id);
    }
    book.metrics.native_attachments.inc();
    book.changed();
    Ok(())
}

/// Unlike the full discovery pass, this probe cannot attach or wake a
/// thread. A malformed page is never proof of access or an empty catalog.
pub async fn verify_catalog(rpc: &crate::rpc::Rpc, scope: &ThreadScope) -> Api<Option<bool>> {
    use crate::rpc::{CATALOG_LOST, CATALOG_REJECTED, CATALOG_TIMEOUT, LOST, TIMEOUT};
    let mut params = listing(1, None);
    let scoped = scope.constrain(&mut params);
    params["useStateDbOnly"] = json!(true);
    let result = rpc
        .call_timeout("thread/list", params, std::time::Duration::from_secs(7))
        .await
        .map_err(|err| match err {
            TIMEOUT => CATALOG_TIMEOUT,
            LOST => CATALOG_LOST,
            NATIVE => CATALOG_REJECTED,
            other => other,
        })?;
    if rpc.closed.is_cancelled() {
        return Err(CATALOG_LOST);
    }
    let empty = probe_page(&result).ok_or(CATALOG_REJECTED)?;
    Ok(if scoped { empty } else { None })
}

fn probe_page(value: &Value) -> Option<Option<bool>> {
    let (rows, cursor) = catalog_page(value).ok()?;
    Some(if rows.is_empty() {
        cursor.is_none().then_some(true)
    } else {
        Some(false)
    })
}

fn active_page(l: &Live) -> Api<Value> {
    let book = l.book()?;
    let mut rows = book
        .threads
        .values()
        .filter(|t| t.discovered())
        .map(Thread::summary)
        .collect::<Vec<_>>();
    rows.sort_by(|a, b| {
        b["updatedAt"]
            .as_f64()
            .partial_cmp(&a["updatedAt"].as_f64())
            .unwrap_or(std::cmp::Ordering::Equal)
    });
    let loaded = rows
        .iter()
        .map(|r| r["id"].as_str().unwrap_or_default())
        .collect::<BTreeSet<_>>();
    Ok(
        json!({"targetId":l.target.id,"epoch":l.epoch,"threads":rows,"nextCursor":null,"loadedIds":loaded,"loadedComplete":!book.scan.stale()}),
    )
}
async fn active(State(app): State<App>, user: User, Path(target): Path<String>) -> ReadResponse {
    let l = live(&app, &user, &target, None).await?;
    reads::run(&app, &user, &l, Kind::Snapshot, async {
        l.first_snapshot().await?;
        let mut page = active_page(&l)?;
        crate::ssh::terminal::persistence::project(&app, &l, &mut page, true).await;
        Ok(Json(page))
    })
    .await
}

#[derive(Deserialize)]
struct List {
    cursor: Option<String>,
    search: Option<String>,
    archived: Option<bool>,
    limit: Option<usize>,
}
async fn history(
    State(app): State<App>,
    user: User,
    Path(target): Path<String>,
    Query(form): Query<List>,
) -> ReadResponse {
    let l = live(&app, &user, &target, None).await?;
    history_page(&app, &user, &l, form).await
}

#[derive(Deserialize)]
struct ReadQuery {
    cursor: Option<String>,
    archived: Option<bool>,
}

async fn pending(State(app): State<App>, user: User, Path(target): Path<String>) -> ReadResponse {
    let l = live(&app, &user, &target, None).await?;
    reads::run(&app, &user, &l, Kind::Snapshot, async {
        l.first_snapshot().await?;
        let book = l.book()?;
        let mut rows = Vec::new();
        let mut complete = !book.scan.stale() && book.held.is_empty();
        for (id,(_,t)) in &book.held {
            // Keep only a time-limited indication of a possible outstanding
            // request. Its old keys, content and title are no longer visible.
            if l.thread_scope.allows(id) && (t.has_attention() || t.uncertain ||
                t.meta["status"]["activeFlags"].as_array().is_some_and(|v| !v.is_empty())) {
                rows.push(json!({"threadId":id,"title":"会话待核验","attached":false,
                    "pendingCount":t.pending.len()+t.questions.cards().count(),"pendingKeys":[],"pendingUncertain":true,
                    "blockingAttention":true}));
            }
        }
        for (id, t) in &book.threads {
            if !l.thread_scope.allows(id){continue;}
            complete &= t.attached || t.quiet_release();
            let s = t.summary();
            if !t.discovered() || s["needsAttention"] != true {
                continue;
            }
            complete &= s["pendingUncertain"] != true;
            rows.push(json!({"threadId":id,"title":s["title"],"attached":t.attached,"pendingCount":s["pendingCount"],
                "pendingKeys":s["pendingKeys"],"pendingUncertain":s["pendingUncertain"],"blockingAttention":s["blockingAttention"]}));
        }
        Ok(Json(
            json!({"targetId":target,"epoch":l.epoch,"revision":book.last_seq,"items":rows,"complete":complete}),
        ))
    })
    .await
}

async fn interactions(
    State(app): State<App>,
    user: User,
    Path((target, id)): Path<(String, String)>,
) -> ReadResponse {
    let l = live(&app, &user, &target, None).await?;
    l.thread_scope.require(&id)?;
    reads::run(&app, &user, &l, Kind::Native, async {
        let before = l.book()?.removals;
        review(&l, &id).await?;
        let (releasing, attached) = {
            let book = l.book()?;
            approvals::require_unquarantined(&book, &id)?;
            (book.releases.contains_key(&id), book.attached_root(&id).is_some())
        };
        let unattached = if !releasing && !attached {
            Some(Thread::new(&read(&l, &id).await?))
        } else {
            if !releasing {
                approvals::recover(&app, &user, &l, &id).await?;
            }
            None
        };
        l.identity().await?;
        let book = l.book()?;
        if book.removed_after(&id, before) {
            return Err(STALE);
        }
        approvals::require_unquarantined(&book, &id)?;
        let t = book.threads.get(&id)
            .filter(|t| t.attached_as(&id) || t.releasing)
            .or(unattached.as_ref())
            .ok_or(STALE)?;
        let mut pending=t.pending.values().collect::<Vec<_>>();
        pending.sort_by_key(|r|r.position);
        let requests=pending.into_iter().map(|r|r.for_device(&app,&user,&l,t))
            .chain(t.questions.cards().map(|c| c.view(&app,&user,&l,t))).collect::<Vec<_>>();
        let s = t.summary();
        Ok(Json(
            json!({"targetId":target,"epoch":l.epoch,"threadId":id,"attached":t.attached,
            "pending":requests,"needsAttention":s["needsAttention"],"pendingUncertain":s["pendingUncertain"]}),
        ))
    })
    .await
}

async fn control(
    State(app): State<App>,
    user: User,
    Path((target, id)): Path<(String, String)>,
) -> ReadResponse {
    let l = live(&app, &user, &target, None).await?;
    l.thread_scope.require(&id)?;
    reads::run(
        &app,
        &user,
        &l,
        Kind::Native,
        control::read(&app, &user, &target, &id, &l),
    )
    .await
}

async fn refresh(State(app): State<App>, user: User, Path(target): Path<String>) -> ReadResponse {
    let l = live(&app, &user, &target, None).await?;
    reads::run(&app, &user, &l, Kind::Native, async {
        let _guard = l.serial.write().await;
        l.identity().await?;
        let report = scan(&app, &user, &l, ScanSource::Manual).await?;
        Ok(Json(json!({"targetId":target, "epoch":l.epoch, "added":report.added, "removed": report.removed,
            "total":report.total, "unreadable":report.unreadable})))
    })
    .await
}

async fn account(State(app): State<App>, user: User, Path(target): Path<String>) -> ReadResponse {
    let l = live(&app, &user, &target, None).await?;
    reads::run(&app, &user, &l, Kind::Native, async {
        let mut cache = l.advertisements.lock().await;
        if let Some((time, view)) = cache.account.as_ref()
            && time.elapsed() < std::time::Duration::from_secs(30)
        {
            return Ok(Json(view.clone()));
        }
        let plan = l.account_plan().await?;
        let name = match l.account {
            Account::Chat(..) => Some("chatgpt"),
            Account::ApiKey => Some("apiKey"),
            Account::LoggedOut => None,
        };
        let view = json!({"type":name,"plan":plan,"updatedAt":now() as i64});
        cache.admit();
        cache.account = Some((tokio::time::Instant::now(), view.clone()));
        Ok(Json(view))
    })
    .await
}

pub fn routes() -> Router<App> {
    Router::new()
        .route("/threads", get(aggregate::all))
        .route("/targets/{target}/plan-tool", get(plan_tool::show))
        .route(
            "/targets/{target}/threads/{id}/plan-release",
            get(plan_release::show),
        )
        .route(
            "/targets/{target}/threads/{id}/permission-profiles",
            get(profiles::list),
        )
        .route(
            "/targets/{target}/threads/{id}/collaboration",
            get(profiles::collaboration),
        )
        .route("/targets/{target}/models", get(models::creation))
        .route("/targets/{target}/threads/{id}/models", get(models::thread))
        .route(
            "/targets/{target}/threads/{id}/settings",
            get(models::settings),
        )
        .route("/targets/{target}/account", get(account))
        .route("/targets/{target}/account/usage", get(usage::show))
        .route("/targets/{target}/limits", get(quota::limits))
        .route("/targets/{target}/active-threads", get(active))
        .route("/targets/{target}/threads", get(history))
        .route("/targets/{target}/pending", get(pending))
        .route("/targets/{target}/scan", post(refresh))
        .route(
            "/targets/{target}/threads/{id}/transcript",
            get(history::transcript),
        )
        .route(
            "/targets/{target}/threads/{id}/turns/{turn_id}/activity",
            get(history::activity),
        )
        .route(
            "/targets/{target}/threads/{id}/items/{item_id}",
            get(detail::item),
        )
        .route(
            "/targets/{target}/threads/{id}/history-search",
            post(search::history_search),
        )
        .route("/targets/{target}/threads/{id}/control", get(control))
        .route("/targets/{target}/threads/{id}/details", get(details::read))
        .route(
            "/targets/{target}/threads/{id}/children/{child_id}/transcript",
            get(history::child),
        )
        .route(
            "/targets/{target}/threads/{id}/interactions",
            get(interactions),
        )
}
