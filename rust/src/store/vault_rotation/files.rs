//! Private installed Rust profiles only. Keep both key files recoverable
//! until the database transaction preceding the file switch is durable.
use super::{
    DB_FILE, PERSONAL, Secrets, Store, backup, platform, present, snapshot, verify_personal,
};
use anyhow::{Context, Result, ensure};
use ring::rand::{SecureRandom, SystemRandom};
use std::{
    fs,
    path::{Path, PathBuf},
};
use zeroize::Zeroizing;

type Key = Zeroizing<Vec<u8>>;

pub(super) struct Profile<'a> {
    pub dir: &'a Path,
    database: &'a Path,
    directory_id: (u64, u64),
    file_id: (u64, u64),
    session: Key,
    current: Key,
    recovery: Option<Key>,
    candidate: PathBuf,
    _service: platform::InstanceLock,
    #[cfg(unix)]
    _legacy: fs::File,
    #[cfg(windows)]
    _legacy: platform::InstanceLock,
}

fn optional(path: &Path) -> Result<Option<Key>> {
    present(path)?.then(|| backup::key(path)).transpose()
}

impl<'a> Profile<'a> {
    pub async fn open(database: &'a Path, next: i64) -> Result<Self> {
        platform::require_user()?;
        let dir = database.parent().context("Missing database directory")?;
        ensure!(
            database == dir.join(DB_FILE),
            "Expected a Rust service database"
        );
        Store::require_stamp(dir)?;
        platform::check_private(database, false)?;
        let directory_id = snapshot::identity(dir)?;
        // Also contend with Python maintenance commands using instance_locks.
        #[cfg(unix)]
        let legacy = {
            use std::os::unix::fs::{MetadataExt, OpenOptionsExt};
            let file = fs::File::options()
                .read(true)
                .custom_flags(libc::O_DIRECTORY | libc::O_NOFOLLOW)
                .open(dir)?;
            let stat = file.metadata()?;
            ensure!(
                (stat.dev(), stat.ino()) == directory_id,
                "State directory changed"
            );
            file.try_lock()
                .context("Another instance is using this state directory")?;
            file
        };
        #[cfg(windows)]
        let legacy = platform::named_lock(dir, ".instance.lock")?;
        let service = platform::lock(dir)?;
        verify_personal(&dir.join(PERSONAL)).await?;
        for suffix in ["-wal", "-shm", "-journal"] {
            present(&dir.join(format!("{DB_FILE}{suffix}")))?;
        }
        let profile = Self {
            dir,
            database,
            directory_id,
            file_id: snapshot::identity(database)?,
            session: backup::key(&dir.join("session-key"))?,
            current: backup::key(&dir.join("vault-key"))?,
            recovery: optional(&dir.join(backup::RECOVERY))?,
            candidate: dir.join(format!("vault-key.next-{next}")),
            _service: service,
            _legacy: legacy,
        };
        ensure!(
            profile.independent(&profile.current),
            "Duplicate vault key material"
        );
        profile.check(&profile.current)?;
        Ok(profile)
    }

    fn independent(&self, key: &[u8]) -> bool {
        key != self.session.as_slice()
            && self
                .recovery
                .as_ref()
                .is_none_or(|k| k.as_slice() != key && *k != self.session)
    }

    fn check(&self, active: &[u8]) -> Result<()> {
        Store::require_stamp(self.dir)?;
        platform::check_private(self.database, false)?;
        ensure!(
            snapshot::identity(self.dir)? == self.directory_id
                && snapshot::identity(self.database)? == self.file_id
                && backup::key(&self.dir.join("session-key"))? == self.session
                && backup::key(&self.dir.join("vault-key"))?.as_slice() == active
                && optional(&self.dir.join(backup::RECOVERY))? == self.recovery,
            "Private state changed during vault rotation"
        );
        Ok(())
    }

    pub fn active(&self) -> Result<Secrets> {
        Secrets::new(&self.session, &self.current)
    }

    pub fn destination(&self, candidate: &Option<Key>) -> Result<Secrets> {
        Secrets::new(&self.session, candidate.as_ref().unwrap_or(&self.current))
    }

    // No candidate file is valid only after a successful rename. The caller
    // must authenticate the on-disk key against the pending marker in that case.
    pub fn candidate(&self, create: bool) -> Result<Option<Key>> {
        self.check(&self.current)?;
        if create && !present(&self.candidate)? {
            let mut bytes = Zeroizing::new([0_u8; 32]);
            SystemRandom::new()
                .fill(bytes.as_mut_slice())
                .map_err(|_| anyhow::anyhow!("Vault key generation failed"))?;
            platform::write_new(&self.candidate, bytes.as_slice())?;
        }
        let key = optional(&self.candidate)?;
        if let Some(value) = &key {
            ensure!(
                *value != self.current && self.independent(value),
                "Pending vault key must be independent"
            );
        }
        Ok(key)
    }

    pub fn recheck(&self, key: &Option<Key>) -> Result<()> {
        self.check(&self.current)?;
        ensure!(
            optional(&self.candidate)? == *key,
            "Pending vault key changed"
        );
        Ok(())
    }

    pub fn publish(&self, key: &Option<Key>) -> Result<()> {
        self.recheck(key)?;
        if key.is_some() {
            // Both names are in the same private directory. One rename
            // replaces the old key and removes the candidate name atomically.
            fs::rename(&self.candidate, self.dir.join("vault-key"))?;
        }
        // Retry the durability barrier even when a prior run already renamed.
        #[cfg(unix)]
        fs::File::open(self.dir)?.sync_all()?;
        #[cfg(windows)]
        fs::File::options()
            .write(true)
            .open(self.dir.join("vault-key"))?
            .sync_all()?;
        self.check_published(key)
    }

    pub fn check_published(&self, key: &Option<Key>) -> Result<()> {
        self.check(key.as_ref().unwrap_or(&self.current))?;
        ensure!(!present(&self.candidate)?, "Incomplete vault key switch");
        Ok(())
    }
}
