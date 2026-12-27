//! Platform accounts and issuer-scoped ticket metadata. No target privileges
//! follow from the platform role.
mod budget;
mod lifecycle;
mod recovery;
mod reset;
mod signup;
mod tickets;

use crate::{
    auth::{self, User},
    store::{self, now},
    web::{Api, App, Fault, INVALID_BODY},
};
use axum::{
    Json, Router,
    extract::{Path, State, rejection::JsonRejection},
    http::StatusCode,
    routing::{get, patch},
};
use serde::Deserialize;
use serde_json::{Value, json};
use sqlx::{Row, SqliteConnection, sqlite::SqliteRow};

fn admin(user: &User) -> Api<()> {
    if !user.admin {
        return Err(Fault(
            StatusCode::FORBIDDEN,
            "HTTP_403",
            "当前用户无管理权限。",
        ));
    }
    Ok(())
}

fn missing_user() -> Fault {
    Fault(StatusCode::NOT_FOUND, "HTTP_404", "用户不可用。")
}

fn conflict(message: &'static str) -> Fault {
    Fault(StatusCode::CONFLICT, "HTTP_409", message)
}

fn invalid(message: &'static str) -> Fault {
    Fault(StatusCode::UNPROCESSABLE_ENTITY, "HTTP_422", message)
}

fn canonical(name: &str) -> Api<String> {
    if !(3..=40).contains(&name.chars().count()) {
        return Err(INVALID_BODY);
    }
    auth::normalize(name).map_err(|_| invalid("用户名需为 3–40 位字母、数字、点、下划线或短横线。"))
}

fn user_view(row: &SqliteRow) -> Value {
    json!({
        "id":row.get::<String,_>("id"),
        "username":row.get::<String,_>("username"),
        "platformRole":row.get::<String,_>("platform_role"),
        "enabled":row.get::<bool,_>("enabled"),
        "createdAt":row.get::<f64,_>("created_at"),
        "mustChangePassword":row.get::<bool,_>("must_change_password"),
        "departed":row.get::<Option<f64>,_>("departed_at").is_some()
    })
}

async fn users(State(app): State<App>, user: User) -> Api {
    admin(&user)?;
    let rows = sqlx::query(
        "SELECT id,username,platform_role,enabled,created_at,must_change_password,departed_at
         FROM users ORDER BY username LIMIT 1000",
    )
    .fetch_all(&app.store.db)
    .await?;
    user.recheck(&app).await?;
    Ok(Json(
        json!({"items":rows.iter().map(user_view).collect::<Vec<_>>()}),
    ))
}

