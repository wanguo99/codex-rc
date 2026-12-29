//! Pin each installation and its service locks until both SQLite handles
//! have closed. Raw file descriptors for SQLite databases are never opened
//! here: closing one would release process-scoped POSIX record locks.
use super::super::{identity, root};
use crate::store::{
    DB_FILE, MARKER, PERSONAL, backup, check_integrity, key_status, personal_version, platform,
    present, snapshot, upgrade::import,
};
use anyhow::{Result, anyhow, ensure};
use ring::hmac;
use sqlx::Connection;
#[cfg(unix)]
use std::fs;
use std::{
    path::{Path, PathBuf},
    time::SystemTime,
};

type Id = (u64, u64);

#[cfg(unix)]
struct Lock {
    _file: fs::File,
    path: PathBuf,
    id: Id,
    created: bool,
}

#[cfg(unix)]
impl Lock {
    fn take(path: &Path, directory: bool) -> Result<Self> {
        use std::os::unix::fs::{MetadataExt, OpenOptionsExt};
        let created = !directory && !present(path)?;
        let mut options = fs::File::options();
        options
            .read(true)
            .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK);
        if directory {
            options.custom_flags(libc::O_NOFOLLOW | libc::O_DIRECTORY);
        } else {
            options.write(true).create_new(created).mode(0o600);
        }
        let file = options.open(path)?;
        file.try_lock()
            .map_err(|_| anyhow!("Stop both instances before recovery reconciliation"))?;
        let data = file.metadata()?;
        let id = (data.dev(), data.ino());
        platform::check_private(path, directory)?;
        ensure!(
            id == snapshot::identity(path)? && (directory || data.len() == 0),
            "Recovery lock changed"
        );
        Ok(Self {
            _file: file,
            path: path.to_owned(),
            id,
            created,
        })
    }

    fn check(&self) -> Result<()> {
        ensure!(
            snapshot::identity(&self.path)? == self.id,
            "Recovery lock replaced"
        );
        Ok(())
    }
}

#[cfg(unix)]
impl Drop for Lock {
    fn drop(&mut self) {
        // A freshly staged native directory has no service lock file yet.
        // Never unlink a pre-existing lock, a replacement or a nonempty file.
        if self.created
            && self.check().is_ok()
            && self.path.symlink_metadata().is_ok_and(|m| m.len() == 0)
        {
            let _ = fs::remove_file(&self.path);
        }
    }
}

#[cfg(windows)]
struct Lock {
    _file: platform::InstanceLock,
    path: PathBuf,
    id: Id,
}

#[cfg(windows)]
impl Lock {
    fn take(dir: &Path, name: &'static str) -> Result<Self> {
        let file = platform::named_lock(dir, name)?;
        let path = dir.join(name);
        Ok(Self {
            _file: file,
            id: identity(&path)?,
            path,
        })
    }

    fn check(&self) -> Result<()> {
        ensure!(identity(&self.path)? == self.id, "Recovery lock replaced");
        Ok(())
    }
}

fn hold(dir: &Path, native: bool) -> Result<Vec<Lock>> {
    // Python holds flock on the directory on Unix and .instance.lock on
    // Windows. Native service and backup operations use separate lock files.
    #[cfg(unix)]
    let mut locks = vec![Lock::take(dir, true)?];
    #[cfg(windows)]
    let mut locks = vec![Lock::take(dir, ".instance.lock")?];
    for name in ["rust-server.lock", "rust-backup.lock"] {
        if native || present(&dir.join(name))? {
            #[cfg(unix)]
            locks.push(Lock::take(&dir.join(name), false)?);
            #[cfg(windows)]
            locks.push(Lock::take(dir, name)?);
        }
    }
    Ok(locks)
}

#[derive(PartialEq)]
struct Stamp {
    id: Id,
    modified: SystemTime,
    len: u64,
}

fn stamp(path: &Path) -> Result<Option<Stamp>> {
    if !present(path)? {
        return Ok(None);
    }
    let metadata = path.symlink_metadata()?;
    Ok(Some(Stamp {
        id: identity(path)?,
        modified: metadata.modified()?,
        len: metadata.len(),
    }))
}

fn files(dir: &Path) -> Result<Vec<Option<Stamp>>> {
    [
        "session-key",
        "vault-key",
        MARKER,
        backup::RECOVERY,
        PERSONAL,
        "rust-server.lock",
        "rust-backup.lock",
        import::RECEIPT,
    ]
    .into_iter()
    .map(|name| stamp(&dir.join(name)))
    .collect()
}

