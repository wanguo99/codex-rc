//! Administrator-scoped update control state.
//!
//! A portable server may check release metadata. A managed server enqueues
//! one durable request and can signal its fixed user unit. Only the separate
//! installed worker can verify an archive and switch an executable.
mod discovery;
#[cfg(all(target_os = "linux", target_arch = "x86_64"))]
mod download;
pub(crate) mod journal;
pub(crate) mod managed;
pub(crate) mod notices;
#[cfg(all(target_os = "linux", target_arch = "x86_64"))]
mod release;
pub(crate) mod worker;
use crate::{
    auth::User,
    web::{Api, App, DENIED, INTERNAL, INVALID_BODY},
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
    path::Path,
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

// Discovery and downloads use the first system bundle with usable roots.
// Each transport rejects an empty store with its own error type.
fn system_roots() -> rustls::RootCertStore {
    use rustls::{
        RootCertStore,
        pki_types::{CertificateDer, pem::PemObject},
    };

    let mut roots = RootCertStore::empty();
    for path in [
        "/etc/ssl/certs/ca-certificates.crt",
        "/etc/pki/tls/certs/ca-bundle.crt",
        "/etc/ssl/cert.pem",
        "/etc/ssl/ca-bundle.pem",
    ] {
        if let Ok(pem) = fs::read(path) {
            roots.add_parsable_certificates(CertificateDer::pem_slice_iter(&pem).flatten());
            if !roots.is_empty() {
                break;
            }
        }
    }
    roots
}

#[derive(Clone, Deserialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
struct Preferences {
    period: Period,
    strategy: Strategy,
    channel: Channel,
    #[serde(deserialize_with = "Option::deserialize")]
    revision: Option<Uuid>,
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

#[derive(Clone, Copy, Deserialize, Serialize, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
enum Action {
    Check,
    Install,
    Configure,
}
#[derive(Clone, Copy, Deserialize, Serialize, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
enum Period {
    Daily,
    Weekly,
    Monthly,
    Off,
}
#[derive(Clone, Copy, Deserialize, Serialize, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
enum Strategy {
    Notify,
    Ignore,
    Auto,
}
#[derive(Clone, Copy, Deserialize, Serialize, PartialEq, Eq)]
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
    INVALID_BODY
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
    let bytes = serde_json::to_vec(value).map_err(|_| INTERNAL)?;
    crate::platform::replace_private(&dir.join(name), &bytes).map_err(|_| INTERNAL)
}

fn lock(dir: &Path) -> Api<crate::platform::InstanceLock> {
    crate::platform::named_lock(dir, LOCK)
        .map_err(|_| conflict("已有更新任务正在处理，请稍后再试。"))
}

fn number() -> f64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_secs_f64()
}

fn commit_id(text: &str) -> bool {
    text.len() == 40
        && text
            .bytes()
            .all(|c| c.is_ascii_hexdigit() && !c.is_ascii_uppercase())
}

fn status(dir: &Path) -> Api<Value> {
    let policy = read_named(dir, POLICY)?.unwrap_or_else(|| json!({}));
    let cache = read_named(dir, CACHE)?.unwrap_or_else(|| json!({}));
    let job = read_named(dir, JOB)?.unwrap_or_else(|| json!({}));
    view(dir, &policy, cache, job)
}

