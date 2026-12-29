//! Online backup of one installed Rust profile. The service keeps its own
//! instance lock. Only the two new images and the disposable rehearsal are
//! ever opened for writing.
use super::{
    DB_FILE, PERSONAL, PERSONAL_VERSION, SCHEMA, Store, backup, check_integrity,
    initialize_personal, installed_keys, key_status, personal_version, pool, present,
};
use crate::platform;
use anyhow::{Context, Result, anyhow, ensure};
use serde_json::{Value, json};
use sqlx::{
    Connection, SqliteConnection,
    sqlite::{LockedSqliteHandle, SqliteConnectOptions},
};
use std::{
    ffi::{c_char, c_int, c_void},
    fs::{self, File, OpenOptions},
    io,
    path::{Path, PathBuf},
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

const BUDGET: Duration = Duration::from_secs(60);
const RETRY: Duration = Duration::from_millis(50);
const PAGES: c_int = 128;

// SQLx exposes its locked handles but does not re-export libsqlite3-sys.
// SAFETY: these match the C ABI of the same linked SQLite. The opaque
// pointers only cross this boundary under the guards in copy_pages.
unsafe extern "C" {
    fn sqlite3_backup_init(
        dest: *mut c_void,
        dest_db: *const c_char,
        source: *mut c_void,
        source_db: *const c_char,
    ) -> *mut c_void;
    fn sqlite3_backup_step(backup: *mut c_void, pages: c_int) -> c_int;
    fn sqlite3_backup_finish(backup: *mut c_void) -> c_int;
}

fn copy_pages(
    mut source: LockedSqliteHandle<'_>,
    mut dest: LockedSqliteHandle<'_>,
    deadline: Instant,
) -> Result<usize> {
    const OK: c_int = 0;
    const BUSY: c_int = 5;
    const LOCKED: c_int = 6;
    const DONE: c_int = 101;
    // SAFETY: both SQLx guards exclusively own distinct, live sqlite3*
    // handles until finish. Both database names have static C storage.
    let handle = unsafe {
        sqlite3_backup_init(
            dest.as_raw_handle().as_ptr().cast(),
            c"main".as_ptr(),
            source.as_raw_handle().as_ptr().cast(),
            c"main".as_ptr(),
        )
    };
    ensure!(!handle.is_null(), "Cannot start SQLite backup");
    // No await, early return or other use of either connection while SQLite
    // owns the backup. Finish also rolls back an incomplete destination.
    let mut steps = 0;
    let result = loop {
        if Instant::now() >= deadline {
            break Err(anyhow!("SQLite snapshot time limit exceeded"));
        }
        // SAFETY: init succeeded, the handle is still live and exclusively
        // used by this thread, and the two guards are held throughout.
        let status = unsafe { sqlite3_backup_step(handle, PAGES) };
        steps += 1;
        if Instant::now() >= deadline {
            break Err(anyhow!("SQLite snapshot time limit exceeded"));
        }
        match status & 0xff {
            DONE => break Ok(steps),
            OK => (),
            BUSY | LOCKED => {
                std::thread::sleep(RETRY.min(deadline.saturating_duration_since(Instant::now())))
            }
            _ => break Err(anyhow!("SQLite snapshot failed")),
        }
    };
    // SAFETY: one matching finish for the successful init, before releasing
    // either SQLx guard. No pointer is used after this call.
    let finished = unsafe { sqlite3_backup_finish(handle) };
    ensure!(finished == OK, "Cannot finalize SQLite snapshot");
    result
}

fn check_live(path: &Path) -> Result<()> {
    platform::check_private(path, false)?;
    for suffix in ["-wal", "-shm", "-journal"] {
        let mut name = path.as_os_str().to_owned();
        name.push(suffix);
        present(Path::new(&name))?;
    }
    Ok(())
}

/// Even mode=ro may update read marks in a live WAL index. The Unix and
/// Windows VFS both honor readonly_shm. Encode every byte so a private
/// directory name cannot supply URI options. Do not use immutable here,
/// which would hide commits present only in the WAL.
pub(super) async fn observe(path: &Path) -> Result<SqliteConnection> {
    use std::fmt::Write as _;
    check_live(path)?;
    let mut uri = String::from("file:");
    for byte in path
        .to_str()
        .context("Expected a UTF-8 state path")?
        .bytes()
    {
        write!(uri, "%{byte:02X}")?;
    }
    uri.push_str("?readonly_shm=1");
    open_reader(Path::new(&uri)).await
}

pub(super) async fn reader(path: &Path) -> Result<SqliteConnection> {
    check_live(path)?;
    open_reader(path).await
}

async fn open_reader(path: &Path) -> Result<SqliteConnection> {
    let options = SqliteConnectOptions::new()
        .filename(path)
        .create_if_missing(false)
        .read_only(true)
        .busy_timeout(RETRY)
        .pragma("query_only", "ON")
        .pragma("trusted_schema", "OFF")
        .pragma("temp_store", "MEMORY");
    Ok(SqliteConnection::connect_with(&options).await?)
}

pub(super) async fn copy_offline(input: SqliteConnection, dest: &Path) -> Result<()> {
    copy_from(input, dest, Instant::now() + BUDGET)
        .await
        .map(|_| ())
}

async fn snapshot(source: &Path, dest: &Path, budget: Duration) -> Result<usize> {
    let deadline = Instant::now() + budget;
    copy_from(reader(source).await?, dest, deadline).await
}

async fn copy_from(mut input: SqliteConnection, dest: &Path, deadline: Instant) -> Result<usize> {
    // Pin a WAL reader so an active writer cannot restart the copy forever.
    // In rollback-journal mode leave the shared lock to each individual step.
    let journal: String = sqlx::query_scalar("PRAGMA journal_mode")
        .fetch_one(&mut input)
        .await?;
    if journal.eq_ignore_ascii_case("wal") {
        sqlx::query("BEGIN").execute(&mut input).await?;
        sqlx::query("SELECT 1 FROM sqlite_schema LIMIT 1")
            .fetch_one(&mut input)
            .await?;
    }
    platform::write_new(dest, &[])?;
    key_status::standalone(dest)?;
    let options = SqliteConnectOptions::new()
        .filename(dest)
        .create_if_missing(false)
        .busy_timeout(RETRY)
        .pragma("trusted_schema", "OFF")
        .pragma("temp_store", "MEMORY");
    let mut output = SqliteConnection::connect_with(&options).await?;
    let result = copy_pages(
        input.lock_handle().await?,
        output.lock_handle().await?,
        deadline,
    );
    let (read_close, write_close) = tokio::join!(input.close(), output.close());
    read_close?;
    write_close?;
    let steps = result?;
    // Online backup also copies the WAL-mode header. A subsequent mode=ro
    // client (including Python verify_backup) would create -shm and -wal in
    // the sealed directory. Normalize only this new destination before hashing.
    let mut image = SqliteConnection::connect_with(&options).await?;
    let mode = sqlx::query_scalar::<_, String>("PRAGMA journal_mode=DELETE")
        .fetch_one(&mut image)
        .await;
    image.close().await?;
    ensure!(
        mode?.eq_ignore_ascii_case("delete"),
        "Cannot detach snapshot journal"
    );
    key_status::standalone(dest)?;
    File::options().write(true).open(dest)?.sync_all()?;
    ensure!(
        Instant::now() < deadline,
        "SQLite snapshot time limit exceeded"
    );
    Ok(steps)
}

// A persistent empty file avoids the unlink/recreate race between two
// processes. Key maintenance can take this same lock after the instance lock.
pub(crate) fn lock(state: &Path) -> Result<File> {
    platform::check_private(state, true)?;
    let path = state.join("rust-backup.lock");
    if !present(&path)?
        && let Err(error) = platform::write_new(&path, &[])
        && !error
            .downcast_ref::<io::Error>()
            .is_some_and(|e| e.kind() == io::ErrorKind::AlreadyExists)
    {
        return Err(error);
    }
    platform::check_private(&path, false)?;
    let mut options = OpenOptions::new();
    options.read(true).write(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        options.custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK);
    }
    #[cfg(windows)]
    {
        use std::os::windows::fs::OpenOptionsExt;
        use windows_sys::Win32::Storage::FileSystem::{
            FILE_FLAG_OPEN_REPARSE_POINT, FILE_SHARE_READ, FILE_SHARE_WRITE,
        };
        options
            .custom_flags(FILE_FLAG_OPEN_REPARSE_POINT)
            .share_mode(FILE_SHARE_READ | FILE_SHARE_WRITE);
    }
    let file = options.open(&path)?;
    file.try_lock()
        .context("Another backup or key change is in progress")?;
    platform::check_private(&path, false)?;
    let opened = file.metadata()?;
    ensure!(opened.is_file() && opened.len() == 0, "Invalid backup lock");
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        ensure!(
            identity(&path)? == (opened.dev(), opened.ino()),
            "Backup lock replaced"
        );
    }
    Ok(file)
}

