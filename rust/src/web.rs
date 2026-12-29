use axum::{
    Json, Router,
    extract::{DefaultBodyLimit, Request, State},
    http::{HeaderMap, HeaderValue, Method, StatusCode, header},
    middleware::{self, Next},
    response::{IntoResponse, Response},
    routing::get,
};
use serde_json::{Value, json};
use std::{
    collections::{HashMap, VecDeque},
    ops::Deref,
    sync::{Arc, Mutex},
    time::{Duration, Instant},
};
use tokio::sync::Semaphore;
use tokio_util::{sync::CancellationToken, task::TaskTracker};

use crate::{auth, config::Config, store::Store};
mod assets;
pub(crate) use assets::{built as frontend_built, export_assets, package_info, probe_service};

pub type Api<T = Json<Value>> = Result<T, Fault>;

/// Only static, intentionally public messages cross this boundary.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Fault(pub StatusCode, pub &'static str, pub &'static str);
pub const INVALID_BODY: Fault = Fault(
    StatusCode::UNPROCESSABLE_ENTITY,
    "INVALID_REQUEST",
    "请求格式不正确。",
);
pub const BAD: Fault = Fault(
    StatusCode::UNPROCESSABLE_ENTITY,
    "INVALID_REQUEST",
    "请求参数无效。",
);
pub const AUTH: Fault = Fault(StatusCode::UNAUTHORIZED, "SESSION_REQUIRED", "请重新登录。");
pub const DENIED: Fault = Fault(StatusCode::FORBIDDEN, "FORBIDDEN", "当前身份没有该权限。");
pub const MISSING: Fault = Fault(
    StatusCode::NOT_FOUND,
    "HTTP_404",
    "运行环境或登记记录不可用。",
);
pub const STALE: Fault = Fault(
    StatusCode::CONFLICT,
    "STALE_SCOPE",
    "连接或授权已变化，请刷新。",
);
pub const BUSY: Fault = Fault(
    StatusCode::TOO_MANY_REQUESTS,
    "TOO_MANY_REQUESTS",
    "请求过多，请稍后重试。",
);
pub const INTERNAL: Fault = Fault(
    StatusCode::SERVICE_UNAVAILABLE,
    "SERVICE_UNAVAILABLE",
    "服务暂不可用。",
);
impl IntoResponse for Fault {
    fn into_response(self) -> Response {
        // The compatibility stubs explicitly decline unsupported operations.
        // An ordinary read or receipt review has no native dispatch phase.
        let phase = (self == crate::stubs::UNAVAILABLE || self.1 == "BATCH_ID_REQUIRED")
            .then_some(WritePhase::Refused);
        self.render(phase)
    }
}

pub(crate) enum WritePhase {
    Refused,
    Unverified,
}

impl Fault {
    pub(crate) fn render(self, phase: Option<WritePhase>) -> Response {
        let id = uuid::Uuid::new_v4();
        let mut payload = json!({"detail":self.2,"code":self.1,"requestId":id});
        let ordinary =
            self.1.starts_with("HTTP_") || self.1 == "AUTH_REQUIRED" || self == INVALID_BODY;
        if let Some(phase) = phase {
            let (stage, action) = match phase {
                WritePhase::Refused if self.1 != "OPERATION_ID_CONFLICT" => {
                    ("before_dispatch", "correct")
                }
                _ => ("unverified", "reconcile"),
            };
            payload["phase"] = json!(stage);
            payload["nextAction"] = json!(action);
        }
        let mut response = (self.0, Json(payload)).into_response();
        response
            .extensions_mut()
            .insert(crate::reads::RequestId(id));
        if self.1 == crate::stubs::UNAVAILABLE.1 {
            response
                .headers_mut()
                .insert(crate::stubs::HEADER, HeaderValue::from_static("true"));
        }
        if self.0 == StatusCode::TOO_MANY_REQUESTS && !ordinary && self.1 != "WRITE_BUSY" {
            response
                .headers_mut()
                .insert(header::RETRY_AFTER, HeaderValue::from_static("5"));
        }
        response
    }
}

impl From<sqlx::Error> for Fault {
    fn from(err: sqlx::Error) -> Self {
        match err {
            sqlx::Error::RowNotFound => MISSING,
            sqlx::Error::Database(ref e) if e.is_unique_violation() => {
                Fault(StatusCode::CONFLICT, "DUPLICATE", "已存在相同登记。")
            }
            _ => Fault(
                StatusCode::SERVICE_UNAVAILABLE,
                "HTTP_503",
                "Codex RC 数据服务暂不可用。",
            ),
        }
    }
}

