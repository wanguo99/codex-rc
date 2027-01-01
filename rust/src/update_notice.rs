//! A prepared release switch is the only shutdown that advertises an update.
use anyhow::{Result, ensure};
use serde::Deserialize;
use std::{
    fs::{File, OpenOptions},
    io::Read,
    path::{Path, PathBuf},
    sync::Arc,
    time::Duration,
};
use tokio::sync::oneshot;
use tokio_util::{
    sync::CancellationToken,
    task::{TaskTracker, task_tracker::TaskTrackerToken},
};

const JOURNAL_LIMIT: u64 = 4096;
const DEADLINE: Duration = Duration::from_millis(350);

#[derive(Default)]
pub(crate) struct UpdateNotice {
    running: Running,
    updating: CancellationToken,
    writers: TaskTracker,
}

impl UpdateNotice {
    pub(crate) fn register(&self) -> TaskTrackerToken {
        self.writers.token()
    }

    pub(crate) async fn notified(&self) {
        self.updating.cancelled().await;
    }

    pub(crate) async fn announce(&self) {
        if tokio::time::timeout(DEADLINE, self.flush()).await.is_err() {
            eprintln!("Update notification incomplete, proceeding with shutdown");
        }
    }

    async fn flush(&self) {
        if !self.updating.is_cancelled() {
            let Some(running) = self.running.0.clone() else {
                return;
            };
            // Keep even a stalled filesystem outside the runtime's shutdown
            // join. A late result cannot wake writers once the receiver drops.
            let (send, recv) = oneshot::channel();
            let probe = std::thread::Builder::new().spawn(move || {
                let _ = send.send(running.prepared().unwrap_or(false));
            });
            if probe.is_err() {
                eprintln!("Update notification incomplete, proceeding with shutdown");
                return;
            }
            if recv.await != Ok(true) {
                return;
            }
            self.updating.cancel();
            self.writers.close();
        }
        self.writers.wait().await;
    }
}

struct Running(Option<Arc<Executable>>);

impl Default for Running {
    fn default() -> Self {
        Self(Executable::current().ok().map(Arc::new))
    }
}

struct Executable {
    path: PathBuf,
    // Retaining the original handle prevents identity reuse after a rename.
    file: File,
}

impl Executable {
    fn current() -> Result<Self> {
        let path = std::env::current_exe()?;
        let file = regular(&path)?;
        #[cfg(target_os = "linux")]
        ensure!(identity(&file)? == identity(&File::open("/proc/self/exe")?)?);
        Ok(Self { path, file })
    }

    fn prepared(&self) -> Result<bool> {
        #[derive(Deserialize)]
        struct Transaction {
            phase: String,
        }

        let original = identity(&self.file)?;
        let mut old = self.path.as_os_str().to_os_string();
        old.push(".old");
        ensure!(identity(&regular(Path::new(&old))?)? == original);

        let journal = self.path.with_file_name("publish-transaction.json");
        let file = regular(&journal)?;
        let journal_id = identity(&file)?;
        let size = file.metadata()?.len();
        ensure!(size <= JOURNAL_LIMIT);
        let mut data = Vec::new();
        (&file).take(JOURNAL_LIMIT + 1).read_to_end(&mut data)?;
        ensure!(data.len() as u64 == size);
        // serde also accepts a sequence as a struct. Require an object and
        // reject ambiguous duplicate phases while allowing publisher metadata.
        ensure!(data.iter().find(|b| !b.is_ascii_whitespace()) == Some(&b'{'));
        ensure!(serde_json::from_slice::<Transaction>(&data)?.phase == "prepared");
        Ok(identity(&regular(&journal)?)? == journal_id
            && identity(&regular(&self.path)?)? == original
            && identity(&regular(Path::new(&old))?)? == original)
    }
}

fn regular(path: &Path) -> Result<File> {
    ensure!(path.symlink_metadata()?.is_file());
    let mut options = OpenOptions::new();
    options.read(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        options.custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK);
    }
    #[cfg(windows)]
    {
        use std::os::windows::fs::OpenOptionsExt;
        use windows_sys::Win32::Storage::FileSystem::FILE_FLAG_OPEN_REPARSE_POINT;
        options.custom_flags(FILE_FLAG_OPEN_REPARSE_POINT);
    }
    let file = options.open(path)?;
    ensure!(file.metadata()?.is_file());
    Ok(file)
}

#[cfg(unix)]
fn identity(file: &File) -> Result<(u64, u64)> {
    use std::os::unix::fs::MetadataExt;
    let meta = file.metadata()?;
    Ok((meta.dev(), meta.ino()))
}

