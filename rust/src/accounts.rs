//! Platform accounts and issuer-scoped ticket metadata. No target privileges
//! follow from the platform role.
use crate::{
    auth::{self, User},
    store::{self, now},
    web::{Api, App, BAD, Fault, INVALID_BODY},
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

mod lifecycle;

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

async fn tickets(State(app): State<App>, user: User) -> Api {
    admin(&user)?;
    let rows = sqlx::query(
        "SELECT id,username,kind,expires FROM account_tickets
         WHERE issuer=? AND expires>? AND username!='!o:' || id ORDER BY expires",
    )
    .bind(&user.id)
    .bind(now())
    .fetch_all(&app.store.db)
    .await?;
    user.recheck(&app).await?;
    let items: Vec<_> = rows
        .iter()
        .map(|row| {
            json!({
                "id": row.get::<String,_>("id"),
                "username": row.get::<String,_>("username"),
                "purpose": row.get::<String,_>("kind"),
                "expiresAt": row.get::<f64,_>("expires")
            })
        })
        .collect();
    Ok(Json(json!({"items":items})))
}

async fn open_invitations(State(app): State<App>, user: User) -> Api {
    admin(&user)?;
    let rows = sqlx::query(
        "SELECT id,expires FROM account_tickets
         WHERE issuer=? AND expires>? AND kind='invite' AND username='!o:' || id ORDER BY expires",
    )
    .bind(&user.id)
    .bind(now())
    .fetch_all(&app.store.db)
    .await?;
    user.recheck(&app).await?;
    let items: Vec<_> = rows
        .iter()
        .map(|row| {
            json!({
                "id": row.get::<String,_>("id"),
                "expiresAt": row.get::<f64,_>("expires")
            })
        })
        .collect();
    Ok(Json(json!({"items":items})))
}

// Issuance remains explicitly unsupported until redemption is available.
// Count only unexpired rows, never prune or reserve a name on a refused write.
#[derive(Deserialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
pub struct TicketRequest {
    username: String,
    purpose: String,
    expires_in_seconds: Option<Value>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
pub struct OpenRequest {
    expires_in_seconds: Option<Value>,
}

fn duration(purpose: &str, requested: Option<Value>) -> Api<u64> {
    match (purpose, requested) {
        ("recovery", None) => Ok(900),
        ("invite", None) => Ok(86400),
        ("invite", Some(value)) => value
            .as_u64()
            .filter(|n| (300..=30 * 86400).contains(n))
            .ok_or(BAD),
        _ => Err(BAD),
    }
}

async fn ticket_budget(
    db: &mut SqliteConnection,
    purpose: &str,
    username: Option<&str>,
) -> Api<()> {
    let row = sqlx::query(
        "SELECT count(*) AS active, count(*) FILTER (WHERE kind=? AND username=?) AS duplicate
         FROM account_tickets WHERE expires>?",
    )
    .bind(purpose)
    .bind(username)
    .bind(now())
    .fetch_one(db)
    .await?;
    if row.get::<i64, _>("duplicate") > 0 {
        return Err(conflict("该账号已有待使用凭据，请先撤销或等待过期。"));
    }
    if row.get::<i64, _>("active") >= 1000 {
        return Err(conflict("待使用凭据已达上限。"));
    }
    Ok(())
}

pub async fn pending_ticket(
    State(app): State<App>,
    user: User,
    input: Result<Json<TicketRequest>, JsonRejection>,
) -> Api {
    admin(&user)?;
    let Json(body) = input.map_err(|_| crate::stubs::UNAVAILABLE)?;
    if !(3..=40).contains(&body.username.chars().count()) {
        return Err(BAD);
    }
    let name = auth::normalize(&body.username)?;
    duration(&body.purpose, body.expires_in_seconds)?;
    let mut tx = app.store.db.begin().await?;
    user.validate(&mut tx, false).await?;
    ticket_budget(&mut tx, &body.purpose, Some(&name)).await?;
    Err(crate::stubs::UNAVAILABLE)
}

pub async fn pending_open(
    State(app): State<App>,
    user: User,
    input: Result<Json<OpenRequest>, JsonRejection>,
) -> Api {
    admin(&user)?;
    let Json(body) = input.map_err(|_| crate::stubs::UNAVAILABLE)?;
    duration("invite", body.expires_in_seconds)?;
    let mut tx = app.store.db.begin().await?;
    user.validate(&mut tx, false).await?;
    ticket_budget(&mut tx, "invite", None).await?;
    Err(crate::stubs::UNAVAILABLE)
}

pub fn routes() -> Router<App> {
    Router::new()
        .merge(lifecycle::routes())
        .route("/admin/users", get(users).post(create))
        .route("/admin/users/{id}", patch(change_user))
        .route("/admin/account-tickets", get(tickets))
        .route("/admin/open-invitations", get(open_invitations))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_integer_invitation_durations_within_bounds_are_valid() {
        assert_eq!(duration("invite", None).unwrap(), 86_400);
        assert_eq!(duration("recovery", None).unwrap(), 900);
        assert!(duration("recovery", Some(json!(900))).is_err());
        for seconds in [300, 2_592_000] {
            assert_eq!(duration("invite", Some(json!(seconds))).unwrap(), seconds);
        }
        for value in [
            json!(299),
            json!(2_592_001),
            json!(300.0),
            json!("300"),
            json!(true),
        ] {
            assert!(duration("invite", Some(value)).is_err());
        }
    }
}
