//! Independent Web identities and device-bound browser sessions.
use crate::{
    crypto,
    store::{self, id, now},
    web::{AUTH, Api, App, BAD, BUSY, DENIED, Fault, INTERNAL, STALE, header_value},
};
use axum::{
    Json, Router,
    extract::{ConnectInfo, FromRequestParts, Query, State},
    http::{HeaderMap, HeaderValue, StatusCode, header, request::Parts},
    response::{IntoResponse, Response},
    routing::{get, post},
};
use serde::Deserialize;
use serde_json::{Value, json};
use sqlx::{Row, SqliteConnection};
use std::net::SocketAddr;
use zeroize::Zeroizing;

#[derive(Clone)]
pub struct User {
    pub id: String,
    pub workspace: String,
    pub device: String,
    pub name: String,
    pub admin: bool,
    pub must_change: bool,
    digest: String,
}
impl User {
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
        "SELECT u.id,u.username,u.platform_role,u.must_change_password,s.device_id,m.workspace_id
        FROM web_sessions s JOIN devices d ON d.user_id=s.user_id AND s.device_id=d.id
        JOIN users u ON u.id=d.user_id JOIN memberships m ON m.user_id=u.id
        JOIN workspaces w ON w.id=m.workspace_id AND w.owner_id=u.id
        WHERE s.digest=? AND s.expires_at>? AND u.enabled=1 AND d.revoked_at IS NULL",
    )
    .bind(&digest)
    .bind(now())
    .fetch_optional(&app.store.db)
    .await?;
    Ok(row.map(|r| User {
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
        let user = identity(app, &parts.headers).await?.ok_or(AUTH)?;
        if header_value(&parts.headers, "x-rc-device") != Some(&user.device) {
            return Err(AUTH);
        }
        if user.must_change && !matches!(parts.uri.path(), "/auth/password" | "/auth/logout") {
            return Err(DENIED);
        }
        app.limits
            .take(format!("device:{}", user.device), 900, 60)?;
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
            return Err(AUTH);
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
    conn: &mut SqliteConnection,
    browser: &str,
    user: &str,
    remember: bool,
) -> Api<(Response, String)> {
    let key = app.store.keys.digest("browser", browser);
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
    sqlx::query("INSERT INTO audit(user_id,device_id,action,outcome,created_at) VALUES(?,?,'login','success',?)")
        .bind(user).bind(&device).bind(time).execute(&mut *conn).await?;
    let mut response = Json(json!({"authenticated":true})).into_response();
    set_cookie(&mut response, &login_name(app), &token, age)?;
    set_cookie(&mut response, &browser_name(app), browser, age)?;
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
fn limit(app: &App, name: &str, addr: SocketAddr) -> Api<()> {
    app.limits.take("login".into(), 100, 60)?;
    app.limits
        .take(format!("login-address:{}", addr.ip()), 20, 60)?;
    app.limits
        .take(app.store.keys.digest("login-name", name), 8, 60)
}
async fn verify(app: &App, encoded: String, secret: String) -> Api<()> {
    let permit = app.kdf.clone().try_acquire_owned().map_err(|_| BUSY)?;
    let password = Zeroizing::new(secret);
    if password.len() > 1024 {
        return Err(BAD);
    }
    let ok = tokio::task::spawn_blocking(move || {
        let _slot = permit;
        crypto::verify_password(&encoded, &password)
    })
    .await
    .map_err(|_| INTERNAL)?;
    if !ok {
        return Err(Fault(
            StatusCode::UNAUTHORIZED,
            "INVALID_CREDENTIALS",
            "用户名或密码不正确。",
        ));
    }
    Ok(())
}
async fn encode(app: &App, secret: String) -> Api<String> {
    let permit = app.kdf.clone().try_acquire_owned().map_err(|_| BUSY)?;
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
    Json(body): Json<Login>,
) -> Api<Response> {
    let name = normalize(&body.username).unwrap_or_default();
    limit(&app, &name, addr)?;
    let browser = cookie(&headers, &browser_name(&app)).ok_or(BAD)?;
    let key = app.store.keys.digest("browser", browser);
    let version = header_value(&headers, "x-rc-login").ok_or(BAD)?;
    if identity(&app, &headers).await?.is_some() {
        return Err(STALE);
    }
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
    verify(&app, encoded, body.password).await?;
    let (user, hash) = row.ok_or(AUTH)?;
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    if browser_version(&mut tx,&key).await?!=version ||
        sqlx::query("SELECT 1 FROM browser_logins b JOIN web_sessions s ON s.device_id=b.device_id WHERE b.browser=? AND s.expires_at>?")
        .bind(key).bind(now()).fetch_optional(&mut *tx).await?.is_some() {return Err(STALE)}
    if sqlx::query("SELECT 1 FROM users WHERE id=? AND enabled=1 AND password_hash=?")
        .bind(&user)
        .bind(hash)
        .fetch_optional(&mut *tx)
        .await?
        .is_none()
    {
        return Err(STALE);
    }
    let (response, device) = issue(&app, &mut tx, browser, &user, body.remember).await?;
    tx.commit().await?;
    crate::connections::upon_login(app, user, device);
    Ok(response)
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
struct Change {
    current_password: String,
    new_password: String,
    #[serde(default)]
    remember: bool,
}

async fn change(
    State(app): State<App>,
    user: User,
    ConnectInfo(addr): ConnectInfo<SocketAddr>,
    headers: HeaderMap,
    Json(body): Json<Change>,
) -> Api<Response> {
    limit(&app, &user.name, addr)?;
    let browser = cookie(&headers, &browser_name(&app)).ok_or(BAD)?;
    if body.new_password == body.current_password
        || body.new_password.eq_ignore_ascii_case(&user.name)
    {
        return Err(BAD);
    }
    let hash: String = sqlx::query_scalar("SELECT password_hash FROM users WHERE id=?")
        .bind(&user.id)
        .fetch_one(&app.store.db)
        .await?;
    verify(&app, hash.clone(), body.current_password).await?;
    let replacement = encode(&app, body.new_password).await?;
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    user.validate(&mut tx, true).await?;
    if sqlx::query(
        "UPDATE users SET password_hash=?,must_change_password=0 WHERE id=? AND password_hash=?",
    )
    .bind(replacement)
    .bind(&user.id)
    .bind(hash)
    .execute(&mut *tx)
    .await?
    .rows_affected()
        != 1
    {
        return Err(STALE);
    }
    revoke(&mut tx, &user.id).await?;
    let (response, device) = issue(&app, &mut tx, browser, &user.id, body.remember).await?;
    tx.commit().await?;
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
async fn logout(State(app): State<App>, user: User) -> Api {
    let mut tx = app.store.db.begin().await?;
    sqlx::query("DELETE FROM web_sessions WHERE digest=? AND device_id=? AND user_id=?")
        .bind(&user.digest)
        .bind(&user.device)
        .bind(&user.id)
        .execute(&mut *tx)
        .await?;
    sqlx::query("UPDATE devices SET revoked_at=? WHERE id=? AND user_id=?")
        .bind(now())
        .bind(&user.device)
        .bind(&user.id)
        .execute(&mut *tx)
        .await?;
    tx.commit().await?;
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
    let r=sqlx::query("SELECT u.username,u.platform_role,s.device_id,s.digest,m.workspace_id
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
    })
}