#[cfg(windows)]
fn identity(file: &File) -> Result<(u64, u64)> {
    use std::os::windows::io::AsRawHandle;
    use windows_sys::Win32::Storage::FileSystem::{
        BY_HANDLE_FILE_INFORMATION, FILE_ATTRIBUTE_REPARSE_POINT, FILE_TYPE_DISK,
        GetFileInformationByHandle, GetFileType,
    };
    let handle = file.as_raw_handle();
    let mut info = BY_HANDLE_FILE_INFORMATION::default();
    // SAFETY: the borrowed file remains open and info is writable for this call.
    unsafe {
        ensure!(GetFileType(handle) == FILE_TYPE_DISK);
        ensure!(GetFileInformationByHandle(handle, &mut info) != 0);
    }
    ensure!(info.dwFileAttributes & FILE_ATTRIBUTE_REPARSE_POINT == 0);
    Ok((
        u64::from(info.dwVolumeSerialNumber),
        (u64::from(info.nFileIndexHigh) << 32) | u64::from(info.nFileIndexLow),
    ))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;

    const PREPARED: &str = r#"{"phase":"prepared","schema":25}"#;

    fn fixture(root: &Path) -> Executable {
        let path = root.join("codex-rc.exe");
        fs::write(&path, "fixture").unwrap();
        let file = regular(&path).unwrap();
        fs::hard_link(&path, root.join("codex-rc.exe.old")).unwrap();
        fs::write(root.join("publish-transaction.json"), PREPARED).unwrap();
        Executable { path, file }
    }

    #[test]
    fn journal_must_be_a_bounded_prepared_object() {
        let root = tempfile::tempdir().unwrap();
        let exe = fixture(root.path());
        let journal = root.path().join("publish-transaction.json");
        fs::write(&journal, format!("{PREPARED:4096}")).unwrap();
        assert!(exe.prepared().unwrap());
        for invalid in [
            "{}",
            "{",
            "[]",
            r#"["prepared"]"#,
            r#"{"phase":"switching"}"#,
            r#"{"phase":"prepared","phase":"prepared"}"#,
            &format!("{PREPARED:4097}"),
        ] {
            fs::write(&journal, invalid).unwrap();
            assert!(!exe.prepared().unwrap_or(false));
        }
        fs::remove_file(&journal).unwrap();
        assert!(!exe.prepared().unwrap_or(false));
    }

    #[test]
    fn matching_names_and_content_do_not_replace_the_launch_identity() {
        let root = tempfile::tempdir().unwrap();
        let exe = fixture(root.path());
        let old = root.path().join("codex-rc.exe.old");
        fs::remove_file(&old).unwrap();
        assert!(!exe.prepared().unwrap_or(false));
        fs::copy(&exe.path, &old).unwrap();
        assert!(!exe.prepared().unwrap_or(false));
        fs::rename(&exe.path, root.path().join("original")).unwrap();
        fs::hard_link(&old, &exe.path).unwrap();
        assert!(!exe.prepared().unwrap_or(false));
        fs::remove_file(&old).unwrap();
        fs::hard_link(root.path().join("original"), &old).unwrap();
        assert!(!exe.prepared().unwrap_or(false));
    }

    #[cfg(unix)]
    #[test]
    fn symlinks_never_count_as_publisher_files() {
        use std::os::unix::fs::symlink;
        for name in [
            "codex-rc.exe.old",
            "codex-rc.exe",
            "publish-transaction.json",
        ] {
            let root = tempfile::tempdir().unwrap();
            let exe = fixture(root.path());
            let path = root.path().join(name);
            let other = root.path().join("other");
            fs::rename(&path, &other).unwrap();
            symlink(other, path).unwrap();
            assert!(!exe.prepared().unwrap_or(false));
        }
    }

    fn notice(root: &Path) -> UpdateNotice {
        UpdateNotice {
            running: Running(Some(Arc::new(fixture(root)))),
            updating: CancellationToken::new(),
            writers: TaskTracker::new(),
        }
    }

    #[tokio::test]
    async fn wake_all_writers_and_remember_the_switch_for_retries() {
        let root = tempfile::tempdir().unwrap();
        let notice = notice(root.path());
        let first = notice.register();
        let second = notice.register();
        let writer = |token| async {
            notice.notified().await;
            drop(token);
        };
        tokio::time::timeout(Duration::from_secs(2), async {
            tokio::join!(notice.announce(), writer(first), writer(second));
        })
        .await
        .unwrap();
        assert!(notice.writers.is_empty());
        tokio::time::timeout(Duration::from_millis(50), notice.notified())
            .await
            .unwrap();
    }

    #[tokio::test]
    async fn stalled_writer_cannot_hold_up_shutdown() {
        let root = tempfile::tempdir().unwrap();
        let notice = notice(root.path());
        let _stalled = notice.register();
        let start = tokio::time::Instant::now();
        tokio::time::timeout(Duration::from_secs(2), notice.announce())
            .await
            .unwrap();
        assert!(notice.updating.is_cancelled());
        assert_eq!(DEADLINE, Duration::from_millis(350));
        assert!(start.elapsed() >= DEADLINE);
    }
}
