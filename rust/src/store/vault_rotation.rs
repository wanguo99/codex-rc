//! Restartable offline master-key rotation for a private, installed Rust profile.
//! File publication comes strictly after the last credential commit. Until
//! finish commits, startup and backups must continue to reject this manifest.
use super::{
    DB_FILE, PERSONAL, SCHEMA, Secrets, Store, VAULT_CONTEXT, VAULT_MARK, backup, crypto,
    key_status, now, platform, present, snapshot, verify_personal, web_rotation,
};
use crate::config;
use anyhow::{Context, Result, anyhow, ensure};
use files::Profile;
use serde_json::{Value, json};
use sqlx::{
    Connection, Row, SqliteConnection,
    sqlite::{SqliteConnectOptions, SqliteSynchronous},
};
use std::{
    io,
    path::{Path, PathBuf},
    time::Duration,
};

mod credentials;
mod files;
#[cfg(test)]
mod tests;

const WINDOW: f64 = 86400.0;
const INVALID: &str = "Invalid vault rotation state";

#[derive(clap::Args)]
pub(crate) struct Rotate {
    /// Central database of a stopped Rust installation.
    #[arg(long)]
    database: PathBuf,
    /// Expected active version. Reuse this value to resume an interrupted rotation.
    #[arg(long)]
    from_version: i64,
    /// Maximum number of credentials per committed batch.
    #[arg(long, default_value_t = 100)]
    batch_size: i64,
    /// Stop after at most one batch, finishing if no old ciphertext remains.
    #[arg(long)]
    one_batch: bool,
    /// Renew the old-key migration window after authenticating both keys.
    #[arg(long)]
    renew_window: bool,
}

/// Only SSH credential payloads and the pending marker are versioned.
/// The initialized vault marker always uses VAULT_CONTEXT unchanged.
pub(crate) fn versioned_aad(version: i64, context: &[u8]) -> Vec<u8> {
    if version == 1 {
        return context.to_vec();
    }
    let mut aad = format!("codex-rc:vault-key-version:{version}:").into_bytes();
    aad.extend_from_slice(context);
    aad
}

#[derive(PartialEq)]
struct Proof {
    nonce: Vec<u8>,
    check: Vec<u8>,
}

impl Proof {
    fn authenticates(&self, keys: &Secrets, aad: &[u8]) -> bool {
        self.nonce.len() == 12
            && self.check.len() == VAULT_MARK.len() + 16
            && keys
                .open(aad, &self.nonce, &self.check)
                .is_ok_and(|plain| plain.as_slice() == VAULT_MARK)
    }
}

struct State {
    status: key_status::Status,
    active: Proof,
    pending: Option<Proof>,
}

impl State {
    async fn read(db: &mut SqliteConnection) -> Result<Self> {
        let status = key_status::inspect(db, SCHEMA).await?;
        let rows = sqlx::query(
            "SELECT v.id,v.nonce,v.key_check,m.pending_nonce,m.pending_check
             FROM vault_metadata v CROSS JOIN vault_manifest m LIMIT 2",
        )
        .fetch_all(db)
        .await?;
        ensure!(
            rows.len() == 1 && rows[0].try_get::<i64, _>("id")? == 1,
            "Initialize the credential vault before rotation"
        );
        let row = &rows[0];
        let active = Proof {
            nonce: row.try_get("nonce")?,
            check: row.try_get("key_check")?,
        };
        let pending = match (
            status.pending_version,
            row.try_get("pending_nonce")?,
            row.try_get("pending_check")?,
        ) {
            (None, None, None) => None,
            (Some(_), Some(nonce), Some(check)) => Some(Proof { nonce, check }),
            _ => anyhow::bail!(INVALID),
        };
        Ok(Self {
            status,
            active,
            pending,
        })
    }

    // The same authenticated manifest must span all independently committed
    // batches. Only the number of old-key rows is expected to change.
    async fn expect(&self, db: &mut SqliteConnection, remaining: i64) -> Result<()> {
        let state = Self::read(db).await?;
        ensure!(
            state.active == self.active
                && state.pending == self.pending
                && state.status.vault_version == self.status.vault_version
                && state.status.pending_version == self.status.pending_version
                && state.status.decrypt_until == self.status.decrypt_until
                && state.status.remaining == remaining,
            "Vault rotation state changed"
        );
        Ok(())
    }
}

