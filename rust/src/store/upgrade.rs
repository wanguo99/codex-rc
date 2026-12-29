//! prepare-upgrade preserves the legacy format. import-python creates a
//! separate Rust profile from a stopped copy. Neither releases a checkpoint.
use super::{
    DB_FILE, PERSONAL, SCHEMA, Store, backup, check_integrity, key_status, migrations, present,
    reconciliation, snapshot,
};
use crate::platform;
use anyhow::{Context, Result, anyhow, ensure};
use image::Image;
use serde_json::{Value, json};
use sqlx::{Connection, SqliteConnection};
use std::{
    fs::{self, File},
    io,
    path::{Path, PathBuf},
};

mod image;
pub(super) mod import;
pub(crate) use import::import_python;
pub(super) mod restore;
#[cfg(test)]
mod tests;

fn paths(source: &Path, destination: &Path) -> Result<()> {
    ensure!(
        source.is_absolute() && destination.is_absolute(),
        "Use absolute --data-dir and --restore-dir paths"
    );
    if let Some(configured) = std::env::var_os("CODEX_RC_CENTRAL_DIR") {
        ensure!(
            Path::new(&configured) == source,
            "--data-dir conflicts with the configured state directory"
        );
    }
    platform::check_private(source, true)?;
    platform::validate_state_path(destination)?;
    ensure!(
        matches!(destination.symlink_metadata(), Err(e) if e.kind() == io::ErrorKind::NotFound),
        "The upgrade destination must not exist"
    );
    // Check directory identities as well as spelling (case and mount aliases).
    let original = snapshot::identity(source)?;
    for parent in destination.ancestors().skip(1) {
        ensure!(
            snapshot::identity(parent)? != original,
            "The upgrade destination must be outside the source"
        );
    }
    Ok(())
}

/// Match the legacy process lock. On Unix Python uses flock on the directory
/// itself, while Windows takes an exclusive byte-range lock on .instance.lock.
fn instance(directory: &Path) -> Result<File> {
    platform::check_private(directory, true)?;
    #[cfg(unix)]
    let file = {
        use std::os::unix::fs::{MetadataExt, OpenOptionsExt};
        let file = File::options()
            .read(true)
            .custom_flags(libc::O_NOFOLLOW | libc::O_DIRECTORY)
            .open(directory)?;
        let opened = file.metadata()?;
        ensure!(
            (opened.dev(), opened.ino()) == snapshot::identity(directory)?,
            "Source directory replaced"
        );
        file
    };
    #[cfg(windows)]
    let file = {
        use std::os::windows::fs::OpenOptionsExt;
        use windows_sys::Win32::Storage::FileSystem::{
            FILE_FLAG_OPEN_REPARSE_POINT, FILE_SHARE_READ, FILE_SHARE_WRITE,
        };
        let path = directory.join(".instance.lock");
        if !present(&path)? {
            platform::write_new(&path, &[])?;
        }
        let file = File::options()
            .read(true)
            .write(true)
            .custom_flags(FILE_FLAG_OPEN_REPARSE_POINT)
            .share_mode(FILE_SHARE_READ | FILE_SHARE_WRITE)
            .open(&path)?;
        platform::check_private(&path, false)?;
        file
    };
    file.try_lock()
        .map_err(|_| anyhow!("Another Codex RC instance is using this private state directory"))?;
    Ok(file)
}

async fn idle(db: &mut SqliteConnection) -> Result<()> {
    ensure!(
        sqlx::query("SELECT 1 FROM central_operations WHERE state IN ('submitting','awaiting_confirmation') LIMIT 1")
            .fetch_optional(db).await?.is_none(),
        "Resolve pending operations in the previous installation before upgrading"
    );
    Ok(())
}

async fn data_version(db: &mut SqliteConnection) -> Result<i64> {
    Ok(sqlx::query_scalar("PRAGMA data_version")
        .fetch_one(db)
        .await?)
}

