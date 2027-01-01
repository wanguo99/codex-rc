//! Host OS operations only. Target OS selection lives in the SSH layer.
#[cfg(target_os = "linux")]
mod self_socket;
#[cfg(target_os = "linux")]
pub(crate) use self_socket::SelfSocket;
#[cfg(unix)]
mod unix;
#[cfg(unix)]
pub use unix::*;
#[cfg(windows)]
mod windows;
#[cfg(windows)]
pub use windows::*;
#[cfg(any(test, windows))]
mod windows_names;

use anyhow::{Context, Result, ensure};
use std::{
    fs::{self, File},
    io::{Read, Write},
    path::Path,
};
use zeroize::Zeroizing;

pub fn write_new(path: &Path, bytes: &[u8]) -> Result<()> {
    write_staged(path, |file| Ok(file.write_all(bytes)?))
}

fn write_staged(path: &Path, write: impl FnOnce(&mut File) -> Result<()>) -> Result<()> {
    stage(path, write, publish_new)
}

/// Publish complete snapshots only. The destination name is a fixed basename
/// chosen by the service and the private parent is held throughout staging.
pub(crate) fn replace_private(path: &Path, bytes: &[u8]) -> Result<()> {
    stage(
        path,
        |f| Ok(f.write_all(bytes)?),
        |src, dest| {
            fs::rename(src, dest)?;
            #[cfg(unix)]
            File::open(dest.parent().context("Missing parent")?)?.sync_all()?;
            Ok(())
        },
    )
}

fn stage(
    path: &Path,
    write: impl FnOnce(&mut File) -> Result<()>,
    publish: impl FnOnce(&Path, &Path) -> Result<()>,
) -> Result<()> {
    ensure!(path.file_name().is_some(), "Invalid private file name");
    let parent = path.parent().context("Missing private file parent")?;
    check_private(parent, true)?;
    #[cfg(windows)]
    let _parents = windows::pin_parents(path, true)?;
    let staged = parent.join(format!(".private-write-{}", uuid::Uuid::new_v4().simple()));
    let mut file = create_file(&staged)?;
    let result = (|| {
        check_open(&staged, &file)?;
        write(&mut file)?;
        file.sync_all()?;
        check_open(&staged, &file)?;
        drop(file);
        publish(&staged, path)
    })();
    if let Err(error) = result {
        // Publication may already have succeeded before a directory sync failed.
        // Only the unique stage belongs to this attempt. Never remove the target.
        if let Err(cleanup) = fs::remove_file(&staged)
            && cleanup.kind() != std::io::ErrorKind::NotFound
        {
            return Err(error.context("Could not remove private file stage"));
        }
        return Err(error);
    }
    check_private(path, false)
}

pub fn read(path: &Path) -> Result<Zeroizing<Vec<u8>>> {
    #[cfg(windows)]
    let _parents = windows::pin_parents(path, false)?;
    let mut bytes = Zeroizing::new(Vec::new());
    let file = open_file(path, false)?;
    (&file).take(1024 * 1024 + 1).read_to_end(&mut bytes)?;
    ensure!(
        bytes.len() <= 1024 * 1024,
        "Private file exceeds size limit"
    );
    check_open(path, &file)?;
    Ok(bytes)
}

pub struct InstanceLock {
    file: File,
    #[cfg(windows)]
    _parents: Vec<File>,
}

#[cfg(unix)]
impl Drop for InstanceLock {
    fn drop(&mut self) {
        // A concurrent fork can keep the open file description alive until
        // exec. Release the lock at the guard boundary, before closing our fd.
        let _ = self.file.unlock();
    }
}

pub fn lock(directory: &Path) -> Result<InstanceLock> {
    named_lock(directory, "rust-server.lock")
}

pub(crate) fn named_lock(directory: &Path, name: &'static str) -> Result<InstanceLock> {
    check_private(directory, true)?;
    // One directory per Rust instance. The OS locks the file object, so the
    // same directory reached via a case alias still contends on the same lock.
    let path = directory.join(name);
    #[cfg(windows)]
    let parents = windows::pin_parents(&path, true)?;
    let file = if path.try_exists()? {
        open_file(&path, true)?
    } else {
        let file = create_file(&path)?;
        check_open(&path, &file)?;
        file
    };
    file.try_lock()
        .context("This state directory is already in use")?;
    let held = InstanceLock {
        file,
        #[cfg(windows)]
        _parents: parents,
    };
    check_open(&path, &held.file)?;
    Ok(held)
}

#[cfg(test)]
pub(crate) fn test_directory() -> Result<(tempfile::TempDir, std::path::PathBuf)> {
    #[cfg(unix)]
    let tmp = tempfile::tempdir()?;
    #[cfg(windows)]
    let tmp = tempfile::tempdir_in(windows::user_local_appdata()?)?;
    #[cfg(unix)]
    let dir = tmp.path().canonicalize()?.join("state");
    #[cfg(windows)]
    let dir = tmp.path().join("state");
    validate_state_path(&dir)?;
    create_dir(&dir)?;
    Ok((tmp, dir))
}

#[cfg(test)]
mod tests {
    use super::test_directory as private;
    use super::*;
    use std::io;

    fn assert_contended(dir: &Path) {
        let error = lock(dir).err().expect("contender acquired a second lock");
        assert_eq!(error.to_string(), "This state directory is already in use");
        assert!(matches!(
            error.downcast_ref::<fs::TryLockError>(),
            Some(fs::TryLockError::WouldBlock)
        ));
    }

