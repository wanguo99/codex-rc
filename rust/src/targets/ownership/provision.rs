//! Operator actions are independent of HTTP sessions and never open a channel.
//! Both verify existing state and hold the instance lock until the transaction ends.
use super::{Policy, inspect};
use crate::{
    auth,
    config::{Config, address, valid_socket_path},
    store::{self, Store},
    targets::label_text,
    trust::{self, Binding, Os, Pin, login_name},
    web::MISSING,
};
use anyhow::{Context, Result, ensure};
use sqlx::{Row, SqliteConnection};
use std::{
    collections::HashMap,
    path::{Path, PathBuf},
};

#[derive(clap::Args)]
pub(crate) struct Approval {
    #[arg(long)]
    user: String,
    #[arg(long)]
    label: Option<String>,
    #[arg(long)]
    address: String,
    #[arg(long, default_value_t = 22)]
    port: u16,
    #[arg(long)]
    linux_user: String,
    #[arg(long)]
    socket_path: Option<String>,
    #[arg(long)]
    host_key_file: PathBuf,
}

impl Approval {
    pub(crate) async fn run(self, cfg: &Config) -> Result<String> {
        let name = auth::normalize(&self.user)
            .ok()
            .context("Invalid Web user")?;
        let login = login_name(&self.linux_user, Os::Linux)
            .ok()
            .context("Invalid SSH account")?;
        let addr = address(&self.address, self.port)?;
        let socket = self.socket_path.unwrap_or_else(|| Os::Linux.socket(&login));
        ensure!(valid_socket_path(&socket), "Invalid Linux socket path");
        let label = label_text(
            &self
                .label
                .unwrap_or_else(|| format!("{login}@{}", addr.ip())),
        )
        .ok()
        .context("Invalid label")?;
        let pin = trust::public_pin(&self.host_key_file)?;
        let binding = Binding::approved(store::id(), addr, pin, login, socket);
        let (_lock, db, mut tx) = Store::target_write(cfg).await?;
        let (owner, workspace): (String, String) = sqlx::query_as(
            "SELECT u.id,w.id FROM users u JOIN workspaces w ON w.owner_id=u.id
             WHERE u.enabled=1 AND u.username=?",
        )
        .bind(name)
        .fetch_optional(&mut *tx)
        .await?
        .context("RC account unavailable")?;
        let id = approve(&mut tx, &owner, &workspace, &label, &binding).await?;
        sqlx::query("INSERT INTO audit(action,object_id,outcome,created_at) VALUES('binding.approve',?,'success',?)")
            .bind(&id).bind(store::now()).execute(&mut *tx).await?;
        tx.commit().await?;
        db.close().await;
        Ok(id)
    }
}

async fn approve(
    db: &mut SqliteConnection,
    owner: &str,
    workspace: &str,
    label: &str,
    b: &Binding,
) -> Result<String> {
    let policy = Policy::load(db, MISSING)
        .await
        .ok()
        .context("Invalid ownership inventory")?;
    let claim = if let Some(p) = &policy {
        let socket = p
            .socket((owner, workspace), b.addr, &b.pin.key, &b.socket, &b.login)
            .context("Socket ownership not verified")?;
        let existing: Option<(String, String, String)> = sqlx::query_as(
            "SELECT b.id,b.user_id,b.workspace_id FROM socket_claims c
             JOIN approved_bindings b ON b.id=c.binding_id WHERE c.socket_id=? AND b.enabled=1",
        )
        .bind(socket)
        .fetch_optional(&mut *db)
        .await?;
        if let Some((id, user, space)) = existing {
            ensure!(
                user == owner && space == workspace,
                "Socket ownership conflict"
            );
            return Ok(id);
        }
        Some(socket)
    } else {
        None
    };
    let ip = b.addr.ip().to_string();
    let mut matched = None;
    for row in sqlx::query(
        "SELECT * FROM approved_bindings WHERE enabled=1 AND socket_path=?
         AND ((address=? AND port=?) OR substr(host_key,1,80)=?)",
    )
    .bind(&b.socket)
    .bind(&ip)
    .bind(b.addr.port())
    .bind(&b.pin.key)
    .fetch_all(&mut *db)
    .await?
    {
        ensure!(
            row.try_get::<&str, _>("address")? == ip
                && row.try_get::<u16, _>("port")? == b.addr.port()
                && row.try_get::<&str, _>("linux_user")? == b.login
                && Pin::parse(Os::Linux, row.try_get("host_key")?)? == b.pin,
            "Conflicting SSH binding"
        );
        if row.try_get::<&str, _>("user_id")? == owner
            && row.try_get::<&str, _>("workspace_id")? == workspace
        {
            ensure!(
                claim.is_none() && matched.is_none(),
                "Unverified or duplicate binding"
            );
            matched = Some(row.try_get("id")?);
        }
    }
    if let Some(id) = matched {
        return Ok(id);
    }
    let added=sqlx::query(
        "INSERT INTO approved_bindings
         (id,workspace_id,user_id,label,address,port,linux_user,socket_path,host_key,enabled,target_id,created_at)
         SELECT ?,?,?,?,?,?,?,?,?,1,NULL,?
         WHERE (SELECT count(*) FROM approved_bindings WHERE user_id=? AND enabled=1)<128",
    ).bind(&b.id).bind(workspace).bind(owner).bind(label)
        .bind(&ip).bind(b.addr.port()).bind(&b.login).bind(&b.socket).bind(&b.pin.key)
        .bind(store::now()).bind(owner).execute(&mut *db).await?;
    ensure!(added.rows_affected() == 1, "Approval capacity reached");
    if let Some(socket) = claim {
        insert_claim(db, socket, &b.id).await?;
    }
    clear_request(db, workspace, owner, b).await?;
    Ok(b.id.clone())
}