fn keys(dir: &Path, native: bool) -> Result<backup::Keys> {
    let material = if native {
        ensure!(
            present(&dir.join(PERSONAL))?,
            "Missing native personal image"
        );
        let keys = backup::Keys::load(dir)?;
        keys.rust_keys()?;
        keys
    } else {
        backup::Keys::legacy(dir)?
    };
    let recovery = dir.join(backup::RECOVERY);
    if present(&recovery)? {
        material.independent(&backup::key(&recovery)?)?;
    }
    Ok(material)
}

pub(super) struct Profile {
    dir: PathBuf,
    directory_id: Id,
    pub(super) db: PathBuf,
    database_id: Id,
    files: Vec<Option<Stamp>>,
    native: bool,
    pub(super) keys: backup::Keys,
    locks: Vec<Lock>,
}

impl Profile {
    pub(super) async fn check_personal(&self) -> Result<()> {
        let path = self.dir.join(PERSONAL);
        if !present(&path)? {
            for suffix in ["-wal", "-shm", "-journal"] {
                ensure!(
                    !present(&self.dir.join(format!("{PERSONAL}{suffix}")))?,
                    "Incomplete personal recovery"
                );
            }
            return Ok(());
        }
        let mut db = key_status::open(&path).await?;
        if self.native {
            personal_version(&mut db).await?;
        }
        let result = check_integrity(&mut db).await;
        db.close().await?;
        result
    }

    fn lock(dir: &Path, directory_id: Id) -> Result<Self> {
        let native = present(&dir.join(MARKER))?;
        let locks = hold(dir, native)?;
        let db = dir.join(DB_FILE);
        let state = Self {
            dir: dir.to_owned(),
            directory_id,
            database_id: identity(&db)?,
            db,
            native,
            files: files(dir)?,
            keys: keys(dir, native)?,
            locks,
        };
        state.check()?;
        Ok(state)
    }

    fn check(&self) -> Result<()> {
        for lock in &self.locks {
            lock.check()?;
        }
        platform::check_private(&self.dir, true)?;
        ensure!(
            snapshot::identity(&self.dir)? == self.directory_id
                && identity(&self.db)? == self.database_id
                && files(&self.dir)? == self.files
                && keys(&self.dir, self.native)? == self.keys,
            "Recovery input or keys changed"
        );
        Ok(())
    }
}

pub(super) struct Pair {
    pub(super) source: Profile,
    pub(super) staged: Profile,
    source_file: Option<Stamp>,
    staged_file: Option<Stamp>,
    wal: [Option<Stamp>; 2],
}

impl Pair {
    pub(super) fn lock(source: &Path, staged: &Path) -> Result<Self> {
        for path in [source, staged] {
            ensure!(path.is_absolute(), "Use absolute recovery directories");
            platform::check_private(path, true)?;
        }
        if let Some(active) = std::env::var_os("CODEX_RC_CENTRAL_DIR") {
            ensure!(
                Path::new(&active) == source,
                "Conflicting recovery authority"
            );
        }
        let a = snapshot::identity(source)?;
        let b = snapshot::identity(staged)?;
        ensure!(a != b, "Recovery needs two distinct directories");
        let (source, staged) = if a < b {
            (Profile::lock(source, a)?, Profile::lock(staged, b)?)
        } else {
            let dst = Profile::lock(staged, b)?;
            (Profile::lock(source, a)?, dst)
        };
        ensure!(
            source.database_id != staged.database_id && (!source.native || staged.native),
            "Recovery requires distinct compatible databases"
        );
        let context = b"codex-rc:recovery:identity";
        let proof = hmac::sign(&root(&source.db)?, context);
        hmac::verify(&root(&staged.db)?, context, proof.as_ref())
            .map_err(|_| anyhow!("Different recovery identities"))?;
        let staged_file = stamp(&staged.db)?;
        if source.native != staged.native {
            import::verify_import(&source.dir, &staged.dir)?;
        } else {
            ensure!(
                source.keys == staged.keys,
                "Different recovery keys in the two installations"
            );
        }
        let wal = [
            stamp(&source.dir.join(format!("{DB_FILE}-wal")))?,
            stamp(&staged.dir.join(format!("{DB_FILE}-wal")))?,
        ];
        Ok(Self {
            source_file: stamp(&source.db)?,
            staged_file,
            source,
            staged,
            wal,
        })
    }

    pub(super) fn check(&self) -> Result<()> {
        self.source.check()?;
        self.staged.check()?;
        ensure!(
            stamp(&self.source.db)? == self.source_file,
            "Authority changed during recovery"
        );
        Ok(())
    }

    pub(super) fn check_preview(&self) -> Result<()> {
        self.check()?;
        ensure!(
            self.staged_file == stamp(&self.staged.db)?
                && self.wal
                    == [
                        stamp(&self.source.dir.join(format!("{DB_FILE}-wal")))?,
                        stamp(&self.staged.dir.join(format!("{DB_FILE}-wal")))?
                    ],
            "Recovery inputs changed during preview"
        );
        Ok(())
    }
}
