//! Owner-scoped Linux proposals. No host-key lookup, credentials, target
//! creation or network access belongs in this transaction.
use super::{Policy, label_text};
use crate::{
    auth::User,
    config,
    store::{id, now},
    trust::{Os, login_name},
    web::{Api, App, Fault, INVALID_BODY},
};
use axum::{
    Json,
    extract::{Path, State},
    http::StatusCode,
};
use serde::Deserialize;
use serde_json::json;
use sqlx::SqliteConnection;

const DIRECT: Fault = Fault(
    StatusCode::CONFLICT,
    "HTTP_409",
    "请通过 SSH 验证并直接连接运行环境。",
);
const CONFLICT: Fault = Fault(StatusCode::CONFLICT, "HTTP_409", "已达到登记数量上限。");
const INVALID: Fault = Fault(
    StatusCode::UNPROCESSABLE_ENTITY,
    "HTTP_422",
    "请检查名称、IP 地址、SSH 用户和 Socket 绝对路径。",
);

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub(crate) struct Proposal {
    label: String,
    address: String,
    port: u16,
    linux_user: String,
    socket_path: String,
}

impl Proposal {
    async fn record(
        &self,
        db: &mut SqliteConnection,
        user: &User,
        label: &str,
    ) -> Api<(String, bool)> {
        let addr = config::address(&self.address, self.port).map_err(|_| INVALID)?;
        login_name(&self.linux_user, Os::Linux).map_err(|_| INVALID)?;
        if !config::valid_socket_path(&self.socket_path) {
            return Err(INVALID);
        }
        if cfg!(windows)
            || Policy::load(db, CONFLICT)
                .await?
                .is_some_and(|p| p.conflicts(user, addr, &self.socket_path, &self.linux_user))
        {
            return Err(CONFLICT);
        }
        let existing = sqlx::query_as::<_, (String, bool)>(
            "SELECT id,1 AS approved FROM approved_bindings WHERE enabled=1
                AND workspace_id=?1 AND user_id=?2 AND address=?3 AND port=?4
                AND linux_user=?5 AND socket_path=?6
             UNION ALL
             SELECT id,0 FROM environment_requests
                WHERE workspace_id=?1 AND user_id=?2 AND address=?3 AND port=?4
                AND linux_user=?5 AND socket_path=?6
             ORDER BY approved DESC LIMIT 1",
        )
        .bind(&user.workspace)
        .bind(&user.id)
        .bind(&self.address)
        .bind(self.port)
        .bind(&self.linux_user)
        .bind(&self.socket_path)
        .fetch_optional(&mut *db)
        .await?;
        if let Some(row) = existing {
            return Ok(row);
        }
        let ident = id();
        let added = sqlx::query(
            "INSERT INTO environment_requests
                (id,workspace_id,user_id,label,address,port,linux_user,socket_path,created_at)
             SELECT ?,?,?,?,?,?,?,?,?
             WHERE (SELECT count(*) FROM environment_requests WHERE user_id=?)<100",
        )
        .bind(&ident)
        .bind(&user.workspace)
        .bind(&user.id)
        .bind(label)
        .bind(&self.address)
        .bind(self.port)
        .bind(&self.linux_user)
        .bind(&self.socket_path)
        .bind(now())
        .bind(&user.id)
        .execute(db)
        .await?;
        if added.rows_affected() != 1 {
            return Err(CONFLICT);
        }
        Ok((ident, false))
    }
}

pub(crate) async fn submit(State(app): State<App>, user: User, Json(form): Json<Proposal>) -> Api {
    if !(1..=120).contains(&form.label.chars().count())
        || !(1..=45).contains(&form.address.chars().count())
        || form.port == 0
        || !(1..=64).contains(&form.linux_user.chars().count())
        || !(2..=107).contains(&form.socket_path.chars().count())
    {
        return Err(INVALID_BODY);
    }
    if app.cfg.direct_only {
        return Err(DIRECT);
    }
    let label = label_text(&form.label).map_err(|_| INVALID)?;
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    user.validate(&mut tx, false).await?;
    let (ident, approved) = form.record(&mut tx, &user, &label).await?;
    sqlx::query(
        "INSERT INTO audit(user_id,device_id,action,object_id,outcome,created_at)
        VALUES(?,?,'environment.request',?,'success',?)",
    )
    .bind(&user.id)
    .bind(&user.device)
    .bind(&ident)
    .bind(now())
    .execute(&mut *tx)
    .await?;
    tx.commit().await?;
    Ok(Json(
        json!({"requestId":(!approved).then_some(&ident),"approvalId":approved.then_some(&ident)}),
    ))
}

pub(crate) async fn cancel(State(app): State<App>, user: User, Path(id): Path<String>) -> Api {
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    user.validate(&mut tx, false).await?;
    let removed =
        sqlx::query("DELETE FROM environment_requests WHERE id=? AND workspace_id=? AND user_id=?")
            .bind(&id)
            .bind(&user.workspace)
            .bind(&user.id)
            .execute(&mut *tx)
            .await?;
    if removed.rows_affected() != 1 {
        return Err(crate::web::MISSING);
    }
    sqlx::query(
        "INSERT INTO audit(user_id,device_id,action,object_id,outcome,created_at)
         VALUES(?,?,'environment.cancel',?,'success',?)",
    )
    .bind(&user.id)
    .bind(&user.device)
    .bind(&id)
    .bind(now())
    .execute(&mut *tx)
    .await?;
    tx.commit().await?;
    Ok(Json(json!({"accepted":true})))
}
