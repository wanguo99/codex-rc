//! Administrator-scoped update control state.
//!
//! The Web process owns only a private mailbox.  A separate, explicitly
//! installed updater may consume the queue; this module never starts a
//! process, contacts GitHub, SSH, or Codex, and never reports an install as
//! completed merely because it was accepted.
use crate::{
    auth::User,
    web::{Api, App, BAD, DENIED, INTERNAL, INVALID_BODY},
};
use axum::{
    Json, Router,
    extract::{State, rejection::JsonRejection},
    http::StatusCode,
    routing::get,
};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::{
    fs,
    path::{Path, PathBuf},
    time::{SystemTime, UNIX_EPOCH},
};
use uuid::Uuid;

const POLICY: &str = "update-policy.json";
const CACHE: &str = "update-cache.json";
const JOB: &str = "update-job.json";
const LOCK: &str = "update.lock";
const ACTIVE: [&str; 5] = [
    "queued",
    "checking",
    "downloading",
    "verifying",
    "switching",
];

#[derive(Clone, Deserialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
struct Preferences {
    period: Period,
    strategy: Strategy,
    channel: Channel,
    revision: Option<String>,
    #[serde(default)]
    confirm_automatic: bool,
}

#[derive(Clone, Deserialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
struct Request {
    operation_id: Uuid,
    action: Action,
    #[serde(default)]
    settings: Option<Preferences>,
    #[serde(default)]
    target: Option<String>,
}

#[derive(Clone, Copy, Deserialize, Serialize)]
#[serde(rename_all = "lowercase")]
enum Action {
    Check,
    Install,
    Configure,
}
#[derive(Clone, Copy, Deserialize, Serialize)]
#[serde(rename_all = "lowercase")]
enum Period {
    Daily,
    Weekly,
    Monthly,
    Off,
}
#[derive(Clone, Copy, Deserialize, Serialize)]
#[serde(rename_all = "lowercase")]
enum Strategy {
    Notify,
    Ignore,
    Auto,
}
#[derive(Clone, Copy, Deserialize, Serialize)]
#[serde(rename_all = "lowercase")]
enum Channel {
    Stable,
    Preview,
}

impl Period {
    fn text(self) -> &'static str {
        match self {
            Self::Daily => "daily",
            Self::Weekly => "weekly",
            Self::Monthly => "monthly",
            Self::Off => "off",
        }
    }
}
impl Strategy {
    fn text(self) -> &'static str {
        match self {
            Self::Notify => "notify",
            Self::Ignore => "ignore",
            Self::Auto => "auto",
        }
    }
}
impl Channel {
    fn text(self) -> &'static str {
        match self {
            Self::Stable => "stable",
            Self::Preview => "preview",
        }
    }
}

fn invalid() -> crate::web::Fault {
    BAD
}
fn conflict(message: &'static str) -> crate::web::Fault {
    crate::web::Fault(StatusCode::CONFLICT, "HTTP_409", message)
}

fn private_file(path: &Path) -> Api<Option<Value>> {
    let metadata = match fs::symlink_metadata(path) {
        Ok(value) => value,
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => return Ok(None),
        Err(_) => return Err(INTERNAL),
    };
    if !metadata.is_file() || metadata.file_type().is_symlink() {
        return Err(INTERNAL);
    }
    let data = crate::platform::read(path).map_err(|_| INTERNAL)?;
    serde_json::from_slice(&data)
        .map(Some)
        .map_err(|_| INTERNAL)
}

fn read_named(dir: &Path, name: &str) -> Api<Option<Value>> {
    private_file(&dir.join(name))
}

fn atomic_write(dir: &Path, name: &str, value: &Value) -> Api<()> {
    let tmp = dir.join(format!(".{name}.{}.tmp", Uuid::new_v4()));
    let bytes = serde_json::to_vec(value).map_err(|_| INTERNAL)?;
    let result = (|| {
        fs::write(&tmp, bytes).map_err(|_| INTERNAL)?;
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            fs::set_permissions(&tmp, fs::Permissions::from_mode(0o600)).map_err(|_| INTERNAL)?;
        }
        fs::rename(&tmp, dir.join(name)).map_err(|_| INTERNAL)
    })();
    if result.is_err() {
        let _ = fs::remove_file(tmp);
    }
    result
}