// Hold a reader to observe WAL commits via data_version. Standalone immutable
// readers use the file identity and modification stamp checked on each pass.
struct Source<'a> {
    dir: &'a Path,
    directory_id: (u64, u64),
    image: Image,
    schema: i64,
    version: i64,
    stream: String,
    keys: backup::Keys,
    db: SqliteConnection,
}

impl<'a> Source<'a> {
    async fn open(dir: &'a Path, import: bool) -> Result<Self> {
        let directory_id = snapshot::identity(dir)?;
        let image = Image::inspect(dir, DB_FILE)?.context("Missing central database")?;
        let keys = backup::Keys::legacy(dir)?;
        let mut db = image.reader().await?;
        let version = data_version(&mut db).await?;
        let schema = Store::check_schema(&mut db, 21).await?;
        ensure!(
            (21..=24).contains(&schema) || (import && schema == SCHEMA),
            "Expected an older schema (21–24)"
        );
        restore::check_original(&mut db, schema, &keys).await?;
        if schema < SCHEMA {
            idle(&mut db).await?;
        }
        let stream = backup::stream(&mut db).await?;
        Ok(Self {
            dir,
            directory_id,
            image,
            schema,
            version,
            stream,
            keys,
            db,
        })
    }

    async fn unchanged(&mut self) -> Result<()> {
        ensure!(
            snapshot::identity(self.dir)? == self.directory_id
                && Image::inspect(self.dir, DB_FILE)?.as_ref() == Some(&self.image)
                && backup::Keys::legacy(self.dir)? == self.keys
                && data_version(&mut self.db).await? == self.version,
            "Source changed during upgrade preparation"
        );
        Ok(())
    }

    async fn backup(&mut self, root: &Path) -> Result<(PathBuf, backup::Verified)> {
        self.unchanged().await?;
        let backups = root.join("backups");
        if !backups.try_exists()? {
            platform::create_dir(&backups)?;
        }
        platform::check_private(&backups, true)?;
        let recovery = backup::recovery_key(root)?;
        self.keys.independent(&recovery)?;
        let stage = snapshot::Stage::new(&backups, "snapshot")?;
        self.image.copy(&stage.path.join(DB_FILE)).await?;
        stage.check()?;
        self.unchanged().await?;
        let manifest = backup::seal_legacy(
            &stage.path,
            &self.keys,
            &recovery,
            self.schema,
            &self.stream,
        )
        .await?;
        let key = root.join(backup::RECOVERY);
        let verified = backup::unpack(&stage.path, &key).await?;
        ensure!(
            verified.schema() == self.schema && verified.matches(&self.keys, &recovery, &manifest),
            "Backup changed during preparation"
        );
        rehearse(&stage.path, &verified).await?;
        verified.recheck(&stage.path, &key)?;
        self.unchanged().await?;
        Ok((stage.publish_backup()?, verified))
    }
}

pub(super) async fn rehearse(directory: &Path, verified: &backup::Verified) -> Result<()> {
    let mut scratch = snapshot::restore_scratch(directory)?;
    let result = restore::copy(directory, verified, &scratch.path, false).await;
    scratch.discard()?;
    result
}

async fn personal(input: Option<&Image>, staged: &Path) -> Result<Option<String>> {
    let Some(input) = input else {
        return Ok(None);
    };
    let copy = staged.join(PERSONAL);
    input.copy(&copy).await?;
    let mut db = key_status::open(&copy).await?;
    let result = check_integrity(&mut db).await;
    db.close().await?;
    result?;
    Ok(Some(backup::database_digest(&copy)?))
}

