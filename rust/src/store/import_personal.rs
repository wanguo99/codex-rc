//! Convert an offline Python personal database into a new Rust schema.
//! The caller holds the Python instance lock, owns the unpublished destination
//! and has already staged the isolated central image and its original root key.
use super::{
    DB_FILE, MARKER, PERSONAL, PERSONAL_VERSION, backup, check_integrity, key_status,
    personal_version, pool, prepare_personal, present, snapshot,
};
use crate::platform;
use anyhow::{Result, anyhow, ensure};
use sqlx::{Connection, SqliteConnection};
use std::{
    fs,
    path::Path,
    time::{Duration, Instant, SystemTime},
};

mod layout;
mod records;
mod schema;
#[cfg(test)]
mod tests;
mod wal;

const BUDGET: Duration = Duration::from_secs(60);
const INVALID: &str = "Invalid Python personal database";
const CHANGED: &str = "Personal import source or stage changed";

type Identity = (u64, u64);

#[derive(PartialEq)]
struct Stamp {
    id: Identity,
    size: u64,
    modified: SystemTime,
    #[cfg(unix)]
    changed: (i64, i64),
}

impl Stamp {
    fn read(path: &Path) -> Result<Self> {
        platform::check_private(path, false)?;
        let meta = path.symlink_metadata()?;
        #[cfg(unix)]
        use std::os::unix::fs::MetadataExt;
        Ok(Self {
            id: snapshot::identity(path)?,
            size: meta.len(),
            modified: meta.modified()?,
            #[cfg(unix)]
            changed: (meta.ctime(), meta.ctime_nsec()),
        })
    }
}

// Immutable SQLite ignores the WAL. Only use it for a standalone file,
// and never let opening a closed database create an empty WAL or index.
#[derive(PartialEq)]
struct Image {
    main: Stamp,
    wal: Option<(Stamp, Stamp)>,
}

impl Image {
    fn inspect(dir: &Path, name: &str) -> Result<Option<Self>> {
        let file = dir.join(name);
        let wal = dir.join(format!("{name}-wal"));
        let shm = dir.join(format!("{name}-shm"));
        let exists = present(&file)?;
        let journal = present(&wal)?;
        ensure!(
            !present(&dir.join(format!("{name}-journal")))?
                && present(&shm)? == journal
                && (exists || !journal),
            "Incomplete offline SQLite image"
        );
        if !exists {
            return Ok(None);
        }
        let main = Stamp::read(&file)?;
        ensure!(main.size >= 512, INVALID);
        let wal = if journal {
            let log = Stamp::read(&wal)?;
            let index = Stamp::read(&shm)?;
            ensure!(
                (log.size == 0 || log.size >= 32)
                    && index.size >= 32768
                    && index.size.is_multiple_of(32768),
                INVALID
            );
            Some((log, index))
        } else {
            None
        };
        Ok(Some(Self { main, wal }))
    }

    async fn check_pages(&self, db: &mut SqliteConnection) -> Result<()> {
        let page: i64 = sqlx::query_scalar("PRAGMA page_size")
            .fetch_one(&mut *db)
            .await?;
        ensure!(
            (512..=65536).contains(&page) && self.main.size.is_multiple_of(page as u64),
            INVALID
        );
        if let Some((wal, _)) = &self.wal {
            let mode: String = sqlx::query_scalar("PRAGMA journal_mode")
                .fetch_one(&mut *db)
                .await?;
            ensure!(
                mode.eq_ignore_ascii_case("wal")
                    && (wal.size == 0 || (wal.size - 32).is_multiple_of(page as u64 + 24)),
                INVALID
            );
        } else {
            let count: i64 = sqlx::query_scalar("PRAGMA page_count")
                .fetch_one(&mut *db)
                .await?;
            ensure!(
                count > 0 && self.main.size / page as u64 == count as u64,
                INVALID
            );
        }
        Ok(())
    }

    async fn open(&self, file: &Path) -> Result<SqliteConnection> {
        let mut db = if self.wal.is_some() {
            snapshot::observe(file).await?
        } else {
            key_status::open(file).await?
        };
        self.check_pages(&mut db).await?;
        Ok(db)
    }
}

#[derive(PartialEq)]
struct Inputs {
    source: Identity,
    dest: Identity,
    central: Image,
    staged: Stamp,
    personal: Option<Image>,
    key: zeroize::Zeroizing<Vec<u8>>,
}

