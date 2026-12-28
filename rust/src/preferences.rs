//! Personal UI data is separate from session contents. Mutations are CAS
//! protected and account settings are never returned for a different target.
use crate::reads::{self, Kind, Read as ReadResponse};
use crate::{
    auth::User,
    catalog,
    connections::{Live, live},
    targets,
    web::{Api, App, BAD, Fault, INTERNAL, STALE},
};
use axum::{
    Json, Router,
    extract::{Path, Query, State},
    http::StatusCode,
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
    match value {
        None => Ok(json!({"revision":0,"settings":null})),
        Some(raw) => stored_appearance(&raw),
    }
}

fn stored_appearance(raw: &str) -> Api<Value> {
    let mut data = parse(raw)?;
    data.as_object_mut()
        .ok_or(INTERNAL)?
        .remove("statusFieldsVersion");
    // Only an absent row may default to an unconfigured workspace. A broken
    // opt-out must not silently enable cross-device reading.
    let view = Appearance::deserialize(&data).map_err(|_| INTERNAL)?;
    if view.revision < 0 {
        return Err(INTERNAL);
    }
    Ok(data)
}
async fn read_ui(State(app): State<App>, user: User) -> Api {
    Ok(Json(
        appearance(&mut *app.store.personal.acquire().await?, &user).await?,
    ))
}
#[derive(Deserialize, Serialize, PartialEq, Eq, Hash)]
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
    #[serde(default, deserialize_with = "muted_sessions")]
    muted_sessions: Option<Vec<Exception>>,
    #[serde(default)]
    push_follows_popup: bool,
    #[serde(default = "default_sync")]
    sync_reading: bool,
    #[serde(default = "notifications")]
    notifications: Vec<String>,
}
// Omission from a legacy request must retain saved mutes. Null is invalid,
// while an explicit empty list clears them.
fn muted_sessions<'de, D: serde::Deserializer<'de>>(
    d: D,
) -> Result<Option<Vec<Exception>>, D::Error> {
    Vec::deserialize(d).map(Some)
}