async fn audit(db: &mut SqliteConnection, action: &'static str) -> Result<()> {
    let result = sqlx::query("INSERT INTO audit(action,outcome,created_at) VALUES(?,'success',?)")
        .bind(action)
        .bind(now())
        .execute(&mut *db)
        .await?;
    let recorded: bool = sqlx::query_scalar(
        "SELECT EXISTS(SELECT 1 FROM audit a JOIN audit_stream s ON s.id=1 AND a.seq=s.high
         WHERE a.id=? AND a.action=? AND a.outcome='success' AND length(a.event_key)=32
         AND a.user_id IS NULL AND a.device_id IS NULL AND a.object_id IS NULL
         AND a.operation_id IS NULL)",
    )
    .bind(result.last_insert_rowid())
    .bind(action)
    .fetch_one(db)
    .await?;
    ensure!(
        result.rows_affected() == 1 && recorded,
        "Incomplete vault rotation audit"
    );
    Ok(())
}

async fn begin(
    db: &mut SqliteConnection,
    dest: &Secrets,
    version: i64,
    deadline: f64,
) -> Result<()> {
    let next = version + 1;
    let (nonce, proof) = dest.seal(&versioned_aad(next, b"vault-rotation-check"), VAULT_MARK)?;
    let result = sqlx::query(
        "UPDATE vault_manifest SET pending=?,decrypt_until=?,pending_nonce=?,pending_check=?
         WHERE id=1 AND active=? AND pending IS NULL",
    )
    .bind(next)
    .bind(deadline)
    .bind(nonce.as_slice())
    .bind(proof)
    .bind(version)
    .execute(&mut *db)
    .await?;
    ensure!(result.rows_affected() == 1, INVALID);
    audit(db, "vault.rotate.begin").await
}

async fn extend(db: &mut SqliteConnection, version: i64, deadline: f64) -> Result<()> {
    let result = sqlx::query(
        "UPDATE vault_manifest SET decrypt_until=? WHERE id=1 AND active=? AND pending=?",
    )
    .bind(deadline)
    .bind(version)
    .bind(version + 1)
    .execute(&mut *db)
    .await?;
    ensure!(result.rows_affected() == 1, INVALID);
    audit(db, "vault.rotate.extend").await
}

async fn finish(db: &mut SqliteConnection, dest: &Secrets, version: i64) -> Result<()> {
    let next = version + 1;
    let (nonce, proof) = dest.seal(VAULT_CONTEXT, VAULT_MARK)?;
    let marker = sqlx::query("UPDATE vault_metadata SET nonce=?,key_check=? WHERE id=1")
        .bind(nonce.as_slice())
        .bind(proof)
        .execute(&mut *db)
        .await?;
    let result = sqlx::query(
        "UPDATE vault_manifest SET active=?,pending=NULL,decrypt_until=NULL,
             pending_nonce=NULL,pending_check=NULL WHERE id=1 AND active=? AND pending=?",
    )
    .bind(next)
    .bind(version)
    .bind(next)
    .execute(&mut *db)
    .await?;
    ensure!(
        marker.rows_affected() == 1 && result.rows_affected() == 1,
        INVALID
    );
    audit(db, "vault.rotate.finish").await?;
    let state = State::read(db).await?;
    ensure!(
        state.status.vault_version == next
            && state.pending.is_none()
            && state.active.authenticates(dest, VAULT_CONTEXT),
        INVALID
    );
    credentials::versions(db, next, None).await
}

fn summary(version: i64, remaining: i64) -> Value {
    json!({"version":version,"remaining":remaining,"complete":remaining==0})
}

async fn connection(path: &Path) -> Result<SqliteConnection> {
    let options = SqliteConnectOptions::new()
        .filename(path)
        .create_if_missing(false)
        .foreign_keys(true)
        .busy_timeout(Duration::from_secs(3))
        .synchronous(SqliteSynchronous::Full)
        .pragma("trusted_schema", "OFF")
        .pragma("temp_store", "MEMORY");
    Ok(SqliteConnection::connect_with(&options).await?)
}

impl Rotate {
    pub(crate) async fn run(self) -> Result<Value> {
        self.offline().await.map_err(|error| {
            // Never echo SQLite trigger messages or private filesystem paths.
            if error.is::<sqlx::Error>() {
                anyhow!("Cannot rotate vault in this database")
            } else if error.is::<io::Error>() {
                anyhow!("Cannot access the private vault or acquire its locks")
            } else {
                error
            }
        })
    }