pub(super) async fn clear_request(
    db: &mut SqliteConnection,
    workspace: &str,
    owner: &str,
    b: &Binding,
) -> sqlx::Result<()> {
    sqlx::query(
        "DELETE FROM environment_requests WHERE workspace_id=? AND user_id=?
                 AND address=? AND port=? AND linux_user=? AND socket_path=?",
    )
    .bind(workspace)
    .bind(owner)
    .bind(b.addr.ip().to_string())
    .bind(b.addr.port())
    .bind(&b.login)
    .bind(&b.socket)
    .execute(db)
    .await?;
    Ok(())
}

pub(super) async fn insert_claim(
    db: &mut SqliteConnection,
    socket: &str,
    id: &str,
) -> sqlx::Result<()> {
    sqlx::query("INSERT INTO socket_claims(socket_id,binding_id) VALUES(?,?)")
        .bind(socket)
        .bind(id)
        .execute(db)
        .await?;
    Ok(())
}

pub(crate) async fn activate(config: &Config, manifest: &Path, hosts: &Path) -> Result<()> {
    let (policy, data) = Policy::from_files(manifest, hosts)?;
    let mut pins = policy
        .hosts
        .iter()
        .map(|(addr, (_, key))| (addr.ip().to_string(), addr.port(), key))
        .collect::<Vec<_>>();
    pins.sort_unstable();
    let (_lock, db, mut tx) = Store::target_write(config).await?;
    for owner in &policy.owners {
        let valid: bool =
            sqlx::query_scalar("SELECT EXISTS(SELECT 1 FROM workspaces WHERE id=? AND owner_id=?)")
                .bind(&owner.workspace_id)
                .bind(&owner.user_id)
                .fetch_one(&mut *tx)
                .await?;
        ensure!(valid, "Unknown inventory owner or workspace");
    }
    let report = inspect::assess(&mut tx, Some(&policy)).await?;
    let old: HashMap<String, String> =
        sqlx::query_as("SELECT binding_id,socket_id FROM socket_claims")
            .fetch_all(&mut *tx)
            .await?
            .into_iter()
            .collect();
    sqlx::query("DELETE FROM socket_claims")
        .execute(&mut *tx)
        .await?;
    sqlx::query(
        "INSERT INTO socket_policy(id,revision,inventory,pins) VALUES(1,?,?,?)
         ON CONFLICT(id) DO UPDATE SET revision=excluded.revision,inventory=excluded.inventory,pins=excluded.pins")
        .bind(&policy.revision).bind(data).bind(serde_json::to_string(&pins)?).execute(&mut *tx).await?;
    for item in report.into_iter().filter(|item| item.kind == "binding") {
        let previous = old.get(&item.id);
        if item.status == "confirmed" {
            let socket = &policy.owners[item.socket.context("Missing socket identity")?].id;
            if previous.is_none_or(|old_id| old_id == socket) {
                insert_claim(&mut tx, socket, &item.id).await?;
                continue;
            }
        }
        if item.status == "conflict" || previous.is_some() {
            sqlx::query("UPDATE approved_bindings SET enabled=0 WHERE id=?")
                .bind(&item.id)
                .execute(&mut *tx)
                .await?;
            sqlx::query("UPDATE targets SET status='disabled' WHERE id=(SELECT target_id FROM approved_bindings WHERE id=?)")
                .bind(&item.id).execute(&mut *tx).await?;
            sqlx::query("INSERT INTO audit(action,object_id,outcome,created_at) VALUES('binding.revoke',?,'ownership_changed',?)")
                .bind(item.id).bind(store::now()).execute(&mut *tx).await?;
        }
    }
    sqlx::query(
        "INSERT INTO audit(action,outcome,created_at) VALUES('socket_policy.activate','success',?)",
    )
    .bind(store::now())
    .execute(&mut *tx)
    .await?;
    tx.commit().await?;
    db.close().await;
    Ok(())
}