#[derive(Default)]
pub struct Limits(Mutex<HashMap<String, VecDeque<Instant>>>);
impl Limits {
    pub fn take(&self, key: String, max: usize, seconds: u64) -> Api<()> {
        self.check_group([(key, max)], Instant::now, |age| {
            age >= Duration::from_secs(seconds)
        })
    }

    /// Check all independent buckets first. A denied device or account must
    /// never consume another bucket's allowance.
    pub fn take_group<const N: usize>(
        &self,
        limits: [(String, usize); N],
        seconds: u64,
    ) -> Api<()> {
        self.take_group_at(limits, seconds, Instant::now)
    }

    pub(crate) fn take_group_at<const N: usize>(
        &self,
        limits: [(String, usize); N],
        seconds: u64,
        clock: impl FnOnce() -> Instant,
    ) -> Api<()> {
        // WebAuth.trim retains an attempt exactly at the edge of the window.
        self.check_group(limits, clock, |age| age > Duration::from_secs(seconds))
    }

    fn check_group<const N: usize>(
        &self,
        limits: [(String, usize); N],
        clock: impl FnOnce() -> Instant,
        expired: impl Fn(Duration) -> bool,
    ) -> Api<()> {
        let mut all = self.0.lock().map_err(|_| INTERNAL)?;
        let now = clock();
        if all.len() + N > 4096 {
            all.retain(|_, q| {
                q.back()
                    .is_some_and(|t| now.duration_since(*t) < Duration::from_secs(300))
            });
            let new = limits
                .iter()
                .filter(|(key, _)| !all.contains_key(key))
                .count();
            if all.len() + new > 4096 {
                return Err(BUSY);
            }
        }
        for (key, max) in &limits {
            if let Some(q) = all.get_mut(key) {
                while q.front().is_some_and(|t| expired(now.duration_since(*t))) {
                    q.pop_front();
                }
                if q.len() >= *max {
                    return Err(BUSY);
                }
            }
        }
        for (key, _) in limits {
            all.entry(key).or_default().push_back(now);
        }
        Ok(())
    }
}

#[derive(Clone)]
pub struct App(Arc<Core>);
pub struct Core {
    pub cfg: Config,
    pub hub: crate::connections::Hub,
    pub trust: crate::trust::Trust,
    pub store: Store,
    pub(crate) alerts: Arc<crate::notifications::Alerts>,
    pub(crate) cleanup: Arc<crate::operations::management::Cleanup>,
    pub(crate) appearance_slots: Semaphore,
    pub(crate) push_key: tokio::sync::OnceCell<ring::signature::EcdsaKeyPair>,
    pub(crate) terminal_pages: crate::ssh::terminal::Pages,
    pub(crate) plans: crate::sessions::checklist::history::Writer,
    pub journal: Arc<crate::operations::Journal>,
    pub writer: crate::operations::Writer,
    pub limits: Limits,
    pub reads: crate::reads::Reads,
    pub key_inputs: crate::vault::KeyInputs,
    pub kdf: Arc<Semaphore>,
    pub dummy_password: String,
    pub update: crate::update_notice::UpdateNotice,
    pub(crate) notices: crate::updates::notices::Notices,
    pub workbenches: TaskTracker,
    pub tasks: crate::runtime::Tasks,
    pub draining: CancellationToken,
    pub stop: CancellationToken,
}

impl App {
    pub(crate) fn weak(&self) -> std::sync::Weak<Core> {
        Arc::downgrade(&self.0)
    }
    // Auth, the target registry, and the operation journal all borrow this
    // same Store and Hub. Validate before starting recovery or serving HTTP.
    pub fn assemble(cfg: Config, store: Store) -> anyhow::Result<Self> {
        let reads = crate::reads::Reads::default();
        reads.validate()?;
        let stop = CancellationToken::new();
        // The journal must outlive transports that can still settle a write.
        let writer = crate::operations::Writer::new(&store.db, CancellationToken::new());
        Ok(Self(Arc::new(Core {
            cfg,
            store,
            plans: Default::default(),
            alerts: Default::default(),
            notices: Default::default(),
            cleanup: Default::default(),
            appearance_slots: Semaphore::new(4),
            push_key: Default::default(),
            terminal_pages: Default::default(),
            journal: Default::default(),
            writer,
            hub: Default::default(),
            trust: Default::default(),
            limits: Default::default(),
            reads,
            key_inputs: Default::default(),
            kdf: Arc::new(Semaphore::new(2)),
            dummy_password: crate::crypto::hash_password(&crate::crypto::token())?,
            update: Default::default(),
            tasks: Default::default(),
            workbenches: TaskTracker::new(),
            draining: stop.child_token(),
            stop,
        })))
    }
}