fn require_clean(report: &Value) -> Result<()> {
    const CHANGES: [&str; 5] = [
        "disabledUsers",
        "departedUsers",
        "disabledTargets",
        "revokedBindings",
        "removedGrants",
    ];
    ensure!(
        report.as_object().is_some_and(|object| object.len() == 3)
            && report["authorization"] == "isolated"
            && report["conflicts"].as_array().is_some_and(Vec::is_empty)
            && report["changes"].as_object().is_some_and(|changes| {
                changes.len() == CHANGES.len()
                    && CHANGES
                        .iter()
                        .all(|key| changes.get(*key).and_then(Value::as_u64) == Some(0))
            }),
        "Upgrade requires manual review of the authorization comparison"
    );
    Ok(())
}

// Both offline entry points require the exact same read-only authorization
// comparison. Passing it permits publication of an isolated directory only.
// Explicit release acquires both locks and computes its own fresh comparison.
async fn preflight(source: &Path, staged: &Path) -> Result<Value> {
    let report = reconciliation::preview(&source.join(DB_FILE), &staged.join(DB_FILE)).await?;
    require_clean(&report)?;
    Ok(report)
}

async fn run(source: &Path, destination: &Path) -> Result<Value> {
    platform::require_user()?;
    paths(source, destination)?;
    let parent = destination.parent().context("Missing destination parent")?;
    let parent_id = snapshot::identity(parent)?;
    let _instance = instance(source)?;
    let _rust = if present(&source.join("rust-server.lock"))? {
        Some(platform::lock(source)?)
    } else {
        None
    };
    let mut original = Source::open(source, false).await?;
    let (archive, verified) = original.backup(source).await?;
    // A later failure retains the independently rehearsed rollback image.
    let key = source.join(backup::RECOVERY);
    verified.recheck(&archive, &key)?;
    let stage = snapshot::Stage::new(parent, "rc-upgrade")?;
    restore::copy(&archive, &verified, &stage.path, true).await?;
    let db = stage.path.join(DB_FILE);
    let central_digest = backup::database_digest(&db)?;
    let preferences = Image::inspect(source, PERSONAL)?;
    let personal_digest = personal(preferences.as_ref(), &stage.path).await?;
    let mut report = preflight(source, &stage.path).await?;
    stage.check()?;
    for item in fs::read_dir(&stage.path)? {
        let name = item?.file_name();
        ensure!(
            [DB_FILE, "session-key", "vault-key", backup::RECOVERY]
                .iter()
                .any(|allowed| name == *allowed)
                || name == PERSONAL && personal_digest.is_some(),
            "Unexpected files in upgrade stage"
        );
    }
    ensure!(
        backup::database_digest(&db)? == central_digest
            && backup::Keys::legacy(&stage.path)? == original.keys
            && backup::key(&stage.path.join(backup::RECOVERY))? == backup::key(&key)?,
        "Staged database or key material changed"
    );
    if let Some(digest) = &personal_digest {
        ensure!(
            backup::database_digest(&stage.path.join(PERSONAL))? == *digest,
            "Personal image changed"
        );
    }
    verified.recheck(&archive, &key)?;
    paths(source, destination)?;
    ensure!(
        snapshot::identity(parent)? == parent_id,
        "Upgrade parent directory replaced"
    );
    ensure!(
        Image::inspect(source, PERSONAL)? == preferences,
        "Source preferences changed"
    );
    original.unchanged().await?;
    let name = archive
        .file_name()
        .and_then(|name| name.to_str())
        .context("Invalid backup name")?;
    stage.publish_to(destination)?;
    report["sourceSchema"] = json!(original.schema);
    report["schema"] = json!(SCHEMA);
    report["backup"] = json!(name);
    report["personalCopied"] = json!(personal_digest.is_some());
    Ok(report)
}

pub(crate) async fn prepare(source: &Path, destination: &Path) -> Result<Value> {
    run(source, destination).await.map_err(|error| {
        // Do not echo private paths or data-controlled SQLite diagnostics.
        if error.is::<sqlx::Error>() {
            anyhow!("Offline upgrade failed SQLite validation")
        } else if error.is::<io::Error>() {
            anyhow!("Offline upgrade could not access private state")
        } else {
            error
        }
    })
}
