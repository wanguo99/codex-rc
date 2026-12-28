//! Host public keys may be readable by the group. Keep that exception local
//! to the deployment pins. Inventory and state files remain private.
use super::*;
pub(super) const MAX: usize = 256 * 1024;

#[cfg(unix)]
pub(super) fn public_file(path: &Path, owner: u32) -> Result<Vec<u8>> {
    use std::{
        fs::OpenOptions,
        io::Read,
        os::unix::fs::{MetadataExt, OpenOptionsExt},
    };
    let check = |m: &std::fs::Metadata| {
        ensure!(
            m.is_file() && m.uid() == owner && m.mode() & 0o022 == 0,
            "Untrusted SSH pin file"
        );
        ensure!(m.len() <= MAX as u64, "SSH pin file is too large");
        Ok::<_, anyhow::Error>((m.dev(), m.ino()))
    };
    let id = check(&path.symlink_metadata()?)?;
    let file = OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK)
        .open(path)?;
    ensure!(check(&file.metadata()?)? == id, "SSH pin file was replaced");
    let mut bytes = Vec::new();
    (&file).take(MAX as u64 + 1).read_to_end(&mut bytes)?;
    ensure!(
        check(&path.symlink_metadata()?)? == id && check(&file.metadata()?)? == id,
        "SSH pin file changed"
    );
    Ok(bytes)
}

pub(super) fn read(path: &Path) -> Result<Vec<u8>> {
    #[cfg(unix)]
    // SAFETY: geteuid does not access caller-provided memory.
    let bytes = public_file(path, unsafe { libc::geteuid() })?;
    #[cfg(windows)]
    let bytes = platform::read(path)?.to_vec();
    ensure!(bytes.len() <= MAX, "SSH pin file is too large");
    Ok(bytes)
}

#[cfg(all(test, unix))]
mod tests {
    use super::*;
    use std::{
        fs,
        os::unix::fs::{PermissionsExt, symlink},
    };

    #[test]
    fn deployment_public_keys_are_not_private_credentials() -> Result<()> {
        let root = tempfile::tempdir()?;
        let file = root.path().join("pins");
        fs::write(&file, vec![b'#'; MAX])?;
        fs::set_permissions(&file, fs::Permissions::from_mode(0o644))?;
        assert_eq!(read(&file)?.len(), MAX);
        assert!(platform::read(&file).is_err());
        assert!(public_file(&file, 0u32.wrapping_sub(1)).is_err());
        let link = root.path().join("link");
        symlink(&file, &link)?;
        assert!(read(&link).is_err());
        for mode in [0o620, 0o602] {
            fs::set_permissions(&file, fs::Permissions::from_mode(mode))?;
            assert!(read(&file).is_err());
        }
        fs::set_permissions(&file, fs::Permissions::from_mode(0o600))?;
        fs::write(&file, vec![b'#'; MAX + 1])?;
        assert!(read(&file).is_err());
        Ok(())
    }
}
