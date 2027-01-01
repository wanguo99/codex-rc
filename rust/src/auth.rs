//! Independent Web identities and device-bound browser sessions.
use crate::{
    crypto,
    store::{id, now},
    web::{AUTH, Api, App, BAD, BUSY, Fault, INTERNAL, INVALID_BODY, header_value},
};
use axum::{
    Extension, Json, Router,
    extract::{ConnectInfo, FromRequestParts, Path, Query, State, rejection::JsonRejection},
    http::{HeaderMap, HeaderValue, StatusCode, header, request::Parts},
    response::{IntoResponse, Response},
    routing::{get, post},
};
use serde::Deserialize;
use serde_json::json;
use sqlx::{Row, SqliteConnection};
use std::net::{IpAddr, Ipv4Addr, SocketAddr};
use std::time::Instant;
use zeroize::Zeroizing;

mod kdf;
pub(crate) use kdf::{Slot, encode, verify};

pub(crate) const SESSION_CHANGED: Fault = Fault(
    StatusCode::FORBIDDEN,
    "HTTP_403",
    "授权已变化，请重新登录。",
);
const WRONG_DEVICE: Fault = Fault(
    StatusCode::UNAUTHORIZED,
    "AUTH_REQUIRED",
    "登录身份已变化，请刷新。",
);
const NO_LOGIN: Fault = Fault(StatusCode::UNAUTHORIZED, "AUTH_REQUIRED", "请先登录。");

/// Derived once from the bound socket and deployment, never from request headers.
#[derive(Clone, Copy)]
pub struct BootstrapListener(bool);

impl BootstrapListener {
    pub fn for_address(address: IpAddr, lan: Option<Ipv4Addr>, origins: &[String]) -> Self {
        Self(match lan {
            Some(trusted) => address == IpAddr::V4(trusted),
            None => {
                address.is_loopback()
                    && !origins.is_empty()
                    && origins.iter().all(|origin| {
                        origin.parse::<axum::http::Uri>().ok().is_some_and(|uri| {
                            matches!(uri.host(), Some("127.0.0.1" | "localhost" | "[::1]"))
                        })
                    })
            }
        })
    }

    fn check(self, must_change: bool, default_credential: bool) -> Api<()> {
        if must_change && default_credential && !self.0 {
            return Err(Fault(
                StatusCode::FORBIDDEN,
                "HTTP_403",
                "请在直连可信局域网完成初始密码设置。",
            ));
        }
        Ok(())
    }
}

pub(crate) fn rate_error(error: Fault, detail: &'static str) -> Fault {
    if error == BUSY {
        Fault(StatusCode::TOO_MANY_REQUESTS, "HTTP_429", detail)
    } else {
        error
    }
}

#[derive(Clone)]
pub struct User {
    pub id: String,
    pub workspace: String,
    workspace_label: String,
    pub device: String,
    pub name: String,
    pub admin: bool,
    pub must_change: bool,
    digest: String,
    issued_at: f64,
}
impl User {
    pub(crate) fn update_actor(&self) -> serde_json::Value {
        json!({"user_id":self.id,"workspace_id":self.workspace,"device_id":self.device,"issued_at":self.issued_at,
            "session_binding":crate::crypto::sha256(self.digest.as_bytes())})
    }

    pub fn limit(&self, app: &App) -> Api<()> {
        app.limits
            .take_group(
                [
                    (format!("device:{}", self.device), 600),
                    (format!("user:{}", self.id), 1800),
                ],
                60,
            )
            .map_err(|e| rate_error(e, "请求频率过高，请稍后重试。"))
    }

    pub async fn recheck(&self, app: &App) -> Api<()> {
        self.validate(&mut *app.store.db.acquire().await?, false)
            .await
    }
    /// Classify a failed read using the original browser login. A renewed
    /// session can still be authenticated even if exact authorization failed.
    pub(crate) async fn require_login(&self, app: &App) -> Api<()> {
        lookup_identity(app, self.digest.clone())
            .await?
            .filter(|actor| actor.id == self.id && actor.device == self.device)
            .map(|_| ())
            .ok_or(NO_LOGIN)
    }

