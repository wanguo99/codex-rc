//! Offline, non-activating recovery from a single verified backup.
use super::{DB_FILE, MARKER, PERSONAL, SCHEMA, backup, key_status, migrations, present, snapshot};
use crate::{config, platform};
use anyhow::{Context, Result, anyhow, ensure};
use serde_json::{Value, json};
use sqlx::Connection;
use std::{
    io,
    path::{Path, PathBuf},
};

mod materialize;
#[cfg(test)]
mod tests;

#[derive(clap::Args)]
pub(crate) struct StageRestore {
    /// Private format-1 snapshot directory.
    #[arg(long)]
    backup_dir: PathBuf,
    /// New recovery directory. Ignored for a disposable rehearsal.
    #[arg(long, required_unless_present = "dry_run")]
    restore_dir: Option<PathBuf>,
    /// Separate recovery key. Defaults to backup-key above backups/.
    #[arg(long)]
    recovery_key: Option<PathBuf>,
    /// Rehearse in a disposable private directory without publishing anything.
    #[arg(long)]
    dry_run: bool,
    /// Migrate the recovered copy to the current schema. Requires schema 18 or newer.
    #[arg(long, visible_alias = "upgrade-schema")]
    upgrade: bool,
    /// Select a Python central-only archive explicitly. Required for schema 25
    /// without a Rust companion, where a missing personal image is ambiguous.
    #[arg(long)]
    python_backup: bool,
}

fn private_error(error: anyhow::Error) -> anyhow::Error {
    if error.is::<sqlx::Error>() {
        anyhow!("Recovery failed SQLite validation")
    } else if error.is::<io::Error>() {
        anyhow!("Recovery could not access private files")
    } else {
        error
    }
}

fn default_key(archive: &Path) -> Result<PathBuf> {
    let state = archive
        .parent()
        .filter(|p| p.file_name().is_some_and(|name| name == "backups"))
        .and_then(Path::parent)
        .context("Explicit recovery key required")?;
    Ok(state.join(backup::RECOVERY))
}

fn destination_parent<'a>(archive: &Path, destination: &'a Path) -> Result<&'a Path> {
    platform::validate_state_path(destination)?;
    ensure!(
        matches!(destination.symlink_metadata(), Err(e) if e.kind() == io::ErrorKind::NotFound),
        "The recovery destination must not exist"
    );
    if let Some(active) = std::env::var_os("CODEX_RC_CENTRAL_DIR") {
        let active = config::resolve(&std::env::current_dir()?, active.into())?;
        ensure!(
            destination != active,
            "Keep the active state directory separate"
        );
    }
    let original = snapshot::identity(archive)?;
    for ancestor in destination.ancestors().skip(1) {
        ensure!(
            snapshot::identity(ancestor)? != original,
            "Keep the backup separate"
        );
    }
    destination.parent().context("Missing recovery parent")
}

impl StageRestore {
    pub(crate) async fn run(self) -> Result<Value> {
        self.recover().await.map_err(private_error)
    }