struct MailboxLock(PathBuf);
impl Drop for MailboxLock {
    fn drop(&mut self) {
        let _ = fs::remove_file(&self.0);
    }
}
fn lock(dir: &Path) -> Api<MailboxLock> {
    let path = dir.join(LOCK);
    match fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&path)
    {
        Ok(file) => {
            drop(file);
            Ok(MailboxLock(path))
        }
        Err(error) if error.kind() == std::io::ErrorKind::AlreadyExists => {
            Err(conflict("已有更新任务正在处理，请稍后再试。"))
        }
        Err(_) => Err(INTERNAL),
    }
}

fn number() -> f64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_secs_f64()
}

fn status(dir: &Path) -> Api<Value> {
    let policy = read_named(dir, POLICY)?.unwrap_or_else(|| json!({}));
    let mut cache = read_named(dir, CACHE)?.unwrap_or_else(|| json!({}));
    let mut job = read_named(dir, JOB)?.unwrap_or_else(|| json!({}));
    let managed = policy
        .get("managed")
        .and_then(Value::as_bool)
        .unwrap_or(false);
    let channel = policy
        .get("channel")
        .and_then(Value::as_str)
        .unwrap_or("stable");
    if cache.get("channel").and_then(Value::as_str) != Some(channel) {
        cache = json!({});
    }
    if job.get("channel").and_then(Value::as_str) != Some(channel) {
        job = json!({});
    }
    let state = job.get("state").and_then(Value::as_str).unwrap_or("idle");
    let install_phase = match (job.get("action").and_then(Value::as_str), state) {
        (Some("install"), "switching") => Some(
            if job
                .get("restarting")
                .and_then(Value::as_bool)
                .unwrap_or(false)
            {
                "restarting"
            } else {
                "installing"
            },
        ),
        (Some("install"), value) if ["queued", "downloading", "verifying"].contains(&value) => {
            Some(value)
        }
        _ => None,
    };
    Ok(json!({
        "source": cache.get("source").and_then(Value::as_str).unwrap_or("github"),
        "localAvailable": false, "localCommit": null,
        "period": policy.get("period").and_then(Value::as_str).unwrap_or("off"),
        "strategy": policy.get("strategy").and_then(Value::as_str).unwrap_or("ignore"),
        "revision": policy.get("revision").and_then(Value::as_str),
        "managed": managed, "configurable": managed || portable(&policy), "latest": cache.get("latest").and_then(Value::as_str),
        "currentCommit": cache.get("currentCommit").and_then(Value::as_str), "channel": channel,
        "checkedAt": cache.get("checkedAt"), "installable": managed && cache.get("installable").and_then(Value::as_bool).unwrap_or(false),
        "state": state, "installPhase": install_phase, "downloadedBytes": cache.get("downloadedBytes"),
        "totalBytes": cache.get("totalBytes"), "operationId": job.get("id"),
        "error": job.get("error").or_else(|| cache.get("error"))
    }))
}

fn admin(user: &User) -> Api<()> {
    user.admin.then_some(()).ok_or(DENIED)
}

fn portable(policy: &Value) -> bool {
    policy.get("managed") == Some(&Value::Bool(false))
        && policy.get("portable") == Some(&Value::Bool(true))
}

fn enabled(dir: &Path, user: &User) -> Api<Value> {
    admin(user)?;
    let policy = read_named(dir, POLICY).map_err(|_| DENIED)?.ok_or(DENIED)?;
    let allowed = portable(&policy)
        || (policy.get("managed") == Some(&Value::Bool(true))
            && policy.get("portable").is_none_or(|v| v == false)
            && policy
                .get("admins")
                .and_then(Value::as_array)
                .is_some_and(|admins| {
                    admins.iter().all(Value::is_string)
                        && admins.iter().any(|id| id.as_str() == Some(&user.id))
                }));
    allowed.then_some(policy).ok_or(DENIED)
}

