//! Host OS operations only. Target OS selection lives in the SSH layer.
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
    ensure!(path.file_name().is_some(), "Invalid private file name");
    let parent = path.parent().context("Missing private file parent")?;
    check_private(parent, true)?;
    let staged = parent.join(format!(".private-write-{}", uuid::Uuid::new_v4().simple()));
    let mut file = create_file(&staged)?;
    let result = (|| {
        check_open(&staged, &file)?;
        write(&mut file)?;
        file.sync_all()?;
        check_open(&staged, &file)?;
        drop(file);
        publish_new(&staged, path)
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

pub fn lock(directory: &Path) -> Result<File> {
    check_private(directory, true)?;
    let path = directory.join("rust-server.lock");
    let file = if path.try_exists()? {
        open_file(&path, true)?
    } else {
        let file = create_file(&path)?;
        check_open(&path, &file)?;
        file
    };
    file.try_lock()
        .context("This state directory is already in use")?;
    check_open(&path, &file)?;
    Ok(file)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{io, path::PathBuf};

    fn private() -> Result<(tempfile::TempDir, PathBuf)> {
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
