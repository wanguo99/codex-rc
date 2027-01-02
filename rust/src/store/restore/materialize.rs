//! All writes are confined to an exclusive stage. The original is rechecked
//! separately after the recovered copies have been closed and validated.
use super::{DB_FILE, MARKER, PERSONAL, backup, key_status, migrations, snapshot};
use crate::store::{
    id,
    upgrade::restore::{check_original, quarantine, validate_isolated},
};
use anyhow::{Result, ensure};
use sqlx::{
    Connection, SqliteConnection,
    sqlite::{SqliteConnectOptions, SqliteSynchronous},
};
use std::{fs, path::Path};

pub(super) struct Restored {
    central: String,
    personal: Option<String>,
    pub(super) status: Option<serde_json::Value>,
}

impl Restored {
    pub(super) fn check(
        &self,
        root: &Path,
        verified: &backup::Verified,
        recovery: &Path,
    ) -> Result<()> {
        for item in fs::read_dir(root)? {
            let name = item?.file_name();
            ensure!(
                name == DB_FILE
                    || name == "session-key"
                    || name == "vault-key"
                    || (name == backup::RECOVERY && self.status.is_some())
                    || ((name == MARKER || name == PERSONAL) && verified.is_native()),
                "Unexpected recovery contents"
            );
        }
        verified.restored_keys(root)?;
        if self.status.is_some() {
            ensure!(
                backup::key(&root.join(backup::RECOVERY))? == backup::key(recovery)?,
                "Recovery key changed"
            );
        }
        ensure!(
            backup::database_digest(&root.join(DB_FILE))? == self.central,
            "Restored central database changed"
        );
        if let Some(digest) = &self.personal {
            ensure!(
                backup::database_digest(&root.join(PERSONAL))? == *digest,
                "Restored personal database changed"
            );
        }
        Ok(())
    }
}

async fn transaction(
    db: &mut SqliteConnection,
    source: i64,
    target: i64,
    keys: &backup::Keys,
    checkpoint: Option<&str>,
) -> Result<()> {
    check_original(db, source, keys).await?;
    let mut tx = db.begin_with("BEGIN IMMEDIATE").await?;
    migrations::restore_copy(&mut tx, source, target).await?;
    keys.restore_vault(&mut tx, target).await?;
    if let Some(token) = checkpoint {
        quarantine(&mut tx, source, target, token, keys).await?;
    }
    tx.commit().await?;
    Ok(())
}

pub(super) async fn copy(
    archive: &Path,
    verified: &backup::Verified,
    root: &Path,
    target: i64,
    isolate: bool,
) -> Result<Restored> {
    let (keys, personal) = if verified.is_native() {
        // restore() streams and hashes both databases before any writable
        // SQLite connection. Exercise the existing native personal migrations.
        verified.restore(archive, root)?;
        snapshot::check_restored(root).await?;
        (
            verified.restored_keys(root)?,
            Some(backup::database_digest(&root.join(PERSONAL))?),
        )
    } else {
        (verified.restore_legacy(archive, root)?, None)
    };
    let path = root.join(DB_FILE);
    key_status::standalone(&path)?;
    let options = SqliteConnectOptions::new()
        .filename(&path)
        .create_if_missing(false)
        .foreign_keys(true)
        .synchronous(SqliteSynchronous::Full)
        .pragma("trusted_schema", "OFF")
        .pragma("temp_store", "MEMORY");
    let checkpoint = isolate.then(id);
    let mut db = SqliteConnection::connect_with(&options).await?;
    let result = transaction(
        &mut db,
        verified.schema(),
        target,
        &keys,
        checkpoint.as_deref(),
    )
    .await;
    db.close().await?;
    result?;

    let central = backup::database_digest(&path)?;
    let mut db = key_status::open(&path).await?;
    let result = match &checkpoint {
        Some(token) => validate_isolated(&mut db, target, token, &keys).await,
        None => backup::inspect_connection(&mut db, target, &keys, None).await,
    };
    db.close().await?;
    result?;
    let status = if isolate {
        verified.restore_recovery_key(root)?;
        let status = super::inspect_inner(root).await?;
        ensure!(
            status["authorization"] == "isolated",
            "Recovery is not isolated"
        );
        Some(status)
    } else {
        None
    };
    Ok(Restored {
        central,
        personal,
        status,
    })
}
