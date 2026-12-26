//! Host OS operations only. Target OS selection lives in the SSH layer.
#[cfg(unix)]
mod unix;
#[cfg(unix)]
pub use unix::*;
#[cfg(windows)]
mod windows;
#[cfg(windows)]
pub use windows::*;

use anyhow::{Context, Result, ensure};
use std::{
    fs::File,
    io::{Read, Write},
    path::Path,
};
use zeroize::Zeroizing;

pub fn write_new(path: &Path, bytes: &[u8]) -> Result<()> {
    let mut file = create_file(path)?;
    file.write_all(bytes)?;
    file.sync_all()?;
    check_private(path, false)
}

pub fn read(path: &Path) -> Result<Zeroizing<Vec<u8>>> {
    let mut bytes = Zeroizing::new(Vec::new());
    open_file(path, false)?
        .take(1024 * 1024 + 1)
        .read_to_end(&mut bytes)?;
    ensure!(
        bytes.len() <= 1024 * 1024,
        "Private file exceeds size limit"
    );
    Ok(bytes)
}

pub fn lock(directory: &Path) -> Result<File> {
    let path = directory.join("rust-server.lock");
    let file = if path.try_exists()? {
        open_file(&path, true)?
    } else {
        create_file(&path)?
    };
    file.try_lock()
        .context("This state directory is already in use")?;
    Ok(file)
}