fn merge_mutes(settings: &mut Settings, view: &Value) -> Api<bool> {
    let previous: Vec<Exception> = view["settings"]
        .get("mutedSessions")
        .map(|raw| serde_json::from_value(raw.clone()))
        .transpose()
        .map_err(|_| INTERNAL)?
        .unwrap_or_default();
    let Some(next) = &settings.muted_sessions else {
        settings.muted_sessions = Some(previous);
        return Ok(false);
    };
    Ok(previous.iter().collect::<HashSet<_>>() != next.iter().collect::<HashSet<_>>())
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
        || s.muted_sessions
            .iter()
            .flatten()
            .chain(&s.popup_exceptions)
            .any(|v| {
                v.target.is_empty()
                    || v.target.chars().count() > 512
                    || v.thread_id.is_empty()
                    || v.thread_id.chars().count() > 512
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
    let changed = merge_mutes(s, &view)?;
    let revision = change.revision.checked_add(1).ok_or(INTERNAL)?;
    let data = json!({"revision":revision,"settings":change.settings,"statusFieldsVersion":2});
    sqlx::query("INSERT OR REPLACE INTO appearance(workspace,user,data) VALUES(?,?,?)")
        .bind(&user.workspace)
        .bind(&user.id)
        .bind(data.to_string())
        .execute(&mut *db)
        .await?;
    let result = appearance(&mut db, &user).await?;
    db.commit().await?;
    if changed {
        app.hub
            .watchers
            .appearance_changed(&user.id, &user.workspace, revision);
    }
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
    pages: u64,
    width: u64,
    block: i64,
    fraction: f64,
}

impl Mark {
    fn valid(&self) -> bool {
        self.turn.chars().count() <= 512
            && self.item.chars().count() <= 512
            && self.offset.is_finite()
            && self.pages > 0
            && self.block >= -1
            && (0.0..=1.0).contains(&self.fraction)
    }
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Position {
    revision: i64,
    // An explicit null clears the mark. Omitting the field is not a clear.
    #[serde(deserialize_with = "Option::deserialize")]
    mark: Option<Mark>,
}

const SYNC_DISABLED: Fault = Fault(
    StatusCode::CONFLICT,
    "READING_SYNC_DISABLED",
    "已关闭跨设备阅读进度同步。",
);
const POSITION_CHANGED: Fault = Fault(
    StatusCode::CONFLICT,
    "READING_POSITION_CHANGED",
    "阅读位置已变更。",
);

async fn reading(
    app: &App,
    user: &User,
    l: &Live,
    thread: &str,
    query: Read,
    change: Option<Position>,
) -> Api {
    let target = &l.target.id;
    if thread.chars().count() > 128
        || change
            .as_ref()
            .is_some_and(|p| p.revision < 0 || p.mark.as_ref().is_some_and(|m| !m.valid()))
    {
        return Err(BAD);
    }
    if !l.thread_scope.allows(thread) || l.scope.as_ref() != Some(&query.scope) {
        return Err(STALE);
    }
    if query.archived {
        return Err(crate::stubs::UNAVAILABLE);
    }
    let access =
        catalog::history::authorize(l, thread, catalog::history::Purpose::Bookmark).await?;
    l.recheck(app, user).await?;
    access.check()?;

    // Serialize writes with appearance changes. A GET uses one snapshot for
    // deletion, opt-out and position so it cannot combine different revisions.
    let mut db = app
        .store
        .personal
        .begin_with(if change.is_some() {
            "BEGIN IMMEDIATE"
        } else {
            "BEGIN"
        })
        .await?;
    let deleted: bool = sqlx::query_scalar(
        "SELECT EXISTS(SELECT 1 FROM thread_deletions WHERE target=? AND scope=? AND thread=?)",
    )
    .bind(target)
    .bind(&query.scope)
    .bind(thread)
    .fetch_one(&mut *db)
    .await?;
    if deleted {
        return Err(STALE);
    }
    if appearance(&mut db, user).await?["settings"]["syncReading"] == false {
        return Err(SYNC_DISABLED);
    }
    let row: Option<(i64, Option<String>)> = sqlx::query_as(
        "SELECT revision,mark FROM reading WHERE target=? AND scope=? AND thread=? AND archived=?",
    )
    .bind(target)
    .bind(&query.scope)
    .bind(thread)
    .bind(query.archived)
    .fetch_optional(&mut *db)
    .await?;
    access.check()?;
    let (revision, mark) = row.unwrap_or_default();
    let Some(position) = change else {
        // Only return validated location fields, never arbitrary stored JSON.
        let mark = mark
            .as_deref()
            .map(serde_json::from_str::<Mark>)
            .transpose()
            .map_err(|_| INTERNAL)?;
        if revision < 0 || mark.as_ref().is_some_and(|m| !m.valid()) {
            return Err(INTERNAL);
        }
        return Ok(Json(json!({"revision":revision,"mark":mark})));
    };
    if position.revision != revision {
        return Err(POSITION_CHANGED);
    }
    let mut authority = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    let current = targets::lookup(&mut authority, user, target).await?;
    current.binding.check(&app.cfg, &user.id)?;
    if !app
        .hub
        .current(&current)?
        .is_some_and(|entry| std::ptr::eq(l, entry.as_ref()))
        || app.stop.is_cancelled()
    {
        return Err(STALE);
    }
    access.check()?;
    let mut next = revision;
    if position.mark.is_some() || mark.is_some() {
        next = revision.checked_add(1).ok_or(INTERNAL)?;
        sqlx::query("INSERT OR REPLACE INTO reading(target,scope,thread,archived,revision,mark) VALUES(?,?,?,?,?,?)")
            .bind(target).bind(&query.scope).bind(thread).bind(query.archived).bind(next)
            .bind(position.mark.as_ref().map(|v|json!(v).to_string())).execute(&mut *db).await?;
    }
    access.check()?;
    db.commit().await?;
    authority.rollback().await?;
    Ok(Json(json!({"revision":next,"mark":position.mark})))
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

#[cfg(test)]
mod reading_tests {
    use super::*;

    #[test]
    fn broken_stored_settings_cannot_enable_position_sync() {
        for raw in [
            "null",
            "{}",
            "[1]",
            "{",
            r#"{"revision":1,"settings":null}"#,
        ] {
            assert_eq!(stored_appearance(raw), Err(INTERNAL));
        }
        let mut row = json!({"revision":1,"statusFieldsVersion":2,"settings":{
            "theme":"system","chatWidth":90,"statusFields":[],
            "renderAllMessages":false,"autoInteractionPopup":true,"terminalPasteEnter":true,
            "confirmSystemPaste":true,"syncReading":false
        }});
        let view = stored_appearance(&row.to_string()).unwrap();
        assert_eq!(view["settings"]["syncReading"], false);
        assert!(view.get("statusFieldsVersion").is_none());
        row["settings"]["syncReading"] = json!("false");
        assert_eq!(stored_appearance(&row.to_string()), Err(INTERNAL));
    }

    #[test]
    fn omission_is_not_a_clear_and_ids_are_limited_by_characters() {
        assert!(serde_json::from_value::<Position>(json!({"revision":1})).is_err());
        let clear: Position = serde_json::from_value(json!({"revision":1,"mark":null})).unwrap();
        assert!(clear.mark.is_none());
        let mut mark:Mark=serde_json::from_value(json!({"turn":"汉".repeat(512),"item":"i","pages":1,"width":0,"block":-1,"fraction":1.0,"offset":-40})).unwrap();
        assert!(mark.valid());
        mark.turn.push('字');
        assert!(!mark.valid());
    }
}
