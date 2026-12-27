//! Administrator-only changes. Recheck the actor inside every write transaction.
//! Disconnect only the affected user, after the change and audit have committed.
use super::{
    NewUser, Role, admin, audit, conflict, create_account, missing_user, replace_password,
    require_other_ready_admin, user_view,
};
use crate::{
    auth::{self, User},
    crypto,
    store::now,
    web::{Api, App, Fault, INTERNAL, INVALID_BODY},
};
use axum::{
    Json, Router,
    extract::{Path, State, rejection::JsonRejection},
    http::StatusCode,
    routing::{patch, post},
};
use base64::{Engine, engine::general_purpose::URL_SAFE_NO_PAD};
use serde::Deserialize;
use serde_json::{Value, json};
use sqlx::{Row, SqliteConnection};
use zeroize::Zeroizing;

#[derive(Deserialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
struct Generated {
    username: String,
    #[serde(default)]
    platform_role: Role,
}

async fn generated(
    State(app): State<App>,
    user: User,
    input: Result<Json<Generated>, JsonRejection>,
) -> Api<(StatusCode, Json<Value>)> {
    admin(&user)?;
    let Json(body) = input.map_err(|_| INVALID_BODY)?;
    if !(3..=40).contains(&body.username.chars().count()) {
        return Err(INVALID_BODY);
    }
    let password = Zeroizing::new(URL_SAFE_NO_PAD.encode(crypto::random::<24>()));
    let account = create_account(
        &app,
        &user,
        NewUser {
            username: body.username,
            platform_role: body.platform_role,
            password: password.to_string(),
        },
    )
    .await?;
    user.recheck(&app).await?;
    Ok((
        StatusCode::CREATED,
        Json(json!({"user":account,"initialPassword":password.as_str()})),
    ))
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
struct SetRole {
    platform_role: Role,
}

async fn revoke_tickets(db: &mut SqliteConnection, subject: &str) -> Api<()> {
    sqlx::query("DELETE FROM account_tickets WHERE issuer=? OR subject=?")
        .bind(subject)
        .bind(subject)
        .execute(db)
        .await?;
    Ok(())
}

async fn change_role(
    State(app): State<App>,
    user: User,
    Path(subject): Path<String>,
    input: Result<Json<SetRole>, JsonRejection>,
) -> Api {
    admin(&user)?;
    let Json(body) = input.map_err(|_| INVALID_BODY)?;
    let (role, action) = match body.platform_role {
        Role::Admin => ("admin", "platform.promote"),
        Role::User => ("user", "platform.demote"),
    };
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    user.validate(&mut tx, false).await?;
    let row = sqlx::query("SELECT * FROM users WHERE id=?")
        .bind(&subject)
        .fetch_optional(&mut *tx)
        .await?
        .ok_or_else(missing_user)?;
    if !row.get::<bool, _>("enabled") || row.get::<Option<f64>, _>("departed_at").is_some() {
        return Err(conflict("仅可调整已启用且未离职的账号。"));
    }
    if row.get::<&str, _>("platform_role") == role {
        return Ok(Json(user_view(&row)));
    }
    if role == "admin" && row.get::<bool, _>("must_change_password") {
        return Err(conflict("该用户须先完成初始密码设置。"));
    }
    if role == "user" {
        require_other_ready_admin(&mut tx, &subject).await?;
    }
    let result = sqlx::query("UPDATE users SET platform_role=? WHERE id=? RETURNING *")
        .bind(role)
        .bind(&subject)
        .fetch_one(&mut *tx)
        .await?;
    auth::revoke(&mut tx, &subject).await?;
    revoke_tickets(&mut tx, &subject).await?;
    sqlx::query("DELETE FROM account_recovery WHERE user_id=?")
        .bind(&subject)
        .execute(&mut *tx)
        .await?;
    audit(&mut tx, &user, action, &subject).await?;
    tx.commit().await?;
    app.hub.stop_user(&subject)?;
    Ok(Json(user_view(&result)))
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Temporary {
    password: String,
}

async fn temporary_password(
    State(app): State<App>,
    user: User,
    Path(subject): Path<String>,
    input: Result<Json<Temporary>, JsonRejection>,
) -> Api {
    admin(&user)?;
    let Json(body) = input.map_err(|_| INVALID_BODY)?;
    let password = Zeroizing::new(body.password);
    if !(12..=256).contains(&password.chars().count()) {
        return Err(INVALID_BODY);
    }
    // Never hold a SQLite writer while computing the two password hashes.
    const CURRENT: &str = "SELECT username,password_hash,platform_role FROM users
                           WHERE id=? AND enabled=1 AND departed_at IS NULL";
    let snapshot: (String, String, String) = sqlx::query_as(CURRENT)
        .bind(&subject)
        .fetch_optional(&app.store.db)
        .await?
        .ok_or(Fault(
            StatusCode::NOT_FOUND,
            "HTTP_404",
            "仅可重设已启用账号的密码。",
        ))?;
    if auth::verify(&app, snapshot.1.clone(), password.to_string()).await? {
        return Err(Fault(
            StatusCode::UNPROCESSABLE_ENTITY,
            "HTTP_422",
            "新密码不能与当前密码相同。",
        ));
    }
    if auth::matches_username(&password, &snapshot.0) {
        return Err(Fault(
            StatusCode::UNPROCESSABLE_ENTITY,
            "HTTP_422",
            "新密码不能与当前密码或用户名相同。",
        ));
    }
    let hash = auth::encode(&app, password.to_string()).await?;
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    user.validate(&mut tx, false).await?;
    if sqlx::query_as(CURRENT)
        .bind(&subject)
        .fetch_optional(&mut *tx)
        .await?
        .as_ref()
        != Some(&snapshot)
    {
        return Err(conflict("账号状态已变化，请刷新后再试。"));
    }
    if snapshot.2 == "admin" {
        require_other_ready_admin(&mut tx, &subject).await?;
        sqlx::query("DELETE FROM account_tickets WHERE issuer=?")
            .bind(&subject)
            .execute(&mut *tx)
            .await?;
    }
    replace_password(&mut tx, &subject, &hash, true).await?;
    audit(&mut tx, &user, "account.password.temporary", &subject).await?;
    tx.commit().await?;
    app.hub.stop_user(&subject)?;
    Ok(Json(json!({"accepted":true})))
}

async fn offboard(State(app): State<App>, user: User, Path(subject): Path<String>) -> Api {
    admin(&user)?;
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    user.validate(&mut tx, false).await?;
    let mut row = sqlx::query("SELECT * FROM users WHERE id=?")
        .bind(&subject)
        .fetch_optional(&mut *tx)
        .await?
        .ok_or(Fault(
            StatusCode::NOT_FOUND,
            "HTTP_404",
            "运行环境或登记记录不可用。",
        ))?;
    if row.get::<Option<f64>, _>("departed_at").is_none() {
        if row.get::<&str, _>("platform_role") == "admin" {
            require_other_ready_admin(&mut tx, &subject).await?;
        }
        let departed = now();
        row = sqlx::query(
            "UPDATE users SET enabled=0,departed_at=?,password_hash='!departed',
                platform_role='user' WHERE id=? RETURNING *",
        )
        .bind(departed)
        .bind(&subject)
        .fetch_one(&mut *tx)
        .await?;
        auth::revoke(&mut tx, &subject).await?;
        revoke_tickets(&mut tx, &subject).await?;
        sqlx::query(
            "UPDATE central_operations SET state='unknown',updated_at=?
            WHERE user_id=? AND state IN ('submitting','awaiting_confirmation')",
        )
        .bind(departed)
        .bind(&subject)
        .execute(&mut *tx)
        .await?;
        // Keep historical records. Remove credentials before the grants they reference.
        for statement in [
            "DELETE FROM environment_requests WHERE user_id=?",
            "UPDATE approved_bindings SET enabled=0 WHERE user_id=? AND enabled=1",
            "UPDATE targets SET status='disabled' WHERE workspace_id IN
             (SELECT id FROM workspaces WHERE owner_id=?) AND status!='disabled'",
            "DELETE FROM target_passwords WHERE user_id=?",
            "DELETE FROM target_credentials WHERE user_id=?",
            "DELETE FROM target_grants WHERE user_id=?",
        ] {
            sqlx::query(statement)
                .bind(&subject)
                .execute(&mut *tx)
                .await?;
        }
        sqlx::query("INSERT INTO revocations VALUES('departure',?,?)")
            .bind(&subject)
            .bind(departed)
            .execute(&mut *tx)
            .await?;
        audit(&mut tx, &user, "user.offboard", &subject).await?;
    }
    // A client disconnect during COMMIT must not leave transports running
    // after a successful departure. A failed commit must not stop anything.
    app.tasks
        .requests
        .clone()
        .spawn(async move {
            tx.commit().await?;
            app.hub.stop_user(&subject)?;
            Ok(Json(user_view(&row)))
        })
        .await
        .map_err(|_| INTERNAL)?
}

pub(super) fn routes() -> Router<App> {
    Router::new()
        .route("/admin/users/generated", post(generated))
        .route("/admin/users/{id}/role", patch(change_role))
        .route(
            "/admin/users/{id}/temporary-password",
            post(temporary_password),
        )
        .route("/admin/users/{id}/offboard", post(offboard))
}
