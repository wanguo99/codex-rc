//! One-use directed and open invitations, and admin-assisted password resets.
use super::{admin, audit, conflict, replace_password};
use crate::{
    auth::{self, User},
    crypto,
    store::{self, id, now},
    web::{Api, App, Fault, INTERNAL, INVALID_BODY},
};
use axum::{
    Json, Router,
    extract::{ConnectInfo, Path, State, rejection::JsonRejection},
    http::StatusCode,
    routing::{delete, get, post},
};
use serde::Deserialize;
use serde_json::{Value, json};
use sqlx::{Row, SqliteConnection};
use std::net::SocketAddr;
use zeroize::Zeroizing;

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

#[derive(Deserialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
struct TicketRequest {
    username: String,
    purpose: String,
    expires_in_seconds: Option<u64>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
struct OpenRequest {
    expires_in_seconds: Option<u64>,
}

fn duration(purpose: &str, requested: Option<u64>) -> Api<u64> {
    if requested.is_some_and(|n| !(300..=30 * 86400).contains(&n)) {
        return Err(INVALID_BODY);
    }
    match (purpose, requested) {
        ("recovery", None) => Ok(900),
        ("recovery", Some(_)) => Err(invalid("恢复码固定有效 15 分钟。")),
        ("invite", duration) => Ok(duration.unwrap_or(86400)),
        _ => Err(INVALID_BODY),
    }
}

// Expired rows were already pruned within the same issuance transaction.
async fn ticket_budget(db: &mut SqliteConnection, purpose: &str, username: &str) -> Api<()> {
    let row = sqlx::query(
        "SELECT count(*) AS active, count(*) FILTER (WHERE kind=? AND username=?) AS duplicate
         FROM account_tickets",
    )
    .bind(purpose)
    .bind(username)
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

fn invalid(message: &'static str) -> Fault {
    Fault(StatusCode::UNPROCESSABLE_ENTITY, "HTTP_422", message)
}
fn canonical(name: &str) -> Api<String> {
    if !(3..=40).contains(&name.chars().count()) {
        return Err(INVALID_BODY);
    }
    auth::normalize(name).map_err(|_| invalid("用户名需为 3–40 位字母、数字、点、下划线或短横线。"))
}

async fn issue(
    app: &App,
    user: &User,
    name: Option<String>,
    purpose: &str,
    seconds: u64,
) -> Api<(StatusCode, Json<Value>)> {
    let ticket = id();
    let reserved = name.clone().unwrap_or_else(|| format!("!o:{ticket}"));
    let code = Zeroizing::new(crypto::token());
    let digest = app.store.keys.account_digest(purpose, &code);
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    user.validate(&mut tx, false).await?;
    let time = now();
    let expires = time + seconds as f64;
    sqlx::query("DELETE FROM account_tickets WHERE expires<=?")
        .bind(time)
        .execute(&mut *tx)
        .await?;
    let target = sqlx::query("SELECT id,enabled,platform_role FROM users WHERE username=?")
        .bind(&name)
        .fetch_optional(&mut *tx)
        .await?;
    let subject = match (purpose, target) {
        ("invite", Some(_)) => return Err(conflict("用户名已存在。")),
        ("invite", None) => None,
        ("recovery", Some(row))
            if row.get::<bool, _>("enabled") && row.get::<&str, _>("platform_role") == "user" =>
        {
            Some(row.get::<String, _>("id"))
        }
        _ => return Err(conflict("仅可恢复已启用的普通账号。")),
    };
    ticket_budget(&mut tx, purpose, &reserved).await?;
    sqlx::query("INSERT INTO account_tickets(id,kind,username,subject,issuer,digest,expires) VALUES(?,?,?,?,?,?,?)")
        .bind(&ticket).bind(purpose).bind(reserved).bind(subject).bind(&user.id).bind(digest).bind(expires)
        .execute(&mut *tx).await?;
    let action = if purpose == "invite" {
        "account.invite.issue"
    } else {
        "account.recovery.issue"
    };
    audit(&mut tx, user, action, &ticket).await?;
    tx.commit().await?;
    user.recheck(app).await?;
    let mut response = json!({"id":ticket,"expiresAt":expires,"code":code.as_str()});
    if let Some(username) = name {
        response["username"] = json!(username);
        response["purpose"] = json!(purpose);
    }
    Ok((StatusCode::CREATED, Json(response)))
}

async fn directed(
    State(app): State<App>,
    user: User,
    input: Result<Json<TicketRequest>, JsonRejection>,
) -> Api<(StatusCode, Json<Value>)> {
    admin(&user)?;
    let Json(body) = input.map_err(|_| INVALID_BODY)?;
    let name = canonical(&body.username)?;
    let seconds = duration(&body.purpose, body.expires_in_seconds)?;
    issue(&app, &user, Some(name), &body.purpose, seconds).await
}

async fn open(
    State(app): State<App>,
    user: User,
    input: Result<Json<OpenRequest>, JsonRejection>,
) -> Api<(StatusCode, Json<Value>)> {
    admin(&user)?;
    let Json(body) = input.map_err(|_| INVALID_BODY)?;
    let seconds = duration("invite", body.expires_in_seconds)?;
    issue(&app, &user, None, "invite", seconds).await
}

async fn revoke(State(app): State<App>, user: User, Path(ticket): Path<String>) -> Api {
    admin(&user)?;
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    user.validate(&mut tx, false).await?;
    let purpose: String =
        sqlx::query_scalar("DELETE FROM account_tickets WHERE id=? AND issuer=? RETURNING kind")
            .bind(&ticket)
            .bind(&user.id)
            .fetch_optional(&mut *tx)
            .await?
            .ok_or(Fault(
                StatusCode::NOT_FOUND,
                "HTTP_404",
                "一次性凭据不可用。",
            ))?;
    let action = if purpose == "invite" {
        "account.invite.revoke"
    } else {
        "account.recovery.revoke"
    };
    audit(&mut tx, &user, action, &ticket).await?;
    tx.commit().await?;
    Ok(Json(json!({"accepted":true})))
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Consume {
    username: String,
    purpose: String,
    code: String,
    password: String,
}

const INVALID_TICKET: Fault = Fault(
    StatusCode::FORBIDDEN,
    "HTTP_403",
    "一次性凭据无效或已过期。",
);

#[derive(PartialEq)]
struct Ticket {
    id: String,
    reserved: String,
    subject: Option<String>,
    issuer: String,
    expires: f64,
    password: Option<String>,
}

async fn lookup(db: &mut SqliteConnection, name: &str, purpose: &str, digest: &str) -> Api<Ticket> {
    let row = sqlx::query(
        "SELECT t.id,t.username,t.subject,t.issuer,t.expires,u.password_hash FROM account_tickets t
        JOIN users a ON a.id=t.issuer AND a.enabled=1 AND a.platform_role='admin'
        LEFT JOIN users u ON u.id=t.subject AND u.enabled=1
        WHERE (t.username=? OR (t.kind='invite' AND t.username='!o:' || t.id))
        AND t.kind=? AND t.digest=? AND t.expires>?
        AND (t.kind='invite' OR (u.username=t.username AND u.platform_role='user'))",
    )
    .bind(name)
    .bind(purpose)
    .bind(digest)
    .bind(now())
    .fetch_optional(db)
    .await?
    .ok_or(INVALID_TICKET)?;
    Ok(Ticket {
        id: row.get("id"),
        reserved: row.get("username"),
        subject: row.get("subject"),
        issuer: row.get("issuer"),
        expires: row.get("expires"),
        password: row.get("password_hash"),
    })
}

async fn accept_invite(
    db: &mut SqliteConnection,
    name: &str,
    encoded: &str,
    ticket: &str,
) -> Api<String> {
    let count: i64 = sqlx::query_scalar("SELECT count(*) FROM users")
        .fetch_one(&mut *db)
        .await?;
    if count >= 1000 {
        return Err(conflict("用户数量已达上限。"));
    }
    let occupied=sqlx::query(
        "SELECT 1 FROM users WHERE username=? UNION ALL
        SELECT 1 FROM account_tickets WHERE kind='invite' AND username=? AND id!=? AND expires>? LIMIT 1"
    ).bind(name).bind(name).bind(ticket).bind(now()).fetch_optional(&mut *db).await?.is_some();
    if occupied {
        return Err(conflict("此用户名不可用，请选择其他用户名。"));
    }
    let subject = store::insert_user(db, name, encoded, "user").await?;
    // Unlike an admin-created password, this password was chosen by the user.
    sqlx::query("UPDATE users SET must_change_password=0 WHERE id=?")
        .bind(&subject)
        .execute(db)
        .await?;
    Ok(subject)
}

async fn consume(
    State(app): State<App>,
    ConnectInfo(peer): ConnectInfo<SocketAddr>,
    input: Result<Json<Consume>, JsonRejection>,
) -> Api {
    let Json(body) = input.map_err(|_| INVALID_BODY)?;
    let code = Zeroizing::new(body.code);
    if !(32..=128).contains(&code.chars().count())
        || !(12..=256).contains(&body.password.chars().count())
        || !matches!(body.purpose.as_str(), "invite" | "recovery")
    {
        return Err(INVALID_BODY);
    }
    let name = canonical(&body.username)?;
    auth::limit(&app, &name, peer)?;
    let digest = app.store.keys.account_digest(&body.purpose, &code);
    let before = lookup(
        &mut *app.store.db.acquire().await?,
        &name,
        &body.purpose,
        &digest,
    )
    .await?;
    if let Some(hash) = &before.password
        && auth::verify(&app, hash.clone(), body.password.clone()).await?
    {
        return Err(invalid("新密码不能与当前密码相同。"));
    }
    if auth::matches_username(&body.password, &name) {
        return Err(invalid("新密码不能与当前密码或用户名相同。"));
    }
    let encoded = auth::encode(&app, body.password).await?;
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    if before != lookup(&mut tx, &name, &body.purpose, &digest).await? {
        return Err(INVALID_TICKET);
    }
    let (subject, action) = if body.purpose == "invite" {
        (
            accept_invite(&mut tx, &name, &encoded, &before.id).await?,
            "account.invite.consume",
        )
    } else {
        let subject = before.subject.ok_or(INTERNAL)?;
        replace_password(&mut tx, &subject, &encoded, false).await?;
        (subject, "account.recovery.consume")
    };
    // Schema 25 may already have removed the same ticket on user creation or
    // password change. The exclusive transaction and second lookup decide who won.
    sqlx::query("DELETE FROM account_tickets WHERE id=?")
        .bind(before.id)
        .execute(&mut *tx)
        .await?;
    sqlx::query("INSERT INTO audit(action,object_id,outcome,created_at) VALUES(?,?,'success',?)")
        .bind(action)
        .bind(&subject)
        .bind(now())
        .execute(&mut *tx)
        .await?;
    tx.commit().await?;
    if body.purpose == "recovery" {
        app.hub.stop_user(&subject)?;
    }
    Ok(Json(json!({"accepted":true})))
}

pub(super) fn routes() -> Router<App> {
    Router::new()
        .route("/admin/account-tickets", get(tickets).post(directed))
        .route("/admin/open-invitations", get(open_invitations).post(open))
        .route("/admin/account-tickets/{ticket_id}", delete(revoke))
        .route("/auth/account-tickets/consume", post(consume))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_integer_invitation_durations_within_bounds_are_valid() {
        assert_eq!(duration("invite", None).unwrap(), 86_400);
        assert_eq!(duration("recovery", None).unwrap(), 900);
        assert!(duration("recovery", Some(900)).is_err());
        for seconds in [300, 2_592_000] {
            assert_eq!(duration("invite", Some(seconds)).unwrap(), seconds);
        }
        for seconds in [299, 2_592_001] {
            assert!(duration("invite", Some(seconds)).is_err());
        }
        for value in [json!(300.0), json!("300"), json!(true)] {
            assert!(
                serde_json::from_value::<OpenRequest>(json!({"expiresInSeconds":value})).is_err()
            );
        }
    }
}
