//! Personal UI data is separate from session contents. Mutations are CAS
//! protected and account settings are never returned for a different target.
mod order;
use crate::reads::{self, Kind, Read as ReadResponse};
use crate::{
    auth::User,
    catalog,
    connections::{Live, live},
    targets,
    web::{Api, App, BAD, Fault, INTERNAL, STALE},
};
use axum::{
    Extension, Json, Router,
    extract::{Path, Query, State},
    http::StatusCode,
    routing::get,
};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use sqlx::SqliteConnection;
use std::{
    collections::{HashMap, HashSet},
    sync::{Arc, Mutex},
    time::{Duration, Instant},
};

fn parse(data: &str) -> Api<Value> {
    serde_json::from_str(data).map_err(|_| INTERNAL)
}
const ORDER: [&str; 12] = [
    "pin",
    "rename",
    "mute",
    "copyId",
    "search",
    "details",
    "plan",
    "goal",
    "children",
    "copyResume",
    "unarchive",
    "delete",
];
const SHORTCUTS: [&str; 4] = ["plan", "goal", "children", "copyResume"];
fn submitted<'de, D: serde::Deserializer<'de>, T: Deserialize<'de>>(
    d: D,
) -> Result<Option<T>, D::Error> {
    T::deserialize(d).map(Some)
}
fn menu_valid(actions: &[String], all: bool) -> bool {
    (!all || actions.len() == ORDER.len())
        && actions.len() <= ORDER.len()
        && actions.iter().all(|s| ORDER.contains(&s.as_str()))
        && actions.iter().collect::<HashSet<_>>().len() == actions.len()
}
const PERSONAL_UNAVAILABLE: Fault = Fault(
    StatusCode::SERVICE_UNAVAILABLE,
    "HTTP_503",
    "个人数据暂时不可用。",
);
fn personal_error(_: sqlx::Error) -> Fault {
    PERSONAL_UNAVAILABLE
}
const INVALID_LAYOUT: Fault = Fault(
    StatusCode::SERVICE_UNAVAILABLE,
    "HTTP_503",
    "个人设置暂时不可用。",
);
// Read the base document and the optional layout rows in one snapshot.
// A side table overrides an old inline value only when that row exists.
type LayoutRow = (
    String,
    Option<String>,
    Option<String>,
    Option<String>,
    Option<String>,
    Option<String>,
);

pub(crate) async fn appearance(db: &mut SqliteConnection, user: &User) -> Api<Value> {
    appearance_for(db, &user.workspace, &user.id).await
}

async fn appearance_for(db: &mut SqliteConnection, workspace: &str, user: &str) -> Api<Value> {
    let row: Option<LayoutRow> = sqlx::query_as(
        "SELECT a.data,m.shortcuts,m.action_order,p.stage_order,c.swipe_left,c.buttons FROM appearance a
         LEFT JOIN session_menus m USING(workspace,user)
         LEFT JOIN plan_preferences p USING(workspace,user)
         LEFT JOIN chat_controls c USING(workspace,user)
         WHERE a.workspace=? AND a.user=?",
    )
    .bind(workspace)
    .bind(user)
    .fetch_optional(db)
    .await
    .map_err(personal_error)?;
    let Some((raw, shortcuts, order, stage, swipe, buttons)) = row else {
        return Ok(json!({"revision":0,"settings":null}));
    };
    let mut data = parse(&raw).map_err(|_| INVALID_LAYOUT)?;
    let settings = data["settings"].as_object_mut().ok_or(INVALID_LAYOUT)?;
    for (field, raw) in [
        ("sessionMenuActions", shortcuts),
        ("sessionMenuOrder", order),
    ] {
        if let Some(raw) = raw {
            settings.insert(field.to_owned(), parse(&raw).map_err(|_| INVALID_LAYOUT)?);
        }
    }
    if let Some(stage) = stage {
        settings.insert("planStageOrder".to_owned(), json!(stage));
    }
    if let Some(swipe) = swipe {
        settings.insert("chatSwipeLeft".to_owned(), json!(swipe));
    }
    if let Some(buttons) = buttons {
        settings.insert(
            "chatButtons".to_owned(),
            parse(&buttons).map_err(|_| INVALID_LAYOUT)?,
        );
    }
    decode_appearance(data).map_err(|_| INVALID_LAYOUT)
}