    pub async fn validate(&self, db: &mut SqliteConnection, allow_change: bool) -> Api<()> {
        self.check_session(db, allow_change, true).await.map(|_| ())
    }
    // A voluntary confirmation refreshes the same session. A new WSS message may
    // use its current timestamp, but never adopt a new device, login or role.
    pub async fn refresh_stream(&mut self, app: &App) -> Api<()> {
        self.issued_at = self
            .check_session(&mut *app.store.db.acquire().await?, false, false)
            .await?;
        Ok(())
    }
    async fn check_session(
        &self,
        db: &mut SqliteConnection,
        allow_change: bool,
        exact: bool,
    ) -> Api<f64> {
        sqlx::query_scalar("SELECT s.issued_at FROM web_sessions s JOIN devices d ON d.id=s.device_id AND d.user_id=s.user_id
            JOIN users u ON s.user_id=u.id JOIN memberships m ON m.user_id=u.id
            JOIN workspaces w ON w.id=m.workspace_id AND w.owner_id=u.id
            WHERE s.digest=? AND u.id=? AND d.id=? AND m.workspace_id=? AND u.enabled=1
            AND d.revoked_at IS NULL AND s.expires_at>? AND (u.must_change_password=0 OR ?)
            AND u.username=? AND u.platform_role=? AND u.must_change_password=?
            AND (?=0 OR s.issued_at=?)")
            .bind(&self.digest).bind(&self.id).bind(&self.device).bind(&self.workspace)
            .bind(now()).bind(allow_change).bind(&self.name)
            .bind(if self.admin {"admin"} else {"user"}).bind(self.must_change)
            .bind(exact).bind(self.issued_at).fetch_optional(db).await?
            .ok_or(SESSION_CHANGED)
    }
}

fn cookie<'a>(headers: &'a HeaderMap, name: &str) -> Option<&'a str> {
    let mut values = headers
        .get_all(header::COOKIE)
        .iter()
        .filter_map(|v| v.to_str().ok())
        .flat_map(|v| v.split(';'))
        .filter_map(|kv| kv.trim().split_once('='))
        .filter_map(|(k, v)| (k == name).then_some(v));
    let val = values.next()?;
    (values.next().is_none()
        && val.len() == 43
        && val
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'-' | b'_')))
    .then_some(val)
}
fn set_cookie(response: &mut Response, name: &str, value: &str, age: u32) -> Api<()> {
    let age = if age > 0 {
        format!("; Max-Age={age}")
    } else {
        String::new()
    };
    let raw = format!("{name}={value}; Path=/; Secure; HttpOnly; SameSite=Strict{age}");
    response.headers_mut().append(
        header::SET_COOKIE,
        HeaderValue::from_str(&raw).map_err(|_| INTERNAL)?,
    );
    Ok(())
}
fn browser_name(app: &App) -> String {
    format!("__Host-rc-browser-{}", app.cfg.port)
}
fn login_name(app: &App) -> String {
    format!("__Host-rc-login-{}", app.cfg.port)
}

pub async fn identity(app: &App, headers: &HeaderMap) -> Api<Option<User>> {
    let Some(token) = cookie(headers, &login_name(app)) else {
        return Ok(None);
    };
    let digest = app.store.keys.digest("session", token);
    lookup_identity(app, digest).await
}

async fn lookup_identity(app: &App, digest: String) -> Api<Option<User>> {
    let row = sqlx::query(
        "SELECT u.id,u.username,u.platform_role,u.must_change_password,s.device_id,m.workspace_id,w.label,
            s.issued_at,COALESCE(d.last_seen,d.created_at) AS seen
        FROM web_sessions s JOIN devices d ON d.user_id=s.user_id AND s.device_id=d.id
        JOIN users u ON u.id=d.user_id JOIN memberships m ON m.user_id=u.id
        JOIN workspaces w ON w.id=m.workspace_id AND w.owner_id=u.id
        WHERE s.digest=? AND s.expires_at>? AND u.enabled=1 AND d.revoked_at IS NULL",
    )
    .bind(&digest)
    .bind(now())
    .fetch_optional(&app.store.db)
    .await?;
    let Some(r) = row else {
        return Ok(None);
    };
    let seen: f64 = r.get("seen");
    let time = now();
    if seen < time - 300.0 {
        // Parallel requests must not advance the same observation twice.
        sqlx::query(
            "UPDATE devices SET last_seen=? WHERE id=? AND revoked_at IS NULL
            AND COALESCE(last_seen,created_at)=? AND EXISTS(
              SELECT 1 FROM web_sessions WHERE digest=? AND device_id=devices.id AND expires_at>?)",
        )
        .bind(time)
        .bind(r.get::<&str, _>("device_id"))
        .bind(seen)
        .bind(&digest)
        .bind(time)
        .execute(&app.store.db)
        .await?;
    }
    Ok(Some(User {
        issued_at: r.get("issued_at"),
        id: r.get("id"),
        name: r.get("username"),
        admin: r.get::<String, _>("platform_role") == "admin",
        must_change: r.get("must_change_password"),
        workspace: r.get("workspace_id"),
        workspace_label: r.get("label"),
        device: r.get("device_id"),
        digest,
    }))
}

impl FromRequestParts<App> for User {
    type Rejection = Fault;
    async fn from_request_parts(parts: &mut Parts, app: &App) -> Api<Self> {
        let user = identity(app, &parts.headers).await?.ok_or(NO_LOGIN)?;
        if header_value(&parts.headers, "x-rc-device") != Some(&user.device) {
            return Err(WRONG_DEVICE);
        }
        user.limit(app)?;
        if user.must_change && parts.uri.path() != "/auth/password" {
            return Err(Fault(
                StatusCode::FORBIDDEN,
                "HTTP_403",
                "请先修改初始密码。",
            ));
        }
        Ok(user)
    }
}

