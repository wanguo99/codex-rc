//! Personal UI data is separate from session contents. Mutations are CAS
//! protected and account settings are never returned for a different target.
use crate::reads::{self, Kind, Read as ReadResponse};
use crate::{
    auth::User,
    catalog,
    connections::{Live, live},
    targets,
    web::{Api, App, BAD, DENIED, INTERNAL, STALE},
};
use axum::{
    Json, Router,
    extract::{Path, Query, State},
    routing::get,
};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use sqlx::SqliteConnection;
use std::collections::{HashMap, HashSet};

fn parse(data: &str) -> Api<Value> {
    serde_json::from_str(data).map_err(|_| INTERNAL)
}
async fn appearance(db: &mut SqliteConnection, user: &User) -> Api<Value> {
    let value: Option<String> =
        sqlx::query_scalar("SELECT data FROM appearance WHERE workspace=? AND user=?")
            .bind(&user.workspace)
            .bind(&user.id)
            .fetch_optional(db)
            .await?;
    let mut data = value
        .map(|v| parse(&v))
        .transpose()?
        .unwrap_or_else(|| json!({"revision":0,"settings":null}));
    data.as_object_mut()
        .ok_or(INTERNAL)?
        .remove("statusFieldsVersion");
    Ok(data)
}
async fn read_ui(State(app): State<App>, user: User) -> Api {
    Ok(Json(
        appearance(&mut *app.store.personal.acquire().await?, &user).await?,
    ))
}
#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
struct Exception {
    target: String,
    thread_id: String,
}
#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
struct Settings {
    theme: String,
    chat_width: u8,
    status_fields: Vec<String>,
    render_all_messages: bool,
    auto_interaction_popup: bool,
    terminal_paste_enter: bool,
    confirm_system_paste: bool,
    #[serde(default)]
    popup_exceptions: Vec<Exception>,
    #[serde(default)]
    muted_sessions: Vec<Exception>,
    #[serde(default)]
    push_follows_popup: bool,
    #[serde(default = "default_sync")]
    sync_reading: bool,
    #[serde(default = "notifications")]
    notifications: Vec<String>,
}
fn default_sync() -> bool {
    true
}
fn notifications() -> Vec<String> {
    ["approval", "question", "complete", "failure"]
        .map(str::to_owned)
        .to_vec()
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Appearance {
    revision: i64,
    settings: Settings,
}
async fn save_ui(State(app): State<App>, user: User, Json(mut change): Json<Appearance>) -> Api {
    let s = &mut change.settings;
    if !matches!(s.theme.as_str(), "system" | "dark" | "light")
        || !(50..=100).contains(&s.chat_width)
        || s.status_fields.iter().collect::<HashSet<_>>().len() != s.status_fields.len()
        || s.status_fields.iter().any(|v| {
            !matches!(
                v.as_str(),
                "model"
                    | "effort"
                    | "permission"
                    | "resetTime"
                    | "resetCountdown"
                    | "git"
                    | "context"
                    | "quota"
                    | "connection"
            )
        })
        || s.notifications.len() > 4
        || s.notifications.iter().any(|v| !notifications().contains(v))
        || s.muted_sessions.iter().any(|v| {
            v.target.is_empty()
                || v.target.len() > 512
                || v.thread_id.is_empty()
                || v.thread_id.len() > 512
        })
    {
        return Err(BAD);
    }
    s.popup_exceptions.clear();
    let mut db = app.store.personal.begin_with("BEGIN IMMEDIATE").await?;
    // Always lock personal before central. Hold the authorization snapshot
    // against concurrent revocation until the personal write has committed.
    let mut authority = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    user.validate(&mut authority, false).await?;
    let view = appearance(&mut db, &user).await?;
    if view["revision"] != change.revision {
        return Err(STALE);
    }
    let data =
        json!({"revision":change.revision+1,"settings":change.settings,"statusFieldsVersion":2});
    sqlx::query("INSERT OR REPLACE INTO appearance(workspace,user,data) VALUES(?,?,?)")
        .bind(&user.workspace)
        .bind(&user.id)
        .bind(data.to_string())
        .execute(&mut *db)
        .await?;
    let result = appearance(&mut db, &user).await?;
    db.commit().await?;
    authority.rollback().await?;
    Ok(Json(result))
}

async fn prompts(db: &mut SqliteConnection, scope: &str) -> Api<Value> {
    let row: Option<(i64, String)> =
        sqlx::query_as("SELECT revision,items FROM prompt_library WHERE scope=?")
            .bind(scope)
            .fetch_optional(db)
            .await?;
    let (revision, s) = row.unwrap_or_else(|| (0, "[]".into()));
    Ok(json!({"revision":revision,"items":parse(&s)?}))
}
fn prompt_scope(user: &User) -> String {
    format!("{}:{}", user.workspace, user.id)
}
async fn read_prompts(State(app): State<App>, user: User) -> Api {
    Ok(Json(
        prompts(&mut *app.store.db.acquire().await?, &prompt_scope(&user)).await?,
    ))
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Prompts {
    revision: i64,
    items: Vec<String>,
}
async fn save_prompts(State(app): State<App>, user: User, Json(input): Json<Prompts>) -> Api {
    let scope = prompt_scope(&user);
    let items = input.items.iter().map(|v| v.trim()).collect::<Vec<_>>();
    if items.len() > 20
        || items.iter().collect::<HashSet<_>>().len() != items.len()
        || items
            .iter()
            .any(|s| s.is_empty() || s.chars().count() > 2000)
    {
        return Err(BAD);
    }
    let mut db = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    user.validate(&mut db, false).await?;
    let current = prompts(&mut db, &scope).await?;
    if current["revision"] != input.revision {
        return Err(STALE);
    }
    if current["items"] == json!(items) {
        return Ok(Json(current));
    }
    sqlx::query("INSERT OR REPLACE INTO prompt_library(scope,revision,items) VALUES(?,?,?)")
        .bind(&scope)
        .bind(input.revision + 1)
        .bind(json!(items).to_string())
        .execute(&mut *db)
        .await?;
    db.commit().await?;
    Ok(Json(json!({"revision":input.revision+1,"items":items})))
}

#[derive(Default, Deserialize, Serialize)]
#[serde(default, deny_unknown_fields, rename_all = "camelCase")]
struct Prefs {
    pins: Vec<String>,
    manual_order: Vec<String>,
    seen: HashMap<String, Option<String>>,
}

async fn preferences(db: &mut SqliteConnection, user: &User, l: &Live) -> Api<Value> {
    let data: Option<(i64, String)> = sqlx::query_as(
        "SELECT revision,data FROM central_preferences
        WHERE target_id=? AND user_id=? AND workspace_id=? AND account_scope=?",
    )
    .bind(&l.target.id)
    .bind(&user.id)
    .bind(&user.workspace)
    .bind(&l.scope)
    .fetch_optional(db)
    .await?;
    let (revision, mut data) = match data {
        Some((v, s)) => (v, parse(&s)?),
        None => (0, json!(Prefs::default())),
    };
    l.thread_scope.filter_preferences(&mut data);
    Ok(
        json!({"targetId":l.target.id,"epoch":l.epoch,"scope":l.scope,"writable":l.scope.is_some() && !l.thread_scope.restricted(),"revision":revision,"data":data}),
    )
}
async fn read_prefs(
    State(app): State<App>,
    user: User,
    Path(target): Path<String>,
) -> ReadResponse {
    let l = crate::connections::startup::for_preferences(&app, &user, &target).await?;
    reads::run(&app, &user, &l, Kind::Native, async {
        l.private_identity(false).await?;
        Ok(Json(
            preferences(&mut *app.store.db.acquire().await?, &user, &l).await?,
        ))
    })
    .await
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
struct Write {
    connection_epoch: String,
    scope: String,
    data: Prefs,
    revision: i64,
}
async fn save_prefs(
    State(app): State<App>,
    user: User,
    Path(target): Path<String>,
    Json(form): Json<Write>,
) -> Api {
    let l = live(&app, &user, &target, Some(&form.connection_epoch)).await?;
    if l.thread_scope.restricted() || l.scope.as_ref() != Some(&form.scope) {
        return Err(STALE);
    }
    let d = &form.data;
    if d.pins.len() > 100
        || d.manual_order.len() > 2000
        || d.seen.len() > 2000
        || d.pins
            .iter()
            .chain(&d.manual_order)
            .chain(d.seen.keys())
            .any(|s| s.is_empty() || s.len() > 128)
        || d.seen.values().flatten().any(|v| {
            v.len() != 24
                || !v
                    .bytes()
                    .all(|b| b.is_ascii_hexdigit() && !b.is_ascii_uppercase())
        })
    {
        return Err(BAD);
    }
    l.private_identity(true).await?;
    let mut db = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    let t = targets::lookup(&mut db, &user, &target).await?;
    if !l.matches(&t)
        || !l.usable()
        || preferences(&mut db, &user, &l).await?["revision"] != form.revision
    {
        return Err(STALE);
    }
    sqlx::query("INSERT OR REPLACE INTO central_preferences(target_id,workspace_id,user_id,account_scope,revision,data) VALUES(?,?,?,?,?,?)")
        .bind(&target).bind(&user.workspace).bind(&user.id).bind(&form.scope).bind(form.revision+1)
        .bind(json!(d).to_string()).execute(&mut *db).await?;
    let result = preferences(&mut db, &user, &l).await?;
    db.commit().await?;
    l.book()?.preferences += 1;
    l.wake();
    Ok(Json(result))
}

#[derive(Deserialize)]
struct Read {
    epoch: String,
    scope: String,
    #[serde(default)]
    archived: bool,
}
#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Mark {
    turn: String,
    item: String,
    offset: f64,
    pages: u32,
    width: u32,
    block: i64,
    fraction: f64,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Position {
    revision: i64,
    mark: Option<Mark>,
}

async fn reading(
    app: &App,
    user: &User,
    l: &Live,
    thread: &str,
    query: Read,
    change: Option<Position>,
) -> Api {
    let target = &l.target.id;
    if !l.thread_scope.allows(thread) || l.scope.as_ref() != Some(&query.scope) {
        return Err(STALE);
    }
    if query.archived {
        return Err(crate::stubs::UNAVAILABLE);
    }
    catalog::review(l, thread).await?;
    let mut db = app
        .store
        .personal
        .begin_with(if change.is_some() {
            "BEGIN IMMEDIATE"
        } else {
            "BEGIN"
        })
        .await?;
    if appearance(&mut db, user).await?["settings"]["syncReading"] == false {
        return Err(DENIED);
    }
    let row: Option<(i64, Option<String>)> = sqlx::query_as(
        "SELECT revision,mark FROM reading WHERE target=? AND scope=? AND thread=? AND archived=0",
    )
    .bind(target)
    .bind(&query.scope)
    .bind(thread)
    .fetch_optional(&mut *db)
    .await?;
    let (revision, mark) = row.unwrap_or_default();
    let Some(position) = change else {
        return Ok(Json(
            json!({"revision":revision,"mark":mark.as_deref().map(parse).transpose()?}),
        ));
    };
    if position.revision != revision {
        return Err(STALE);
    }
    if position.mark.as_ref().is_some_and(|m| {
        m.turn.len() > 512
            || m.item.len() > 512
            || m.pages == 0
            || m.block < -1
            || !(0.0..=1.0).contains(&m.fraction)
    }) {
        return Err(BAD);
    }
    let mut authority = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    let current = targets::lookup(&mut authority, user, target).await?;
    current.binding.check(&app.cfg, &user.id)?;
    if !l.matches(&current) || current.manually_offline() || !l.usable() || app.stop.is_cancelled()
    {
        return Err(STALE);
    }
    sqlx::query("INSERT OR REPLACE INTO reading(target,scope,thread,archived,revision,mark) VALUES(?,?,?,0,?,?)")
        .bind(target).bind(&query.scope).bind(thread).bind(revision+1)
        .bind(position.mark.as_ref().map(|v|json!(v).to_string())).execute(&mut *db).await?;
    db.commit().await?;
    authority.rollback().await?;
    Ok(Json(json!({"revision":revision+1,"mark":position.mark})))
}
async fn read_position(
    State(app): State<App>,
    user: User,
    Path((target, thread)): Path<(String, String)>,
    Query(query): Query<Read>,
) -> ReadResponse {
    let l = live(&app, &user, &target, Some(&query.epoch)).await?;
    reads::run(&app, &user, &l, Kind::Native, async {
        reading(&app, &user, &l, &thread, query, None).await
    })
    .await
}
async fn save_position(
    State(app): State<App>,
    user: User,
    Path((target, thread)): Path<(String, String)>,
    Query(query): Query<Read>,
    Json(form): Json<Position>,
) -> Api {
    let l = live(&app, &user, &target, Some(&query.epoch)).await?;
    reading(&app, &user, &l, &thread, query, Some(form)).await
}

#[derive(Deserialize)]
struct TimeQuery {
    #[serde(default)]
    archived: bool,
}

async fn times(
    State(app): State<App>,
    user: User,
    Path((target, id)): Path<(String, String)>,
    Query(query): Query<TimeQuery>,
) -> ReadResponse {
    let l = live(&app, &user, &target, None).await?;
    l.thread_scope.require(&id)?;
    reads::run(&app, &user, &l, Kind::Native, async {
        if query.archived {
            return Err(crate::stubs::UNAVAILABLE);
        }
        catalog::review(&l, &id).await?;
        if l.book()?
            .threads
            .get(&id)
            .is_some_and(crate::sessions::Thread::fresh_empty)
        {
            return Ok(Json(
                json!({"targetId":target,"epoch":l.epoch,"threadId":id,"lastInputAt":null,"lastMessageAt":null}),
            ));
        }
        let result = l
            .rpc
            .call(
                "thread/turns/list",
                json!({"threadId":id,"limit":1,"itemsView":"notLoaded","sortDirection":"desc"}),
            )
            .await?;
        let latest = catalog::page(&result)?.0.first();
        let last = latest.and_then(|r| {
            r["completedAt"]
                .as_i64()
                .or_else(|| r["startedAt"].as_i64())
        });
        Ok(Json(
            json!({"targetId":target,"epoch":l.epoch,"threadId":id,"lastInputAt":latest.and_then(|r|r["startedAt"].as_i64()),"lastMessageAt":last}),
        ))
    })
    .await
}
pub fn routes() -> Router<App> {
    Router::new()
        .route("/appearance", get(read_ui).put(save_ui))
        .route("/prompts", get(read_prompts).put(save_prompts))
        .route(
            "/targets/{target}/preferences",
            get(read_prefs).patch(save_prefs),
        )
        .route(
            "/targets/{target}/threads/{id}/reading",
            get(read_position).patch(save_position),
        )
        .route("/targets/{target}/threads/{id}/message-time", get(times))
}
