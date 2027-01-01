//! Each attempt owns one 0700 directory. Keep file descriptors until the
//! worker is done, and only unlink matching inodes on failure or cancellation.
use super::{Progress, wire::Sink};
use crate::{crypto::hex, platform};
use anyhow::{Result, ensure};
use ring::digest::{self, SHA256};
use std::{
    fs::{self, File},
    os::{
        fd::AsRawFd,
        unix::fs::{FileExt, MetadataExt, OpenOptionsExt},
    },
    path::{Path, PathBuf},
    sync::Arc,
    time::{Duration, Instant},
};
use uuid::Uuid;

fn same(file: &File, path: &Path) -> bool {
    matches!((file.metadata(),path.symlink_metadata()),(Ok(a),Ok(b)) if a.dev()==b.dev() && a.ino()==b.ino())
}

pub(super) struct Folder {
    pub path: PathBuf,
    handle: File,
    files: Vec<(&'static str, Arc<File>)>,
}

impl Folder {
    pub(super) fn new(root: &Path) -> Result<Self> {
        platform::require_user()?;
        platform::check_private(root, true)?;
        ensure!(
            root.canonicalize()?.as_os_str() == root.as_os_str(),
            "Noncanonical installation"
        );
        let path = root.join(format!(".rust-download-{}", Uuid::new_v4()));
        platform::create_dir(&path)?;
        let handle = File::options()
            .read(true)
            .custom_flags(libc::O_DIRECTORY | libc::O_NOFOLLOW)
            .open(&path)?;
        let folder = Self {
            path,
            handle,
            files: Vec::new(),
        };
        folder.check()?;
        Ok(folder)
    }

    fn at(&self, name: &str) -> PathBuf {
        PathBuf::from(format!("/proc/self/fd/{}", self.handle.as_raw_fd())).join(name)
    }

    pub(super) fn check(&self) -> Result<()> {
        platform::check_private(&self.path, true)?;
        ensure!(
            same(&self.handle, &self.path),
            "Download directory replaced"
        );
        for (name, file) in &self.files {
            let path = self.path.join(name);
            platform::check_private(&path, false)?;
            ensure!(same(file, &path), "Download file replaced");
        }
        Ok(())
    }

    pub(super) fn create(&mut self, name: &'static str) -> Result<Arc<File>> {
        self.check()?;
        let file = Arc::new(
            File::options()
                .write(true)
                .create_new(true)
                .mode(0o600)
                .custom_flags(libc::O_NOFOLLOW)
                .open(self.at(name))?,
        );
        self.files.push((name, file.clone()));
        self.check()?;
        Ok(file)
    }

    pub(super) async fn save(&mut self, name: &'static str, bytes: Vec<u8>) -> Result<()> {
        write_at(self.create(name)?, bytes, 0).await
    }

    pub(super) async fn sync(&self) -> Result<()> {
        self.check()?;
        let files = self.files.clone();
        let dir = self.handle.try_clone()?;
        tokio::task::spawn_blocking(move || {
            for (_, file) in files {
                file.sync_all()?;
            }
            dir.sync_all()
        })
        .await??;
        self.check()
    }
}

impl Drop for Folder {
    fn drop(&mut self) {
        for (name, file) in &self.files {
            let path = self.at(name);
            if same(file, &path) {
                let _ = fs::remove_file(path);
            }
        }
        if same(&self.handle, &self.path) {
            let _ = fs::remove_dir(&self.path);
        }
    }
}

async fn write_at(file: Arc<File>, bytes: Vec<u8>, pos: u64) -> Result<()> {
    tokio::task::spawn_blocking(move || file.write_all_at(&bytes, pos)).await??;
    Ok(())
}

pub(super) struct Archive<'a, F> {
    file: Arc<File>,
    digest: digest::Context,
    progress: Progress,
    last: Option<(Instant, u64)>,
    report: &'a mut F,
}

impl<'a, F: FnMut(Progress) -> Result<()>> Archive<'a, F> {
    pub(super) fn new(file: Arc<File>, size: u64, report: &'a mut F) -> Self {
        Self {
            file,
            digest: digest::Context::new(&SHA256),
            progress: Progress {
                downloaded_bytes: 0,
                total_bytes: size,
            },
            last: None,
            report,
        }
    }

    pub(super) fn finish(self, sha: &str) -> Result<Progress> {
        ensure!(
            self.progress.downloaded_bytes == self.progress.total_bytes
                && hex(self.digest.finish().as_ref()) == sha,
            "Signed archive mismatch"
        );
        Ok(self.progress)
    }
}

impl<F: FnMut(Progress) -> Result<()>> Sink for Archive<'_, F> {
    async fn write(&mut self, bytes: &[u8]) -> Result<()> {
        let start = self.progress.downloaded_bytes;
        let n = bytes.len() as u64;
        ensure!(
            n > 0 && n <= self.progress.total_bytes - start,
            "Archive write exceeds signed size"
        );
        write_at(self.file.clone(), bytes.to_owned(), start).await?;
        self.digest.update(bytes);
        let count = start + n;
        self.progress.downloaded_bytes = count;
        // Reserve the last event for a successful sync and release::inspect.
        if count < self.progress.total_bytes
            && self.last.is_none_or(|(t, old)| {
                count - old >= 1024 * 1024 || t.elapsed() >= Duration::from_secs(1)
            })
        {
            (self.report)(self.progress)?;
            self.last = Some((Instant::now(), count));
        }
        Ok(())
    }
}