pub(crate) fn can_manage(dir: &Path, user: &User) -> bool {
    enabled(dir, user).is_ok()
}

async fn read(State(app): State<App>, user: User) -> Api {
    admin(&user)?;
    user.recheck(&app).await?;
    let policy = enabled(&app.cfg.dir, &user)?;
    let view = status(&app.cfg.dir)?;
    if enabled(&app.cfg.dir, &user)? != policy {
        return Err(DENIED);
    }
    Ok(Json(view))
}

async fn submit(
    State(app): State<App>,
    user: User,
    input: Result<Json<Request>, JsonRejection>,
) -> Api<(StatusCode, Json<Value>)> {
    admin(&user)?;
    user.recheck(&app).await?;
    enabled(&app.cfg.dir, &user)?;
    let Json(request) = input.map_err(|_| INVALID_BODY)?;
    if request
        .target
        .as_ref()
        .is_some_and(|value| value.len() > 48)
    {
        return Err(invalid());
    }
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    user.validate(&mut tx, false).await?;
    let _guard = lock(&app.cfg.dir)?;
    let mut policy = enabled(&app.cfg.dir, &user)?;
    let managed = !portable(&policy);
    let current = status(&app.cfg.dir)?;
    match request.action {
        Action::Configure => {
            let Some(settings) = request.settings else {
                return Err(invalid());
            };
            if request.target.is_some()
                || matches!(settings.strategy, Strategy::Auto)
                    && (!managed
                        || !settings.confirm_automatic
                        || matches!(settings.period, Period::Off))
            {
                return Err(conflict("此安装不支持所选策略，或缺少自动升级确认。"));
            }
            if active(&current) {
                return Err(conflict("已有更新任务正在处理，请稍后再试。"));
            }
            let old = current.get("revision").and_then(Value::as_str);
            if settings.revision.as_deref() != old && settings.revision.is_some() {
                return Err(conflict("更新设置已变更，请重新读取。"));
            }
            policy["period"] = json!(settings.period.text());
            policy["strategy"] = json!(settings.strategy.text());
            policy["channel"] = json!(settings.channel.text());
            policy["revision"] = json!(request.operation_id.to_string());
            policy["owner"] = json!(user.id);
            atomic_write(&app.cfg.dir, POLICY, &policy)?;
        }
        Action::Check => {
            if request.settings.is_some() || request.target.is_some() {
                return Err(invalid());
            }
            enqueue(&app.cfg.dir, &user.id, channel(&current), &request, false)?;
        }
        Action::Install => {
            if !managed {
                return Err(DENIED);
            }
            if request.settings.is_some() || request.target.is_none() {
                return Err(invalid());
            }
            let expected = current.get("latest").and_then(Value::as_str);
            if !current
                .get("installable")
                .and_then(Value::as_bool)
                .unwrap_or(false)
                || expected != request.target.as_deref()
            {
                return Err(conflict("候选版本已变化，请重新检查。"));
            }
            enqueue(&app.cfg.dir, &user.id, channel(&current), &request, true)?;
        }
    }
    let response = status(&app.cfg.dir)?;
    tx.commit().await?;
    Ok((StatusCode::ACCEPTED, Json(response)))
}

fn channel(status: &Value) -> &str {
    status
        .get("channel")
        .and_then(Value::as_str)
        .unwrap_or("stable")
}

fn active(state: &Value) -> bool {
    state
        .get("state")
        .and_then(Value::as_str)
        .is_some_and(|value| ACTIVE.contains(&value))
}

