use anyhow::{Result, ensure};
use std::{
    ffi::CString,
    fs::{self, File, OpenOptions},
    os::unix::fs::{DirBuilderExt, MetadataExt, OpenOptionsExt},
    path::Path,
};

pub fn require_user() -> Result<()> {
    // SAFETY: the process uid accessors take no arguments and retain no pointers.
    unsafe {
        ensure!(
            libc::geteuid() != 0 && libc::geteuid() == libc::getuid(),
            "Run as an ordinary user"
        );
    }
    Ok(())
}

pub fn create_dir(path: &Path) -> Result<()> {
    fs::DirBuilder::new().mode(0o700).create(path)?;
    check_private(path, true)
}

pub fn check_private(path: &Path, directory: bool) -> Result<()> {
    let m = path.symlink_metadata()?;
    ensure!(
        if directory {
            m.is_dir()
        } else {
            m.is_file() && m.nlink() == 1
        },
        "Invalid state file type or link"
    );
    // SAFETY: geteuid does not dereference any caller-provided pointers.
    ensure!(
        m.uid() == unsafe { libc::geteuid() } && m.mode() & 0o077 == 0,
        "State must be private and owned by the current user"
    );
    Ok(())
}

pub fn create_file(path: &Path) -> Result<File> {
    Ok(OpenOptions::new()
        .read(true)
        .write(true)
        .create_new(true)
        .mode(0o600)
        .open(path)?)
}

pub fn open_file(path: &Path, write: bool) -> Result<File> {
    check_private(path, false)?;
    Ok(OpenOptions::new()
        .read(true)
        .write(write)
        .custom_flags(libc::O_NOFOLLOW)
        .open(path)?)
}

pub fn local_uid(name: &str) -> Result<libc::uid_t> {
    let name = CString::new(name)?;
    let mut record = std::mem::MaybeUninit::<libc::passwd>::uninit();
    let mut buf = vec![0u8; 65536];
    let mut result = std::ptr::null_mut();
    // SAFETY: both buffers live until after the result is consumed. No pointer escapes.
    unsafe {
        let status = libc::getpwnam_r(
            name.as_ptr(),
            record.as_mut_ptr(),
            buf.as_mut_ptr().cast(),
            buf.len(),
            &mut result,
        );
        ensure!(
            status == 0 && !result.is_null(),
            "Cannot verify local account"
        );
        ensure!(
            (*result).pw_uid != 0,
            "Privileged SSH accounts are not allowed"
        );
        Ok((*result).pw_uid)
    }
}

pub fn is_own_user(name: &str) -> Result<bool> {
    // SAFETY: geteuid has no arguments and retains no pointers.
    Ok(local_uid(name)? == unsafe { libc::geteuid() })
}

/// Only inspect metadata for the explicitly configured self binding. The
/// actual connection is always opened by sshd, including on loopback.
pub fn verify_self_socket(path: &Path) -> Result<()> {
    use std::os::unix::fs::FileTypeExt;
    // SAFETY: geteuid has no arguments and retains no pointers.
    let uid = unsafe { libc::geteuid() };
    match path.symlink_metadata() {
        Ok(m) => ensure!(
            m.uid() == uid && (m.is_symlink() || m.file_type().is_socket()),
            "Invalid self SSH control socket"
        ),
        Err(err) if err.kind() == std::io::ErrorKind::NotFound => return Ok(()),
        Err(err) => return Err(err.into()),
    }
    match path.metadata() {
        Ok(m) => ensure!(
            m.uid() == uid && m.file_type().is_socket(),
            "Invalid self SSH socket owner"
        ),
        Err(err) if err.kind() == std::io::ErrorKind::NotFound => {}
        Err(err) => return Err(err.into()),
    }
    Ok(())
}
