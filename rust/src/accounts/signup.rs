//! Invitation and public sign-up share the same ordinary user, workspace and
//! name reservations. Neither path creates a device or assigns an SSH grant.
use super::{canonical, conflict, invalid};
use crate::{
    auth, crypto,
    store::{self, now},
    web::{Api, App, Fault, INVALID_BODY},
};
use axum::{
    Json, Router,
    extract::{ConnectInfo, State, rejection::JsonRejection},
    http::StatusCode,
    routing::post,
};
use serde::Deserialize;
use serde_json::{Value, json};
use sqlx::SqliteConnection;
use std::net::SocketAddr;
use zeroize::Zeroizing;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Registration {
    username: String,
    password: String,
}

pub(super) async fn insert(
    db: &mut SqliteConnection,
    name: &str,
    encoded: &str,
    invitation: Option<&str>,
) -> Api<String> {
    let count: i64 = sqlx::query_scalar("SELECT count(*) FROM users")
        .fetch_one(&mut *db)
        .await?;
    if count >= 1000 {
        return Err(conflict("用户数量已达上限。"));
    }
    let reserved = sqlx::query(
        "SELECT 1 FROM users WHERE username=? UNION ALL
         SELECT 1 FROM account_tickets WHERE kind='invite' AND username=?
           AND id IS NOT ? AND expires>? LIMIT 1",
    )
    .bind(name)
    .bind(name)
    .bind(invitation)
    .bind(now())
    .fetch_optional(&mut *db)
    .await?
    .is_some();
    if reserved {
        return Err(conflict(if invitation.is_some() {
            "此用户名不可用，请选择其他用户名。"
        } else {
            "此用户名不可用。"
        }));
    }
    let subject = store::insert_user(db, name, encoded, "user").await?;
    // The user chose this password, unlike a temporary admin-issued password.
    sqlx::query("UPDATE users SET must_change_password=0 WHERE id=?")
        .bind(&subject)
        .execute(db)
        .await?;
    Ok(subject)
}

async fn register(
    State(app): State<App>,
    ConnectInfo(peer): ConnectInfo<SocketAddr>,
    input: Result<Json<Registration>, JsonRejection>,
) -> Api<(StatusCode, Json<Value>)> {
    let Json(body) = input.map_err(|_| INVALID_BODY)?;
    if !(3..=40).contains(&body.username.chars().count())
        || !(12..=256).contains(&body.password.chars().count())
    {
        return Err(INVALID_BODY);
    }
    if !app.cfg.public_registration {
        return Err(Fault(StatusCode::NOT_FOUND, "HTTP_404", "自助注册未开放。"));
    }
    let name = canonical(&body.username)?;
    app.limits
        .take_group(
            [
                ("registration".into(), 20),
                (
                    app.store
                        .keys
                        .digest("register-source", &peer.ip().to_string()),
                    5,
                ),
            ],
            60,
        )
        .map_err(|e| auth::rate_error(e, "请求次数过多，请稍后重试。"))?;
    if auth::matches_username(&body.password, &name) {
        return Err(invalid("新密码不能与当前密码或用户名相同。"));
    }
    let encoded = auth::encode(&app, body.password).await?;
    let code = Zeroizing::new(crypto::token());
    let digest = app.store.keys.account_digest("self-recovery", &code);
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    let user = insert(&mut tx, &name, &encoded, None).await?;
    sqlx::query("INSERT INTO account_recovery(user_id,code_digest) VALUES(?,?)")
        .bind(&user)
        .bind(digest)
        .execute(&mut *tx)
        .await?;
    sqlx::query("INSERT INTO audit(action,object_id,outcome,created_at) VALUES('account.register',?,'success',?)")
        .bind(&user).bind(now()).execute(&mut *tx).await?;
    tx.commit().await?;
    Ok((
        StatusCode::CREATED,
        Json(json!({"method":"code","code":code.as_str(),"question":null})),
    ))
}

pub(super) fn routes() -> Router<App> {
    Router::new().route("/auth/register", post(register))
}