    #[test]
    fn instance_lock_contends_across_processes_and_releases() -> Result<()> {
        const CHILD: &str = "CODEX_RC_TEST_LOCK_CONTENDER";
        #[cfg(windows)]
        let alias = "STATE";
        #[cfg(unix)]
        let alias = "state";

        if std::env::var_os(CHILD).is_some() {
            let dir = std::env::current_dir()?.join(alias);
            assert!(dir.join("rust-server.lock").is_file());
            assert_contended(&dir);
            println!("lock contention verified");
            return Ok(());
        }

        let (tmp, dir) = private()?;
        let held = lock(&dir).context("acquiring the initial instance lock")?;
        let alias = dir.with_file_name(alias);
        assert_contended(&alias);
        let output = std::process::Command::new(std::env::current_exe()?)
            .args([
                "--exact",
                "platform::tests::instance_lock_contends_across_processes_and_releases",
                "--nocapture",
            ])
            .current_dir(tmp.path())
            .env(CHILD, "1")
            .output()
            .context("running the instance lock contender")?;
        assert!(
            output.status.success()
                && String::from_utf8_lossy(&output.stdout).contains("lock contention verified"),
            "instance lock contender failed: {output:?}"
        );
        #[cfg(windows)]
        assert!(fs::rename(&dir, dir.with_file_name("moved")).is_err());
        drop(held);
        let _reopened = lock(&alias).context("reopening after releasing the instance lock")?;
        assert_eq!(fs::read_dir(&dir)?.count(), 1);
        Ok(())
    }

    #[cfg(unix)]
    #[test]
    fn instance_lock_releases_with_an_inherited_descriptor() -> Result<()> {
        let (_tmp, dir) = private()?;
        let held = lock(&dir).context("acquiring the initial instance lock")?;
        // Like fork, try_clone shares the open file description. Keep this
        // descriptor alive until the next owner has acquired the lock.
        let inherited = held.file.try_clone()?;
        drop(held);
        let _reopened = lock(&dir).context("reopening before the inherited descriptor closes")?;
        drop(inherited);
        assert_contended(&dir);
        Ok(())
    }

    #[test]
    fn incomplete_writes_and_collisions_leave_no_stage() -> Result<()> {
        let (_tmp, dir) = private()?;
        let path = dir.join("secret");
        let error = write_staged(&path, |file| {
            file.write_all(b"partial")?;
            assert!(!path.try_exists()?);
            Err(io::Error::other("interrupted").into())
        })
        .unwrap_err();
        assert_eq!(error.to_string(), "interrupted");
        assert_eq!(fs::read_dir(&dir)?.count(), 0);
        write_new(&path, b"old")?;
        assert!(write_new(&path, b"new").is_err());
        assert_eq!(&*read(&path)?, b"old");
        assert_eq!(fs::read_dir(&dir)?.count(), 1);
        Ok(())
    }

    #[test]
    fn concurrent_publication_has_one_complete_winner() -> Result<()> {
        let (_tmp, dir) = private()?;
        let path = dir.join("secret");
        let barrier = std::sync::Barrier::new(2);
        let attempt = |byte| {
            barrier.wait();
            write_new(&path, &vec![byte; 65536]).is_ok()
        };
        let (a, b) = std::thread::scope(|scope| {
            let a = scope.spawn(|| attempt(1));
            let b = attempt(2);
            (a.join().unwrap(), b)
        });
        assert_ne!(a, b);
        assert_eq!(*read(&path)?, vec![if a { 1 } else { 2 }; 65536]);
        assert_eq!(fs::read_dir(&dir)?.count(), 1);
        Ok(())
    }

    #[test]
    fn rejects_linked_files_and_oversize_input() -> Result<()> {
        let (_tmp, dir) = private()?;
        let path = dir.join("secret");
        write_new(&path, b"data")?;
        let other = dir.join("another");
        fs::hard_link(&path, &other)?;
        assert!(check_private(&path, false).is_err());
        assert!(read(&other).is_err());
        fs::remove_file(other)?;
        fs::write(&path, vec![b'a'; 1024 * 1024 + 1])?;
        assert!(read(&path).is_err());
        Ok(())
    }

    #[cfg(unix)]
    #[test]
    fn rejects_broad_permissions_links_and_replaced_files() -> Result<()> {
        use std::os::unix::fs::{PermissionsExt, symlink};
        let (_tmp, dir) = private()?;
        let path = dir.join("secret");
        write_new(&path, b"old")?;
        let file = open_file(&path, false)?;
        fs::rename(&path, dir.join("old"))?;
        write_new(&path, b"new")?;
        assert!(check_open(&path, &file).is_err());
        let link = dir.join("link");
        symlink(&path, &link)?;
        assert!(read(&link).is_err());
        assert!(write_new(&link, b"replacement").is_err());
        assert_eq!(&*read(&path)?, b"new");
        let alias = dir.with_file_name("alias");
        symlink(&dir, &alias)?;
        assert!(validate_state_path(&alias).is_err());
        assert!(create_dir(&alias.join("nested")).is_err());
        assert!(read(&alias.join("secret")).is_err());
        assert!(validate_state_path(&dir.join("../other")).is_err());
        fs::set_permissions(&path, fs::Permissions::from_mode(0o640))?;
        assert!(read(&path).is_err());
        fs::set_permissions(&dir, fs::Permissions::from_mode(0o750))?;
        assert!(validate_state_path(&dir).is_err());
        assert!(write_new(&dir.join("other"), b"x").is_err());
        Ok(())
    }
}
