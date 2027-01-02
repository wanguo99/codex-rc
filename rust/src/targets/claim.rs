//! POST /targets attaches one enabled approval. It never dials SSH or adds a
//! host pin. Manual and direct deployments both support the API. Only the
//! workspace owner of the immutable approval can claim it.
use super::{Policy, Summary, VISIBLE, insert_target, ownership, permits};
use crate::{
    auth::User,
    store::{id, now},
    web::{Api, App, Fault, INVALID_BODY, MISSING},
};
use axum::{Json, extract::State, http::StatusCode};
use serde::Deserialize;
use sqlx::{Row, SqliteConnection};

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub(crate) struct Claim {
    approval_id: String,
}

async fn claim(db: &mut SqliteConnection, user: &User, approval: &str) -> Api<Summary> {
    user.validate(db, false).await?;
    let policy = Policy::load(db, MISSING).await?;
    let binding = sqlx::query(
        "SELECT b.*,c.socket_id FROM approved_bindings b
        LEFT JOIN socket_claims c ON c.binding_id=b.id
        WHERE b.id=? AND b.user_id=? AND b.workspace_id=? AND b.enabled=1",
    )
    .bind(approval)
    .bind(&user.id)
    .bind(&user.workspace)
    .fetch_one(&mut *db)
    .await?;
    if !permits(&policy, user, &binding)? {
        return Err(MISSING);
    }
    let target = if let Some(existing) = binding.try_get::<Option<String>, _>("target_id")? {
        existing
    } else {
        let (_, targets) = ownership::counts(db, user).await?;
        if targets >= ownership::LIMIT {
            return Err(Fault(
                StatusCode::CONFLICT,
                "HTTP_409",
                "已达到环境数量上限。",
            ));
        }
        let target = id();
        insert_target(db, user, &target, binding.try_get("label")?, now()).await?;
        let attached = sqlx::query(
            "UPDATE approved_bindings SET target_id=?
             WHERE id=? AND workspace_id=? AND user_id=? AND enabled=1 AND target_id IS NULL",
        )
        .bind(&target)
        .bind(approval)
        .bind(&user.workspace)
        .bind(&user.id)
        .execute(&mut *db)
        .await?;
        if attached.rows_affected() != 1 {
            return Err(MISSING);
        }
        target
    };

    // A previous claim is idempotent only while this same target and owner
    // grant remain available. A visible read-only summary is insufficient.
    let row = sqlx::query(VISIBLE)
        .bind(&user.id)
        .bind(&user.workspace)
        .bind(&target)
        .fetch_one(&mut *db)
        .await?;
    let summary = Summary::decode(row)?;
    if summary.binding_id.as_deref() != Some(approval) {
        return Err(MISSING);
    }
    sqlx::query(
        "INSERT INTO audit(user_id,device_id,action,object_id,outcome,created_at)
         VALUES(?,?,'target.claim',?,'success',?)",
    )
    .bind(&user.id)
    .bind(&user.device)
    .bind(&target)
    .bind(now())
    .execute(db)
    .await?;
    Ok(summary)
}

pub(crate) async fn submit(State(app): State<App>, user: User, Json(form): Json<Claim>) -> Api {
    if !(1..=64).contains(&form.approval_id.chars().count()) {
        return Err(INVALID_BODY);
    }
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    let summary = claim(&mut tx, &user, &form.approval_id).await?;
    tx.commit().await?;
    Ok(Json(app.hub.summary(&user, &summary)?))
}
