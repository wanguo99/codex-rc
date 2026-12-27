//! Independent Web identities and device-bound browser sessions.
use crate::{
    crypto,
    store::{self, id, now},
    web::{AUTH, Api, App, BAD, BUSY, DENIED, Fault, INTERNAL, INVALID_BODY, header_value},
};
use axum::{
    Json, Router,
    extract::{ConnectInfo, FromRequestParts, Query, State, rejection::JsonRejection},
    http::{HeaderMap, HeaderValue, StatusCode, header, request::Parts},
    response::{IntoResponse, Response},
    routing::{get, post},
};
use serde::Deserialize;
use serde_json::{Value, json};
use sqlx::{Row, SqliteConnection};
use std::net::SocketAddr;
use zeroize::Zeroizing;

const WRONG_DEVICE: Fault = Fault(
    StatusCode::UNAUTHORIZED,
    "AUTH_REQUIRED",
    "登录身份已变化，请刷新。",
);
const NO_LOGIN: Fault = Fault(StatusCode::UNAUTHORIZED, "AUTH_REQUIRED", "请先登录。");

fn rate_error(error: Fault, detail: &'static str) -> Fault {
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
    pub device: String,
    pub name: String,
    pub admin: bool,
    pub must_change: bool,
    digest: String,
    issued_at: f64,
}
impl User {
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
    pub async fn validate(&self, db: &mut SqliteConnection, allow_change: bool) -> Api<()> {
        let ok=sqlx::query("SELECT 1 FROM web_sessions s JOIN devices d ON d.id=s.device_id AND d.user_id=s.user_id
            JOIN users u ON s.user_id=u.id JOIN memberships m ON m.user_id=u.id
            WHERE s.digest=? AND u.id=? AND d.id=? AND m.workspace_id=? AND u.enabled=1
            AND d.revoked_at IS NULL AND s.expires_at>? AND (u.must_change_password=0 OR ?)
            AND (u.platform_role='admin')=?")
            .bind(&self.digest).bind(&self.id).bind(&self.device).bind(&self.workspace)
            .bind(now()).bind(allow_change).bind(self.admin).fetch_optional(db).await?;
        if ok.is_none() {
            return Err(AUTH);
        }
        Ok(())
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
    let row = sqlx::query(
        "SELECT u.id,u.username,u.platform_role,u.must_change_password,s.device_id,m.workspace_id,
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

#[derive(Deserialize)]
struct SessionQuery {
    capabilities: Option<String>,
}

async fn session(
    State(app): State<App>,
    headers: HeaderMap,
    Query(query): Query<SessionQuery>,
) -> Api<Response> {
    if query.capabilities.as_deref() == Some("browser-login") {
        return Ok(Json(json!({"authenticated":false,"sharedLogin":true})).into_response());
    }
    if let Some(user) = identity(&app, &headers).await? {
        if header_value(&headers, "x-rc-device").is_some_and(|d| d != user.device) {
            return Err(WRONG_DEVICE);
        }
        return Ok(Json(json!({"authenticated":true,"sharedLogin":true,"needsConfirmation":false,
            "mustChangePassword":user.must_change, "rememberDays":app.cfg.remember_days,"initialPasswordPolicy":"manual",
            "user":{"id":user.id,"username":user.name,"platformRole":if user.admin{"admin"}else{"user"}},
            "workspace":{"id":user.workspace,"label":"个人工作区"},"deviceId":user.device})).into_response());
    }
    let name = browser_name(&app);
    let current = cookie(&headers, &name);
    let browser = current.map(str::to_owned).unwrap_or_else(crypto::token);
    let key = app.store.keys.digest("browser", &browser);
    let ver = browser_version(&mut *app.store.db.acquire().await?, &key).await?;
    let mut response = Json(
        json!({"authenticated":false,"sharedLogin":true,"loginVersion":ver,
        "rememberDays":app.cfg.remember_days}),
    )
    .into_response();
    if current.is_none() {
        set_cookie(&mut response, &name, &browser, 0)?;
    }
    Ok(response)
}

async fn issue(
    app: &App,
    browser: &str,
    expected_version: &str,
    user: &str,
    password_hash: &str,
    remember: bool,
    login: bool,
) -> Api<(Response, String)> {
    let key = app.store.keys.digest("browser", browser);
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    let conn = &mut *tx;
    if browser_version(conn, &key).await? != expected_version
        || sqlx::query(
            "SELECT 1 FROM browser_logins b JOIN web_sessions s ON s.device_id=b.device_id
                       WHERE b.browser=? AND s.expires_at>?",
        )
        .bind(&key)
        .bind(now())
        .fetch_optional(&mut *conn)
        .await?
        .is_some()
        || sqlx::query("SELECT 1 FROM users WHERE id=? AND enabled=1 AND password_hash=?")
            .bind(user)
            .bind(password_hash)
            .fetch_optional(&mut *conn)
            .await?
            .is_none()
    {
        return Err(Fault(
            StatusCode::CONFLICT,
            "HTTP_409",
            "登录期间账户或浏览器状态已变化，请刷新。",
        ));
    }
    let token = Zeroizing::new(crypto::token());
    let digest = app.store.keys.digest("session", &token);
    let device = id();
    let time = now();
    let age = if remember {
        app.cfg.remember_days * 86400
    } else {
        0
    };
    let expiry = time + if age > 0 { age as f64 } else { 28800. };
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
        .bind(key).bind(&device).bind(id()).bind(time).execute(&mut *conn).await?;
    if login {
        audit(conn, Some((user, &device)), "login", "success").await?;
    }
    let mut response = Json(json!({"authenticated":true})).into_response();
    set_cookie(&mut response, &login_name(app), &token, age)?;
    set_cookie(&mut response, &browser_name(app), browser, age)?;
    tx.commit().await?;
    Ok((response, device))
}

fn normalize(name: &str) -> Api<String> {
    let name = name.trim().to_ascii_lowercase();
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

fn limit(app: &App, name: &str, addr: SocketAddr) -> Api<()> {
    app.limits
        .take_group(
            [
                ("login".into(), 40),
                (
                    app.store
                        .keys
                        .digest("login-source", &addr.ip().to_string()),
                    20,
                ),
                (app.store.keys.digest("login-name", name), 8),
            ],
            60,
        )
        .map_err(|e| rate_error(e, "登录尝试过多，请稍候。"))
}

async fn verify(app: &App, encoded: String, secret: String) -> Api<bool> {
    let password = Zeroizing::new(secret);
    let permit = app.kdf.clone().acquire_owned().await.map_err(|_| BUSY)?;
    tokio::task::spawn_blocking(move || {
        let _slot = permit;
        crypto::verify_password(&encoded, &password)
    })
    .await
    .map_err(|_| INTERNAL)
}

async fn current_password(
    app: &App,
    user: &User,
    password: String,
    action: &'static str,
) -> Api<String> {
    let hash: String = sqlx::query_scalar("SELECT password_hash FROM users WHERE id=?")
        .bind(&user.id)
        .fetch_one(&app.store.db)
        .await?;
    if !verify(app, hash.clone(), password).await? {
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
async fn encode(app: &App, secret: String) -> Api<String> {
    let permit = app.kdf.clone().acquire_owned().await.map_err(|_| BUSY)?;
    let password = Zeroizing::new(secret);
    tokio::task::spawn_blocking(move || {
        let _slot = permit;
        crypto::hash_password(&password)
    })
    .await
    .map_err(|_| INTERNAL)?
    .map_err(|_| {
        Fault(
            StatusCode::UNPROCESSABLE_ENTITY,
            "INVALID_PASSWORD",
            "密码需为 12–256 个字符。",
        )
    })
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
    let row: Option<(String, String)> =
        sqlx::query_as("SELECT id,password_hash FROM users WHERE username=? AND enabled=1")
            .bind(name)
            .fetch_optional(&app.store.db)
            .await?;
    let encoded = row
        .as_ref()
        .map(|x| &x.1)
        .unwrap_or(&app.dummy_password)
        .clone();
    if !verify(&app, encoded, body.password).await? || row.is_none() {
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
    }
    let (user, hash) = row.ok_or(AUTH)?;
    let (response, device) =
        issue(&app, browser, version, &user, &hash, body.remember, true).await?;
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
    let hash = current_password(&app, &user, body.password, "identity.confirm").await?;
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
fn matches_username(password: &str, name: &str) -> bool {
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
    let hash = current_password(&app, &user, body.current_password, "password.change").await?;
    if unchanged || matches_username(&body.new_password, &user.name) {
        return Err(Fault(
            StatusCode::UNPROCESSABLE_ENTITY,
            "HTTP_422",
            "新密码不能与当前密码或用户名相同。",
        ));
    }
    let replacement = encode(&app, body.new_password).await?;
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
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
        false,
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

async fn revoke(conn: &mut SqliteConnection, user: &str) -> Api<()> {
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

fn user_view(row: &sqlx::sqlite::SqliteRow) -> Value {
    json!({"id":row.get::<String,_>("id"),"username":row.get::<String,_>("username"),
        "platformRole":row.get::<String,_>("platform_role"),"enabled":row.get::<bool,_>("enabled"),
        "createdAt":row.get::<f64,_>("created_at"),"mustChangePassword":row.get::<bool,_>("must_change_password"),"departed":false})
}

async fn users(State(app): State<App>, user: User) -> Api {
    if !user.admin {
        return Err(DENIED);
    }
    let rows = sqlx::query("SELECT * FROM users ORDER BY username LIMIT 1000")
        .fetch_all(&app.store.db)
        .await?;
    Ok(Json(
        json!({"items":rows.iter().map(user_view).collect::<Vec<_>>()}),
    ))
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
struct NewUser {
    username: String,
    password: String,
    platform_role: Option<String>,
}
async fn create(
    State(app): State<App>,
    user: User,
    Json(body): Json<NewUser>,
) -> Api<(StatusCode, Json<Value>)> {
    if !user.admin {
        return Err(DENIED);
    }
    let name = normalize(&body.username)?;
    let role = body.platform_role.as_deref().unwrap_or("user");
    if !matches!(role, "admin" | "user") {
        return Err(BAD);
    }
    let hash = encode(&app, body.password).await?;
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    user.validate(&mut tx, false).await?;
    let count: i64 = sqlx::query_scalar("SELECT count(*) FROM users")
        .fetch_one(&mut *tx)
        .await?;
    if count >= 1000 {
        return Err(BUSY);
    }
    let account = store::insert_user(&mut tx, &name, &hash, role).await?;
    let data = sqlx::query("SELECT * FROM users WHERE id=?")
        .bind(&account)
        .fetch_one(&mut *tx)
        .await?;
    sqlx::query("INSERT INTO audit(user_id,device_id,action,object_id,outcome,created_at) VALUES(?,?,'user.create',?,'success',?)")
        .bind(&user.id).bind(&user.device).bind(account).bind(now()).execute(&mut *tx).await?;
    tx.commit().await?;
    Ok((StatusCode::CREATED, Json(user_view(&data))))
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct SetEnabled {
    enabled: bool,
}
async fn change_user(
    State(app): State<App>,
    user: User,
    axum::extract::Path(subject): axum::extract::Path<String>,
    Json(body): Json<SetEnabled>,
) -> Api {
    if !user.admin || subject == user.id {
        return Err(DENIED);
    }
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    user.validate(&mut tx, false).await?;
    let data =
        sqlx::query("UPDATE users SET enabled=? WHERE id=? AND departed_at IS NULL RETURNING *")
            .bind(body.enabled)
            .bind(&subject)
            .fetch_one(&mut *tx)
            .await?;
    if !body.enabled {
        revoke(&mut tx, &subject).await?;
    }
    tx.commit().await?;
    Ok(Json(user_view(&data)))
}

pub fn routes() -> Router<App> {
    Router::new()
        .route("/auth/session", get(session))
        .route("/auth/login", post(login))
        .route("/auth/password", post(change))
        .route("/auth/confirm", post(confirm))
        .route("/auth/logout", post(logout))
        .route("/admin/users", get(users).post(create))
        .route("/admin/users/{id}", axum::routing::patch(change_user))
}

/// Re-evaluate the same owner and workspace for background recovery. An expired
/// device can never be used to extend a grant or authenticate a browser.
pub async fn active(
    app: &App,
    owner: &str,
    workspace: Option<&str>,
    device: Option<&str>,
) -> Api<User> {
    let r=sqlx::query("SELECT u.username,u.platform_role,s.device_id,s.issued_at,s.digest,m.workspace_id
        FROM web_sessions s JOIN devices d ON d.user_id=s.user_id AND s.device_id=d.id
        JOIN users u ON u.id=s.user_id JOIN memberships m ON m.user_id=u.id
        WHERE u.id=? AND u.enabled=1 AND u.must_change_password=0 AND d.revoked_at IS NULL AND s.expires_at>?
        AND m.workspace_id=coalesce(?,m.workspace_id) AND d.id=coalesce(?,d.id)
        ORDER BY s.expires_at DESC LIMIT 1")
        .bind(owner).bind(now()).bind(workspace).bind(device).fetch_optional(&app.store.db).await?.ok_or(AUTH)?;
    Ok(User {
        id: owner.to_owned(),
        name: r.get("username"),
        admin: r.get::<String, _>("platform_role") == "admin",
        must_change: false,
        workspace: r.get("workspace_id"),
        device: r.get("device_id"),
        digest: r.get("digest"),
        issued_at: r.get("issued_at"),
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_passwords_folding_to_the_ascii_login_name_are_equal() {
        assert!(matches_username("Straße.KeY_ﬂower", "strasse.key_flower"));
        assert!(matches_username("ﬀﬁﬂﬃﬄﬅﬆſẞ", "fffiflffifflststsss"));
        assert!(!matches_username("username  ", "username"));
        assert!(!matches_username("username", "username2"));
        assert!(!matches_username("ı", "i"));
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