#[cfg(unix)]
pub(super) fn identity(path: &Path) -> Result<(u64, u64)> {
    use std::os::unix::fs::MetadataExt;
    let metadata = path.symlink_metadata()?;
    Ok((metadata.dev(), metadata.ino()))
}

#[cfg(windows)]
pub(super) fn identity(path: &Path) -> Result<(u64, u64)> {
    use std::os::windows::{fs::OpenOptionsExt, io::AsRawHandle};
    use windows_sys::Win32::Storage::FileSystem::{
        BY_HANDLE_FILE_INFORMATION, FILE_FLAG_BACKUP_SEMANTICS, FILE_FLAG_OPEN_REPARSE_POINT,
        FILE_READ_ATTRIBUTES, GetFileInformationByHandle,
    };
    let file = OpenOptions::new()
        .access_mode(FILE_READ_ATTRIBUTES)
        .custom_flags(FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT)
        .open(path)?;
    let mut info = BY_HANDLE_FILE_INFORMATION::default();
    // SAFETY: file owns a valid handle and info is writable for the call.
    if unsafe { GetFileInformationByHandle(file.as_raw_handle(), &mut info) } == 0 {
        return Err(io::Error::last_os_error().into());
    }
    Ok((
        info.dwVolumeSerialNumber.into(),
        (u64::from(info.nFileIndexHigh) << 32) | u64::from(info.nFileIndexLow),
    ))
}

