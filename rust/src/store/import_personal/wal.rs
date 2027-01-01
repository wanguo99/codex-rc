//! An exported WAL can be cold, truncated, or paired with a stale index.
//! Rebuild the lookup index in private storage so SQLite checks the frame
//! chain itself. A normal recovery may silently stop at an older commit.
use super::{CHANGED, INVALID, Image, PERSONAL, Stamp, platform, snapshot};
use anyhow::{Result, ensure};
use sqlx::SqliteConnection;
use std::{
    fs::{File, OpenOptions},
    io::{Read, Write},
    path::Path,
    time::Instant,
};

fn reader(path: &Path, stamp: &Stamp) -> Result<File> {
    ensure!(&Stamp::read(path)? == stamp, CHANGED);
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
    let meta = file.metadata()?;
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        ensure!(
            (meta.dev(), meta.ino()) == stamp.id && meta.nlink() == 1,
            CHANGED
        );
    }
    ensure!(
        meta.is_file() && meta.len() == stamp.size && meta.modified()? == stamp.modified,
        CHANGED
    );
    Ok(file)
}

fn duplicate(path: &Path, stamp: &Stamp, dest: &Path, deadline: Instant) -> Result<()> {
    let mut input = reader(path, stamp)?;
    let mut options = OpenOptions::new();
    options.write(true).create_new(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        options.mode(0o600);
    }
    let mut output = options.open(dest)?;
    platform::check_private(dest, false)?;
    let mut buffer = vec![0u8; 65536];
    let mut copied = 0;
    loop {
        ensure!(Instant::now() < deadline, "Personal import timed out");
        let n = input.read(&mut buffer)?;
        if n == 0 {
            break;
        }
        copied += n as u64;
        ensure!(copied <= stamp.size, CHANGED);
        output.write_all(&buffer[..n])?;
    }
    ensure!(
        copied == stamp.size && &Stamp::read(path)? == stamp,
        CHANGED
    );
    Ok(())
}

// Both copies of SQLite's 48-byte WAL-index header must agree. Bytes 12..40
// include the page size, committed frame number, DB size, frame checksums
// and salts. The local change counter, reader slots and locks are disposable.
fn header(path: &Path, stamp: &Stamp) -> Result<[u8; 48]> {
    let mut file = reader(path, stamp)?;
    let mut first = [0; 48];
    let mut second = [0; 48];
    file.read_exact(&mut first)?;
    file.read_exact(&mut second)?;
    ensure!(first == second && first[12] == 1, INVALID);
    Ok(first)
}

pub(super) async fn personal(
    image: &Image,
    source: &Path,
    scratch: &Path,
    deadline: Instant,
) -> Result<SqliteConnection> {
    let Some((log, index)) = &image.wal else {
        return image.open(&source.join(PERSONAL)).await;
    };
    let original = header(&source.join(format!("{PERSONAL}-shm")), index)?;
    let main = scratch.join("replay.sqlite3");
    duplicate(&source.join(PERSONAL), &image.main, &main, deadline)?;
    duplicate(
        &source.join(format!("{PERSONAL}-wal")),
        log,
        &scratch.join("replay.sqlite3-wal"),
        deadline,
    )?;
    // No source -shm is ever attached. Only this private directory receives a
    // new index. The SQLite backup is taken from this same read-only handle.
    let mut db = snapshot::reader(&main).await?;
    image.check_pages(&mut db).await?;
    sqlx::query("SELECT 1 FROM sqlite_schema LIMIT 1")
        .fetch_one(&mut db)
        .await?;
    let shm = scratch.join("replay.sqlite3-shm");
    let replay = header(&shm, &Stamp::read(&shm)?)?;
    ensure!(
        original[12..40] == replay[12..40]
            || (log.size == 0 && original[16..20] == [0; 4] && replay[16..20] == [0; 4]),
        INVALID
    );
    Ok(db)
}
