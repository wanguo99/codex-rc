//! Native membership, read-only history, and explicit attachment. A history
//! page can never be used as an instruction to load a thread.
use crate::reads::{self, Kind, Read as ReadResponse};
use crate::{
    auth::User,
    connections::{Live, live},
    rpc::{Account, Guard, HISTORY_TOO_LARGE, HistoryRead, NATIVE, guard_active},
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
mod control;
mod quota;

pub fn page(value: &Value) -> Api<(&[Value], Option<String>)> {
    let data = value["data"].as_array().ok_or(NATIVE)?;
    let cursor = if value["nextCursor"].is_null() {
        None
    } else {
        Some(
            value["nextCursor"]
                .as_str()
                .filter(|s| !s.is_empty() && s.len() <= 4096)
                .ok_or(NATIVE)?
                .to_owned(),
        )
    };
    Ok((data, cursor))
}

pub fn listing(limit: usize, position: Option<String>) -> Value {
    json!({"cursor":position,"limit":limit,"archived":false,"currentAccountOnly":true,
        "sortKey":"updated_at","sortDirection":"desc","sourceKinds":["cli","vscode","exec","appServer","unknown"],"modelProviders":[]})
}

pub async fn loaded(l: &Live) -> Api<BTreeSet<String>> {
    let mut ids = BTreeSet::new();
    let mut seen = HashSet::new();
    let mut cursor = None;
    for _ in 0..32 {
        let result = l
            .rpc
            .call("thread/loaded/list", json!({"limit":100,"cursor":cursor}))
            .await?;
        let (rows, next) = page(&result)?;
        if rows.len() > 100 {
            return Err(NATIVE);
        }
        for row in rows {
            ids.insert(ident(row)?.to_owned());
        }
        let Some(next) = next else { return Ok(ids) };
        if !seen.insert(next.clone()) {
            break;
        }
        cursor = Some(next);
    }
    Err(NATIVE)
}

async fn accessible(l: &Live, ids: &[&str]) -> Api<Vec<Value>> {
    let mut params = listing(100, None);
    params["includedThreadIds"] = json!(ids);
    let mut seen = HashSet::new();
    let mut rows = Vec::new();
    for _ in 0..16 {
        let result = l.rpc.call("thread/list", params.clone()).await?;
        let (data, next) = page(&result)?;
        if data.len() > 100 {
            return Err(NATIVE);
        }
        for row in data {
            let id = ident(&row["id"])?;
            if !ids.contains(&id) {
                return Err(NATIVE);
            }
            if sessions::root(row) && !sessions::valid(row, id) {
                return Err(NATIVE);
            }
            rows.push(row.clone());
        }
        let Some(next) = next else { return Ok(rows) };
        if !seen.insert(next.clone()) {
            break;
        }
        params["cursor"] = json!(next);
    }
    Err(NATIVE)
}

pub async fn review(l: &Live, id: &str) -> Api<Value> {
    l.identity().await?;
    let mut rows = accessible(l, &[id]).await?;
    if rows.is_empty()
        && l.book()?
            .threads
            .get(id)
            .is_some_and(|t| t.created_here && t.attached)
        && loaded(l).await?.contains(id)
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
    let mut response = l
        .rpc
        .call("thread/read", json!({"threadId":id,"includeTurns":false}))
        .await?;
    if !sessions::valid(&response["thread"], id) {
        return Err(NATIVE);
    }
    Ok(response["thread"].take())
}

async fn latest(l: &Live, id: &str, initial: Option<Value>) -> Api<Option<Value>> {
    let removals = l.book()?.removals;
    let data = match initial {
        Some(page) => page,
        None => {
            l.rpc
                .call(
                    "thread/turns/list",
                    json!({"threadId":id,"limit":1,"itemsView":"notLoaded","sortDirection":"desc"}),
                )
                .await?
        }
    };
    let (rows, _) = page(&data)?;
    let Some(first) = rows.first() else {
        return Ok(None);
    };
    let mut first = first.clone();
    if first["items"].as_array().is_none_or(Vec::is_empty) && first["status"] == "inProgress" {
        let (items, _) = items(l, id, ident(&first["id"])?, None, removals).await?;
        first["items"] = json!(items);
    }
    Ok(Some(first))
}

pub async fn attach(l: &Live, id: &str, meta: &Value, guard: Guard) -> Api<()> {
    {
        let mut book = l.book()?;
        if book.threads.contains_key(id) {
            return Err(STALE);
        }
        book.threads.insert(id.into(), Thread::new(meta));
    }
    // Register the private buffer before sending. The native client may
    // receive replayed approval callbacks before the resume result.
    let result = async {
        let mut response = l
            .rpc
            .guarded(
                "thread/resume",
                json!({"threadId":id,"excludeTurns":true,
            "initialTurnsPage":{"limit":1,"itemsView":"notLoaded","sortDirection":"desc"}}),
                Some(guard),
            )
            .await?;
        let data = response["thread"].take();
        if !sessions::valid(&data, id) || data["status"]["type"] == "notLoaded" {
            return Err(NATIVE);
        }
        let initial = response
            .get_mut("initialTurnsPage")
            .filter(|v| !v.is_null())
            .map(Value::take);
        let first = latest(l, id, initial).await;
        let mut book = l.book()?;
        let t = book.threads.get_mut(id).ok_or(STALE)?;
        if !l.usable() {
            return Err(STALE);
        }
        t.finish_attachment(&data, first)?;
        book.changed();
        Ok(())
    }
    .await;
    if result.is_err() {
        l.book()?.threads.remove(id);
    }
    l.wake();
    result
}

pub async fn scan(app: &App, user: &User, l: &Live) -> Api<()> {
    let ids = loaded(l).await?;
    let mut allowed = BTreeSet::new();
    let mut materialized = BTreeSet::new();
    for chunk in ids
        .iter()
        .map(String::as_str)
        .collect::<Vec<_>>()
        .chunks(100)
    {
        for row in accessible(l, chunk).await? {
            let key = ident(&row["id"])?;
            materialized.insert(key.to_owned());
            if sessions::root(&row) {
                allowed.insert(key.to_owned());
            }
        }
    }
    {
        let mut book = l.book()?;
        let len = book.threads.len();
        for (key, t) in &mut book.threads {
            if materialized.contains(key) {
                t.created_here = false;
            }
            if t.created_here && t.attached && ids.contains(key) {
                allowed.insert(key.clone());
            }
        }
        book.threads.retain(|id, _| allowed.contains(id));
        if len != book.threads.len() {
            book.changed();
            l.wake();
        }
    }
    for id in allowed {
        let start = l.book()?.threads.get(&id).map(|t| t.version);
        let row = read(l, &id).await?;
        if row["status"]["type"] == "notLoaded" {
            let mut book = l.book()?;
            if book.threads.remove(&id).is_some() {
                book.changed();
                l.wake();
            }
            continue;
        }
        if let Some(version) = start {
            let mut book = l.book()?;
            if let Some(t) = book.threads.get_mut(&id)
                && t.version == version
            {
                t.update(&row);
                if t.version != version {
                    book.changed();
                    l.wake();
                }
            }
        } else {
            if l.target.manually_offline() {
                // An explicit reconnect verifies the old marker and grant before
                // publishing. Only the transaction after successful verification clears it.
                if crate::targets::get(app, user, &l.target.id).await? != l.target {
                    return Err(STALE);
                }
                l.target.binding.check(&app.cfg, &user.id)?;
            } else if l.target.is_enrolling() {
                l.check_enrollment(app, user).await?;
            } else {
                l.check(app, user).await?;
            }
            if !l.usable() {
                return Err(STALE);
            }
            attach(l, &id, &row, guard_active(l.closed.clone())).await?;
        }
    }
    Ok(())
}

/// Unlike the full discovery pass, this probe cannot attach or wake a
/// thread. A malformed page is never proof of access or an empty catalog.
pub async fn verify_catalog(rpc: &crate::rpc::Rpc) -> Api<Option<bool>> {
    use crate::rpc::{CATALOG_LOST, CATALOG_REJECTED, CATALOG_TIMEOUT, LOST, TIMEOUT};
    let mut params = listing(1, None);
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
    probe_page(&result).ok_or(CATALOG_REJECTED)
}

fn probe_page(value: &Value) -> Option<Option<bool>> {
    let rows = value["data"].as_array()?;
    let cursor = &value["nextCursor"];
    if !cursor.is_null()
        && !cursor
            .as_str()
            .is_some_and(|s| !s.trim().is_empty() && s.chars().count() <= 4096)
    {
        return None;
    }
    if !rows.iter().all(probe_row) {
        return None;
    }
    Some(if rows.is_empty() {
        cursor.is_null().then_some(true)
    } else {
        Some(false)
    })
}

fn probe_row(row: &Value) -> bool {
    let valid_id = |v: &Value| {
        v.as_str()
            .is_some_and(|s| !s.is_empty() && s.trim() == s && s.chars().count() <= 128)
    };
    let status = &row["status"];
    let source = &row["source"];
    let git = &row["gitInfo"];
    valid_id(&row["id"])
        && matches!(
            status["type"].as_str(),
            Some("idle" | "active" | "notLoaded" | "systemError")
        )
        && status.get("activeFlags").is_none_or(|flags| {
            flags.as_array().is_some_and(|items| {
                items
                    .iter()
                    .all(|v| v.as_str().is_some_and(|s| !s.is_empty()))
            })
        })
        && (matches!(
            source.as_str(),
            Some("cli" | "vscode" | "exec" | "appServer" | "unknown")
        ) || source.get("subAgent").is_some()
            || source["custom"].is_string())
        && row.get("ephemeral").is_none_or(Value::is_boolean)
        && (row["canAcceptDirectInput"].is_null() || row["canAcceptDirectInput"].is_boolean())
        && ["parentThreadId", "attachedToThreadId", "forkedFromId"]
            .iter()
            .all(|&k| row[k].is_null() || valid_id(&row[k]))
        && [
            "model",
            "modelProvider",
            "reasoningEffort",
            "cwd",
            "name",
            "preview",
        ]
        .iter()
        .all(|&k| row[k].is_null() || row[k].is_string())
        && ["updatedAt", "recencyAt"]
            .iter()
            .all(|&k| row[k].is_null() || row[k].is_i64() || row[k].is_f64())
        && (git.is_null()
            || (git.is_object() && (git["branch"].is_null() || git["branch"].is_string())))
}

fn project(l: &Live, rows: Option<Vec<Value>>, next: Option<String>) -> Api<Value> {
    let book = l.book()?;
    let mut loaded: Vec<_> = book
        .threads
        .iter()
        .filter(|(_, t)| t.attached)
        .map(|(id, _)| id)
        .collect();
    loaded.sort();
    let threads = if let Some(rows) = rows {
        rows.into_iter()
            .map(|row| {
                book.threads
                    .get(row["id"].as_str().unwrap_or(""))
                    .filter(|t| t.attached)
                    .map_or_else(|| Thread::new(&row).summary(), Thread::summary)
            })
            .collect::<Vec<_>>()
    } else {
        let mut values = book
            .threads
            .values()
            .filter(|t| t.attached)
            .map(Thread::summary)
            .collect::<Vec<_>>();
        values.sort_by(|a, b| {
            b["updatedAt"]
                .as_f64()
                .partial_cmp(&a["updatedAt"].as_f64())
                .unwrap_or(std::cmp::Ordering::Equal)
        });
        values
    };
    Ok(
        json!({"targetId":l.target.id,"epoch":l.epoch,"threads":threads,"nextCursor":next,"loadedIds":loaded,"loadedComplete":l.initial_scan.is_cancelled()}),
    )
}
async fn active(State(app): State<App>, user: User, Path(target): Path<String>) -> ReadResponse {
    let l = live(&app, &user, &target, None).await?;
    reads::run(&app, &user, &l, Kind::Snapshot, async {
        l.first_snapshot().await?;
        Ok(Json(project(&l, None, None)?))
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

async fn history_page(
    app: &App,
    user: &User,
    l: &std::sync::Arc<Live>,
    form: List,
) -> ReadResponse {
    reads::run(app, user, l, Kind::Native, async {
        if form.archived == Some(true) {
            return Err(crate::stubs::UNAVAILABLE);
        }
        let limit = form.limit.unwrap_or(30);
        let search = form.search.unwrap_or_default();
        if !(1..=100).contains(&limit) || search.chars().count() > 160 {
            return Err(BAD);
        }
        let search = search.trim().to_owned();
        let config = l.revision();
        let scope = json!(["list", limit, search]);
        let cursor = crate::tokens::read(app, user, l, &scope, form.cursor.as_deref())?;
        let mut params = listing(limit, cursor.clone());
        if !search.is_empty() {
            params["searchTerm"] = json!(search);
        }
        l.identity().await?;
        l.recheck(app, user).await?;
        let revision = l.book()?.revision;
        let entry = l.clone();
        let key = reads::PageKey::Catalog {
            search,
            limit,
            cursor,
        };
        let (mut view, next) = l
            .pages
            .read(config, revision, key, async move {
                let l = entry;
                let result = l.rpc.call("thread/list", params).await?;
                let (data, next) = page(&result)?;
                if data.len() > limit {
                    return Err(NATIVE);
                }
                let mut rows = Vec::new();
                for row in data {
                    if !sessions::root(row) {
                        continue;
                    }
                    if !sessions::valid(row, ident(&row["id"])?) {
                        return Err(NATIVE);
                    }
                    rows.push(row.clone());
                }
                Ok((project(&l, Some(rows), None)?, next))
            })
            .await?;
        view["nextCursor"] = json!(crate::tokens::issue(app, user, l, &scope, next)?);
        Ok(Json(view))
    })
    .await
}

async fn items(
    l: &Live,
    id: &str,
    turn: &str,
    cursor: Option<String>,
    removals: u64,
) -> Api<(Vec<Value>, Option<String>)> {
    let mut limit = 4;
    let result = loop {
        let request = HistoryRead::new(
            "thread/items/list",
            json!({
                "threadId":id,"turnId":turn,"cursor":cursor,"limit":limit,
                "sortDirection":"desc","deferImages":true,
                "deferOutput":{"commandExecution":true,"mcpToolCall":true}
            }),
        )?;
        match l.history.read(l, request, removals).await {
            Err(HISTORY_TOO_LARGE) if limit > 1 => limit /= 2,
            other => break other?,
        }
    };
    let (rows, next) = page(&result)?;
    if rows.len() > limit {
        return Err(NATIVE);
    }
    let mut out = Vec::new();
    for row in rows.iter().rev() {
        if row["turnId"] != turn || !row["item"].is_object() {
            return Err(NATIVE);
        }
        ident(&row["item"]["id"])?;
        let mut item = row["item"].clone();
        for k in ["startedAtMs", "completedAtMs"] {
            if row[k].is_i64() {
                item[k] = row[k].clone();
            }
        }
        out.push(item);
    }
    Ok((out, next))
}

#[derive(Deserialize)]
struct ReadQuery {
    cursor: Option<String>,
    archived: Option<bool>,
}

#[derive(Deserialize, serde::Serialize, Default)]
struct Position {
    turns: Option<String>,
    within: Option<(String, String)>,
}

async fn transcript_page(
    l: &Live,
    id: &str,
    pos: Position,
    removals: u64,
) -> Api<(Value, Option<String>)> {
    let result=l.rpc.call("thread/turns/list",json!({"threadId":id,"limit":1,"itemsView":"notLoaded","cursor":pos.turns,"sortDirection":"desc"})).await?;
    let (rows, next) = page(&result)?;
    let mut next = next.map(|n| Position {
        turns: Some(n),
        within: None,
    });
    if rows.len() > 1 {
        return Err(NATIVE);
    }
    let mut turns = Vec::new();
    if let Some(row) = rows.first() {
        let turn_id = ident(&row["id"])?;
        let mut turn = sessions::turn(row)?;
        let cursor = if let Some((anchor, cursor)) = pos.within {
            if anchor != turn_id {
                return Err(STALE);
            }
            Some(cursor)
        } else {
            None
        };
        if cursor.is_some() || row["items"].as_array().is_none_or(Vec::is_empty) {
            let (rows, more) = items(l, id, turn_id, cursor, removals).await?;
            turn["items"] = json!(rows.iter().filter_map(sessions::item).collect::<Vec<_>>());
            if let Some(cursor) = more {
                next = Some(Position {
                    turns: pos.turns,
                    within: Some((turn_id.to_owned(), cursor)),
                });
            }
        }
        turns.push(turn);
    }
    Ok((Value::Array(turns), next.map(|s| json!(s).to_string())))
}

async fn transcript(
    State(app): State<App>,
    user: User,
    Path((target, id)): Path<(String, String)>,
    Query(query): Query<ReadQuery>,
) -> ReadResponse {
    let l = live(&app, &user, &target, None).await?;
    reads::run(&app, &user, &l, Kind::Transcript, async {
        if query.archived == Some(true) {
            return Err(crate::stubs::UNAVAILABLE);
        }
        let config=l.revision();
        let scope = json!(["transcript", id]);
        let position=crate::tokens::read(&app, &user, &l, &scope, query.cursor.as_deref())?;
        let pos: Position = position.as_deref().map(serde_json::from_str).transpose()
            .map_err(|_| BAD)?.unwrap_or_default();
        let removals = l.book()?.removals;
        review(&l, &id).await?;
        // Each waiter revalidates independently after the native membership
        // check, before either joining a shared read or returning a fresh turn.
        l.recheck(&app, &user).await?;
        if query.cursor.is_none() && l.book()?.threads.get(&id).is_some_and(Thread::fresh_empty) {
            return Ok(Json(
                json!({"targetId":target,"epoch":l.epoch,"threadId":id,"turns":[],"nextCursor":null,"prefetchOlder":false}),
            ));
        }
        let revision=l.book()?.revision;
        let key=reads::PageKey::Transcript{thread:id.clone(),position};
        let entry=l.clone();
        let thread=id.clone();
        let (turns,next)=l.pages.read(config,revision,key,async move {
            transcript_page(&entry,&thread,pos,removals).await
        }).await?;
        if l.book()?.removals != removals {
            return Err(STALE);
        }
        if l.revision() != config {
            // A label change is allowed on this transport. Before minting a
            // cursor for its new revision prove this is still the same Live,
            // grant, binding and device. A replacement is always stale.
            l.recheck(&app, &user).await?;
        }
        let cursor = crate::tokens::issue(&app, &user, &l, &scope, next)?;
        Ok(Json(
            json!({"targetId":target,"epoch":l.epoch,"threadId":id,"turns":turns,"nextCursor":cursor,"prefetchOlder":false}),
        ))
    })
    .await
}

async fn pending(State(app): State<App>, user: User, Path(target): Path<String>) -> ReadResponse {
    let l = live(&app, &user, &target, None).await?;
    reads::run(&app, &user, &l, Kind::Snapshot, async {
        l.first_snapshot().await?;
        let book = l.book()?;
        let mut rows = Vec::new();
        for (id, t) in &book.threads {
            let s = t.summary();
            if !t.attached || s["needsAttention"] != true {
                continue;
            }
            rows.push(json!({"threadId":id,"title":s["title"],"attached":true,"pendingCount":s["pendingCount"],
                "pendingKeys":s["pendingKeys"],"pendingUncertain":s["pendingUncertain"],"blockingAttention":s["blockingAttention"]}));
        }
        Ok(Json(
            json!({"targetId":target,"epoch":l.epoch,"revision":book.last_seq,"items":rows,"complete":l.initial_scan.is_cancelled()}),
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
    reads::run(&app, &user, &l, Kind::Native, async {
        let book = l.book()?;
        let t = book
            .threads
            .get(&id)
            .filter(|t| t.attached)
            .ok_or(MISSING)?;
        let requests = t.pending.values().map(|r| t.context(r)).collect::<Vec<_>>();
        let s = t.summary();
        Ok(Json(
            json!({"targetId":target,"epoch":l.epoch,"threadId":id,"attached":true,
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
    reads::run(
        &app,
        &user,
        &l,
        Kind::Native,
        control::read(&app, &user, &target, &id, &l),
    )
    .await
}

async fn details(
    State(app): State<App>,
    user: User,
    Path((target, id)): Path<(String, String)>,
    Query(query): Query<ReadQuery>,
) -> ReadResponse {
    let l = live(&app, &user, &target, None).await?;
    reads::run(&app, &user, &l, Kind::Native, async {
        if query.archived == Some(true) {
            return Err(crate::stubs::UNAVAILABLE);
        }
        let row = review(&l, &id).await?;
        let s = l
            .book()?
            .threads
            .get(&id)
            .filter(|t| t.attached)
            .map_or_else(|| Thread::new(&row).summary(), Thread::summary);
        Ok(Json(
            json!({"targetId":target,"epoch":l.epoch,"threadId":id,"thread":s,
            "children":null,"goal":null,"plan":null,"lastPlan":null,"proposal":null,"adoptedProposal":null}),
        ))
    })
    .await
}

async fn refresh(State(app): State<App>, user: User, Path(target): Path<String>) -> ReadResponse {
    let l = live(&app, &user, &target, None).await?;
    reads::run(&app, &user, &l, Kind::Native, async {
        let _guard = l.serial.write().await;
        let before = l.book()?.threads.keys().cloned().collect::<HashSet<_>>();
        l.identity().await?;
        scan(&app, &user, &l).await?;
        let after = l.book()?.threads.keys().cloned().collect::<HashSet<_>>();
        Ok(Json(
            json!({"targetId":target,"epoch":l.epoch,"added":after.difference(&before).count(),
        "removed":before.difference(&after).count(),"total":after.len(),"unreadable":0}),
        ))
    })
    .await
}

async fn account(State(app): State<App>, user: User, Path(target): Path<String>) -> ReadResponse {
    let l = live(&app, &user, &target, None).await?;
    reads::run(&app, &user, &l, Kind::Native, async {
        l.identity().await?;
        let name = match l.account {
            Account::Chat(..) => Some("chatgpt"),
            Account::ApiKey => Some("apiKey"),
            Account::LoggedOut => None,
        };
        Ok(Json(
            json!({"type":name,"plan":null,"updatedAt":now() as i64}),
        ))
    })
    .await
}

pub fn routes() -> Router<App> {
    Router::new()
        .route("/threads", get(aggregate::all))
        .route("/targets/{target}/account", get(account))
        .route("/targets/{target}/active-threads", get(active))
        .route("/targets/{target}/threads", get(history))
        .route("/targets/{target}/pending", get(pending))
        .route("/targets/{target}/scan", post(refresh))
        .route("/targets/{target}/threads/{id}/transcript", get(transcript))
        .route("/targets/{target}/threads/{id}/control", get(control))
        .route("/targets/{target}/threads/{id}/details", get(details))
        .route(
            "/targets/{target}/threads/{id}/interactions",
            get(interactions),
        )
}