async fn save_layout(
    db: &mut SqliteConnection,
    (workspace, user): (&str, &str),
    s: &Settings,
    view: &Value,
) -> Api<bool> {
    let old = &view["settings"];
    let before = old
        .get("sessionMenuActions")
        .cloned()
        .unwrap_or_else(|| json!(SHORTCUTS));
    let order = old
        .get("sessionMenuOrder")
        .cloned()
        .unwrap_or_else(|| json!(ORDER));
    let next = s.session_menu_actions.as_ref().map(|a| json!(a));
    let sorted = s.session_menu_order.as_ref().map(|a| json!(a));
    let a = next.as_ref().unwrap_or(&before);
    let b = sorted.as_ref().unwrap_or(&order);
    sqlx::query("INSERT OR REPLACE INTO session_menus(workspace,user,shortcuts,action_order) VALUES(?,?,?,?)")
        .bind(workspace).bind(user).bind(a.to_string()).bind(b.to_string()).execute(&mut *db).await.map_err(personal_error)?;
    let previous = old["planStageOrder"].as_str().unwrap_or("reverse");
    let stage = s.plan_stage_order.as_deref().unwrap_or(previous);
    sqlx::query(
        "INSERT OR REPLACE INTO plan_preferences(workspace,user,stage_order) VALUES(?,?,?)",
    )
    .bind(workspace)
    .bind(user)
    .bind(stage)
    .execute(&mut *db)
    .await
    .map_err(personal_error)?;
    let old_swipe = old["chatSwipeLeft"].as_str().unwrap_or("plan");
    let old_buttons = old
        .get("chatButtons")
        .cloned()
        .unwrap_or_else(|| json!(["plan", "terminal", "planMode"]));
    let swipe = s.chat_swipe_left.as_deref().unwrap_or(old_swipe);
    let buttons = s.chat_buttons.as_ref().map(|items| json!(items));
    let buttons = buttons.as_ref().unwrap_or(&old_buttons);
    sqlx::query(
        "INSERT OR REPLACE INTO chat_controls(workspace,user,swipe_left,buttons) VALUES(?,?,?,?)",
    )
    .bind(workspace)
    .bind(user)
    .bind(swipe)
    .bind(buttons.to_string())
    .execute(&mut *db)
    .await
    .map_err(personal_error)?;
    Ok(a != &before
        || b != &order
        || stage != previous
        || swipe != old_swipe
        || buttons != &old_buttons)
}

fn stored_appearance(raw: &str) -> Api<Value> {
    decode_appearance(parse(raw)?)
}

fn decode_appearance(mut data: Value) -> Api<Value> {
    let version = data
        .as_object_mut()
        .ok_or(INTERNAL)?
        .remove("statusFieldsVersion");
    let settings = data["settings"].as_object_mut().ok_or(INTERNAL)?;
    if settings.remove("chatMargin").is_some() {
        settings.entry("chatWidth").or_insert(json!(90));
    }
    let mut view = Appearance::deserialize(&data).map_err(|_| INTERNAL)?;
    if view.revision < 0 {
        return Err(INTERNAL);
    }
    let s = &mut view.settings;
    validate_settings(s).map_err(|_| INTERNAL)?;
    if s.muted_sessions.is_none() {
        s.muted_sessions = Some(if s.auto_interaction_popup {
            std::mem::take(&mut s.popup_exceptions)
        } else {
            vec![]
        });
    }
    s.popup_exceptions.clear();
    if version.is_none_or(|v| v == 1) {
        if let Some(i) = s.status_fields.iter().position(|k| k == "model") {
            s.status_fields.insert(i + 1, "effort".to_owned());
        }
        s.status_fields.push("permission".to_owned());
        if s.status_fields.iter().any(|k| k == "quota") {
            s.status_fields
                .extend(["resetTime".to_owned(), "resetCountdown".to_owned()]);
        }
    }
    let mut result = json!({"revision":view.revision,"settings":s});
    result["settings"]["sessionMenuActions"] = s
        .session_menu_actions
        .as_ref()
        .map_or_else(|| json!(SHORTCUTS), |actions| json!(actions));
    result["settings"]["sessionMenuOrder"] = s
        .session_menu_order
        .as_ref()
        .map_or_else(|| json!(ORDER), |order| json!(order));
    result["settings"]["planStageOrder"] =
        json!(s.plan_stage_order.as_deref().unwrap_or("reverse"));
    result["settings"]["chatSwipeLeft"] = json!(s.chat_swipe_left.as_deref().unwrap_or("plan"));
    result["settings"]["chatButtons"] = s.chat_buttons.as_ref().map_or_else(
        || json!(["plan", "terminal", "planMode"]),
        |buttons| json!(buttons),
    );
    Ok(result)
}

// Only consult a private, per-user export under the configured Rust state
// directory. Never search another installation or overwrite a concurrent save.
async fn legacy_if_missing(app: &App, u: &User) -> Api<Option<Value>> {
    let exists: bool =
        sqlx::query_scalar("SELECT EXISTS(SELECT 1 FROM appearance WHERE workspace=? AND user=?)")
            .bind(&u.workspace)
            .bind(&u.id)
            .fetch_one(&app.store.personal)
            .await
            .map_err(personal_error)?;
    if exists {
        return Ok(None);
    }
    let key =
        crate::crypto::sha256(format!("central.sqlite3\0{}\0{}", u.workspace, u.id).as_bytes());
    let path = app.cfg.dir.join(format!("appearance-{key}.json"));
    let legacy = tokio::task::spawn_blocking(move || match path.symlink_metadata() {
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(None),
        Err(_) => Err(INTERNAL),
        Ok(_) => crate::platform::read(&path).map(Some).map_err(|_| INTERNAL),
    })
    .await
    .map_err(|_| INTERNAL)??;
    let Some(legacy) = legacy else {
        return Ok(None);
    };
    let raw = std::str::from_utf8(&legacy).map_err(|_| INTERNAL)?;
    if parse(raw)? == json!({}) {
        return Ok(None);
    }
    stored_appearance(raw).map(Some).map_err(|_| INVALID_LAYOUT)
}