async fn browser_version(conn: &mut SqliteConnection, key: &str) -> Api<String> {
    let current: Option<String> =
        sqlx::query_scalar("SELECT version FROM browser_logins WHERE browser=?")
            .bind(key)
            .fetch_optional(conn)
            .await?;
    Ok(current.unwrap_or_else(|| crypto::sha256(key.as_bytes())))
}

fn session_policy(app: &App, view: &mut serde_json::Value) {
    if app.cfg.remember_days != 30 {
        view["rememberDays"] = json!(app.cfg.remember_days);
    }
    if app.cfg.public_registration {
        view["publicRegistration"] = json!(true);
    }
}

async fn session(
    State(app): State<App>,
    headers: HeaderMap,
    Query(query): Query<Vec<(String, String)>>,
) -> Api<Response> {
    if query
        .iter()
        .rev()
        .find(|(name, _)| name == "capabilities")
        .is_some_and(|(_, value)| !value.is_empty())
    {
        return Ok(Json(json!({"authenticated":false,"sharedLogin":true})).into_response());
    }
    if let Some(user) = identity(&app, &headers).await? {
        if headers.contains_key("x-rc-device")
            && header_value(&headers, "x-rc-device") != Some(&user.device)
        {
            return Err(WRONG_DEVICE);
        }
        let mut view = json!({"authenticated":true,"sharedLogin":true,"needsConfirmation":false,
            "accountTickets":true,"accountRecovery":true,"mustChangePassword":user.must_change,
            "user":{"id":user.id,"username":user.name,"platformRole":if user.admin{"admin"}else{"user"}},
            "workspace":{"id":user.workspace,"label":user.workspace_label},"deviceId":user.device});
        session_policy(&app, &mut view);
        if user.admin {
            view["initialPasswordPolicy"] = json!(app.cfg.initial_password_policy);
            view["canOffboard"] = json!(true);
            if crate::updates::can_manage(&app.cfg.dir, &user) {
                view["manageUpdates"] = json!(true);
            }
        }
        return Ok(Json(view).into_response());
    }
    let name = browser_name(&app);
    let current = cookie(&headers, &name);
    let browser = current.map(str::to_owned).unwrap_or_else(crypto::token);
    let key = app.store.keys.digest("browser", &browser);
    let ver = browser_version(&mut *app.store.db.acquire().await?, &key).await?;
    let mut view = json!({"authenticated":false,"sharedLogin":true,"loginVersion":ver,"accountTickets":true,"accountRecovery":true});
    session_policy(&app, &mut view);
    let mut response = Json(view).into_response();
    if current.is_none() {
        set_cookie(&mut response, &name, &browser, 0)?;
    }
    Ok(response)
}

enum Issue<'a> {
    Login { upgraded: Option<&'a str> },
    PasswordChange,
}

async fn issue(
    app: &App,
    browser: &str,
    expected_version: &str,
    user: &str,
    password_hash: &str,
    remember: bool,
    purpose: Issue<'_>,
) -> Api<(Response, String)> {
    let key = app.store.keys.digest("browser", browser);
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    let conn = &mut *tx;
    let time = now();
    if sqlx::query("SELECT 1 FROM users WHERE id=? AND enabled=1 AND password_hash=?")
        .bind(user)
        .bind(password_hash)
        .fetch_optional(&mut *conn)
        .await?
        .is_none()
    {
        return Err(Fault(
            StatusCode::CONFLICT,
            "HTTP_409",
            "登录期间账户状态已变化，请使用当前密码重新登录。",
        ));
    }
    if browser_version(conn, &key).await? != expected_version
        || sqlx::query(
            "SELECT 1 FROM browser_logins b JOIN web_sessions s ON s.device_id=b.device_id
                       WHERE b.browser=? AND s.expires_at>?",
        )
        .bind(&key)
        .bind(time)
        .fetch_optional(&mut *conn)
        .await?
        .is_some()
    {
        return Err(Fault(
            StatusCode::CONFLICT,
            "HTTP_409",
            "此浏览器的登录已变化，请刷新，换账号前请先退出。",
        ));
    }
    let token = Zeroizing::new(crypto::token());
    let digest = app.store.keys.digest("session", &token);
    let device = id();
    let age = if remember {
        app.cfg.remember_days * 86400
    } else {
        0
    };
    let expiry = time + if age > 0 { age as f64 } else { 28800. };
    sqlx::query("DELETE FROM web_sessions WHERE expires_at<=?")
        .bind(time)
        .execute(&mut *conn)
        .await?;
    if let Issue::Login {
        upgraded: Some(encoded),
    } = purpose
    {
        sqlx::query("UPDATE users SET password_hash=? WHERE id=?")
            .bind(encoded)
            .bind(user)
            .execute(&mut *conn)
            .await?;
    }
    sqlx::query("INSERT INTO devices(id,user_id,created_at) VALUES(?,?,?)")
        .bind(&device)
        .bind(user)
        .bind(time)
        .execute(&mut *conn)
        .await?;
    sqlx::query("INSERT INTO web_sessions VALUES(?,?,?,?,?)")
        .bind(&digest)
        .bind(user)
        .bind(&device)
        .bind(time)
        .bind(expiry)
        .execute(&mut *conn)
        .await?;
    sqlx::query("INSERT INTO browser_logins(browser,device_id,version,changed) VALUES (?,?,?,?)
        ON CONFLICT(browser) DO UPDATE SET device_id=excluded.device_id,version=excluded.version,changed=excluded.changed")
        .bind(key).bind(&device).bind(crypto::hex(&crypto::random::<16>())).bind(time).execute(&mut *conn).await?;
    // A browser version and a device have different retention windows.
    // Active sessions are never displaced by the total number of devices.
    sqlx::query(
        "DELETE FROM browser_logins WHERE changed<? AND NOT EXISTS (
        SELECT 1 FROM web_sessions WHERE device_id=browser_logins.device_id)",
    )
    .bind(time - 366. * 86400.)
    .execute(&mut *conn)
    .await?;
    sqlx::query(
        "DELETE FROM devices WHERE user_id=? AND created_at<? AND NOT EXISTS (
        SELECT 1 FROM web_sessions WHERE device_id=devices.id AND user_id=devices.user_id)",
    )
    .bind(user)
    .bind(time - 30. * 86400.)
    .execute(&mut *conn)
    .await?;
    tx.commit().await?;
    if matches!(purpose, Issue::Login { .. }) {
        let identity = lookup_identity(app, digest)
            .await?
            .filter(|actor| actor.id == user && actor.device == device)
            .ok_or(Fault(
                StatusCode::UNAUTHORIZED,
                "HTTP_401",
                "账户状态已变化。",
            ))?;
        audit(
            &mut *app.store.db.acquire().await?,
            Some((&identity.id, &identity.device)),
            "login",
            "success",
        )
        .await?;
    }
    let mut response = Json(json!({"authenticated":true})).into_response();
    set_cookie(&mut response, &login_name(app), &token, age)?;
    set_cookie(&mut response, &browser_name(app), browser, age)?;
    Ok((response, device))
}