impl Inputs {
    fn inspect(source: &Path, dest: &Path) -> Result<Self> {
        platform::check_private(source, true)?;
        platform::check_private(dest, true)?;
        let source_id = snapshot::identity(source)?;
        let dest_id = snapshot::identity(dest)?;
        for ancestor in dest.ancestors() {
            ensure!(
                source_id != snapshot::identity(ancestor)?,
                "Import outside the source directory"
            );
        }
        for ancestor in source.ancestors() {
            ensure!(
                dest_id != snapshot::identity(ancestor)?,
                "Import into a separate directory"
            );
        }
        for name in [MARKER, ".rust-init-v1", ".rust-ready-v1", ".portable-init"] {
            ensure!(
                !present(&source.join(name))?,
                "Expected an offline Python installation"
            );
        }
        ensure!(
            Image::inspect(dest, PERSONAL)?.is_none(),
            "Personal destination already exists"
        );
        let central =
            Image::inspect(source, DB_FILE)?.ok_or_else(|| anyhow!("Missing Python database"))?;
        key_status::standalone(&dest.join(DB_FILE))?;
        let staged = Stamp::read(&dest.join(DB_FILE))?;
        let key = backup::key(&source.join("session-key"))?;
        ensure!(
            central.main.id != staged.id && key == backup::key(&dest.join("session-key"))?,
            CHANGED
        );
        Ok(Self {
            source: source_id,
            dest: dest_id,
            central,
            staged,
            personal: Image::inspect(source, PERSONAL)?,
            key,
        })
    }
}

async fn limit(db: &mut SqliteConnection, deadline: Instant) -> Result<()> {
    ensure!(Instant::now() < deadline, "Personal import timed out");
    db.lock_handle()
        .await?
        .set_progress_handler(4096, move || Instant::now() < deadline);
    Ok(())
}

async fn convert(source: &Path, dest: &Path, deadline: Instant) -> Result<bool> {
    platform::require_user()?;
    let inputs = Inputs::inspect(source, dest)?;
    let mut scratch = snapshot::Stage::new(dest, "personal-import")?;
    let python = scratch.path.join("python.sqlite3");
    let output = scratch.path.join(PERSONAL);
    let python_seal = if let Some(image) = &inputs.personal {
        let mut db = wal::personal(image, source, &scratch.path, deadline).await?;
        limit(&mut db, deadline).await?;
        snapshot::copy_offline(db, &python).await?;
        scratch.check()?;
        let digest = backup::database_digest(&python)?;
        let mut raw = key_status::open(&python).await?;
        limit(&mut raw, deadline).await?;
        schema::python(&mut raw).await?;
        raw.close().await?;
        Some(digest)
    } else {
        None
    };

    // Only the fresh, private database uses write-capable Rust connections.
    // Python has no user_version and weaker constraints on several tables.
    let fresh = pool(&output, true, false).await?;
    let build: Result<()> = async {
        prepare_personal(&fresh, true).await?;
        if let Some(digest) = python_seal {
            let mut db = fresh.acquire().await?;
            limit(&mut db, deadline).await?;
            schema::transfer(&mut db, &python).await?;
            ensure!(backup::database_digest(&python)? == digest, CHANGED);
        }
        Ok(())
    }
    .await;
    fresh.close().await;
    build?;
    scratch.check()?;
    let seal = backup::database_digest(&output)?;
    let mut old = inputs.central.open(&source.join(DB_FILE)).await?;
    let mut central = key_status::open(&dest.join(DB_FILE)).await?;
    let mut personal = key_status::open(&output).await?;
    for db in [&mut old, &mut central, &mut personal] {
        limit(db, deadline).await?;
        sqlx::query("BEGIN").execute(&mut *db).await?;
    }
    let checked: Result<()> = async {
        ensure!(
            personal_version(&mut personal).await? == PERSONAL_VERSION,
            INVALID
        );
        check_integrity(&mut personal).await?;
        records::validate(&mut old, &mut central, &mut personal, &inputs.key).await
    }
    .await;
    let closed = tokio::join!(old.close(), central.close(), personal.close());
    closed.0?;
    closed.1?;
    closed.2?;
    checked?;

    scratch.check()?;
    ensure!(
        seal == backup::database_digest(&output)? && inputs == Inputs::inspect(source, dest)?,
        CHANGED
    );
    ensure!(Instant::now() < deadline, "Personal import timed out");
    // A same-filesystem link publishes only the verified inode, without
    // overwriting any racing destination. Remove the scratch name immediately.
    let final_path = dest.join(PERSONAL);
    #[cfg(unix)]
    fs::File::open(&output)?.sync_all()?;
    fs::hard_link(&output, &final_path)?;
    scratch.discard()?;
    platform::check_private(&final_path, false)?;
    #[cfg(unix)]
    fs::File::open(dest)?.sync_all()?;
    Ok(inputs.personal.is_some())
}

/// Return personalCopied. An absent database needs an empty versioned image
/// for Rust startup. An existing but incomplete image is never treated as absent.
pub(super) async fn copy(source: &Path, dest: &Path) -> Result<bool> {
    tokio::time::timeout(BUDGET, convert(source, dest, Instant::now() + BUDGET))
        .await
        .map_err(|_| anyhow!("Personal import timed out"))?
        .map_err(|_| anyhow!("Cannot safely import the offline personal database"))
}