impl Deref for App {
    type Target = Core;
    fn deref(&self) -> &Core {
        &self.0
    }
}

pub fn header_value<'a>(headers: &'a HeaderMap, name: &str) -> Option<&'a str> {
    let mut values = headers.get_all(name).iter();
    let v = values.next()?.to_str().ok()?;
    values.next().is_none().then_some(v)
}

const NORMAL_BYTES: u64 = 128 * 1024;
const MESSAGE_BYTES: usize = 18 * 1024 * 1024;
pub(crate) const TOO_LARGE: Fault = Fault(
    StatusCode::PAYLOAD_TOO_LARGE,
    "HTTP_413",
    "Request body is too large",
);
const METHOD: Fault = Fault(
    StatusCode::METHOD_NOT_ALLOWED,
    "HTTP_405",
    "Method not allowed",
);

async fn authorize_request(app: &App, req: Request, next: Next) -> Api<Response> {
    let path = req.uri().path();
    let read = matches!(*req.method(), Method::GET | Method::HEAD);
    if !(read
        || matches!(*req.method(), Method::POST | Method::PATCH | Method::DELETE)
        || (*req.method() == Method::PUT
            && matches!(
                path,
                "/api/v2/prompts" | "/api/v2/appearance" | "/api/v2/notifications"
            )))
    {
        return Err(METHOD);
    }
    let valid_host = header_value(req.headers(), "host").is_some_and(|host| {
        app.cfg.origins.iter().any(|v| {
            v.strip_prefix("https://")
                .is_some_and(|name| name.eq_ignore_ascii_case(host))
        })
    });
    if !valid_host {
        return Err(Fault(
            StatusCode::BAD_REQUEST,
            "HTTP_400",
            "Invalid host header",
        ));
    }
    if !read || req.headers().contains_key(header::UPGRADE) {
        let origin = header_value(req.headers(), "origin");
        if !app.cfg.origins.iter().any(|v| Some(v.as_str()) == origin) {
            return Err(Fault(
                StatusCode::FORBIDDEN,
                "HTTP_403",
                "Access from an untrusted origin is not allowed.",
            ));
        }
    }
    if !read {
        if req.headers().contains_key(header::TRANSFER_ENCODING) {
            return Err(TOO_LARGE);
        }
        let length = if req.headers().contains_key(header::CONTENT_LENGTH) {
            header_value(req.headers(), "content-length")
                .and_then(|s| s.parse::<u64>().ok())
                .ok_or(TOO_LARGE)?
        } else {
            0
        };
        let upload = if req.method() == Method::POST {
            match path.split('/').collect::<Vec<_>>().as_slice() {
                ["", "api", "v2", "targets", target, "threads", thread, kind]
                    if !target.is_empty() && !thread.is_empty() =>
                {
                    *kind
                }
                _ => "",
            }
        } else {
            ""
        };
        let max = match upload {
            "project-files" => app.cfg.message_limits.project_file_bytes as u64,
            "messages" => MESSAGE_BYTES as u64,
            _ => NORMAL_BYTES,
        };
        if length > max {
            return Err(TOO_LARGE);
        }
        if upload == "project-files" || length > NORMAL_BYTES {
            let user = auth::identity(app, req.headers()).await?;
            let actor = user
                .filter(|u| header_value(req.headers(), "x-rc-device") == Some(&u.device))
                .ok_or(Fault(StatusCode::UNAUTHORIZED, "HTTP_401", "请先登录。"))?;
            if actor.must_change {
                return Err(Fault(
                    StatusCode::FORBIDDEN,
                    "HTTP_403",
                    "请先修改初始密码。",
                ));
            }
        }
    }
    let response = next.run(req).await;
    // Axum extractor errors can contain invalid fields and raw input. Replace
    // framework text before it reaches the browser, retaining typed API errors.
    if response.status().is_client_error()
        && !response
            .headers()
            .get(header::CONTENT_TYPE)
            .is_some_and(|v| v.as_bytes().starts_with(b"application/json"))
    {
        return Err(match response.status() {
            StatusCode::NOT_FOUND => MISSING,
            StatusCode::METHOD_NOT_ALLOWED => METHOD,
            StatusCode::PAYLOAD_TOO_LARGE => TOO_LARGE,
            _ => INVALID_BODY,
        });
    }
    Ok(response)
}