/// Match Python str.strip() for user names and recovery answers only.
/// A password itself must keep every character the user supplied.
pub(crate) fn trim_secret(value: &str) -> &str {
    value.trim_matches(|c: char| c.is_whitespace() || ('\u{1c}'..='\u{1f}').contains(&c))
}

pub(crate) fn normalize(name: &str) -> Api<String> {
    let name = trim_secret(name).to_lowercase();
    if !(3..=40).contains(&name.len())
        || !name.as_bytes()[0].is_ascii_alphanumeric()
        || !name
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'-' | b'_' | b'.'))
    {
        return Err(BAD);
    }
    Ok(name)
}
async fn audit(
    conn: &mut SqliteConnection,
    actor: Option<(&str, &str)>,
    action: &'static str,
    outcome: &'static str,
) -> Api<()> {
    sqlx::query("INSERT INTO audit(user_id,device_id,action,outcome,created_at) VALUES(?,?,?,?,?)")
        .bind(actor.map(|a| a.0))
        .bind(actor.map(|a| a.1))
        .bind(action)
        .bind(outcome)
        .bind(now())
        .execute(conn)
        .await
        .map_err(|_| {
            Fault(
                StatusCode::SERVICE_UNAVAILABLE,
                "HTTP_503",
                "Codex RC 数据服务暂不可用。",
            )
        })?;
    Ok(())
}

pub(crate) fn limit(app: &App, name: &str, addr: SocketAddr) -> Api<()> {
    limit_at(&app.limits, &app.store.keys, name, addr, Instant::now)
}

fn limit_at(
    limits: &crate::web::Limits,
    keys: &crypto::Secrets,
    name: &str,
    addr: SocketAddr,
    clock: impl FnOnce() -> Instant,
) -> Api<()> {
    limits
        .take_group_at(
            [
                ("login".into(), 40),
                (keys.digest("login-source", &addr.ip().to_string()), 20),
                (keys.digest("login-name", name), 8),
            ],
            60,
            clock,
        )
        .map_err(|e| rate_error(e, "登录尝试过多，请稍候。"))
}

