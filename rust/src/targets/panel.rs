//! Registration records are scoped to an owner, even before a target exists.
//! Listing these rows must never load credentials or initiate a connection.
use super::{Policy, permits};
use crate::{
    auth::User,
    trust::{Os, Pin},
    web::{Api, App, MISSING},
};
use axum::{Json, extract::State};
use serde_json::{Value, json};
use sqlx::{Row, sqlite::SqliteRow};

fn endpoint(row: &SqliteRow) -> Api<Value> {
    Ok(json!({
        "id": row.try_get::<&str,_>("id")?,
        "label": row.try_get::<&str,_>("label")?,
        "address": row.try_get::<&str,_>("address")?,
        "port": row.try_get::<u16,_>("port")?,
        "linuxUser": row.try_get::<&str,_>("linux_user")?,
        "socketPath": row.try_get::<&str,_>("socket_path")?,
    }))
}

pub(crate) async fn requests(State(app): State<App>, user: User) -> Api {
    let mut tx = app.store.db.begin().await?;
    user.validate(&mut tx, false).await?;
    let rows = sqlx::query(
        "SELECT id,label,address,port,linux_user,socket_path FROM environment_requests
         WHERE user_id=? AND workspace_id=? ORDER BY created_at,id",
    )
    .bind(&user.id)
    .bind(&user.workspace)
    .fetch_all(&mut *tx)
    .await?;
    let items = rows.iter().map(endpoint).collect::<Api<Vec<_>>>()?;
    tx.commit().await?;
    Ok(Json(json!({"items":items})))
}

pub(crate) async fn bindings(State(app): State<App>, user: User) -> Api {
    let mut tx = app.store.db.begin().await?;
    user.validate(&mut tx, false).await?;
    let policy = Policy::load(&mut tx, MISSING).await?;
    let rows = sqlx::query(
        "SELECT b.*,c.socket_id FROM approved_bindings b
         LEFT JOIN targets t ON t.id=b.target_id AND t.workspace_id=b.workspace_id
         LEFT JOIN socket_claims c ON c.binding_id=b.id
         WHERE b.workspace_id=? AND b.user_id=? AND b.enabled=1
         AND (b.target_id IS NULL OR t.kind='ssh') ORDER BY b.label,b.id",
    )
    .bind(&user.workspace)
    .bind(&user.id)
    .fetch_all(&mut *tx)
    .await?;
    let mut items = Vec::new();
    for row in rows {
        if !permits(&policy, &user, &row)? {
            continue;
        }
        let mut item = endpoint(&row)?;
        let os = match row.try_get::<&str, _>("socket_path")? {
            "windows-default" => Os::Windows,
            socket if socket.starts_with("macos-default:") || socket == "macos-default" => {
                item["socketPath"] = json!("macos-default");
                Os::Macos
            }
            _ => Os::Linux,
        };
        let pin = Pin::parse(os, row.try_get("host_key")?).map_err(|_| MISSING)?;
        item["sshPlatform"] = json!(os);
        item["hostFingerprint"] = json!(pin.fingerprint()?);
        item["targetId"] = json!(row.try_get::<Option<&str>, _>("target_id")?);
        items.push(item);
    }
    tx.commit().await?;
    Ok(Json(json!({"items":items})))
}