    async fn offline(self) -> Result<Value> {
        ensure!(
            (1..(1_i64 << 31)).contains(&self.from_version)
                && (1..=1000).contains(&self.batch_size),
            "Invalid expected vault version or batch size"
        );
        let path = config::resolve(&std::env::current_dir()?, self.database.clone())?;
        let profile = Profile::open(&path, self.from_version + 1).await?;
        let mut db = connection(&path).await?;
        let result = self.rotate(&mut db, &profile).await;
        db.close().await?;
        result
    }

    async fn rotate(&self, db: &mut SqliteConnection, files: &Profile<'_>) -> Result<Value> {
        let expected = self.from_version;
        let next = expected + 1;
        let context = versioned_aad(next, b"vault-rotation-check");
        let mut tx = db.begin_with("BEGIN IMMEDIATE").await?;
        Store::verify_layout(&mut tx, true).await?;
        let mut source = files.active()?;
        web_rotation::load(&mut tx, files.dir, &mut source).await?;
        let initial = State::read(&mut tx).await?;
        let original = initial.active.authenticates(&source, VAULT_CONTEXT);
        if initial.status.vault_version == next && initial.pending.is_none() && original {
            credentials::versions(&mut tx, next, None).await?;
            tx.rollback().await?;
            return Ok(summary(next, 0));
        }
        ensure!(
            initial.status.vault_version == expected,
            "Vault manifest version changed"
        );
        ensure!(
            original || initial.pending.is_some(),
            "Original vault key failed authentication"
        );
        credentials::versions(&mut tx, expected, initial.status.pending_version).await?;

        // Backup and service locks are retained across every commit and the rename.
        let _backup = snapshot::lock(files.dir)?;
        let candidate = files.candidate(initial.pending.is_none())?;
        // The sole valid state with no candidate file is a crash after rename.
        ensure!(
            candidate.is_some() == original,
            "Original or pending vault key unavailable"
        );
        let dest = files.destination(&candidate)?;
        let mut deadline = now() + WINDOW;
        if let Some(proof) = &initial.pending {
            ensure!(
                proof.authenticates(&dest, &context),
                "Pending vault key failed authentication"
            );
            ensure!(
                original || initial.status.remaining == 0,
                "Original vault key unavailable"
            );
            if self.renew_window {
                ensure!(original, "Original vault key required for renewal");
                extend(&mut tx, expected, deadline).await?;
            } else {
                deadline = initial.status.decrypt_until.context(INVALID)?;
            }
        } else {
            begin(&mut tx, &dest, expected, deadline).await?;
        }
        let state = State::read(&mut tx).await?;
        ensure!(
            state.active == initial.active
                && state.status.vault_version == expected
                && state.status.pending_version == Some(next)
                && state.status.decrypt_until == Some(deadline)
                && state
                    .pending
                    .as_ref()
                    .is_some_and(|p| p.authenticates(&dest, &context)),
            INVALID
        );
        let mut remaining = state.status.remaining;
        files.recheck(&candidate)?;
        tx.commit().await?;

        while remaining > 0 {
            let mut tx = db.begin_with("BEGIN IMMEDIATE").await?;
            state.expect(&mut tx, remaining).await?;
            files.recheck(&candidate)?;
            ensure!(
                original && now() < deadline,
                "Old-key migration window expired"
            );
            let moved =
                credentials::migrate(&mut tx, &source, &dest, expected, self.batch_size, deadline)
                    .await?;
            ensure!(
                moved == remaining.min(self.batch_size),
                "Incomplete vault batch"
            );
            remaining -= moved;
            state.expect(&mut tx, remaining).await?;
            files.recheck(&candidate)?;
            tx.commit().await?;
            if self.one_batch && remaining > 0 {
                return Ok(summary(expected, remaining));
            }
        }

        // Never rename before every new ciphertext is durable and verified.
        // An interrupted transaction here leaves a valid pending marker, even
        // when vault-key already contains the destination key.
        let mut tx = db.begin_with("BEGIN IMMEDIATE").await?;
        Store::verify_layout(&mut tx, true).await?;
        state.expect(&mut tx, 0).await?;
        credentials::verify(&mut tx, &dest, next).await?;
        files.publish(&candidate)?;
        finish(&mut tx, &dest, expected).await?;
        files.check_published(&candidate)?;
        tx.commit().await?;
        Ok(summary(next, 0))
    }
}
