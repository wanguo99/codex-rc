use axum::{
    Json, Router,
    extract::{DefaultBodyLimit, Request, State},
    http::{HeaderMap, HeaderValue, Method, StatusCode, Uri, header},
    middleware::{self, Next},
    response::{IntoResponse, Response},
    routing::get,
};
use rust_embed::RustEmbed;
use serde_json::{Value, json};
use std::{
    collections::{HashMap, VecDeque},
    ops::Deref,
    sync::{Arc, Mutex},
    time::{Duration, Instant},
};
use tokio::sync::Semaphore;
use tokio_util::sync::CancellationToken;

use crate::{auth, config::Config, store::Store};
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
pub const MISSING: Fault = Fault(StatusCode::NOT_FOUND, "NOT_FOUND", "未找到授权对象。");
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
        let mut payload = json!({"detail":self.2,"code":self.1,"requestId":crate::store::id()});
        // Authentication and input errors have no operation receipt or retry phase.
        let ordinary =
            self.1.starts_with("HTTP_") || self.1 == "AUTH_REQUIRED" || self == INVALID_BODY;
        if self.0.is_client_error() && self.1 != "OPERATION_ID_CONFLICT" && !ordinary {
            payload["phase"] = json!("before_dispatch");
            payload["nextAction"] = json!("correct");
        }
        let mut response = (self.0, Json(payload)).into_response();
        if self.1 == crate::stubs::UNAVAILABLE.1 {
            response
                .headers_mut()
                .insert(crate::stubs::HEADER, HeaderValue::from_static("true"));
        }
        if self.0 == StatusCode::TOO_MANY_REQUESTS && !ordinary {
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
            _ => INTERNAL,
        }
    }
}

#[derive(Default)]
pub struct Limits(Mutex<HashMap<String, VecDeque<Instant>>>);
impl Limits {
    pub fn take(&self, key: String, max: usize, seconds: u64) -> Api<()> {
        self.take_group([(key, max)], seconds)
    }

    /// Check all independent buckets first. A denied device or account must
    /// never consume another bucket's allowance.
    pub fn take_group<const N: usize>(
        &self,
        limits: [(String, usize); N],
        seconds: u64,
    ) -> Api<()> {
        let mut all = self.0.lock().map_err(|_| INTERNAL)?;
        let now = Instant::now();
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
                while q
                    .front()
                    .is_some_and(|t| now.duration_since(*t) >= Duration::from_secs(seconds))
                {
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
pub struct App(pub Arc<Core>);
pub struct Core {
    pub cfg: Config,
    pub hub: crate::connections::Hub,
    pub trust: crate::trust::Trust,
    pub store: Store,
    pub limits: Limits,
    pub kdf: Arc<Semaphore>,
    pub dummy_password: String,
    pub stop: CancellationToken,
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

async fn protect(State(app): State<App>, req: Request, next: Next) -> Response {
    let valid_host = header_value(req.headers(), "host").is_some_and(|host| {
        app.cfg.origins.iter().any(|v| {
            v.strip_prefix("https://")
                .is_some_and(|name| name.eq_ignore_ascii_case(host))
        })
    });
    if !valid_host {
        return DENIED.into_response();
    }
    if !matches!(*req.method(), Method::GET | Method::HEAD)
        || req.headers().contains_key(header::UPGRADE)
    {
        let origin = header_value(req.headers(), "origin");
        if !app.cfg.origins.iter().any(|v| Some(v.as_str()) == origin) {
            return DENIED.into_response();
        }
    }
    let mut response = next.run(req).await;
    let headers = response.headers_mut();
    for (name, value) in [
        ("cache-control", "no-store"),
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

#[derive(RustEmbed)]
#[folder = "../frontend/dist/"]
struct Frontend;

async fn asset(uri: Uri, headers: HeaderMap) -> Response {
    let path = match uri.path() {
        "/" | "/login" => "index.html",
        "/manifest.webmanifest" | "/sw.js" => &uri.path()[1..],
        s if s.starts_with("/assets/") || s.starts_with("/icons/") => &s[1..],
        _ => return MISSING.into_response(),
    };
    if path.contains("..") || path.contains('\\') || path.ends_with(".br") || path.ends_with(".gz")
    {
        return MISSING.into_response();
    }
    let enc = header_value(&headers, "accept-encoding").unwrap_or_default();
    let mut compress = None;
    let mut selected = None;
    for (coding, suffix) in [("br", "br"), ("gzip", "gz")] {
        if enc.split(',').any(|v| v.trim() == coding)
            && let Some(file) = Frontend::get(&format!("{path}.{suffix}"))
        {
            compress = Some(coding);
            selected = Some(file);
            break;
        }
    }
    let Some(file) = selected.or_else(|| Frontend::get(path)) else {
        return MISSING.into_response();
    };
    let mut response = file.data.into_response();
    let mime = mime_guess::from_path(path).first_or_octet_stream();
    response.headers_mut().insert(
        header::CONTENT_TYPE,
        HeaderValue::from_str(mime.as_ref()).unwrap(),
    );
    response
        .headers_mut()
        .insert(header::VARY, HeaderValue::from_static("Accept-Encoding"));
    if let Some(coding) = compress {
        response
            .headers_mut()
            .insert(header::CONTENT_ENCODING, HeaderValue::from_static(coding));
    }
    response
}

async fn deployment() -> Json<Value> {
    Json(json!({"apiVersion":2,"sshTerminal":false,
        "messageLimits":{"messageChars":64000,"imageCount":10,"imageSourceBytes":20000000,"fileCount":10,"textFileBytes":1048576,"projectFileBytes":1073741824},
        "coreSessionsOnly":true}))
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
                if app.stop.is_cancelled()
                    || sqlx::query(
                        "SELECT 1 FROM users WHERE enabled=1 AND platform_role='admin' LIMIT 1",
                    )
                    .fetch_one(&app.store.db)
                    .await
                    .is_err()
                {
                    return Err(INTERNAL);
                }
                Ok(Json(json!({"status":"ready"})))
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
        .merge(crate::stubs::routes());
    Router::new()
        .nest("/api/v2", api)
        .fallback(get(asset))
        .layer(DefaultBodyLimit::max(1024 * 1024))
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