/// Publish a newly populated private directory on the destination filesystem.
/// The population callback never receives the final name or an existing tree.
pub(crate) fn publish_tree(
    destination: &Path,
    populate: impl FnOnce(&Path) -> Result<()>,
) -> Result<()> {
    platform::validate_state_path(destination)?;
    ensure!(!destination.try_exists()?, "Directory already exists");
    let stage = Stage::new(destination.parent().context("Missing parent")?, "export")?;
    populate(&stage.path)?;
    stage.publish_to(destination)
}

pub(super) struct Stage {
    pub(super) path: PathBuf,
    original: (u64, u64),
    owned: bool,
}

impl Stage {
    pub(super) fn new(parent: &Path, prefix: &str) -> Result<Self> {
        let path = parent.join(format!(".{prefix}-{}", uuid::Uuid::new_v4().simple()));
        platform::create_dir(&path)?;
        Ok(Self {
            original: identity(&path)?,
            path,
            owned: true,
        })
    }

    pub(super) fn check(&self) -> Result<()> {
        platform::check_private(&self.path, true)?;
        ensure!(
            identity(&self.path)? == self.original,
            "Private stage replaced"
        );
        Ok(())
    }

    pub(super) fn discard(&mut self) -> Result<()> {
        if self.owned {
            self.check()?;
            fs::remove_dir_all(&self.path)?;
            self.owned = false;
        }
        Ok(())
    }

    pub(super) fn publish_backup(self) -> Result<PathBuf> {
        let stamp = SystemTime::now().duration_since(UNIX_EPOCH)?.as_nanos();
        self.publish(&format!("central-{stamp}"))
    }

    fn publish(self, name: &str) -> Result<PathBuf> {
        let parent = self.path.parent().context("Missing backups directory")?;
        platform::check_private(parent, true)?;
        let final_path = self.path.with_file_name(name);
        self.publish_to(&final_path)?;
        Ok(final_path)
    }

    /// Keep the verified Python rollback material next to (but never
    /// inside) the incoming image until restoration into an empty path
    /// succeeds. Only the private sibling stages of one import may merge.
    pub(super) fn nest_rollback(mut self, profile: &Self) -> Result<PathBuf> {
        self.check()?;
        profile.check()?;
        ensure!(
            self.original != profile.original && self.path.parent() == profile.path.parent(),
            "Invalid rollback stage"
        );
        let destination = profile.path.join("python-rollback");
        platform::validate_state_path(&destination)?;
        #[cfg(unix)]
        File::open(&self.path)?.sync_all()?;
        rename_new(&self.path, &destination)?;
        self.owned = false;
        profile.check()?;
        ensure!(
            identity(&destination)? == self.original,
            "Changed rollback directory"
        );
        #[cfg(unix)]
        File::open(&profile.path)?.sync_all()?;
        Ok(destination)
    }

    pub(super) fn publish_to(mut self, destination: &Path) -> Result<()> {
        self.check()?;
        let parent = self.path.parent().context("Missing stage parent")?;
        ensure!(
            destination.parent() == Some(parent),
            "Invalid stage destination"
        );
        platform::validate_state_path(destination)?;
        #[cfg(unix)]
        File::open(&self.path)?.sync_all()?;
        rename_new(&self.path, destination)?;
        self.owned = false;
        #[cfg(unix)]
        File::open(parent)?.sync_all()?;
        Ok(())
    }
}

impl Drop for Stage {
    fn drop(&mut self) {
        let _ = self.discard();
    }
}

