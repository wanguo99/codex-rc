//! Closed WAL databases must not acquire new sidecars. For an existing WAL
//! pair use SQLite's normal read-only view so committed frames are included.
use super::{key_status, present, snapshot};
use anyhow::{Result, ensure};
use sqlx::SqliteConnection;
use std::{
    path::{Path, PathBuf},
    time::SystemTime,
};

#[derive(PartialEq)]
struct FileStamp {
    id: (u64, u64),
    modified: SystemTime,
    len: u64,
}

impl FileStamp {
    fn read(path: &Path) -> Result<Self> {
        let metadata = path.symlink_metadata()?;
        Ok(Self {
            id: snapshot::identity(path)?,
            modified: metadata.modified()?,
            len: metadata.len(),
        })
    }
}

#[derive(PartialEq)]
pub(super) struct Image {
    path: PathBuf,
    main: FileStamp,
    wal: Option<FileStamp>,
}

impl Image {
    pub(super) fn inspect(dir: &Path, name: &str) -> Result<Option<Self>> {
        let path = dir.join(name);
        let wal = dir.join(format!("{name}-wal"));
        let exists = present(&path)?;
        let has_wal = present(&wal)?;
        ensure!(
            !present(&dir.join(format!("{name}-journal")))?
                && present(&dir.join(format!("{name}-shm")))? == has_wal
                && (exists || !has_wal),
            "Incomplete SQLite snapshot"
        );
        if !exists {
            return Ok(None);
        }
        Ok(Some(Self {
            main: FileStamp::read(&path)?,
            wal: has_wal.then(|| FileStamp::read(&wal)).transpose()?,
            path,
        }))
    }

    pub(super) async fn reader(&self) -> Result<SqliteConnection> {
        if self.wal.is_some() {
            snapshot::reader(&self.path).await
        } else {
            key_status::open(&self.path).await
        }
    }

    pub(super) async fn copy(&self, destination: &Path) -> Result<()> {
        snapshot::copy_offline(self.reader().await?, destination).await
    }
}