fn view(dir: &Path, policy: &Value, mut cache: Value, mut job: Value) -> Api<Value> {
    let managed = policy["managed"] == true;
    let channel = channel(policy);
    let publisher = managed::local_binding(dir, policy);
    let local_commit = cache["localCommit"]
        .as_str()
        .filter(|v| commit_id(v))
        .map(str::to_owned);
    let local = cache["source"] == "local";
    if cache.get("channel").is_some_and(|c| c != channel)
        || cache
            .get("source")
            .is_some_and(|s| s != "local" && s != "github")
        || local
            && (publisher.is_none()
                || local_commit.is_none()
                || cache["localPublisher"] != policy["localPublisher"]
                || cache["publisherBinding"] != policy["publisherBinding"])
    {
        cache = json!({});
    }
    if job.get("channel").is_some_and(|c| c != channel) {
        job = json!({});
    }
    let state = job["state"].as_str().unwrap_or("idle");
    if !ACTIVE.contains(&state)
        && !matches!(
            state,
            "idle" | "completed" | "failed" | "rolledBack" | "interrupted"
        )
    {
        return Err(INTERNAL);
    }
    let phase = match (job["action"].as_str(), state) {
        (Some("install"), "switching") => Some(if job["restarting"] == true {
            "restarting"
        } else {
            "installing"
        }),
        (Some("install"), "queued" | "downloading" | "verifying") => Some(state),
        _ => None,
    };
    let progress = |key: &str| {
        if phase == Some("downloading") {
            job[key].as_u64()
        } else {
            None
        }
    };
    let period = policy["period"].as_str().unwrap_or("daily");
    let strategy = policy["strategy"].as_str().unwrap_or("notify");
    if !matches!(period, "daily" | "weekly" | "monthly" | "off")
        || !matches!(strategy, "notify" | "ignore" | "auto")
        || !matches!(channel, "stable" | "preview")
    {
        return Err(INTERNAL);
    }
    let github = cache["source"] != "local";
    let latest = cache["latest"].as_str();
    let installable = managed
        && cache["installable"] == true
        && if github {
            latest.is_some_and(|v| !v.is_empty())
        } else {
            local_commit.is_some()
        };
    Ok(json!({
        "source": if github {"github"} else {"local"},
        "localAvailable": publisher.is_some(), "localCommit": if github {None} else {local_commit},
        "period":period,"strategy":strategy,"revision":policy["revision"].as_str(),
        "managed": managed, "configurable": (managed && policy["policyVersion"] == 2) || portable(policy),
        "latest": latest, "currentCommit":cache["currentCommit"].as_str(), "channel": channel,
        "checkedAt": cache["checkedAt"].as_f64(), "installable": installable,
        "state":state,"installPhase":phase,"downloadedBytes":progress("downloadedBytes"),
        "totalBytes":progress("totalBytes"),"operationId":job["id"].as_str(),
        "error":job["error"].as_str().filter(|s|!s.is_empty()).or_else(||cache["error"].as_str())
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
    let policy = notices::policy(dir).map_err(|_| DENIED)?.ok_or(DENIED)?;
    if policy
        .get("channel")
        .is_some_and(|v| v != "stable" && v != "preview")
    {
        return Err(DENIED);
    }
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

fn current_view(app: &App, policy: &Value) -> Api<Value> {
    if portable(policy) {
        app.notices.view(policy)
    } else {
        status(&app.cfg.dir)
    }
}

async fn read(State(app): State<App>, user: User) -> Api {
    admin(&user)?;
    user.recheck(&app).await?;
    let policy = enabled(&app.cfg.dir, &user)?;
    let view = current_view(&app, &policy)?;
    user.recheck(&app).await?;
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
    let current = current_view(&app, &policy)?;
    let mut pending = false;
    match request.action {
        Action::Configure => {
            let Some(settings) = request.settings else {
                return Err(invalid());
            };
            if request.target.is_some() {
                return Err(invalid());
            }
            if !current["configurable"].as_bool().unwrap_or(false)
                || settings.strategy == Strategy::Auto
                    && (!managed || !settings.confirm_automatic || settings.period == Period::Off)
            {
                return Err(conflict("此安装不支持所选策略，或缺少自动升级确认。"));
            }
            let operation = request.operation_id.to_string();
            let old = current["revision"].as_str();
            if old == Some(&operation) {
                if policy["owner"] != user.id
                    || current["period"] != settings.period.text()
                    || current["strategy"] != settings.strategy.text()
                    || current["channel"] != settings.channel.text()
                {
                    return Err(conflict("操作编号已被其他设置使用。"));
                }
            } else {
                let prior = settings.revision.map(|id| id.to_string());
                let job = if managed {
                    read_named(&app.cfg.dir, JOB)?.unwrap_or(Value::Null)
                } else {
                    Value::Null
                };
                if prior.as_deref() != old || active(&job) || job["id"] == operation {
                    return Err(conflict("更新设置已变更或有任务正在处理，请重新读取。"));
                }
                policy["period"] = json!(settings.period.text());
                policy["strategy"] = json!(settings.strategy.text());
                policy["channel"] = json!(settings.channel.text());
                policy["revision"] = json!(operation);
                policy["owner"] = json!(user.id);
                let name = if managed || read_named(&app.cfg.dir, POLICY)?.is_some() {
                    POLICY
                } else {
                    notices::PREFERENCES
                };
                atomic_write(&app.cfg.dir, name, &policy)?;
                if !managed {
                    app.notices.changed(&policy)?;
                }
            }
        }
        Action::Check | Action::Install => {
            if request.settings.is_some() {
                return Err(invalid());
            }
            if !managed && (request.action != Action::Check || request.target.is_some()) {
                return Err(DENIED);
            }
            pending = !managed || enqueue(&app.cfg.dir, &user.update_actor(), &policy, &request)?;
        }
    }
    let mut response = current_view(&app, &policy)?;
    tx.commit().await?;
    drop(_guard);
    #[cfg(target_os = "linux")]
    if pending && managed && policy["timerEnabled"] == true && policy["policyVersion"] == 2 {
        let dir = app.cfg.dir.clone();
        app.tasks.requests.spawn(async move {
            let _ = tokio::task::spawn_blocking(move || managed::wake(&dir)).await;
        });
    }
    if pending && !managed {
        notices::Notices::manual(app.clone(), policy.clone(), request.operation_id).await?;
        user.recheck(&app).await?;
        response = current_view(&app, &enabled(&app.cfg.dir, &user)?)?;
    }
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

fn offer(saved: &Value) -> Value {
    json!({"manifestHash":saved["manifestHash"],"currentCommit":saved["currentCommit"],
        "publisherBinding":saved["publisherBinding"],"latest":saved["latest"],"localCommit":saved["localCommit"]})
}

fn enqueue(dir: &Path, actor: &Value, policy: &Value, request: &Request) -> Api<bool> {
    let existing = read_named(dir, JOB)?.unwrap_or_else(|| json!({}));
    let operation = request.operation_id.to_string();
    let install = request.action == Action::Install;
    let channel = channel(policy);
    let target = json!(request.target);
    if existing["id"] == operation {
        if existing["action"] == json!(request.action)
            && existing["target"] == target
            && existing["identity"]["user_id"] == actor["user_id"]
            && existing["channel"] == channel
        {
            return Ok(false);
        }
        return Err(conflict("操作编号已被其他更新任务使用。"));
    }
    let submitted = number();
    if active(&existing)
        || policy["revision"] == operation
        || (install
            && existing["action"] == "install"
            && submitted - existing["submitted"].as_f64().unwrap_or(0.0) < 15.0)
    {
        return Err(conflict("已有更新任务正在处理，请稍后再试。"));
    }
    // Bind the queued manifest to the exact cache snapshot used to validate
    // the displayed target. Another offer can have the same version number.
    let saved = read_named(dir, CACHE)?.unwrap_or_else(|| json!({}));
    let current = view(dir, policy, saved.clone(), existing)?;
    let expected = if current["source"] == "local" {
        &current["localCommit"]
    } else {
        &current["latest"]
    };
    if (install
        && (target.as_str().is_none_or(str::is_empty)
            || current["installable"] != true
            || expected != &target))
        || (!install && request.target.is_some())
    {
        return Err(conflict("候选版本已变化，请重新检查。"));
    }
    let offer = if install { offer(&saved) } else { Value::Null };
    atomic_write(
        dir,
        JOB,
        &json!({
            "id":operation, "action":request.action, "target":target,"channel":channel,
            "identity":actor,"submitted":submitted,"state":"queued","source":current["source"],"offer":offer,
            "revision":policy["revision"],"enrollment":policy["enrollment"]
        }),
    )?;
    Ok(true)
}

pub fn routes() -> Router<App> {
    Router::new().route("/admin/updates", get(read).post(submit))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn private() -> (tempfile::TempDir, std::path::PathBuf) {
        crate::platform::test_directory().unwrap()
    }

    #[test]
    fn process_lock_is_reusable_and_cannot_be_bypassed_by_a_second_writer() {
        let (_root, dir) = private();
        let lease = lock(&dir).unwrap();
        assert!(matches!(lock(&dir),Err(e) if e.0==StatusCode::CONFLICT));
        drop(lease);
        assert!(dir.join(LOCK).is_file());
        lock(&dir).unwrap();
    }

    #[test]
    fn status_defaults_are_not_a_fake_success() {
        let (_root, dir) = private();
        let value = status(&dir).unwrap();
        assert_eq!(value["state"], "idle");
        assert_eq!(value["managed"], false);
        assert_eq!(value["installable"], false);
        assert!(value["operationId"].is_null());
    }

    #[test]
    fn queue_is_durable_and_same_operation_is_idempotent() {
        let (_root, dir) = private();
        let operation = Uuid::new_v4();
        let request = Request {
            operation_id: operation,
            action: Action::Check,
            settings: None,
            target: None,
        };
        enqueue(
            &dir,
            &json!({"user_id":"admin-id"}),
            &json!({"channel":"stable"}),
            &request,
        )
        .unwrap();
        enqueue(
            &dir,
            &json!({"user_id":"admin-id"}),
            &json!({"channel":"stable"}),
            &request,
        )
        .unwrap();
        let value = status(&dir).unwrap();
        assert_eq!(value["state"], "queued");
        assert_eq!(value["operationId"], operation.to_string());
        assert_eq!(value["error"], Value::Null);
    }

    #[test]
    fn repeated_install_keeps_the_first_offer_even_when_its_version_is_reused() {
        let (_root, dir) = private();
        let actor = json!({"user_id":"owner"});
        let policy = json!({"managed":true,"channel":"stable"});
        let mut saved = json!({
            "channel":"stable", "source":"github", "installable":true,
            "latest":"1.2.3", "manifestHash":"a".repeat(64), "currentCommit":"0".repeat(40)
        });
        atomic_write(&dir, CACHE, &saved).unwrap();
        let mut request = Request {
            operation_id: Uuid::new_v4(),
            action: Action::Install,
            settings: None,
            target: Some("1.2.2".to_owned()),
        };
        assert!(
            matches!(enqueue(&dir, &actor, &policy, &request), Err(e) if e.0==StatusCode::CONFLICT)
        );
        assert!(!dir.join(JOB).exists());
        request.target = Some("1.2.3".to_owned());
        assert!(enqueue(&dir, &actor, &policy, &request).unwrap());
        let first = read_named(&dir, JOB).unwrap().unwrap();
        assert_eq!(first["target"], saved["latest"]);
        assert_eq!(first["offer"], offer(&saved));
        saved["manifestHash"] = json!("b".repeat(64));
        atomic_write(&dir, CACHE, &saved).unwrap();
        assert!(!enqueue(&dir, &actor, &policy, &request).unwrap());
        assert_eq!(read_named(&dir, JOB).unwrap().unwrap(), first);
        assert_ne!(first["offer"], offer(&saved));
    }

    #[test]
    fn cache_from_another_channel_is_not_published() {
        let (_root, dir) = private();
        atomic_write(
            &dir,
            POLICY,
            &json!({"managed":true,"channel":"stable","period":"daily","strategy":"notify"}),
        )
        .unwrap();
        atomic_write(
            &dir,
            CACHE,
            &json!({"channel":"preview","latest":"9.9.9","installable":true}),
        )
        .unwrap();
        let value = status(&dir).unwrap();
        assert!(value["latest"].is_null());
        assert_eq!(value["installable"], false);
    }

    #[test]
    fn operation_id_cannot_be_replayed_by_another_actor() {
        let (_root, dir) = private();
        let operation = Uuid::new_v4();
        let request = Request {
            operation_id: operation,
            action: Action::Check,
            settings: None,
            target: None,
        };
        enqueue(
            &dir,
            &json!({"user_id":"first-admin"}),
            &json!({"channel":"stable"}),
            &request,
        )
        .unwrap();
        assert_eq!(
            enqueue(
                &dir,
                &json!({"user_id":"second-admin"}),
                &json!({"channel":"stable"}),
                &request
            ),
            Err(conflict("操作编号已被其他更新任务使用。"))
        );
    }

    #[test]
    fn queued_job_from_another_channel_is_not_published_or_replayed() {
        let (_root, dir) = private();
        atomic_write(
            &dir,
            POLICY,
            &json!({"managed":true,"channel":"stable","period":"daily","strategy":"notify"}),
        )
        .unwrap();
        atomic_write(
            &dir,
            JOB,
            &json!({"id":Uuid::new_v4().to_string(),"action":"check","channel":"preview","state":"queued"}),
        )
        .unwrap();
        let value = status(&dir).unwrap();
        assert_eq!(value["state"], "idle");
        assert!(value["operationId"].is_null());
    }
}