async fn protect(State(app): State<App>, req: Request, next: Next) -> Response {
    let view = crate::reads::view(req.method(), req.extensions().get());
    // User authentication may reject a write before Axum consumes the body.
    // HTTP/1 cannot safely reuse that stream for the next request.
    let has_body = req.version() == axum::http::Version::HTTP_11
        && (req.headers().contains_key(header::TRANSFER_ENCODING)
            || header_value(req.headers(), "content-length").is_some_and(|n| n != "0"));
    let mut response = authorize_request(&app, req, next)
        .await
        .unwrap_or_else(IntoResponse::into_response);
    if let Some(view) = view {
        app.reads.log.record(view, &response);
    }
    let cache = if response.extensions().get::<assets::Immutable>().is_some() {
        "public, max-age=31536000, immutable"
    } else {
        "no-store"
    };
    if has_body
        && matches!(
            response.status(),
            StatusCode::UNAUTHORIZED | StatusCode::FORBIDDEN | StatusCode::PAYLOAD_TOO_LARGE
        )
    {
        response
            .headers_mut()
            .insert(header::CONNECTION, HeaderValue::from_static("close"));
    }
    let headers = response.headers_mut();
    for (name, value) in [
        ("cache-control", cache),
        ("x-content-type-options", "nosniff"),
        ("x-frame-options", "DENY"),
        ("referrer-policy", "no-referrer"),
        (
            "permissions-policy",
            "camera=(), microphone=(), geolocation=(), payment=()",
        ),
    ] {
        headers.insert(name, HeaderValue::from_static(value));
    }
    if app.cfg.hsts_seconds > 0 {
        headers.insert(
            header::STRICT_TRANSPORT_SECURITY,
            HeaderValue::from_str(&format!("max-age={}", app.cfg.hsts_seconds))
                .expect("numeric HSTS duration"),
        );
    }
    let ws = app
        .cfg
        .origins
        .iter()
        .map(|v| v.replacen("https://", "wss://", 1))
        .collect::<Vec<_>>()
        .join(" ");
    let csp = format!(
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self' {ws}; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    );
    if let Ok(value) = HeaderValue::from_str(&csp) {
        headers.insert(header::CONTENT_SECURITY_POLICY, value);
    }
    response
}

async fn deployment(State(app): State<App>) -> Json<Value> {
    Json(
        json!({"apiVersion":2,"sshTerminal":app.cfg.ssh_terminal_enabled,
        "messageLimits":app.cfg.message_limits,
        "coreSessionsOnly":true}),
    )
}

pub fn routes(app: App) -> Router {
    let api = Router::new()
        .route("/deployment", get(deployment))
        .route(
            "/health/live",
            get(|| async { Json(json!({"status":"ok"})) }),
        )
        .route(
            "/health/ready",
            get(|State(app): State<App>| async move {
                if app.draining.is_cancelled()
                    || sqlx::query(
                        "SELECT 1 FROM users WHERE enabled=1 AND platform_role='admin' AND departed_at IS NULL LIMIT 1",
                    )
                    .fetch_one(&app.store.db)
                    .await
                    .is_err()
                {
                    return (StatusCode::SERVICE_UNAVAILABLE, Json(json!({"status":"unavailable"})));
                }
                (StatusCode::OK, Json(json!({"status":"ready"})))
            }),
        )
        .route("/events", get(crate::events::upgrade))
        .route("/enrollment-policy", get(crate::trust::policy))
        .route(
            "/ssh-host-check",
            axum::routing::post(crate::trust::check_host),
        )
        .merge(auth::routes())
        .merge(crate::connections::routes())
        .merge(crate::catalog::routes())
        .merge(crate::operations::routes())
        .merge(crate::directories::routes())
        .merge(crate::preferences::routes())
        .merge(crate::notifications::routes())
        .merge(crate::updates::routes())
        .route("/terminal", get(crate::ssh::terminal::upgrade))
        .merge(crate::stubs::routes());
    Router::new()
        .nest("/api/v2", api)
        .fallback(get(assets::serve))
        .layer(DefaultBodyLimit::max(MESSAGE_BYTES))
        .layer(middleware::from_fn_with_state(app.clone(), protect))
        .with_state(app)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn login_and_ssh_budgets_are_independent() {
        let l = Limits::default();
        for _ in 0..4 {
            l.take("ssh:a".into(), 4, 300).unwrap();
        }
        assert!(l.take("ssh:a".into(), 4, 300).is_err());
        assert!(l.take("auto:a".into(), 5, 300).is_ok());
    }
}