    async fn recover(self) -> Result<Value> {
        platform::require_user()?;
        let cwd = std::env::current_dir()?;
        let archive = config::resolve(&cwd, self.backup_dir)?;
        let key = match self.recovery_key {
            Some(path) => config::resolve(&cwd, path)?,
            None => default_key(&archive)?,
        };
        let destination = if self.dry_run {
            None
        } else {
            Some(config::resolve(
                &cwd,
                self.restore_dir.context("Missing --restore-dir")?,
            )?)
        };
        platform::check_private(&archive, true)?;
        let archive_id = snapshot::identity(&archive)?;
        let parent = destination
            .as_deref()
            .map(|path| destination_parent(&archive, path))
            .transpose()?;
        let parent_id = parent.map(snapshot::identity).transpose()?;
        let verified = backup::unpack(&archive, &key).await?;
        let version = verified.schema();
        let native = verified.is_native();
        ensure!(
            !native || !self.python_backup,
            "A Rust snapshot requires its authenticated personal image"
        );
        ensure!(
            native || version < SCHEMA || self.python_backup,
            "Missing Rust companion. Select --python-backup only for a Python backup"
        );
        ensure!(
            !self.upgrade || version >= migrations::BASE,
            "Offline upgrade requires a backup with a revocation ledger"
        );
        let target = if self.upgrade {
            SCHEMA
        } else {
            version.max(migrations::BASE)
        };
        let mut stage = match parent {
            Some(path) => snapshot::Stage::new(path, "restore")?,
            None => snapshot::restore_scratch(&archive)?,
        };
        // As in the Python CLI, plain --dry-run verifies recoverability.
        // --upgrade --dry-run exercises the entire migration and quarantine.
        let isolate = !self.dry_run || self.upgrade;
        let result = materialize::copy(&archive, &verified, &stage.path, target, isolate).await?;
        verified.recheck(&archive, &key)?;
        ensure!(
            snapshot::identity(&archive)? == archive_id,
            "Backup directory changed"
        );
        stage.check()?;
        result.check(&stage.path, &verified, &key)?;
        if let Some(destination) = destination {
            let parent = destination_parent(&archive, &destination)?;
            ensure!(
                Some(snapshot::identity(parent)?) == parent_id,
                "Recovery parent changed"
            );
            stage.publish_to(&destination)?;
        } else {
            stage.discard()?;
        }
        let mut report = json!({
            "format": 1, "restoreVerified": true, "sourceSchema":version,
            "schema": target, "dryRun": self.dry_run, "personalCopied": native,
        });
        if let Some(status) = result.status {
            report["authorization"] = status["authorization"].clone();
        }
        Ok(report)
    }
}

/// Read only the checkpoint in the selected database. Do not load keys,
/// initialize the service, touch a recovery target or release authorization.
pub(crate) async fn inspect(directory: &Path) -> Result<Value> {
    inspect_inner(directory).await.map_err(private_error)
}

async fn inspect_inner(directory: &Path) -> Result<Value> {
    platform::require_user()?;
    let dir = config::resolve(&std::env::current_dir()?, directory.to_owned())?;
    platform::check_private(&dir, true)?;
    let path = dir.join(DB_FILE);
    let original = snapshot::identity(&path)?;
    let mut db = if present(&dir.join(format!("{DB_FILE}-wal")))? {
        ensure!(
            present(&dir.join(format!("{DB_FILE}-shm")))?
                && !present(&dir.join(format!("{DB_FILE}-journal")))?,
            "Incomplete recovery database"
        );
        snapshot::reader(&path).await?
    } else {
        key_status::open(&path).await?
    };
    let mut tx = db.begin().await?;
    let valid: bool = sqlx::query_scalar(
        "SELECT (SELECT application_id FROM pragma_application_id)=0x43524332
         AND (SELECT user_version FROM pragma_user_version) BETWEEN ? AND ?
         AND EXISTS(SELECT 1 FROM sqlite_schema WHERE name='restore_checkpoint' AND type='table')",
    )
    .bind(migrations::BASE)
    .bind(SCHEMA)
    .fetch_one(&mut *tx)
    .await?;
    ensure!(
        valid,
        "Expected a staged recovery with a quarantine checkpoint"
    );
    let columns: Vec<String> = sqlx::query_scalar(
        "SELECT name FROM pragma_table_xinfo('restore_checkpoint') ORDER BY cid",
    )
    .fetch_all(&mut *tx)
    .await?;
    ensure!(
        columns == ["id", "checkpoint", "state"],
        "Invalid recovery checkpoint"
    );
    let state: Option<String> = sqlx::query_scalar(
        "SELECT state FROM restore_checkpoint WHERE id=1 AND typeof(checkpoint)='text'
         AND length(trim(checkpoint))>0 AND state COLLATE BINARY IN ('isolated','released')
         AND (SELECT count(*) FROM restore_checkpoint)=1",
    )
    .fetch_optional(&mut *tx)
    .await?;
    tx.rollback().await?;
    db.close().await?;
    ensure!(
        snapshot::identity(&path)? == original,
        "Recovery database changed"
    );
    Ok(json!({"authorization": state.context("Invalid recovery checkpoint")?}))
}