async fn import_legacy(app: &App, u: &User) -> Api<()> {
    let Some(view) = legacy_if_missing(app, u).await? else {
        return Ok(());
    };
    let value = Appearance::deserialize(&view).map_err(|_| INTERNAL)?;
    let mut db = app
        .store
        .personal
        .begin_with("BEGIN IMMEDIATE")
        .await
        .map_err(personal_error)?;
    let mut authority = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    u.validate(&mut authority, false).await?;
    let data = json!({"revision":value.revision,"settings":value.settings,"statusFieldsVersion":2});
    let result = sqlx::query("INSERT OR IGNORE INTO appearance VALUES(?,?,?)")
        .bind(&u.workspace)
        .bind(&u.id)
        .bind(data.to_string())
        .execute(&mut *db)
        .await
        .map_err(personal_error)?;
    if result.rows_affected() > 0 {
        save_layout(&mut db, (&u.workspace, &u.id), &value.settings, &view).await?;
    }
    db.commit().await.map_err(personal_error)?;
    authority.rollback().await?;
    Ok(())
}
async fn read_ui(State(app): State<App>, user: User) -> Api {
    let _slot = app
        .appearance_slots
        .try_acquire()
        .map_err(|_| crate::web::BUSY)?;
    import_legacy(&app, &user).await?;
    user.recheck(&app).await?;
    Ok(Json(
        appearance(
            &mut *app.store.personal.acquire().await.map_err(personal_error)?,
            &user,
        )
        .await?,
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
    #[serde(default, skip_serializing, deserialize_with = "submitted")]
    session_menu_actions: Option<Vec<String>>,
    #[serde(default, skip_serializing, deserialize_with = "submitted")]
    session_menu_order: Option<Vec<String>>,
    #[serde(default, skip_serializing, deserialize_with = "submitted")]
    plan_stage_order: Option<String>,
    // These fields were added after the original Rust settings shape. Keep
    // omission observable so an older client cannot overwrite saved values.
    #[serde(default, skip_serializing, deserialize_with = "submitted")]
    chat_swipe_left: Option<String>,
    #[serde(default, skip_serializing, deserialize_with = "submitted")]
    chat_buttons: Option<Vec<String>>,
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
fn validate_settings(s: &Settings) -> Api<()> {
    if !matches!(s.theme.as_str(), "system" | "dark" | "light")
        || s.session_menu_actions
            .as_ref()
            .is_some_and(|a| !menu_valid(a, false))
        || s.session_menu_order
            .as_ref()
            .is_some_and(|a| !menu_valid(a, true))
        || s.plan_stage_order
            .as_deref()
            .is_some_and(|order| !matches!(order, "reverse" | "forward" | "unfinished"))
        || s.chat_swipe_left
            .as_deref()
            .is_some_and(|swipe| !matches!(swipe, "plan" | "menu"))
        || s.chat_buttons.as_ref().is_some_and(|buttons| {
            buttons.len() > 3
                || buttons.iter().collect::<HashSet<_>>().len() != buttons.len()
                || buttons
                    .iter()
                    .any(|button| !matches!(button.as_str(), "plan" | "terminal" | "planMode"))
        })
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
    Ok(())
}
fn mute_ids(view: &Value) -> HashSet<(String, String)> {
    view["settings"]["mutedSessions"]
        .as_array()
        .into_iter()
        .flatten()
        .filter_map(|m| {
            Some((
                m["target"].as_str()?.to_owned(),
                m["threadId"].as_str()?.to_owned(),
            ))
        })
        .collect()
}

// Offline settings still round-trip, but only verified live references may
// later be removed by an account-specific deletion.
async fn track_mutes(
    app: &App,
    user: &User,
    db: &mut SqliteConnection,
    old: &Value,
    new: &Value,
) -> Api<Vec<(String, String)>> {
    let after = mute_ids(new);
    let delta: Vec<_> = mute_ids(old)
        .symmetric_difference(&after)
        .cloned()
        .collect();
    for key in &delta {
        let (target, id) = key;
        sqlx::query(
            "DELETE FROM thread_mute_owners WHERE workspace=? AND user=? AND target=? AND thread=?",
        )
        .bind(&user.workspace)
        .bind(&user.id)
        .bind(target)
        .bind(id)
        .execute(&mut *db)
        .await
        .map_err(personal_error)?;
        if !after.contains(key) {
            continue;
        }
        let Some(l) = app.hub.raw(target)? else {
            continue;
        };
        let Some(scope) = &l.scope else { continue };
        if !l.usable()
            || l.target.workspace != user.workspace
            || l.target.owner != user.id
            || !l.thread_scope.allows(id)
        {
            continue;
        }
        {
            let b = l.book()?;
            if b.scan.stale() || !b.threads.get(id).is_some_and(|t| t.discovered()) {
                continue;
            }
        }
        let deleted: bool = sqlx::query_scalar(
            "SELECT EXISTS(SELECT 1 FROM thread_deletions WHERE target=? AND scope=? AND thread=?)",
        )
        .bind(target)
        .bind(scope)
        .bind(id)
        .fetch_one(&mut *db)
        .await
        .map_err(personal_error)?;
        if deleted {
            return Err(STALE);
        }
        sqlx::query(
            "INSERT INTO thread_mute_owners(workspace,user,target,thread,scope) VALUES(?,?,?,?,?)",
        )
        .bind(&user.workspace)
        .bind(&user.id)
        .bind(target)
        .bind(id)
        .bind(scope)
        .execute(&mut *db)
        .await
        .map_err(personal_error)?;
    }
    Ok(delta)
}

pub(crate) async fn clear_deleted_mute(
    db: &mut SqliteConnection,
    workspace: &str,
    user: &str,
    target: &str,
    id: &str,
    scope: &str,
) -> Api<Option<i64>> {
    if sqlx::query("DELETE FROM thread_mute_owners WHERE workspace=? AND user=? AND target=? AND thread=? AND scope=?")
       .bind(workspace).bind(user).bind(target).bind(id).bind(scope).execute(&mut *db).await?.rows_affected()==0{return Ok(None);}
    let mut data = appearance_for(db, workspace, user).await?;
    if data["settings"].is_null() {
        return Ok(None);
    }
    let entries = data["settings"]["mutedSessions"]
        .as_array_mut()
        .ok_or(INTERNAL)?;
    let before = entries.len();
    entries.retain(|m| m["target"] != target || m["threadId"] != id);
    if entries.len() == before {
        return Ok(None);
    }
    let next = data["revision"]
        .as_i64()
        .and_then(|n| n.checked_add(1))
        .ok_or(INTERNAL)?;
    // Keep legacy JSON readable even when cleanup is the first writer.
    let current = Appearance::deserialize(&data).map_err(|_| INVALID_LAYOUT)?;
    save_layout(db, (workspace, user), &current.settings, &data).await?;
    let data = json!({"revision":next,"settings":current.settings,"statusFieldsVersion":2});
    sqlx::query("UPDATE appearance SET data=? WHERE workspace=? AND user=?")
        .bind(data.to_string())
        .bind(workspace)
        .bind(user)
        .execute(db)
        .await
        .map_err(personal_error)?;
    Ok(Some(next))
}

async fn save_ui(State(app): State<App>, user: User, Json(mut change): Json<Appearance>) -> Api {
    let _slot = app
        .appearance_slots
        .try_acquire()
        .map_err(|_| crate::web::BUSY)?;
    let s = &mut change.settings;
    validate_settings(s)?;
    if change.revision < 0 {
        return Err(BAD);
    }
    s.popup_exceptions.clear();
    // A stale or failed first PUT must leave all personal tables untouched.
    // Honor the file only if a concurrent request has not imported it yet.
    let legacy = legacy_if_missing(&app, &user).await?;
    let mut db = app
        .store
        .personal
        .begin_with("BEGIN IMMEDIATE")
        .await
        .map_err(personal_error)?;
    // Always lock personal before central. Hold the authorization snapshot
    // against concurrent revocation until the personal write has committed.
    let mut authority = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    user.validate(&mut authority, false).await?;
    let mut view = appearance(&mut db, &user).await?;
    if view["settings"].is_null()
        && let Some(previous) = legacy
    {
        view = previous;
    }
    if view["revision"] != change.revision {
        return Err(Fault(
            StatusCode::CONFLICT,
            "HTTP_409",
            "其他设备已修改设置，请重新打开设置。",
        ));
    }
    let muted = merge_mutes(s, &view)?;
    // Use the same merged values for change detection, storage and readback.
    // Omitted layout fields preserve the previous side rows, including [].
    let layout_changed = save_layout(&mut db, (&user.workspace, &user.id), s, &view).await?;
    let changed = muted || layout_changed;
    let revision = change.revision.checked_add(1).ok_or(INTERNAL)?;
    let data = json!({"revision":revision,"settings":change.settings,"statusFieldsVersion":2});
    sqlx::query("INSERT OR REPLACE INTO appearance(workspace,user,data) VALUES(?,?,?)")
        .bind(&user.workspace)
        .bind(&user.id)
        .bind(data.to_string())
        .execute(&mut *db)
        .await
        .map_err(personal_error)?;
    let result = appearance(&mut db, &user).await?;
    let delta = track_mutes(&app, &user, &mut db, &view, &result).await?;
    db.commit().await.map_err(personal_error)?;
    for (target, id) in delta {
        app.alerts.mute_changed(&user, &target, &id);
    }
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

pub(crate) fn without_thread(raw: &str, id: &str) -> Api<Option<String>> {
    let mut data = parse(raw)?;
    let obj = data.as_object_mut().ok_or(INTERNAL)?;
    let mut ranks: HashMap<String, u64> = obj
        .remove("manualRanks")
        .map(serde_json::from_value)
        .transpose()
        .map_err(|_| INTERNAL)?
        .unwrap_or_default();
    if ranks.len() > 2000
        || ranks
            .iter()
            .any(|(key, v)| key.is_empty() || key.chars().count() > 128 || *v > 9007199254740991)
    {
        return Err(INTERNAL);
    }
    obj.retain(|k, _| matches!(k.as_str(), "pins" | "manualOrder" | "seen"));
    let mut prefs: Prefs = serde_json::from_value(data).map_err(|_| INTERNAL)?;
    prefs.validate()?;
    if ranks.remove(id).is_none() && !prefs.refs().contains(id) {
        return Ok(None);
    }
    prefs.pins.retain(|v| v != id);
    prefs.manual_order.retain(|v| v != id);
    prefs.seen.remove(id);
    let mut updated = json!(prefs);
    if !ranks.is_empty() {
        updated["manualRanks"] = json!(ranks);
    }
    Ok(Some(updated.to_string()))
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
    let ranks = data.as_object_mut().ok_or(INTERNAL)?.remove("manualRanks");
    let data: Prefs = serde_json::from_value(data).map_err(|_| INTERNAL)?;
    let mut view = json!({"targetId":l.target.id,"epoch":l.epoch,"scope":l.scope,"writable":l.scope.is_some() && !l.thread_scope.restricted(),"revision":revision,"data":data});
    if let Some(ranks) = ranks {
        let map = ranks.as_object().ok_or(INTERNAL)?;
        if map.len() > 2000
            || map.iter().any(|(k, v)| {
                k.is_empty()
                    || k.chars().count() > 128
                    || v.as_u64().is_none_or(|n| n > 9007199254740991)
            })
        {
            return Err(INTERNAL);
        }
        if !map.is_empty() {
            view["manualRanks"] = ranks;
        }
    }
    Ok(view)
}
// Both preference APIs hold the central writer and have already authorized
// the account. An existing row must be updated in place, never deleted and
// reinserted: update constraints and the original row identity must survive.
async fn store_preferences(
    db: &mut SqliteConnection,
    user: &User,
    live: &Live,
    revision: i64,
    data: Value,
) -> Api<Value> {
    let scope = live.scope.as_deref().ok_or(STALE)?;
    let next = revision.checked_add(1).ok_or(INTERNAL)?;
    let write = sqlx::query(
        "INSERT INTO central_preferences(target_id,workspace_id,user_id,account_scope,revision,data)
         VALUES(?,?,?,?,?,?)
         ON CONFLICT(target_id,workspace_id,user_id,account_scope) DO UPDATE SET
         revision=excluded.revision,data=excluded.data WHERE central_preferences.revision=?",
    )
    .bind(&live.target.id)
    .bind(&user.workspace)
    .bind(&user.id)
    .bind(scope)
    .bind(next)
    .bind(data.to_string())
    .bind(revision)
    .execute(&mut *db)
    .await?;
    if write.rows_affected() != 1 {
        return Err(INTERNAL);
    }
    let view = preferences(db, user, live).await?;
    if view["revision"] != next {
        return Err(INTERNAL);
    }
    Ok(view)
}

/// Called only after the requesting reader has proved the live account.
/// Preferences are scoped by the validated target, workspace and identity.
pub(crate) async fn catalog_pins(app: &App, user: &User, l: &Live) -> Api<Vec<String>> {
    let view = preferences(&mut *app.store.db.acquire().await?, user, l).await?;
    Ok(view["data"]["pins"]
        .as_array()
        .into_iter()
        .flatten()
        .filter_map(|id| crate::sessions::thread_id(id).ok())
        .filter(|id| l.thread_scope.allows(id))
        .take(100)
        .map(str::to_owned)
        .collect())
}

// One window for the whole service. Neither the clock nor the message needs
// an account, a target, a device or the result of the read.
#[derive(Clone, Default)]
struct SlowReadLog {
    next: Arc<Mutex<Option<Instant>>>,
}

struct PreferenceRead<'a> {
    log: &'a SlowReadLog,
    queued_at: Instant,
    started: Instant,
    account_done: Option<Instant>,
}

impl PreferenceRead<'_> {
    fn sample(&self, now: Instant) -> Option<String> {
        let total = now.duration_since(self.queued_at);
        if total < Duration::from_secs(2) {
            return None;
        }
        let mut next = self.log.next.lock().ok()?;
        if next.is_some_and(|deadline| now < deadline) {
            return None;
        }
        *next = Some(now + Duration::from_secs(30));
        drop(next);

        let account_done = self.account_done.unwrap_or(now);
        let millis = |d: Duration| d.as_secs_f64() * 1000.0;
        Some(format!(
            "Slow preference GET queue_ms={:.0} account_ms={:.0} total_ms={:.0}",
            millis(self.started.duration_since(self.queued_at)),
            millis(account_done.duration_since(self.started)),
            millis(total),
        ))
    }
}

impl Drop for PreferenceRead<'_> {
    fn drop(&mut self) {
        // reads::run can drop the lookup on timeout, disconnect or shutdown.
        use std::io::Write as _;
        if let Some(line) = self.sample(Instant::now()) {
            let _ = writeln!(std::io::stderr(), "{line}");
        }
    }
}

async fn read_prefs(
    State(app): State<App>,
    user: User,
    Path(target): Path<String>,
    Extension(log): Extension<SlowReadLog>,
) -> ReadResponse {
    let l = crate::connections::startup::for_preferences(&app, &user, &target).await?;
    let queued_at = Instant::now();
    reads::run(&app, &user, &l, Kind::Preference, async {
        let mut timing = PreferenceRead {
            log: &log,
            queued_at,
            started: Instant::now(),
            account_done: None,
        };
        l.private_identity(false).await?;
        timing.account_done = Some(Instant::now());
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
const CONFLICT: Fault = Fault(
    StatusCode::CONFLICT,
    "CONFLICT",
    "会话偏好已变化，请刷新后重试。",
);

impl Prefs {
    fn validate(&self) -> Api<()> {
        let d = self;
        if d.pins.len() > 100
            || d.manual_order.len() > 2000
            || d.seen.len() > 2000
            || d.pins
                .iter()
                .chain(&d.manual_order)
                .chain(d.seen.keys())
                .any(|s| s.is_empty() || s.chars().count() > 128)
            || d.seen.values().flatten().any(|v| {
                v.len() != 24
                    || !v
                        .bytes()
                        .all(|b| b.is_ascii_hexdigit() && !b.is_ascii_uppercase())
            })
        {
            return Err(BAD);
        }
        Ok(())
    }
    fn refs(&self) -> HashSet<String> {
        self.pins
            .iter()
            .chain(&self.manual_order)
            .chain(self.seen.keys())
            .cloned()
            .collect()
    }
    fn dedup(&mut self) {
        for list in [&mut self.pins, &mut self.manual_order] {
            let mut seen = HashSet::new();
            list.retain(|v| seen.insert(v.clone()));
        }
    }
}
fn check_refs(l: &Live, ids: &HashSet<String>, before: u64) -> Api<()> {
    let book = l.book()?;
    if !l.usable() || ids.iter().any(|id| book.removed_after(id, before)) {
        return Err(STALE);
    }
    Ok(())
}

// Match the reference's exact SQLITE_BUSY code. A schema or I/O failure,
// SQLITE_LOCKED, or an error from the central writer is not a retry signal.
fn retryable(e: &sqlx::Error) -> bool {
    e.as_database_error().and_then(|d| d.code()).as_deref() == Some("5")
}
type References<'a> = (&'a str, &'a str, &'a HashSet<String>);

async fn deleted_refs(
    options: &sqlx::sqlite::SqliteConnectOptions,
    groups: &[References<'_>],
) -> Result<bool, sqlx::Error> {
    use sqlx::Connection;
    let mut connection = SqliteConnection::connect_with(options).await?;
    let mut tx = connection.begin().await?;
    for &(target, scope, ids) in groups {
        let found: bool = sqlx::query_scalar(
            "SELECT EXISTS(SELECT 1 FROM thread_deletions
             WHERE target=? AND scope=? AND thread IN (SELECT value FROM json_each(?)))",
        )
        .bind(target)
        .bind(scope)
        .bind(json!(ids).to_string())
        .fetch_one(&mut *tx)
        .await?;
        if found {
            return Ok(true);
        }
    }
    tx.commit().await?;
    Ok(false)
}

// A separate read-only snapshot has no busy handler. The transaction
// holding central authorization never waits behind a personal writer.
async fn deletion_check(app: &App, groups: &[References<'_>]) -> Api<bool> {
    if groups.iter().all(|(_, _, ids)| ids.is_empty()) {
        return Ok(true);
    }
    let options = app
        .store
        .personal
        .connect_options()
        .as_ref()
        .clone()
        .read_only(true)
        .create_if_missing(false)
        .busy_timeout(std::time::Duration::ZERO);
    // This connection is opened by name on every attempt, outside the pool.
    crate::platform::check_private(options.get_filename(), false)
        .map_err(|_| PERSONAL_UNAVAILABLE)?;
    match deleted_refs(&options, groups).await {
        Ok(true) => Err(Fault(STALE.0, STALE.1, "会话已删除，请刷新。")),
        Ok(false) => Ok(true),
        Err(e) if retryable(&e) => Ok(false),
        Err(e) => Err(personal_error(e)),
    }
}
fn retry_delays() -> impl Iterator<Item = std::time::Duration> {
    [50, 200].into_iter().map(std::time::Duration::from_millis)
}
#[cfg(test)]
#[tokio::test]
async fn personal_busy_only() {
    use sqlx::Connection;
    let dir = tempfile::tempdir().unwrap();
    let opts = sqlx::sqlite::SqliteConnectOptions::new()
        .filename(dir.path().join("personal.db"))
        .create_if_missing(true)
        .busy_timeout(std::time::Duration::ZERO);
    let mut c = SqliteConnection::connect_with(&opts).await.unwrap();
    let mut other = SqliteConnection::connect_with(&opts).await.unwrap();
    sqlx::query("CREATE TABLE items(id INTEGER)")
        .execute(&mut c)
        .await
        .unwrap();
    assert!(!retryable(&sqlx::Error::RowNotFound));
    assert!(!retryable(
        &sqlx::query("SELECT * FROM missing")
            .execute(&mut other)
            .await
            .unwrap_err()
    ));
    let _tx = c.begin_with("BEGIN EXCLUSIVE").await.unwrap();
    assert!(retryable(
        &sqlx::query("SELECT * FROM items")
            .execute(&mut other)
            .await
            .unwrap_err()
    ));
}

// Only newly introduced references require a directory probe. Archived and
// normal catalogs are distinct and neither is permission to resume a thread.
async fn verify_refs(app: &App, user: &User, l: &Live, added: &HashSet<String>) -> Api<()> {
    let mut fresh: Vec<_> = {
        let book = l.book()?;
        added
            .iter()
            .filter(|id| book.attached_root(id).is_none())
            .map(String::as_str)
            .collect()
    };
    if fresh.len() > 500 {
        return Err(CONFLICT);
    }
    fresh.sort_unstable();
    for chunk in fresh.chunks(100) {
        let mut missing: HashSet<&str> = chunk.iter().copied().collect();
        for archive in [false, true] {
            let mut p = catalog::listing(100, None);
            p["includedThreadIds"] = json!(chunk);
            p["useStateDbOnly"] = json!(true);
            p["archived"] = json!(archive);
            let result = l.rpc.call("thread/list", p).await?;
            l.recheck(app, user).await?;
            for row in catalog::page(&result)?.0 {
                if let Some(id) = row["id"].as_str()
                    && row["parentThreadId"].is_null()
                    && row["attachedToThreadId"].is_null()
                    && row["source"].get("subAgent").is_none()
                    && row["ephemeral"] != true
                    && row
                        .get("archived")
                        .is_none_or(|v| v.as_bool() == Some(archive))
                {
                    missing.remove(id);
                }
            }
        }
        if !missing.is_empty() {
            return Err(CONFLICT);
        }
    }
    Ok(())
}
const WRITE_TIMEOUT: std::time::Duration = std::time::Duration::from_secs(20);
const READ_UNAVAILABLE: Fault = Fault(
    StatusCode::SERVICE_UNAVAILABLE,
    "TARGET_READ_UNAVAILABLE",
    "暂时无法读取此环境的 Codex 数据。",
);

struct PendingWrite {
    db: sqlx::Transaction<'static, sqlx::Sqlite>,
    watchers: crate::events::Watchers,
    changes: Vec<std::sync::Arc<Live>>,
    response: Value,
}

// Dropping an in-flight SQLite COMMIT cannot undo it. Only cancel reversible
// work, and never announce changes until the worker confirms the commit.
async fn commit_before(
    requests: &tokio_util::task::TaskTracker,
    deadline: tokio::time::Instant,
    stage: impl Future<Output = Api<PendingWrite>> + Send + 'static,
) -> Api {
    use crate::rpc;
    // The HTTP future may disappear at any await. Keep authorization,
    // the transition to COMMIT, and publication in one tracked task.
    let cancel = tokio_util::sync::CancellationToken::new();
    let _on_disconnect = cancel.clone().drop_guard();
    requests
        .spawn(async move {
            let pending = tokio::select! {
                biased;
                _ = cancel.cancelled() => return Err(READ_UNAVAILABLE),
                result = tokio::time::timeout_at(deadline, stage) => result,
            }
            .map_err(|_| READ_UNAVAILABLE)?
            .map_err(|error| match error {
                rpc::NATIVE | rpc::LOST | rpc::TIMEOUT => READ_UNAVAILABLE,
                _ => error,
            })?;
            if cancel.is_cancelled() || tokio::time::Instant::now() >= deadline {
                return Err(READ_UNAVAILABLE);
            }
            pending.db.commit().await?;
            pending.watchers.preferences_committed(&pending.changes);
            Ok(Json(pending.response))
        })
        .await
        .map_err(|_| INTERNAL)?
}

async fn save_prefs(
    State(app): State<App>,
    user: User,
    Path(target): Path<String>,
    Json(raw): Json<Value>,
) -> Api {
    if !raw["data"].is_object() {
        return Err(BAD);
    }
    let form: Write = serde_json::from_value(raw).map_err(|_| BAD)?;
    if !(1..=128).contains(&form.connection_epoch.chars().count())
        || form.revision < 0
        || form.scope.len() != 64
        || !form
            .scope
            .bytes()
            .all(|b| b.is_ascii_hexdigit() && !b.is_ascii_uppercase())
    {
        return Err(BAD);
    }
    form.data.validate()?;
    let l = live(&app, &user, &target, Some(&form.connection_epoch)).await?;
    let before = l.book()?.removals;
    let deadline = tokio::time::Instant::now() + WRITE_TIMEOUT;
    let _permit = app.reads.preference_slot(&user, &target).await?;
    let requests = app.tasks.requests.clone();
    commit_before(&requests, deadline, async move {
        stage_prefs(&app, &user, l, before, form).await
    })
    .await
}
async fn stage_prefs(
    app: &App,
    user: &User,
    l: std::sync::Arc<Live>,
    before: u64,
    mut form: Write,
) -> Api<PendingWrite> {
    let target = &l.target.id;
    l.recheck(app, user).await?;
    if l.thread_scope.restricted() {
        return Err(CONFLICT);
    }
    if l.scope.as_ref() != Some(&form.scope) {
        return Err(STALE);
    }
    let d = &mut form.data;
    l.private_identity(false).await?;
    l.recheck(app, user).await?;
    let view = preferences(&mut *app.store.db.acquire().await?, user, &l).await?;
    if view["revision"] != form.revision {
        return Err(CONFLICT);
    }
    let old: Prefs = serde_json::from_value(view["data"].clone()).map_err(|_| INTERNAL)?;
    let mut existing = old.refs();
    d.dedup();
    let mut ranks = view["manualRanks"].as_object().cloned().unwrap_or_default();
    existing.extend(ranks.keys().cloned());
    ranks.retain(|id, _| old.pins.contains(id) == d.pins.contains(id));
    let mut refs = d.refs();
    refs.extend(ranks.keys().cloned());
    let added: HashSet<_> = refs.difference(&existing).cloned().collect();
    verify_refs(app, user, &l, &added).await?;
    let mut payload = json!(d);
    if !ranks.is_empty() {
        payload["manualRanks"] = Value::Object(ranks);
    }
    let mut delays = retry_delays();
    loop {
        l.recheck(app, user).await?;
        check_refs(&l, &refs, before)?;
        l.private_identity(true).await?;
        l.recheck(app, user).await?;
        check_refs(&l, &refs, before)?;
        let mut db = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
        let t = targets::lookup(&mut db, user, target).await?;
        if !l.matches(&t)
            || !l.usable()
            || app.draining.is_cancelled()
            || !app
                .hub
                .current(&t)?
                .is_some_and(|v| std::sync::Arc::ptr_eq(&v, &l))
        {
            return Err(STALE);
        }
        t.binding.check(&app.cfg, &user.id)?;
        if preferences(&mut db, user, &l).await?["revision"] != form.revision {
            return Err(CONFLICT);
        }
        if !deletion_check(app, &[(target, &form.scope, &added)]).await? {
            db.rollback().await?;
            tokio::time::sleep(delays.next().ok_or(PERSONAL_UNAVAILABLE)?).await;
            continue;
        }
        check_refs(&l, &refs, before)?;
        let result = store_preferences(&mut db, user, &l, form.revision, payload).await?;
        check_refs(&l, &refs, before)?;
        if app.draining.is_cancelled() || !l.latest_private_scope_matches() {
            return Err(STALE);
        }
        return Ok(PendingWrite {
            db,
            watchers: app.hub.watchers.clone(),
            changes: vec![l],
            response: result,
        });
    }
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
    let access = catalog::history::authorize(
        l,
        thread,
        catalog::history::Purpose::Bookmark,
        query.archived,
    )
    .await?;
    l.recheck(app, user).await?;
    access.check()?;

    import_legacy(app, user).await?;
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
    reads::run(&app, &user, &l, Kind::Preference, async {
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
    let _permit = app.reads.preference_slot(&user, &target).await?;
    l.recheck(&app, &user).await?;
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
        let (message, input) = catalog::search::times(&l, &id, query.archived).await?;
        Ok(Json(json!({
            "targetId":target,"epoch":l.epoch,"threadId":id,
            "lastInputAt":input,"lastMessageAt":message
        })))
    })
    .await
}
pub fn routes() -> Router<App> {
    Router::new()
        .route("/appearance", get(read_ui).put(save_ui))
        .route("/session-order", axum::routing::patch(order::save))
        .route("/prompts", get(read_prompts).put(save_prompts))
        .route(
            "/targets/{target}/preferences",
            get(read_prefs)
                .layer(Extension(SlowReadLog::default()))
                .patch(save_prefs),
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
    fn cancelling_a_slow_preference_get_records_the_unfinished_lookup() {
        use futures_util::FutureExt;
        let log = SlowReadLog::default();
        let started = Instant::now() - Duration::from_secs(2);
        let lookup = async {
            let _timing = PreferenceRead {
                log: &log,
                queued_at: started,
                started,
                account_done: None,
            };
            std::future::pending::<()>().await;
        };
        assert!(lookup.now_or_never().is_none());
        assert!(log.next.lock().unwrap().is_some());
    }

    #[test]
    fn slow_preference_get_includes_queue_and_throttles_from_completion() {
        let log = SlowReadLog::default();
        let queued_at = Instant::now();
        let at = |ms| queued_at + Duration::from_millis(ms);
        let read = PreferenceRead {
            log: &log,
            queued_at,
            started: at(250),
            account_done: Some(at(1750)),
        };
        assert!(read.sample(at(1999)).is_none());
        assert_eq!(
            read.sample(at(2000)).as_deref(),
            Some("Slow preference GET queue_ms=250 account_ms=1500 total_ms=2000")
        );
        let peer = log.clone();
        let cancelled = PreferenceRead {
            log: &peer,
            queued_at: at(29500),
            started: at(29750),
            account_done: None,
        };
        assert!(cancelled.sample(at(31999)).is_none());
        assert_eq!(
            cancelled.sample(at(32000)).as_deref(),
            Some("Slow preference GET queue_ms=250 account_ms=2250 total_ms=2500")
        );
    }

    #[test]
    fn legacy_width_status_and_mutes() {
        let old = json!({"target":"fixture","threadId":"thread"});
        let mut row = json!({"revision":4,"settings":{"theme":"light","chatMargin":12,"statusFields":["model","quota"],"renderAllMessages":false,"autoInteractionPopup":true,"terminalPasteEnter":true,"confirmSystemPaste":true,"popupExceptions":[old]}});
        let v = stored_appearance(&row.to_string()).unwrap();
        assert_eq!(v["settings"]["mutedSessions"], json!([old]));
        assert_eq!(v["settings"]["popupExceptions"], json!([]));
        assert_eq!(v["settings"]["chatWidth"], 90);
        assert_eq!(
            v["settings"]["statusFields"],
            json!([
                "model",
                "effort",
                "quota",
                "permission",
                "resetTime",
                "resetCountdown"
            ])
        );
        row["settings"]["mutedSessions"] = json!([]);
        assert_eq!(
            stored_appearance(&row.to_string()).unwrap()["settings"]["mutedSessions"],
            json!([])
        );
        row["settings"]["theme"] = json!("malformed");
        assert_eq!(stored_appearance(&row.to_string()), Err(INTERNAL));
    }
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
