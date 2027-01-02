use anyhow::{Result, ensure};
use std::{
    ffi::CString,
    fs::{self, File, Metadata, OpenOptions},
    io,
    os::unix::fs::{DirBuilderExt, MetadataExt, OpenOptionsExt},
    path::{Component, Path},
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

fn check_parents(path: &Path) -> Result<()> {
    ensure!(
        path.is_absolute()
            && path.file_name().is_some()
            && !path.components().any(|c| c == Component::ParentDir),
        "Invalid state path"
    );
    let mut parents: Vec<_> = path.ancestors().skip(1).collect();
    while let Some(parent) = parents.pop() {
        ensure!(
            parent.symlink_metadata()?.is_dir(),
            "Unexpected state ancestor or link"
        );
    }
    Ok(())
}

pub fn validate_state_path(path: &Path) -> Result<()> {
    check_parents(path)?;
    match path.symlink_metadata() {
        Ok(metadata) => check_metadata(&metadata, true),
        Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(()),
        Err(error) => Err(error.into()),
    }
}

pub fn create_dir(path: &Path) -> Result<()> {
    validate_state_path(path)?;
    fs::DirBuilder::new().mode(0o700).create(path)?;
    check_private(path, true)
}

pub fn check_private(path: &Path, directory: bool) -> Result<()> {
    check_parents(path)?;
    check_metadata(&path.symlink_metadata()?, directory)
}

fn check_metadata(m: &Metadata, directory: bool) -> Result<()> {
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

pub(super) fn check_open(path: &Path, file: &File) -> Result<()> {
    let opened = file.metadata()?;
    check_metadata(&opened, false)?;
    check_parents(path)?;
    let current = path.symlink_metadata()?;
    ensure!(
        current.dev() == opened.dev() && current.ino() == opened.ino(),
        "Private file was replaced"
    );
    Ok(())
}

pub(super) fn create_file(path: &Path) -> Result<File> {
    Ok(OpenOptions::new()
        .read(true)
        .write(true)
        .create_new(true)
        .mode(0o600)
        .open(path)?)
}

pub(super) fn open_file(path: &Path, write: bool) -> Result<File> {
    check_parents(path)?;
    let before = path.symlink_metadata()?;
    check_metadata(&before, false)?;
    let file = OpenOptions::new()
        .read(true)
        .write(write)
        .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK)
        .open(path)?;
    let opened = file.metadata()?;
    ensure!(
        before.dev() == opened.dev() && before.ino() == opened.ino(),
        "Private file was replaced"
    );
    check_open(path, &file)?;
    Ok(file)
}

pub(super) fn publish_new(staged: &Path, path: &Path) -> Result<()> {
    let parent = path.parent().expect("validated private directory");
    let directory = OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_DIRECTORY | libc::O_NOFOLLOW)
        .open(parent)?;
    check_metadata(&directory.metadata()?, true)?;
    #[cfg(all(target_os = "linux", target_env = "gnu"))]
    {
        use std::os::{fd::AsRawFd, unix::ffi::OsStrExt};
        let fd = directory.as_raw_fd();
        let name = |p: &Path| CString::new(p.file_name().expect("private file name").as_bytes());
        let old = name(staged)?;
        let new = name(path)?;
        // SAFETY: both names are live NUL-terminated basenames in this same open directory.
        let result =
            unsafe { libc::renameat2(fd, old.as_ptr(), fd, new.as_ptr(), libc::RENAME_NOREPLACE) };
        if result != 0 {
            return Err(io::Error::last_os_error().into());
        }
    }
    #[cfg(not(all(target_os = "linux", target_env = "gnu")))]
    {
        fs::hard_link(staged, path)?;
        fs::remove_file(staged)?;
    }
    directory.sync_all()?;
    Ok(())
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

/// Resolve both attributes from the service UID. Neither a login alias
/// sharing that UID nor a process HOME override selects the control socket.
#[cfg(target_os = "linux")]
pub(crate) fn service_account() -> Result<(String, std::path::PathBuf)> {
    use std::{ffi::CStr, os::unix::ffi::OsStrExt};
    let mut record = std::mem::MaybeUninit::<libc::passwd>::uninit();
    let mut buf = vec![0u8; 65536];
    let mut result = std::ptr::null_mut();
    // SAFETY: both strings are checked and copied before the buffer is dropped.
    unsafe {
        let uid = libc::geteuid();
        let status = libc::getpwuid_r(
            uid,
            record.as_mut_ptr(),
            buf.as_mut_ptr().cast(),
            buf.len(),
            &mut result,
        );
        ensure!(
            status == 0
                && !result.is_null()
                && (*result).pw_uid == uid
                && !(*result).pw_name.is_null()
                && !(*result).pw_dir.is_null(),
            "Cannot verify service account"
        );
        let name = CStr::from_ptr((*result).pw_name).to_str()?.to_owned();
        let home = std::ffi::OsStr::from_bytes(CStr::from_ptr((*result).pw_dir).to_bytes());
        Ok((name, home.into()))
    }
}

pub fn is_own_user(name: &str) -> Result<bool> {
    // SAFETY: geteuid has no arguments and retains no pointers.
    Ok(local_uid(name)? == unsafe { libc::geteuid() })
}

/// Restore terminal echo even if the operator cancels a prompt.
pub struct HiddenInput(libc::termios);

impl HiddenInput {
    pub fn enter() -> io::Result<Self> {
        let mut mode = std::mem::MaybeUninit::<libc::termios>::uninit();
        // SAFETY: the OS initializes mode on success and keeps no pointers.
        unsafe {
            if libc::tcgetattr(libc::STDIN_FILENO, mode.as_mut_ptr()) != 0 {
                return Err(io::Error::last_os_error());
            }
            let original = mode.assume_init();
            let mut hidden = original;
            hidden.c_lflag &= !(libc::ECHO | libc::ECHONL);
            if libc::tcsetattr(libc::STDIN_FILENO, libc::TCSAFLUSH, &hidden) != 0 {
                return Err(io::Error::last_os_error());
            }
            Ok(Self(original))
        }
    }
}

impl Drop for HiddenInput {
    fn drop(&mut self) {
        // SAFETY: this is the original mode obtained from the same terminal.
        unsafe {
            libc::tcsetattr(libc::STDIN_FILENO, libc::TCSAFLUSH, &self.0);
        }
    }
}