#[derive(Deserialize, Default)]
#[serde(rename_all = "lowercase")]
enum Role {
    #[default]
    User,
    Admin,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
struct NewUser {
    username: String,
    password: String,
    #[serde(default)]
    platform_role: Role,
}

async fn audit(
    db: &mut SqliteConnection,
    actor: &User,
    action: &'static str,
    subject: &str,
) -> Api<()> {
    sqlx::query(
        "INSERT INTO audit(user_id,device_id,action,object_id,outcome,created_at)
         VALUES(?,?,?,?,'success',?)",
    )
    .bind(&actor.id)
    .bind(&actor.device)
    .bind(action)
    .bind(subject)
    .bind(now())
    .execute(db)
    .await?;
    Ok(())
}

async fn create(
    State(app): State<App>,
    user: User,
    input: Result<Json<NewUser>, JsonRejection>,
) -> Api<(StatusCode, Json<Value>)> {
    admin(&user)?;
    let Json(body) = input.map_err(|_| INVALID_BODY)?;
    if !(3..=40).contains(&body.username.chars().count())
        || !(12..=256).contains(&body.password.chars().count())
    {
        return Err(INVALID_BODY);
    }
    if app.cfg.initial_password_policy == "random" {
        return Err(Fault(
            StatusCode::UNPROCESSABLE_ENTITY,
            "HTTP_422",
            "当前策略要求生成随机初始密码。",
        ));
    }
    let created = create_account(&app, &user, body).await?;
    Ok((StatusCode::CREATED, Json(created)))
}

async fn create_account(app: &App, user: &User, body: NewUser) -> Api<Value> {
    let name = auth::normalize(&body.username).map_err(|_| {
        Fault(
            StatusCode::UNPROCESSABLE_ENTITY,
            "HTTP_422",
            "用户名需为 3–40 位字母、数字、点、下划线或短横线。",
        )
    })?;
    let role = match body.platform_role {
        Role::User => "user",
        Role::Admin => "admin",
    };
    let hash = auth::encode(app, body.password).await?;
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    user.validate(&mut tx, false).await?;
    let count: i64 = sqlx::query_scalar("SELECT count(*) FROM users")
        .fetch_one(&mut *tx)
        .await?;
    if count >= 1000 {
        return Err(Fault(
            StatusCode::UNPROCESSABLE_ENTITY,
            "HTTP_422",
            "Codex RC user capacity reached.",
        ));
    }
    let account = store::insert_user(&mut tx, &name, &hash, role)
        .await
        .map_err(|err| match err {
            sqlx::Error::Database(ref e) if e.is_unique_violation() => conflict("用户名已存在。"),
            other => other.into(),
        })?;
    let data = sqlx::query("SELECT * FROM users WHERE id=?")
        .bind(&account)
        .fetch_one(&mut *tx)
        .await?;
    audit(&mut tx, user, "user.create", &account).await?;
    if role == "admin" {
        audit(&mut tx, user, "platform.promote", &account).await?;
    }
    tx.commit().await?;
    Ok(user_view(&data))
}

// All disruptive admin changes must call this inside their write transaction.
// The schema trigger alone accepts a backup admin still awaiting password change.
async fn require_other_ready_admin(db: &mut SqliteConnection, subject: &str) -> Api<()> {
    let ready: bool = sqlx::query_scalar(
        "SELECT EXISTS(SELECT 1 FROM users WHERE id!=? AND enabled=1 AND platform_role='admin'
          AND must_change_password=0 AND departed_at IS NULL)",
    )
    .bind(subject)
    .fetch_one(db)
    .await?;
    if !ready {
        return Err(conflict("至少保留一名已完成密码设置的启用管理员。"));
    }
    Ok(())
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct SetEnabled {
    enabled: bool,
}

async fn change_user(
    State(app): State<App>,
    user: User,
    Path(subject): Path<String>,
    input: Result<Json<SetEnabled>, JsonRejection>,
) -> Api {
    admin(&user)?;
    let Json(SetEnabled { enabled }) = input.map_err(|_| INVALID_BODY)?;
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    user.validate(&mut tx, false).await?;
    let row = sqlx::query("SELECT * FROM users WHERE id=?")
        .bind(&subject)
        .fetch_optional(&mut *tx)
        .await?
        .ok_or_else(missing_user)?;
    if enabled && row.get::<Option<f64>, _>("departed_at").is_some() {
        return Err(conflict("离职账号已关闭。"));
    }
    if enabled == row.get::<bool, _>("enabled") {
        tx.commit().await?;
        if !enabled {
            app.hub.stop_user(&subject)?;
        }
        return Ok(Json(user_view(&row)));
    }
    if !enabled && row.get::<String, _>("platform_role") == "admin" {
        require_other_ready_admin(&mut tx, &subject).await?;
    }
    let data = sqlx::query("UPDATE users SET enabled=? WHERE id=? RETURNING *")
        .bind(enabled)
        .bind(&subject)
        .fetch_one(&mut *tx)
        .await?;
    let action = if enabled {
        "user.enabled"
    } else {
        "user.disabled"
    };
    audit(&mut tx, &user, action, &subject).await?;
    if !enabled {
        auth::revoke(&mut tx, &subject).await?;
    }
    tx.commit().await?;
    if !enabled {
        app.hub.stop_user(&subject)?;
    }
    Ok(Json(user_view(&data)))
}

// Shared by temporary reset and credential recovery. Keep all changes in
// the caller's authorization and audit transaction.
async fn replace_password(
    db: &mut SqliteConnection,
    subject: &str,
    encoded: &str,
    temporary: bool,
) -> Api<()> {
    sqlx::query("DELETE FROM account_recovery WHERE user_id=?")
        .bind(subject)
        .execute(&mut *db)
        .await?;
    sqlx::query("UPDATE users SET password_hash=?,must_change_password=? WHERE id=?")
        .bind(encoded)
        .bind(temporary)
        .bind(subject)
        .execute(&mut *db)
        .await?;
    auth::revoke(db, subject).await
}

pub fn routes() -> Router<App> {
    Router::new()
        .merge(lifecycle::routes())
        .route("/admin/users", get(users).post(create))
        .route("/admin/users/{id}", patch(change_user))
        .merge(signup::routes())
        .merge(tickets::routes())
        .merge(recovery::routes())
        .merge(reset::routes())
}