#[cfg(any(target_os = "linux", target_os = "macos"))]
fn rename_new(from: &Path, to: &Path) -> Result<()> {
    use std::{ffi::CString, os::unix::ffi::OsStrExt};
    let from = CString::new(from.as_os_str().as_bytes())?;
    let to = CString::new(to.as_os_str().as_bytes())?;
    #[cfg(target_os = "linux")]
    // SAFETY: both absolute, NUL-terminated path buffers live for the call.
    let rc = unsafe {
        libc::renameat2(
            libc::AT_FDCWD,
            from.as_ptr(),
            libc::AT_FDCWD,
            to.as_ptr(),
            libc::RENAME_NOREPLACE,
        )
    };
    #[cfg(target_os = "macos")]
    // SAFETY: both absolute, NUL-terminated path buffers live for the call.
    let rc = unsafe { libc::renamex_np(from.as_ptr(), to.as_ptr(), libc::RENAME_EXCL) };
    if rc != 0 {
        return Err(io::Error::last_os_error().into());
    }
    Ok(())
}

#[cfg(windows)]
fn rename_new(from: &Path, to: &Path) -> Result<()> {
    use std::os::windows::ffi::OsStrExt;
    use windows_sys::Win32::Storage::FileSystem::{MOVEFILE_WRITE_THROUGH, MoveFileExW};
    let wide = |p: &Path| p.as_os_str().encode_wide().chain([0]).collect::<Vec<_>>();
    let (from, to) = (wide(from), wide(to));
    // SAFETY: the validated paths are live, NUL-terminated buffers. Neither
    // replacement nor cross-volume copying is enabled.
    if unsafe { MoveFileExW(from.as_ptr(), to.as_ptr(), MOVEFILE_WRITE_THROUGH) } == 0 {
        return Err(io::Error::last_os_error().into());
    }
    Ok(())
}

// Compare the actual wrapped values as well as the versions. Normal updates
// to users, targets, sessions, operations and audit rows need not stop.
#[derive(PartialEq)]
pub(super) struct KeyState {
    stream: String,
    vault: (i64, Vec<u8>, Vec<u8>),
    web: Option<(i64, Vec<u8>, Vec<u8>)>,
}

impl KeyState {
    async fn read(db: &mut SqliteConnection, keys: &backup::Keys) -> Result<Self> {
        let mut tx = db.begin().await?;
        Store::check_schema(&mut tx, SCHEMA).await?;
        let status = key_status::inspect(&mut tx, SCHEMA).await?;
        ensure!(
            status.pending_version.is_none(),
            "Pending vault key rotation"
        );
        Store::verify_vault(&mut tx, &keys.rust_keys()?, None).await?;
        keys.authenticate_session(&mut tx, status.web_session_version)
            .await?;
        let stream = backup::stream(&mut tx).await?;
        let vault = sqlx::query_as(
            "SELECT m.active,v.nonce,v.key_check FROM vault_manifest m
             JOIN vault_metadata v ON v.id=m.id WHERE m.id=1
             AND m.pending_nonce IS NULL AND m.pending_check IS NULL",
        )
        .fetch_one(&mut *tx)
        .await?;
        let web = sqlx::query_as("SELECT version,nonce,wrapped FROM web_auth_key WHERE id=1")
            .fetch_optional(&mut *tx)
            .await?;
        tx.rollback().await?;
        Ok(Self { stream, vault, web })
    }
}

#[derive(PartialEq)]
struct Source {
    central: (u64, u64),
    personal: (u64, u64),
    keys: backup::Keys,
    state: KeyState,
}

impl Source {
    async fn read(dir: &Path) -> Result<Self> {
        let keys = backup::Keys::load(dir)?;
        let central = dir.join(DB_FILE);
        let personal = dir.join(PERSONAL);
        check_live(&personal)?;
        let mut db = reader(&central).await?;
        let state = KeyState::read(&mut db, &keys).await;
        db.close().await?;
        Ok(Self {
            central: identity(&central)?,
            personal: identity(&personal)?,
            keys,
            state: state?,
        })
    }
}

async fn restored_central(root: &Path, db: &mut SqliteConnection) -> Result<KeyState> {
    let keys = installed_keys(root)?;
    Store::verify_layout(db, true).await?;
    Store::verify_vault(db, &keys, None).await?;
    let owner: bool = sqlx::query_scalar(
        "SELECT EXISTS(SELECT 1 FROM users u JOIN workspaces w ON w.owner_id=u.id
         JOIN memberships m ON m.workspace_id=w.id AND m.user_id=u.id AND m.role='owner'
         WHERE u.platform_role='admin' AND u.enabled=1 AND u.departed_at IS NULL)",
    )
    .fetch_one(&mut *db)
    .await?;
    ensure!(owner, "Missing administrator workspace");
    KeyState::read(db, &backup::Keys::load(root)?).await
}

