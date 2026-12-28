//! Metadata-only validation of an explicitly granted service-account SSH
//! endpoint. Never open the local socket here. StreamLocal goes through sshd.
use anyhow::{Context, Result, ensure};
use std::{
    io::ErrorKind,
    os::unix::{
        ffi::OsStrExt,
        fs::{FileTypeExt, MetadataExt},
    },
    path::{Path, PathBuf},
};

#[derive(Clone)]
pub(crate) struct SelfSocket {
    alias: PathBuf,
    canonical: PathBuf,
    late: Option<PathBuf>,
    uid: u32,
}

// A configured entry and some parents may not have appeared yet. Pin the
// physical prefix which already exists. Don't follow broken or looping links.
fn expected(path: &Path) -> Result<PathBuf> {
    match path.symlink_metadata() {
        Ok(_) => Ok(path.canonicalize()?),
        Err(e) if e.kind() == ErrorKind::NotFound => {
            let parent = path.parent().context("No socket parent")?;
            Ok(expected(parent)?.join(path.file_name().context("Missing socket name")?))
        }
        Err(e) => Err(e.into()),
    }
}

impl SelfSocket {
    pub(crate) fn capture(path: &Path) -> Result<Self> {
        // SAFETY: geteuid is argument-free and retains no pointers.
        let uid = unsafe { libc::geteuid() };
        Self::new(path, Path::new("/tmp"), uid)
    }
    fn new(path: &Path, temp: &Path, uid: u32) -> Result<Self> {
        ensure!(
            path.is_absolute(),
            "Expected an absolute control socket path"
        );
        let canonical = expected(path)?;
        let late = if path.ends_with("app-server-control/app-server-control.sock")
            && path
                .symlink_metadata()
                .is_err_and(|e| e.kind() == ErrorKind::NotFound)
        {
            let hex = crate::crypto::sha256(canonical.as_os_str().as_bytes());
            Some(temp.join(format!("codex-daemon-{uid}")).join(hex))
        } else {
            None
        };
        Ok(Self {
            alias: path.to_owned(),
            canonical,
            late,
            uid,
        })
    }
    pub(crate) fn resolve(&self, binding: &str) -> Result<String> {
        ensure!(Path::new(binding) == self.alias, "Socket binding changed");
        let link = self.alias.symlink_metadata()?;
        ensure!(link.uid() == self.uid, "Untrusted socket alias");
        let parent = self
            .alias
            .parent()
            .context("No alias parent")?
            .canonicalize()?;
        let resolved = self.alias.canonicalize()?;
        let physical = resolved.parent().context("No socket directory")?;
        let late = self.late.as_ref() == Some(&resolved);
        if late {
            ensure!(
                Some(parent.as_path()) == self.canonical.parent()
                    && link.file_type().is_symlink()
                    && self.alias.read_link()?.as_os_str() == resolved.as_os_str(),
                "Unverified native socket link"
            );
        } else {
            ensure!(resolved == self.canonical, "Socket destination changed");
        }
        for dir in [&parent as &Path, physical] {
            let m = dir.symlink_metadata()?;
            ensure!(
                m.is_dir()
                    && m.uid() == self.uid
                    && m.mode() & 0o022 == 0
                    && (!late || dir != physical || m.mode() & 0o7777 == 0o700),
                "Untrusted socket directory"
            );
        }
        let m = resolved.symlink_metadata()?;
        ensure!(
            m.file_type().is_socket()
                && m.uid() == self.uid
                && m.mode() & 0o022 == 0
                && (!late || m.mode() & 0o7777 == 0o600),
            "Untrusted control socket"
        );
        let path = resolved
            .to_str()
            .context("Unrepresentable control socket")?;
        ensure!(
            crate::config::valid_socket_path(path),
            "Invalid physical control socket"
        );
        Ok(path.to_owned())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{
        fs,
        os::unix::{
            fs::{PermissionsExt, symlink},
            net::UnixListener,
        },
    };

    fn mode(path: &Path, bits: u32) -> Result<()> {
        Ok(fs::set_permissions(path, fs::Permissions::from_mode(bits))?)
    }

    #[test]
    fn only_the_granted_physical_socket_survives_alias_changes() -> Result<()> {
        let root = tempfile::tempdir()?;
        mode(root.path(), 0o700)?;
        let physical = root.path().join("socket");
        let alias = root.path().join("configured");
        let other = root.path().join("other");
        let _one = UnixListener::bind(&physical)?;
        let _two = UnixListener::bind(&other)?;
        mode(&physical, 0o600)?;
        mode(&other, 0o600)?;
        symlink(&physical, &alias)?;
        let control = SelfSocket::capture(&alias)?;
        let verify = || control.resolve(alias.to_str().unwrap());
        assert_eq!(Path::new(&verify()?), physical);
        assert!(control.resolve(other.to_str().unwrap()).is_err());
        fs::remove_file(&alias)?;
        symlink(&other, &alias)?;
        assert!(verify().is_err());
        fs::remove_file(&alias)?;
        symlink(&physical, &alias)?;
        mode(&physical, 0o620)?;
        assert!(verify().is_err());
        mode(&physical, 0o600)?;
        mode(root.path(), 0o720)?;
        assert!(verify().is_err());
        mode(root.path(), 0o700)?;
        let wrong = SelfSocket::new(&alias, root.path(), control.uid.wrapping_add(1))?;
        assert!(wrong.resolve(alias.to_str().unwrap()).is_err());
        assert_eq!(Path::new(&verify()?), physical);
        Ok(())
    }

    #[test]
    fn late_native_alias_requires_exact_absolute_target_private_directory_and_socket() -> Result<()>
    {
        let root = tempfile::Builder::new().prefix("rc").tempdir_in("/tmp")?;
        let uid = root.path().metadata()?.uid();
        let directory = root.path().join("app-server-control");
        let alias = directory.join("app-server-control.sock");
        let control = SelfSocket::new(&alias, root.path(), uid)?;
        let verify = || control.resolve(alias.to_str().unwrap());
        assert!(verify().is_err());
        fs::create_dir(&directory)?;
        mode(&directory, 0o700)?;
        let name = crate::crypto::sha256(alias.as_os_str().as_bytes());
        let private = root.path().join(format!("codex-daemon-{uid}"));
        let physical = private.join(&name);
        fs::create_dir(&private)?;
        mode(&private, 0o700)?;
        let _socket = UnixListener::bind(&physical)?;
        mode(&physical, 0o600)?;
        symlink(
            Path::new("..")
                .join(private.file_name().unwrap())
                .join(&name),
            &alias,
        )?;
        assert!(verify().is_err());
        fs::remove_file(&alias)?;
        symlink(&physical, &alias)?;
        assert_eq!(Path::new(&verify()?), physical);
        for (path, bad, good) in [
            (&directory, 0o702, 0o700),
            (&private, 0o750, 0o700),
            (&physical, 0o640, 0o600),
        ] {
            mode(path, bad)?;
            assert!(verify().is_err());
            mode(path, good)?;
        }
        assert_eq!(Path::new(&verify()?), physical);
        fs::remove_file(&physical)?;
        fs::write(&physical, [])?;
        mode(&physical, 0o600)?;
        assert!(verify().is_err());
        Ok(())
    }
}