fn enqueue(dir: &Path, user_id: &str, channel: &str, request: &Request, install: bool) -> Api<()> {
    let existing = read_named(dir, JOB)?.unwrap_or_else(|| json!({}));
    if existing.get("id").and_then(Value::as_str) == Some(&request.operation_id.to_string()) {
        let same_action = existing.get("action").and_then(Value::as_str)
            == Some(if install { "install" } else { "check" });
        let same_target =
            existing.get("target").and_then(Value::as_str) == request.target.as_deref();
        let same_actor = existing
            .pointer("/identity/user_id")
            .and_then(Value::as_str)
            == Some(user_id);
        let same_channel = existing.get("channel").and_then(Value::as_str) == Some(channel);
        if same_action && same_target && same_actor && same_channel {
            return Ok(());
        }
        return Err(conflict("操作编号已被其他更新任务使用。"));
    }
    if existing
        .get("state")
        .and_then(Value::as_str)
        .is_some_and(|value| ACTIVE.contains(&value))
    {
        return Err(conflict("已有更新任务正在处理，请稍后再试。"));
    }
    atomic_write(
        dir,
        JOB,
        &json!({"id":request.operation_id.to_string(),"action":if install { "install" } else { "check" },"target":request.target,"channel":channel,"identity":{"user_id":user_id},"submitted":number(),"state":"queued"}),
    )
}

pub fn routes() -> Router<App> {
    Router::new().route("/admin/updates", get(read).post(submit))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn status_defaults_are_not_a_fake_success() {
        let dir = tempfile::tempdir().unwrap();
        let value = status(dir.path()).unwrap();
        assert_eq!(value["state"], "idle");
        assert_eq!(value["managed"], false);
        assert_eq!(value["installable"], false);
        assert!(value["operationId"].is_null());
    }

    #[test]
    fn queue_is_durable_and_same_operation_is_idempotent() {
        let dir = tempfile::tempdir().unwrap();
        let operation = Uuid::new_v4();
        let request = Request {
            operation_id: operation,
            action: Action::Check,
            settings: None,
            target: None,
        };
        enqueue(dir.path(), "admin-id", "stable", &request, false).unwrap();
        enqueue(dir.path(), "admin-id", "stable", &request, false).unwrap();
        let value = status(dir.path()).unwrap();
        assert_eq!(value["state"], "queued");
        assert_eq!(value["operationId"], operation.to_string());
        assert_eq!(value["error"], Value::Null);
    }

    #[test]
    fn cache_from_another_channel_is_not_published() {
        let dir = tempfile::tempdir().unwrap();
        atomic_write(
            dir.path(),
            POLICY,
            &json!({"managed":true,"channel":"stable","period":"daily","strategy":"notify"}),
        )
        .unwrap();
        atomic_write(
            dir.path(),
            CACHE,
            &json!({"channel":"preview","latest":"9.9.9","installable":true}),
        )
        .unwrap();
        let value = status(dir.path()).unwrap();
        assert!(value["latest"].is_null());
        assert_eq!(value["installable"], false);
    }

    #[test]
    fn operation_id_cannot_be_replayed_by_another_actor() {
        let dir = tempfile::tempdir().unwrap();
        let operation = Uuid::new_v4();
        let request = Request {
            operation_id: operation,
            action: Action::Check,
            settings: None,
            target: None,
        };
        enqueue(dir.path(), "first-admin", "stable", &request, false).unwrap();
        assert_eq!(
            enqueue(dir.path(), "second-admin", "stable", &request, false),
            Err(conflict("操作编号已被其他更新任务使用。"))
        );
    }

    #[test]
    fn queued_job_from_another_channel_is_not_published_or_replayed() {
        let dir = tempfile::tempdir().unwrap();
        atomic_write(
            dir.path(),
            POLICY,
            &json!({"managed":true,"channel":"stable","period":"daily","strategy":"notify"}),
        )
        .unwrap();
        atomic_write(
            dir.path(),
            JOB,
            &json!({"id":Uuid::new_v4().to_string(),"action":"check","channel":"preview","state":"queued"}),
        )
        .unwrap();
        let value = status(dir.path()).unwrap();
        assert_eq!(value["state"], "idle");
        assert!(value["operationId"].is_null());
    }
}