pub(super) async fn check_restored(root: &Path) -> Result<KeyState> {
    let mut db = key_status::open(&root.join(DB_FILE)).await?;
    let state = restored_central(root, &mut db).await;
    db.close().await?;
    let state = state?;

    // Exercise the same migration path as service startup, strictly on the
    // disposable personal image. Do not bind a listener or run the service.
    let personal = pool(&root.join(PERSONAL), false, false).await?;
    let result = async {
        initialize_personal(&personal).await?;
        let mut tx = personal.begin().await?;
        ensure!(
            personal_version(&mut tx).await? == PERSONAL_VERSION,
            "Incomplete restore"
        );
        check_integrity(&mut tx).await?;
        tx.rollback().await?;
        Ok::<_, anyhow::Error>(())
    }
    .await;
    personal.close().await;
    result?;
    Ok(state)
}

pub(super) fn restore_scratch(directory: &Path) -> Result<Stage> {
    // Never create a live profile inside the backup or expose the extracted
    // secrets to a backup-directory collector. Creation itself is exclusive.
    #[cfg(unix)]
    let parent = std::env::temp_dir().canonicalize()?;
    #[cfg(windows)]
    let parent = platform::user_local_appdata()?;
    scratch_in(directory, &parent)
}

fn scratch_in(directory: &Path, parent: &Path) -> Result<Stage> {
    let archive = identity(directory)?;
    for ancestor in parent.ancestors() {
        ensure!(
            identity(ancestor)? != archive,
            "Restore scratch must be separate"
        );
    }
    Stage::new(parent, "codex-rc-restore-check")
}

async fn rehearse(directory: &Path, verified: &backup::Verified) -> Result<KeyState> {
    verified.personal_schema()?;
    let mut scratch = restore_scratch(directory)?;
    verified.restore(directory, &scratch.path)?;
    let state = check_restored(&scratch.path).await;
    scratch.discard()?;
    state
}

struct Pending<'a> {
    dir: &'a Path,
    stage: Stage,
    source: Source,
    verified: backup::Verified,
    _lock: File,
}

impl<'a> Pending<'a> {
    async fn prepare(database: &'a Path) -> Result<Self> {
        let dir = database.parent().context("Missing database directory")?;
        ensure!(
            database == dir.join(DB_FILE),
            "Expected a Rust service database"
        );
        platform::check_private(dir, true)?;
        backup::Keys::load(dir)?;
        check_live(database)?;
        check_live(&dir.join(PERSONAL))?;
        let guard = lock(dir)?;
        let source = Source::read(dir).await?;
        let backups = dir.join("backups");
        if !backups.try_exists()? {
            platform::create_dir(&backups)?;
        }
        platform::check_private(&backups, true)?;
        let recovery = backup::recovery_key(dir)?;
        source.keys.independent(&recovery)?;
        let stage = Stage::new(&backups, "snapshot")?;
        for name in [DB_FILE, PERSONAL] {
            snapshot(&dir.join(name), &stage.path.join(name), BUDGET).await?;
        }
        stage.check()?;
        let manifest = backup::seal_snapshot(&stage.path, &source.keys, &recovery).await?;
        let verified = backup::unpack(&stage.path, &dir.join(backup::RECOVERY)).await?;
        ensure!(
            verified.matches(&source.keys, &recovery, &manifest)
                && rehearse(&stage.path, &verified).await? == source.state,
            "Backup identity or key state changed"
        );
        Ok(Self {
            dir,
            stage,
            source,
            verified,
            _lock: guard,
        })
    }

    async fn publish(self) -> Result<PathBuf> {
        self.stage.check()?;
        self.verified
            .recheck(&self.stage.path, &self.dir.join(backup::RECOVERY))?;
        ensure!(
            Source::read(self.dir).await? == self.source,
            "Backup source changed"
        );
        self.stage.publish_backup()
    }
}

// Data-controlled SQL diagnostics and private paths do not belong in CLI output.
fn diagnostic(error: anyhow::Error) -> anyhow::Error {
    if error.is::<sqlx::Error>() || error.is::<io::Error>() {
        anyhow!("Cannot access or validate private backup data")
    } else {
        error
    }
}

pub(crate) async fn create(database: &Path) -> Result<PathBuf> {
    Pending::prepare(database)
        .await
        .map_err(diagnostic)?
        .publish()
        .await
        .map_err(diagnostic)
}