async fn current_password(
    app: &App,
    slot: &Slot,
    user: &User,
    password: String,
    action: &'static str,
) -> Api<String> {
    let hash: String = sqlx::query_scalar("SELECT password_hash FROM users WHERE id=?")
        .bind(&user.id)
        .fetch_one(&app.store.db)
        .await?;
    if !slot.verify(hash.clone(), Zeroizing::new(password)).await? {
        audit(
            &mut *app.store.db.acquire().await?,
            Some((&user.id, &user.device)),
            action,
            "rejected",
        )
        .await?;
        let detail = if action == "password.change" {
            "当前密码不正确。"
        } else {
            "账号密码不正确。"
        };
        return Err(Fault(StatusCode::FORBIDDEN, "HTTP_403", detail));
    }
    Ok(hash)
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Login {
    username: String,
    password: String,
    #[serde(default)]
    remember: bool,
}

async fn login(
    State(app): State<App>,
    Extension(listener): Extension<BootstrapListener>,
    ConnectInfo(addr): ConnectInfo<SocketAddr>,
    headers: HeaderMap,
    payload: Result<Json<Login>, JsonRejection>,
) -> Api<Response> {
    let Json(body) = payload.map_err(|_| INVALID_BODY)?;
    if !(1..=40).contains(&body.username.chars().count())
        || !(1..=256).contains(&body.password.chars().count())
    {
        return Err(INVALID_BODY);
    }
    let version = header_value(&headers, "x-rc-login").ok_or(INVALID_BODY)?;
    let browser = cookie(&headers, &browser_name(&app)).ok_or(Fault(
        StatusCode::BAD_REQUEST,
        "HTTP_400",
        "请刷新页面后再登录。",
    ))?;
    if identity(&app, &headers).await?.is_some() {
        return Err(Fault(
            StatusCode::CONFLICT,
            "HTTP_409",
            "此浏览器已有登录，请先退出。",
        ));
    }
    let name = normalize(&body.username).unwrap_or_default();
    limit(&app, &name, addr)?;
    let default_credential = name == "admin" && body.password == "admin";
    let password = Zeroizing::new(body.password);
    let slot = Slot::acquire(&app.kdf).await?;
    let row: Option<(String, String, bool)> = sqlx::query_as(
        "SELECT id,password_hash,must_change_password FROM users WHERE username=? AND enabled=1",
    )
    .bind(name)
    .fetch_optional(&app.store.db)
    .await?;
    let (actor, encoded) = match row {
        Some((id, hash, required)) => (Some((id, required)), hash),
        None => (None, app.dummy_password.clone()),
    };
    let verified = slot
        .run(move || {
            if !crypto::verify_password(&encoded, &password) {
                return Ok(None);
            }
            let Some((id, required)) = actor else {
                return Ok(None);
            };
            listener.check(required, default_credential)?;
            let upgraded = crypto::upgrade_verified(&encoded, &password).map_err(|_| INTERNAL)?;
            Ok(Some((id, encoded, upgraded)))
        })
        .await?;
    let Some((user, hash, upgraded)) = verified else {
        audit(
            &mut *app.store.db.acquire().await?,
            None,
            "login",
            "rejected",
        )
        .await?;
        return Err(Fault(
            StatusCode::UNAUTHORIZED,
            "HTTP_401",
            "用户名或密码不正确。",
        ));
    };
    let (response, device) = issue(
        &app,
        browser,
        version,
        &user,
        &hash,
        body.remember,
        Issue::Login {
            upgraded: upgraded.as_deref(),
        },
    )
    .await?;
    drop(slot);
    crate::connections::upon_login(app, user, device);
    Ok(response)
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Confirm {
    password: String,
}

async fn confirm(
    State(app): State<App>,
    user: User,
    ConnectInfo(addr): ConnectInfo<SocketAddr>,
    payload: Result<Json<Confirm>, JsonRejection>,
) -> Api {
    let Json(body) = payload.map_err(|_| INVALID_BODY)?;
    if !(1..=256).contains(&body.password.chars().count()) {
        return Err(INVALID_BODY);
    }
    limit(&app, &user.name, addr)?;
    let slot = Slot::acquire(&app.kdf).await?;
    let hash = current_password(&app, &slot, &user, body.password, "identity.confirm").await?;
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    let updated = sqlx::query(
        "UPDATE web_sessions SET issued_at=? WHERE user_id=? AND device_id=? AND digest=?
        AND issued_at=? AND expires_at>? AND EXISTS(
            SELECT 1 FROM users u JOIN devices d ON d.user_id=u.id
            WHERE u.id=? AND u.enabled=1 AND u.password_hash=? AND d.id=? AND d.revoked_at IS NULL)"
    )
    .bind(now()).bind(&user.id).bind(&user.device).bind(&user.digest).bind(user.issued_at).bind(now())
    .bind(&user.id).bind(hash).bind(&user.device).execute(&mut *tx).await?;
    if updated.rows_affected() != 1 {
        return Err(Fault(
            StatusCode::CONFLICT,
            "HTTP_409",
            "登录状态已变化，请刷新。",
        ));
    }
    audit(
        &mut tx,
        Some((&user.id, &user.device)),
        "identity.confirm",
        "success",
    )
    .await?;
    tx.commit().await?;
    Ok(Json(json!({"accepted":true})))
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
struct Change {
    current_password: String,
    new_password: String,
    #[serde(default = "remember_change")]
    remember: bool,
}

fn remember_change() -> bool {
    true
}

// Usernames are ASCII. These are the non-ASCII full case folds to ASCII.
pub(crate) fn matches_username(password: &str, name: &str) -> bool {
    let mut rest = name;
    for c in password.chars() {
        let folded = match c {
            'ß' | 'ẞ' => "ss",
            'ſ' => "s",
            'K' => "k",
            'ﬀ' => "ff",
            'ﬁ' => "fi",
            'ﬂ' => "fl",
            'ﬃ' => "ffi",
            'ﬄ' => "ffl",
            'ﬅ' | 'ﬆ' => "st",
            c if c.is_ascii() => {
                let Some(tail) = rest.strip_prefix(c.to_ascii_lowercase()) else {
                    return false;
                };
                rest = tail;
                continue;
            }
            _ => return false,
        };
        let Some(tail) = rest.strip_prefix(folded) else {
            return false;
        };
        rest = tail;
    }
    rest.is_empty()
}

async fn change(
    State(app): State<App>,
    Extension(listener): Extension<BootstrapListener>,
    user: User,
    ConnectInfo(addr): ConnectInfo<SocketAddr>,
    headers: HeaderMap,
    payload: Result<Json<Change>, JsonRejection>,
) -> Api<Response> {
    let Json(body) = payload.map_err(|_| INVALID_BODY)?;
    if !(1..=512).contains(&body.current_password.chars().count())
        || !(12..=256).contains(&body.new_password.chars().count())
    {
        return Err(INVALID_BODY);
    }
    let browser = cookie(&headers, &browser_name(&app)).ok_or(Fault(
        StatusCode::BAD_REQUEST,
        "HTTP_400",
        "请刷新页面后再登录。",
    ))?;
    let key = app.store.keys.digest("browser", browser);
    let version = browser_version(&mut *app.store.db.acquire().await?, &key).await?;
    limit(&app, &user.name, addr)?;
    let unchanged = body.new_password == body.current_password;
    let default_credential = user.name == "admin" && body.current_password == "admin";
    let slot = Slot::acquire(&app.kdf).await?;
    let hash =
        current_password(&app, &slot, &user, body.current_password, "password.change").await?;
    listener.check(user.must_change, default_credential)?;
    if unchanged || matches_username(&body.new_password, &user.name) {
        return Err(Fault(
            StatusCode::UNPROCESSABLE_ENTITY,
            "HTTP_422",
            "新密码不能与当前密码或用户名相同。",
        ));
    }
    let replacement = slot.encode(Zeroizing::new(body.new_password)).await?;
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    user.validate(&mut tx, true).await?;
    let updated = sqlx::query(
        "UPDATE users SET password_hash=?,must_change_password=0 WHERE id=? AND enabled=1 AND password_hash=?
        AND EXISTS(SELECT 1 FROM devices d JOIN web_sessions s ON s.device_id=d.id AND s.user_id=d.user_id
        WHERE d.user_id=users.id AND d.id=? AND d.revoked_at IS NULL AND s.expires_at>?
        AND s.digest=? AND s.issued_at=?)"
    )
    .bind(&replacement).bind(&user.id).bind(hash).bind(&user.device).bind(now())
    .bind(&user.digest).bind(user.issued_at)
    .execute(&mut *tx).await?;
    if updated.rows_affected() != 1 {
        return Err(Fault(
            StatusCode::FORBIDDEN,
            "HTTP_403",
            "授权已变化，请重新登录。",
        ));
    }
    revoke(&mut tx, &user.id).await?;
    audit(
        &mut tx,
        Some((&user.id, &user.device)),
        "password.change",
        "success",
    )
    .await?;
    tx.commit().await?;
    // The old password and all previous sessions stay invalid even if issuance fails.
    let (response, device) = issue(
        &app,
        browser,
        &version,
        &user.id,
        &replacement,
        body.remember,
        Issue::PasswordChange,
    )
    .await
    .map_err(|error| {
        if error.0 == StatusCode::CONFLICT {
            Fault(
                StatusCode::CONFLICT,
                "HTTP_409",
                "密码已更新，请使用新密码重新登录。",
            )
        } else {
            error
        }
    })?;
    crate::connections::upon_login(app, user.id, device);
    Ok(response)
}

pub(crate) async fn revoke(conn: &mut SqliteConnection, user: &str) -> Api<()> {
    sqlx::query("UPDATE devices SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL")
        .bind(now())
        .bind(user)
        .execute(&mut *conn)
        .await?;
    sqlx::query("DELETE FROM web_sessions WHERE user_id=?")
        .bind(user)
        .execute(&mut *conn)
        .await?;
    Ok(())
}
async fn logout(State(app): State<App>, headers: HeaderMap) -> Api {
    let expected = header_value(&headers, "x-rc-device").ok_or(INVALID_BODY)?;
    if let Some(user) = identity(&app, &headers).await? {
        if expected != user.device {
            return Err(WRONG_DEVICE);
        }
        let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
        let revoked = sqlx::query(
            "UPDATE devices SET revoked_at=? WHERE id=? AND user_id=? AND revoked_at IS NULL",
        )
        .bind(now())
        .bind(&user.device)
        .bind(&user.id)
        .execute(&mut *tx)
        .await?;
        if revoked.rows_affected() == 1 {
            sqlx::query("DELETE FROM web_sessions WHERE device_id=? AND user_id=?")
                .bind(&user.device)
                .bind(&user.id)
                .execute(&mut *tx)
                .await?;
            audit(&mut tx, Some((&user.id, &user.device)), "logout", "success").await?;
        }
        tx.commit().await?;
    }
    // Never clear cookies in a late response that may follow a new login.
    Ok(Json(json!({"authenticated":false})))
}

async fn workspaces(State(app): State<App>, user: User) -> Api {
    user.recheck(&app).await?;
    Ok(Json(
        json!({"items":[{"id":user.workspace,"label":user.workspace_label}]}),
    ))
}

async fn members(State(app): State<App>, user: User, Path(workspace): Path<String>) -> Api {
    user.recheck(&app).await?;
    if workspace != user.workspace {
        return Err(Fault(StatusCode::NOT_FOUND, "HTTP_404", "工作区不可用。"));
    }
    Ok(Json(
        json!({"items":[{"userId":user.id,"username":user.name,"role":"owner"}]}),
    ))
}

pub fn routes() -> Router<App> {
    Router::new()
        .route("/workspaces", get(workspaces))
        .route("/workspaces/{workspace_id}/members", get(members))
        .route("/auth/session", get(session))
        .route("/auth/login", post(login))
        .route("/auth/password", post(change))
        .route("/auth/confirm", post(confirm))
        .route("/auth/logout", post(logout))
        .merge(crate::accounts::routes())
}

/// Only an already authorized target can fall back to a different device.
/// The login callback must still refer to the exact device which triggered it.
#[derive(Clone, Copy)]
pub(crate) enum Device<'a> {
    Login(&'a str),
    Owner {
        workspace: &'a str,
        preferred: Option<&'a str>,
    },
}

pub(crate) async fn active(db: &sqlx::SqlitePool, owner: &str, choice: Device<'_>) -> Api<User> {
    let (workspace, required, preferred) = match choice {
        Device::Login(device) => (None, Some(device), None),
        Device::Owner {
            workspace,
            preferred,
        } => (Some(workspace), None, preferred),
    };
    let r=sqlx::query("SELECT u.username,u.platform_role,s.device_id,s.issued_at,s.digest,m.workspace_id,w.label
        FROM web_sessions s JOIN devices d ON d.user_id=s.user_id AND s.device_id=d.id
        JOIN users u ON u.id=s.user_id JOIN memberships m ON m.user_id=u.id
        JOIN workspaces w ON w.id=m.workspace_id AND w.owner_id=u.id
        WHERE u.id=? AND u.enabled=1 AND u.must_change_password=0 AND d.revoked_at IS NULL AND s.expires_at>?
        AND m.workspace_id=coalesce(?,m.workspace_id) AND d.id=coalesce(?,d.id)
        ORDER BY (d.id=?) DESC, s.issued_at DESC LIMIT 1")
        .bind(owner).bind(now()).bind(workspace).bind(required).bind(preferred)
        .fetch_optional(db).await?.ok_or(AUTH)?;
    Ok(User {
        id: owner.to_owned(),
        name: r.get("username"),
        admin: r.get::<String, _>("platform_role") == "admin",
        must_change: false,
        workspace: r.get("workspace_id"),
        workspace_label: r.get("label"),
        device: r.get("device_id"),
        digest: r.get("digest"),
        issued_at: r.get("issued_at"),
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[tokio::test]
    async fn online_device_preference_and_scope_do_not_create_a_login() {
        let db = sqlx::sqlite::SqlitePoolOptions::new()
            .max_connections(1)
            .connect("sqlite::memory:")
            .await
            .unwrap();
        sqlx::raw_sql(include_str!("schema.sql"))
            .execute(&db)
            .await
            .unwrap();
        sqlx::raw_sql(
            "INSERT INTO users(id, username, password_hash, platform_role, enabled, created_at)
                VALUES ('u','one','','user',1,0), ('v','two','','admin',1,0);
             INSERT INTO workspaces VALUES ('w','u','one'), ('x','v','two');
             INSERT INTO memberships VALUES ('w','u','owner'), ('x','v','owner');
             INSERT INTO devices(id,user_id,created_at) VALUES
                ('original','u',0), ('long','u',0), ('recent','u',0), ('expired','u',0), ('other','v',0);
             INSERT INTO web_sessions VALUES
                ('a','u','original',1,unixepoch()+600),
                ('b','u','long',2,unixepoch()+900),
                ('c','u','recent',3,unixepoch()+300),
                ('d','u','expired',4,unixepoch()-1),
                ('e','v','other',5,unixepoch()+1200);"
        ).execute(&db).await.unwrap();

        let online = Device::Owner {
            workspace: "w",
            preferred: Some("original"),
        };
        let restart = Device::Owner {
            workspace: "w",
            preferred: None,
        };
        assert_eq!(active(&db, "u", online).await.unwrap().device, "original");
        assert_eq!(active(&db, "u", restart).await.unwrap().device, "recent");
        assert!(active(&db, "v", online).await.is_err());
        assert!(active(&db, "u", Device::Login("other")).await.is_err());
        // Keep the synthetic session in the table to verify device revocation
        // even if the corresponding session has not yet been deleted.
        sqlx::query("UPDATE devices SET revoked_at=unixepoch() WHERE id='original'")
            .execute(&db)
            .await
            .unwrap();
        assert!(active(&db, "u", Device::Login("original")).await.is_err());
        assert_eq!(active(&db, "u", online).await.unwrap().device, "recent");
        sqlx::query("UPDATE web_sessions SET expires_at=0 WHERE device_id='recent'")
            .execute(&db)
            .await
            .unwrap();
        assert_eq!(active(&db, "u", online).await.unwrap().device, "long");
        for change in [
            "UPDATE users SET enabled=0 WHERE id='u'",
            "UPDATE users SET enabled=1, must_change_password=1 WHERE id='u'",
            "UPDATE users SET must_change_password=0 WHERE id='u'; DELETE FROM memberships WHERE user_id='u'",
            "INSERT INTO memberships VALUES ('w','u','owner'); UPDATE web_sessions SET expires_at=0 WHERE device_id='long'",
        ] {
            sqlx::raw_sql(change).execute(&db).await.unwrap();
            assert!(matches!(active(&db, "u", online).await, Err(AUTH)));
        }
        assert_eq!(
            sqlx::query_scalar::<_, i64>("SELECT count(*) FROM web_sessions")
                .fetch_one(&db)
                .await
                .unwrap(),
            5
        );
    }

    #[test]
    fn bootstrap_requires_physical_lan_or_loopback_only_deployment() {
        let local = IpAddr::V4(Ipv4Addr::LOCALHOST);
        let lan = Ipv4Addr::new(192, 168, 10, 12);
        let mut origins = vec![
            "https://127.0.0.1:6202".into(),
            "https://localhost:6202".into(),
            "https://[::1]".into(),
        ];
        let allowed = BootstrapListener::for_address;
        assert!(allowed(local, None, &origins).0);
        assert!(!allowed(local, Some(lan), &origins).0);
        assert!(allowed(lan.into(), Some(lan), &origins).0);
        assert!(!allowed(lan.into(), None, &origins).0);
        origins.push("https://public.example.invalid".into());
        let proxied = allowed(local, None, &origins);
        assert_eq!(
            proxied.check(true, true).unwrap_err().0,
            StatusCode::FORBIDDEN
        );
        assert!(proxied.check(true, false).is_ok());
        assert!(proxied.check(false, true).is_ok());
        assert!(allowed(lan.into(), Some(lan), &origins).0);
    }

    #[test]
    fn username_is_lowercased_before_ascii_validation() {
        assert_eq!(normalize("\u{1f}  KEY.1 \t").unwrap(), "key.1");
        for value in ["K", "-user", "full width", "Ｆoo", "ßeta", "İda"] {
            assert!(normalize(value).is_err());
        }
    }

    #[test]
    fn only_passwords_folding_to_the_ascii_login_name_are_equal() {
        assert!(matches_username("Straße.KeY_ﬂower", "strasse.key_flower"));
        assert!(matches_username("ﬀﬁﬂﬃﬄﬅﬆſẞ", "fffiflffifflststsss"));
        assert!(!matches_username("username  ", "username"));
        assert!(!matches_username("username", "username2"));
        assert!(!matches_username("ı", "i"));
    }

    #[test]
    fn login_limits_use_one_inclusive_minute_and_charge_only_admitted_attempts() {
        use std::time::Duration;
        let limits = crate::web::Limits::default();
        let keys = crypto::Secrets::new(&crypto::random::<32>(), &crypto::random::<32>()).unwrap();
        let start = Instant::now();
        let take = |source, port, name: &str, at| {
            let addr = SocketAddr::from(([127, 0, 0, source], port));
            limit_at(&limits, &keys, name, addr, || at)
        };
        let rejected = Err(Fault(
            StatusCode::TOO_MANY_REQUESTS,
            "HTTP_429",
            "登录尝试过多，请稍候。",
        ));
        for port in 1..=8 {
            take(1, port, "alpha", start).unwrap();
        }
        assert_eq!(take(2, 1, "alpha", start), rejected);
        for port in 9..=20 {
            take(1, port, &format!("user-{port}"), start).unwrap();
        }
        assert_eq!(take(1, 21, "beta", start), rejected);
        for port in 1..=20 {
            take(2, port, &format!("user-{port}"), start).unwrap();
        }
        assert_eq!(take(3, 1, "beta", start), rejected);
        let edge = start + Duration::from_secs(60);
        assert_eq!(take(3, 1, "beta", edge), rejected);
        take(1, 1, "alpha", edge + Duration::from_nanos(1)).unwrap();
    }

    #[test]
    fn denied_account_leaves_device_budget_unchanged() {
        let limits = crate::web::Limits::default();
        let take = |device: &str, user: &str| {
            limits.take_group([(device.into(), 1), (user.into(), 1)], 60)
        };
        take("first", "owner").unwrap();
        assert_eq!(take("second", "owner"), Err(BUSY));
        take("second", "other").unwrap();
    }
}