pub(crate) async fn verify(directory: &Path, recovery_key: &Path) -> Result<Value> {
    async {
        let verified = backup::unpack(directory, recovery_key).await?;
        if (21..=24).contains(&verified.schema()) {
            super::upgrade::rehearse(directory, &verified).await?;
            verified.recheck(directory, recovery_key)?;
            return Ok(json!({
                "format": 1, "schema": verified.schema(), "restoreVerified": true
            }));
        }
        rehearse(directory, &verified).await?;
        verified.recheck(directory, recovery_key)?;
        Ok(json!({
            "format": 1,
            "schema": SCHEMA,
            "personalSchema": verified.personal_schema()?,
            "restoreVerified": true,
        }))
    }
    .await
    .map_err(diagnostic)
}

/// Retain the authenticated digests of the exact rollback copy. A second
/// independently valid snapshot from a different operation is not equivalent.
#[cfg(all(target_os = "linux", target_arch = "x86_64"))]
pub(crate) async fn guard_switch<'a>(
    directory: &'a Path,
    recovery: &'a Path,
) -> Result<impl Fn() -> Result<()> + 'a> {
    let verified = backup::unpack(directory, recovery).await?;
    ensure!(
        verified.schema() == SCHEMA && verified.personal_schema()? == PERSONAL_VERSION,
        "Backup requires a schema migration"
    );
    rehearse(directory, &verified).await?;
    verified.recheck(directory, recovery)?;
    Ok(move || verified.recheck(directory, recovery))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::config::{Cli, Config};
    use clap::Parser;
    use sqlx::SqlitePool;

    #[test]
    fn recovery_never_stages_inside_the_snapshot() -> Result<()> {
        let (_tmp, dir) = crate::platform::test_directory()?;
        let archive = dir.join("archive");
        let nested = archive.join("nested");
        platform::create_dir(&archive)?;
        platform::create_dir(&nested)?;
        assert!(scratch_in(&archive, &archive).is_err());
        assert!(scratch_in(&archive, &nested).is_err());
        assert_eq!(fs::read_dir(&nested)?.count(), 0);
        let mut scratch = restore_scratch(&archive)?;
        #[cfg(windows)]
        assert_eq!(
            scratch.path.parent(),
            Some(platform::user_local_appdata()?.as_path())
        );
        #[cfg(unix)]
        assert_eq!(
            scratch.path.parent(),
            Some(std::env::temp_dir().canonicalize()?.as_path())
        );
        scratch.discard()?;
        Ok(())
    }

    async fn profile() -> Result<(tempfile::TempDir, PathBuf, Store)> {
        let tmp = tempfile::tempdir()?;
        #[cfg(unix)]
        let dir = tmp.path().canonicalize()?.join("state");
        #[cfg(windows)]
        let dir = tmp.path().join("state");
        let cli = Cli::try_parse_from(["rc", "--data-dir", dir.to_str().unwrap()])?;
        let (store, _) = Store::prepare(&Config::load(&cli)?, false, true).await?;
        Ok((tmp, dir, store))
    }

    async fn wal(pool: &SqlitePool, sql: &'static str) -> Result<()> {
        let mut db = pool.acquire().await?;
        let journal: String = sqlx::query_scalar("PRAGMA journal_mode=WAL")
            .fetch_one(&mut *db)
            .await?;
        assert_eq!(journal, "wal");
        sqlx::query("PRAGMA wal_autocheckpoint=0")
            .execute(&mut *db)
            .await?;
        sqlx::raw_sql(sql).execute(&mut *db).await?;
        Ok(())
    }

    #[tokio::test]
    async fn online_wal_keeps_service_and_writers_open_and_restores_both_images() -> Result<()> {
        let (_tmp, dir, store) = profile().await?;
        let database = dir.join(DB_FILE);
        let recovery = dir.join(backup::RECOVERY);
        wal(
            &store.db,
            "CREATE TABLE fixture(item BLOB);
            INSERT INTO fixture VALUES(zeroblob(1500000));
            UPDATE users SET username='committed'",
        )
        .await?;
        wal(
            &store.personal,
            "INSERT INTO reading VALUES('target','scope','thread',0,12,NULL)",
        )
        .await?;
        let mut write = store.db.begin_with("BEGIN IMMEDIATE").await?;
        sqlx::query("UPDATE users SET username='pending'")
            .execute(&mut *write)
            .await?;
        let mut other = store.personal.begin_with("BEGIN IMMEDIATE").await?;
        sqlx::query("UPDATE reading SET revision=13")
            .execute(&mut *other)
            .await?;
        let archive = create(&database).await?;
        assert!(platform::lock(&dir).is_err());
        assert_eq!(fs::read_dir(&archive)?.count(), 5);
        assert!(!archive.join(backup::RECOVERY).exists());
        for name in [DB_FILE, PERSONAL] {
            let mut db = reader(&archive.join(name)).await?;
            assert_eq!(
                sqlx::query_scalar::<_, String>("PRAGMA journal_mode")
                    .fetch_one(&mut db)
                    .await?,
                "delete"
            );
            db.close().await?;
            key_status::standalone(&archive.join(name))?;
        }
        let mut db = key_status::open(&archive.join(DB_FILE)).await?;
        assert_eq!(
            sqlx::query_scalar::<_, String>("SELECT username FROM users")
                .fetch_one(&mut db)
                .await?,
            "committed"
        );
        assert_eq!(
            sqlx::query_scalar::<_, i64>("SELECT length(item) FROM fixture")
                .fetch_one(&mut db)
                .await?,
            1500000
        );
        db.close().await?;
        let mut db = key_status::open(&archive.join(PERSONAL)).await?;
        assert_eq!(
            sqlx::query_scalar::<_, i64>("SELECT revision FROM reading")
                .fetch_one(&mut db)
                .await?,
            12
        );
        db.close().await?;
        write.commit().await?;
        other.commit().await?;
        assert_eq!(
            sqlx::query_scalar::<_, String>("SELECT username FROM users")
                .fetch_one(&store.db)
                .await?,
            "pending"
        );
        let next = create(&database).await?;
        assert_ne!(archive, next);
        assert_eq!(backup::verify(&archive, &recovery).await?, SCHEMA);
        let report = verify(&archive, &recovery).await?;
        assert_eq!(report["personalSchema"], PERSONAL_VERSION);
        assert_eq!(report["restoreVerified"], true);
        fs::copy(next.join(PERSONAL), archive.join(PERSONAL))?;
        let companion = archive.join("rust-snapshot.json");
        let mut forged: Value = serde_json::from_slice(&fs::read(&companion)?)?;
        forged["personalSha256"] = json!(crate::crypto::sha256(&fs::read(archive.join(PERSONAL))?));
        fs::write(companion, serde_json::to_vec(&forged)?)?;
        assert!(verify(&archive, &recovery).await.is_err());
        assert!(backup::verify(&archive, &recovery).await.is_err());
        verify(&next, &recovery).await?;
        Ok(())
    }

    #[tokio::test]
    async fn bounded_steps_and_collision_safe_cleanup() -> Result<()> {
        let (_tmp, dir, store) = profile().await?;
        sqlx::raw_sql(
            "CREATE TABLE fixture(item BLOB); INSERT INTO fixture VALUES(zeroblob(2000000))",
        )
        .execute(&store.db)
        .await?;
        let stage = Stage::new(&dir, "snapshot")?;
        let path = stage.path.clone();
        let db = dir.join(DB_FILE);
        assert!(snapshot(&db, &path.join("one"), BUDGET).await? > 1);
        assert!(
            snapshot(&db, &path.join("two"), Duration::ZERO)
                .await
                .is_err()
        );
        platform::create_dir(&dir.join("taken"))?;
        assert!(stage.publish("taken").is_err());
        assert!(dir.join("taken").is_dir());
        assert!(!path.exists());
        let other = Stage::new(&dir, "snapshot")?;
        let name = other.path.clone();
        fs::rename(&name, dir.join("moved"))?;
        platform::create_dir(&name)?;
        platform::write_new(&name.join("unrelated"), b"other")?;
        drop(other);
        assert_eq!(fs::read(name.join("unrelated"))?, b"other");
        Ok(())
    }

    #[tokio::test]
    async fn racing_backup_key_or_rotation_never_publishes_or_deletes_another_stage() -> Result<()>
    {
        let (_tmp, dir, store) = profile().await?;
        let db = dir.join(DB_FILE);
        let backups = dir.join("backups");
        let pending = Pending::prepare(&db).await?;
        let unrelated = backups.join(".snapshot-unrelated");
        platform::create_dir(&unrelated)?;
        assert!(create(&db).await.is_err());
        sqlx::query("UPDATE vault_manifest SET pending=2,decrypt_until=1")
            .execute(&store.db)
            .await?;
        assert!(pending.publish().await.is_err());
        assert!(create(&db).await.is_err());
        sqlx::query("UPDATE vault_manifest SET pending=NULL,decrypt_until=NULL")
            .execute(&store.db)
            .await?;
        for name in [
            backup::RECOVERY,
            "session-key",
            "vault-key",
            super::super::MARKER,
        ] {
            let pending = Pending::prepare(&db).await?;
            let path = dir.join(name);
            let original = platform::read(&path)?;
            fs::write(&path, [7; 32])?;
            assert!(pending.publish().await.is_err());
            fs::write(&path, &original)?;
        }
        let pending = Pending::prepare(&db).await?;
        fs::write(pending.stage.path.join("manifest.json"), b"{}")?;
        assert!(pending.publish().await.is_err());
        let pending = Pending::prepare(&db).await?;
        // A fully valid Web rotation still changes the backup's authority.
        let nonce = crate::crypto::random::<12>();
        let mut data = crate::crypto::random::<32>().to_vec();
        store
            .keys
            .session_cipher(b"central:web-session-key-wrap:v1")
            .seal_in_place_append_tag(
                ring::aead::Nonce::assume_unique_for_key(nonce),
                ring::aead::Aad::from(b"2"),
                &mut data,
            )
            .unwrap();
        sqlx::query("INSERT INTO web_auth_key VALUES(1,2,?,?)")
            .bind(nonce.as_slice())
            .bind(data)
            .execute(&store.db)
            .await?;
        assert!(pending.publish().await.is_err());
        assert!(unrelated.is_dir());
        assert_eq!(fs::read_dir(&backups)?.count(), 1);
        let after = create(&db).await?;
        verify(&after, &dir.join(backup::RECOVERY)).await?;
        sqlx::query("UPDATE web_auth_key SET version=3")
            .execute(&store.db)
            .await?;
        assert!(create(&db).await.is_err());
        assert_eq!(fs::read_dir(backups)?.count(), 2);
        Ok(())
    }

    #[tokio::test]
    async fn legacy_personal_migrates_only_in_rehearsal_and_lost_key_stays_missing() -> Result<()> {
        let (_tmp, dir, store) = profile().await?;
        sqlx::raw_sql("DROP TABLE chat_controls; PRAGMA user_version=7")
            .execute(&store.personal)
            .await?;
        let db = dir.join(DB_FILE);
        let key = dir.join(backup::RECOVERY);
        let before = fs::read(dir.join(PERSONAL))?;
        let archive = create(&db).await?;
        let saved = fs::read(archive.join(PERSONAL))?;
        assert_eq!(verify(&archive, &key).await?["personalSchema"], 7);
        assert_eq!(fs::read(dir.join(PERSONAL))?, before);
        assert_eq!(fs::read(archive.join(PERSONAL))?, saved);
        let external = dir.join("separate-key");
        fs::rename(&key, &external)?;
        assert!(verify(&archive, &key).await.is_err());
        assert!(create(&db).await.is_err());
        assert!(!key.exists());
        verify(&archive, &external).await?;
        fs::remove_file(archive.join("rust-snapshot.json"))?;
        assert!(verify(&archive, &external).await.is_err());
        fs::remove_file(archive.join(PERSONAL))?;
        assert!(verify(&archive, &external).await.is_err());
        assert_eq!(backup::verify(&archive, &external).await?, SCHEMA);
        Ok(())
    }

    #[tokio::test]
    async fn invalid_stores_and_broken_authority_fail_closed() -> Result<()> {
        let (_tmp, dir, store) = profile().await?;
        let db = dir.join(DB_FILE);
        store.db.close().await;
        store.personal.close().await;
        drop(store);
        #[cfg(unix)]
        {
            use std::os::unix::fs::{PermissionsExt, symlink};
            let alias = dir.with_file_name("alias");
            symlink(&dir, &alias)?;
            assert!(create(&alias.join(DB_FILE)).await.is_err());
            let personal = dir.join(PERSONAL);
            fs::set_permissions(&personal, fs::Permissions::from_mode(0o640))?;
            assert!(create(&db).await.is_err());
            fs::set_permissions(&personal, fs::Permissions::from_mode(0o600))?;
            let linked = dir.join("other");
            fs::hard_link(&personal, &linked)?;
            assert!(create(&db).await.is_err());
            fs::remove_file(linked)?;
            assert!(!dir.join(backup::RECOVERY).exists());
        }
        for name in [DB_FILE, PERSONAL, "vault-key", super::super::MARKER] {
            let path = dir.join(name);
            let before = fs::read(&path)?;
            fs::write(&path, b"damaged")?;
            assert!(create(&db).await.is_err());
            assert_eq!(fs::read(&path)?, b"damaged");
            fs::write(&path, before)?;
        }
        let live = pool(&db, false, false).await?;
        sqlx::raw_sql(
            "CREATE TABLE restore_checkpoint(id INTEGER,checkpoint TEXT,state TEXT);
            INSERT INTO restore_checkpoint VALUES(1,'fixture','isolated')",
        )
        .execute(&live)
        .await?;
        assert!(create(&db).await.is_err());
        sqlx::query("DROP TABLE restore_checkpoint")
            .execute(&live)
            .await?;
        sqlx::query("DELETE FROM memberships")
            .execute(&live)
            .await?;
        assert!(create(&db).await.is_err());
        assert_eq!(fs::read_dir(dir.join("backups"))?.count(), 0);
        live.close().await;
        Ok(())
    }
}
