use std::{
    fs,
    io::{IsTerminal, Write},
    path::Path,
    time::{Duration, SystemTime, UNIX_EPOCH},
};

use anyhow::{Context, Result, ensure};
use sqlx::{
    Row, Sqlite, SqliteConnection, SqlitePool, Transaction,
    sqlite::{SqliteConnectOptions, SqlitePoolOptions},
};
use zeroize::Zeroizing;

use crate::{
    config::Config,
    crypto::{self, Secrets},
    platform,
};

pub(crate) mod admin;
pub(crate) mod backup;
mod bootstrap;
pub(crate) mod key_status;
mod migrations;
#[cfg(test)]
pub(crate) async fn create_personal_for_test(db: &mut sqlx::SqliteConnection) {
    for migration in PERSONAL_MIGRATIONS {
        sqlx::raw_sql(migration).execute(&mut *db).await.unwrap();
    }
}
mod import_personal;

// Restart, offboarding and the restore comparison must agree on which
// operations may become unknown. Pre-22 backups had no batch ledger.
macro_rules! interrupted_operations {
    (legacy) => {
        "state IN ('submitting','awaiting_confirmation')"
    };
    () => {
        "state='submitting' OR (action='interaction' AND state='awaiting_confirmation'
         AND NOT EXISTS(SELECT 1 FROM central_batch_members m
           WHERE m.target_id=central_operations.target_id
             AND m.operation_id=central_operations.operation_id))"
    };
}

pub(crate) mod reconciliation;
pub(crate) mod restore;
mod revocation;
pub(crate) mod snapshot;
pub(crate) mod upgrade;
mod vault_init;
pub(crate) mod vault_rotation;
pub(crate) mod web_rotation;
use bootstrap::{Setup, installed, present};
type Initial = (String, Zeroizing<String>);

const DB_FILE: &str = "central.sqlite3";
// Append only. Version N contains the first N migrations. Use the same
// definitions for read-only verification, new stores and upgrades.
const PERSONAL_MIGRATIONS: [&str; 8] = [
    bootstrap::DELETIONS,
    bootstrap::DISMISSALS,
    bootstrap::PLANS,
    bootstrap::MENUS,
    bootstrap::MUTE_OWNERS,
    bootstrap::TERMINALS,
    bootstrap::PLAN_PREFERENCES,
    bootstrap::CHAT_CONTROLS,
];
const PERSONAL_VERSION: i64 = PERSONAL_MIGRATIONS.len() as i64;
const PERSONAL: &str = "central.sqlite3.personal.sqlite3";
const MARKER: &str = "rust-preview-v1";
const VAULT_CONTEXT: &[u8] = b"codex-rc:vault-check";
const VAULT_MARK: &[u8] = b"codex-rc:vault-key:v1";
pub const SCHEMA: i64 = 25;

pub struct Store {
    pub db: SqlitePool,
    pub personal: SqlitePool,
    pub keys: Secrets,
    pub(crate) vault_version: i64,
    /// Display hint only. The import receipt never grants connection authority.
    pub(crate) imported_python: bool,
    _lock: Option<platform::InstanceLock>,
}

pub fn now() -> f64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_secs_f64()
}

pub fn id() -> String {
    uuid::Uuid::new_v4().to_string()
}

// A batch never waits for an interaction confirmation. Keep such a damaged
// receipt unreadable across restarts. Quarantine also checks idle() after
// this transition, so an inconsistent archive cannot be released.
pub(crate) async fn settle_interrupted(
    db: &mut SqliteConnection,
    source_schema: i64,
    time: f64,
    user: Option<&str>,
) -> Result<(), sqlx::Error> {
    let sql = if source_schema >= 22 {
        concat!(
            "UPDATE central_operations SET state='unknown',updated_at=?1
             WHERE (?2 IS NULL OR user_id=?2) AND (",
            interrupted_operations!(),
            ")"
        )
    } else {
        concat!(
            "UPDATE central_operations SET state='unknown',updated_at=?1
             WHERE (?2 IS NULL OR user_id=?2) AND ",
            interrupted_operations!(legacy)
        )
    };
    sqlx::query(sql).bind(time).bind(user).execute(db).await?;
    Ok(())
}

async fn pool(path: &Path, fresh: bool, check: bool) -> Result<SqlitePool> {
    if fresh {
        platform::write_new(path, b"")?;
    }
    platform::check_private(path, false)?;
    for suffix in ["-wal", "-shm", "-journal"] {
        let mut file = path.as_os_str().to_owned();
        file.push(suffix);
        let file = Path::new(&file);
        present(file)?;
    }
    let options = SqliteConnectOptions::new()
        .filename(path)
        .read_only(check)
        .create_if_missing(false)
        .foreign_keys(true)
        .busy_timeout(Duration::from_secs(3));
    // Discardable setup images never expose partial state or hot journals.
    let options = if fresh {
        options.journal_mode(sqlx::sqlite::SqliteJournalMode::Memory)
    } else {
        options
    };
    Ok(SqlitePoolOptions::new()
        .max_connections(if fresh { 1 } else { 4 })
        .connect_with(options)
        .await?)
}

pub async fn insert_user(
    conn: &mut SqliteConnection,
    username: &str,
    encoded: &str,
    role: &str,
) -> Result<String, sqlx::Error> {
    let user = id();
    insert_user_id(conn, &user, username, encoded, role).await?;
    Ok(user)
}

async fn insert_user_id(
    conn: &mut SqliteConnection,
    user: &str,
    username: &str,
    encoded: &str,
    role: &str,
) -> Result<(), sqlx::Error> {
    let workspace = id();
    sqlx::query("INSERT INTO users(id,username,password_hash,platform_role,enabled,created_at,must_change_password) VALUES(?,?,?,?,1,?,1)")
        .bind(user).bind(username).bind(encoded).bind(role).bind(now()).execute(&mut *conn).await?;
    sqlx::query("INSERT INTO workspaces VALUES(?,?,'个人工作区')")
        .bind(&workspace)
        .bind(user)
        .execute(&mut *conn)
        .await?;
    sqlx::query("INSERT INTO memberships VALUES(?,?,'owner')")
        .bind(workspace)
        .bind(user)
        .execute(&mut *conn)
        .await?;
    Ok(())
}

fn verify_marker(dir: &Path, keys: &Secrets) -> Result<()> {
    ensure!(
        platform::read(&dir.join(MARKER))?.as_slice()
            == keys.digest("isolation", MARKER).as_bytes(),
        "State identity mismatch"
    );
    Ok(())
}

fn installed_keys(dir: &Path) -> Result<Secrets> {
    let keys = Secrets::new(
        &platform::read(&dir.join("session-key"))?,
        &platform::read(&dir.join("vault-key"))?,
    )?;
    verify_marker(dir, &keys)?;
    Ok(keys)
}

async fn check_integrity(db: &mut SqliteConnection) -> Result<()> {
    let result: String = sqlx::query_scalar("PRAGMA quick_check(1)")
        .fetch_one(db)
        .await?;
    ensure!(result == "ok", "Database integrity check failed");
    Ok(())
}

// The original Rust personal DB has no version or application stamp.
// Require its exact DDL, not just two tables with familiar names. A Python
// personal file or a damaged current store must never be repaired as legacy.
async fn personal_version(db: &mut SqliteConnection) -> Result<i64> {
    let version: i64 = sqlx::query_scalar("PRAGMA user_version")
        .fetch_one(&mut *db)
        .await?;
    let app: i64 = sqlx::query_scalar("PRAGMA application_id")
        .fetch_one(&mut *db)
        .await?;
    ensure!(
        app == 0 && (0..=PERSONAL_VERSION).contains(&version),
        "Invalid personal database"
    );
    let mut definitions: Vec<String> = sqlx::query_scalar(
        "SELECT sql FROM sqlite_schema WHERE sql IS NOT NULL AND name NOT GLOB 'sqlite_*'",
    )
    .fetch_all(&mut *db)
    .await?;
    let mut expected: Vec<_> = bootstrap::PERSONAL_SCHEMA
        .split_terminator(';')
        .map(str::trim)
        .collect();
    for migration in &PERSONAL_MIGRATIONS[..version as usize] {
        expected.extend(migration.split_terminator(';').map(str::trim));
    }
    definitions.sort_unstable();
    expected.sort_unstable();
    ensure!(definitions == expected, "Invalid personal schema");
    Ok(version)
}

async fn verify_personal(path: &Path) -> Result<()> {
    let db = pool(path, false, true).await?;
    let mut tx = db.begin().await?;
    personal_version(&mut tx).await?;
    check_integrity(&mut tx).await?;
    tx.commit().await?;
    db.close().await;
    Ok(())
}

async fn initialize_personal(db: &SqlitePool) -> Result<()> {
    prepare_personal(db, false).await
}
async fn prepare_personal(db: &SqlitePool, fresh: bool) -> Result<()> {
    let mut tx = db.begin_with("BEGIN IMMEDIATE").await?;
    if fresh {
        sqlx::raw_sql(bootstrap::PERSONAL_SCHEMA)
            .execute(&mut *tx)
            .await?;
    }
    let version = personal_version(&mut tx).await?;
    if version < PERSONAL_VERSION {
        for &migration in &PERSONAL_MIGRATIONS[version as usize..] {
            sqlx::raw_sql(migration).execute(&mut *tx).await?;
        }
        sqlx::query("PRAGMA user_version=8")
            .execute(&mut *tx)
            .await?;
        ensure!(
            personal_version(&mut tx).await? == PERSONAL_VERSION,
            "Incomplete personal upgrade"
        );
    }
    tx.commit().await?;
    Ok(())
}

impl Store {
    pub(crate) async fn vault_ready(db: &mut SqliteConnection, expected: i64) -> Result<bool> {
        Ok(vault_init::version(db).await? == expected)
    }

    async fn check_schema(db: &mut SqliteConnection, minimum: i64) -> Result<i64> {
        let version: i64 = sqlx::query_scalar("PRAGMA user_version")
            .fetch_one(&mut *db)
            .await?;
        let app: i64 = sqlx::query_scalar("PRAGMA application_id")
            .fetch_one(&mut *db)
            .await?;
        ensure!(
            (minimum..=SCHEMA).contains(&version) && app == 0x43524332,
            "Unsupported database. No upgrade attempted."
        );
        let checkpoint: Option<String> = sqlx::query_scalar(
            "SELECT type FROM sqlite_schema WHERE name='restore_checkpoint' COLLATE NOCASE",
        )
        .fetch_optional(&mut *db)
        .await?;
        if let Some(kind) = checkpoint {
            ensure!(kind == "table", "Invalid restore checkpoint");
            let released:bool=sqlx::query_scalar("SELECT COUNT(*)=1 AND COUNT(CASE WHEN id=1 AND state='released' AND length(checkpoint)>0 THEN 1 END)=1 FROM restore_checkpoint")
                .fetch_one(db).await?;
            ensure!(released, "Recovered data is isolated");
        }
        Ok(version)
    }

    /// Check the Rust state boundary without initializing the server or opening the personal DB.
    pub async fn audit_db(path: &Path) -> Result<(Transaction<'static, Sqlite>, i64)> {
        let dir = path.parent().context("Missing database directory")?;
        ensure!(
            path == dir.join(DB_FILE)
                && !path
                    .components()
                    .any(|part| part == std::path::Component::ParentDir),
            "Expected a private Rust service database"
        );
        platform::check_private(dir, true)?;
        ensure!(installed(dir)?, "Incomplete Rust data directory");
        let stamp = Secrets::state_stamp(&platform::read(&dir.join("session-key"))?, MARKER)?;
        ensure!(
            platform::read(&dir.join(MARKER))?.as_slice() == stamp.as_bytes(),
            "State identity mismatch"
        );
        let db = pool(path, false, true).await?;
        // Only the read-only CLI accepts older marked states. Migration 15 added
        // the stream. Pin the schema check and the whole export to one snapshot.
        let mut tx = db.begin().await?;
        let schema = Self::check_schema(&mut tx, 15).await?;
        Ok((tx, schema))
    }

    /// Pin a read-only health sample to a single Rust ledger. The caller closes
    /// this connection before releasing the last writer in a running installation.
    pub(crate) async fn monitor_ledger(dir: &Path) -> Result<SqliteConnection> {
        Self::require_stamp(dir)?;
        let mut db = snapshot::observe(&dir.join(DB_FILE)).await?;
        sqlx::query("BEGIN").execute(&mut db).await?;
        let checked = Self::check_schema(&mut db, SCHEMA).await;
        if let Err(error) = checked {
            sqlx::Connection::close(db).await?;
            return Err(error);
        }
        Ok(db)
    }

    /// A binary-only switch must not migrate either database. Recheck both
    /// before and after stopping RC, and again before removing the old binary.
    #[cfg(all(target_os = "linux", target_arch = "x86_64"))]
    pub(crate) async fn release_state(dir: &Path, require_idle: bool) -> Result<()> {
        use sqlx::Connection;
        let mut db = Self::monitor_ledger(dir).await?;
        check_integrity(&mut db).await?;
        if require_idle {
            let pending:bool=sqlx::query_scalar("SELECT EXISTS(SELECT 1 FROM central_operations WHERE state IN ('submitting','awaiting_confirmation'))")
                .fetch_one(&mut db).await?;
            ensure!(!pending, "An RC operation is pending");
        }
        db.close().await?;
        let mut personal = snapshot::observe(&dir.join(PERSONAL)).await?;
        sqlx::query("BEGIN").execute(&mut personal).await?;
        ensure!(
            personal_version(&mut personal).await? == PERSONAL_VERSION,
            "Personal migration required"
        );
        check_integrity(&mut personal).await?;
        personal.close().await?;
        Ok(())
    }

    pub async fn open(config: &Config, check: bool) -> Result<Self> {
        let interactive = std::io::stdin().is_terminal() && std::io::stdout().is_terminal();
        Self::start(config, check, interactive, |initial| {
            let mut output = std::io::stdout().lock();
            if let Some((owner, password)) = initial {
                writeln!(output, "Initial Web owner id: {owner}")?;
                writeln!(
                    output,
                    "Initial admin password (shown once): {}",
                    password.as_str()
                )?;
            } else {
                writeln!(
                    output,
                    "Initial account already exists. Use offline administrator recovery if needed."
                )?;
            }
            output.flush()?;
            Ok(())
        })
        .await
    }

    #[cfg(test)]
    pub(crate) async fn prepare(
        config: &Config,
        check: bool,
        interactive: bool,
    ) -> Result<(Self, Option<Initial>)> {
        let mut initial = None;
        let store = Self::start(config, check, interactive, |created| {
            initial = created;
            Ok(())
        })
        .await?;
        Ok((store, initial))
    }

    async fn verify_installed(db: &SqlitePool, keys: &Secrets) -> Result<i64> {
        Self::verify_database(db, keys, true).await
    }

    async fn verify_database(db: &SqlitePool, keys: &Secrets, require_admin: bool) -> Result<i64> {
        let mut tx = db.begin().await?;
        Self::verify_layout(&mut tx, require_admin).await?;
        let version = Self::verify_vault(&mut tx, keys, None).await?;
        tx.commit().await?;
        Ok(version)
    }

    async fn verify_layout(db: &mut SqliteConnection, require_admin: bool) -> Result<()> {
        Self::check_schema(db, SCHEMA).await?;
        Self::verify_dependencies(db, require_admin).await
    }

    async fn verify_dependencies(db: &mut SqliteConnection, require_admin: bool) -> Result<()> {
        check_integrity(db).await?;
        // A version number alone does not establish that the authorization
        // and operation tables required by this build are present.
        let tables: Vec<String> =
            sqlx::query_scalar("SELECT name FROM sqlite_schema WHERE type='table'")
                .fetch_all(&mut *db)
                .await?;
        for definition in include_str!("schema.sql").lines() {
            if let Some(name) = definition
                .strip_prefix("CREATE TABLE ")
                .and_then(|rest| rest.split([' ', '(']).next())
            {
                ensure!(
                    tables.iter().any(|table| table == name),
                    "Incomplete Rust schema"
                );
            }
        }
        // Check the bindings needed by auth, connection ownership and write
        // recovery while the installed database is still open read-only.
        for projection in [
            "SELECT id, username, password_hash, platform_role, enabled, must_change_password, departed_at FROM users LIMIT 0",
            "SELECT user_id, device_id, digest, issued_at, expires_at FROM web_sessions LIMIT 0",
            "SELECT id, user_id, revoked_at, last_seen FROM devices LIMIT 0",
            "SELECT workspace_id, user_id, target_id, role FROM target_grants LIMIT 0",
            "SELECT id, workspace_id, status, config_revision FROM targets LIMIT 0",
            "SELECT workspace_id, user_id, target_id, thread_id, operation_id, action, fingerprint, state, account_scope, actor_device, origin_epoch, executor_id, updated_at, reviewed_at FROM central_operations LIMIT 0",
            "SELECT target_id,batch_id,workspace_id,user_id,actor_device,account_scope,origin_epoch,executor_id,action,fingerprint,item_count,created_at FROM central_batches LIMIT 0",
            "SELECT target_id,batch_id,position,thread_id,operation_id,fingerprint,decision,updated_at FROM central_batch_members LIMIT 0",
        ] {
            sqlx::query(projection)
                .execute(&mut *db)
                .await
                .context("Missing service dependency")?;
        }
        let ready:i64=sqlx::query_scalar("SELECT count(*) FROM users WHERE platform_role='admin' AND enabled=1 AND departed_at IS NULL").fetch_one(&mut *db).await?;
        ensure!(!require_admin || ready > 0, "Missing administrator");
        ensure!(
            sqlx::query("PRAGMA foreign_key_check")
                .fetch_optional(&mut *db)
                .await?
                .is_none(),
            "Database relation check failed"
        );
        Ok(())
    }

    async fn verify_vault(
        db: &mut SqliteConnection,
        keys: &Secrets,
        live: Option<&Secrets>,
    ) -> Result<i64> {
        let version = vault_init::version(db).await?;
        if live.is_none() {
            vault_init::verify_versions(db, version).await?;
        }
        let row = sqlx::query("SELECT nonce,key_check FROM vault_metadata WHERE id=1")
            .fetch_optional(db)
            .await?
            .context("Invalid key metadata")?;
        for material in std::iter::once(keys).chain(live) {
            let marker = material.open(
                VAULT_CONTEXT,
                row.try_get("nonce")?,
                row.try_get("key_check")?,
            )?;
            ensure!(
                marker.as_slice() == VAULT_MARK,
                "Failed to verify vault key"
            );
        }
        Ok(version)
    }

    async fn start(
        config: &Config,
        check: bool,
        interactive: bool,
        output: impl FnOnce(Option<Initial>) -> Result<()>,
    ) -> Result<Self> {
        let dir = &config.dir;
        if !dir.try_exists()? {
            ensure!(
                !check && interactive,
                "First setup requires an interactive terminal and an empty data directory"
            );
            platform::create_dir(dir)?;
        }
        platform::check_private(dir, true)?;
        if !installed(dir)? {
            ensure!(
                !check && interactive,
                "First setup requires an interactive terminal"
            );
            Setup::inspect(config)?;
        }
        let lock = if check {
            None
        } else {
            Some(platform::lock(dir)?)
        };
        let (mut keys, pending) = if installed(dir)? {
            let keys = installed_keys(dir)?;
            if config.generate_tls {
                platform::check_private(&config.cert, false)?;
            }
            crate::tls::load(config)?;
            verify_personal(&dir.join(PERSONAL)).await?;
            (keys, None)
        } else {
            ensure!(
                !check && interactive,
                "First setup requires an interactive terminal"
            );
            let setup = Setup::begin(config)?;
            let (keys, stamp) = setup.materials(config)?;
            let initial = setup.databases(dir, &keys, &stamp, None).await?;
            (keys, Some((setup, initial)))
        };
        // No write-capable connection to an existing store before ownership,
        // schema, release, vault and administrator checks complete read-only.
        let path = dir.join(DB_FILE);
        let inspected = pool(&path, false, true).await?;
        let vault_version = Self::verify_installed(&inspected, &keys).await?;
        let imported_python = present(&dir.join(upgrade::import::RECEIPT))?;
        web_rotation::load(&mut *inspected.acquire().await?, dir, &mut keys).await?;
        if let Some((setup, initial)) = pending {
            setup.verify_owner(&inspected).await?;
            // An interrupted display must never replace the committed account
            // or allow the password to be replayed from a file on restart.
            output(initial)?;
            setup.finish(dir, &keys)?;
        }
        let db = if check {
            inspected
        } else {
            inspected.close().await;
            pool(&path, false, false).await?
        };
        let personal = pool(&dir.join(PERSONAL), false, check).await?;
        if !check {
            // Version 0 stays readable by --check without any schema changes.
            // Only an exclusively owned, verified Rust installation reaches here.
            initialize_personal(&personal).await?;
            let mut tx = db.begin_with("BEGIN IMMEDIATE").await?;
            config.audit.configure(&mut tx).await?;
            // The instance lock is held and this process has no active executors.
            // Unfinished submissions may have reached the peer. Only pending
            // batch members are known never to have been admitted.
            let restarted = now();
            settle_interrupted(&mut tx, SCHEMA, restarted, None).await?;
            sqlx::query(
                "UPDATE central_batch_members SET decision='skipped', updated_at=?
                 WHERE decision='pending'",
            )
            .bind(restarted)
            .execute(&mut *tx)
            .await?;
            tx.commit().await?;
        }
        Ok(Self {
            db,
            personal,
            keys,
            vault_version,
            imported_python,
            _lock: lock,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::config::Cli;
    use clap::Parser;
    #[tokio::test]
    async fn only_explicit_private_directory_config_is_discovered() -> Result<()> {
        let tmp = tempfile::tempdir()?;
        let dir = tmp.path().join("state");
        platform::create_dir(&dir)?;
        let implicit = dir.join("central.toml");
        let args = Cli::try_parse_from(["rc", "--data-dir", dir.to_str().unwrap()])?;
        platform::write_new(&implicit, b"config_dir='../other'")?;
        assert!(Config::load(&args).is_err());
        fs::write(&implicit, "invalid toml")?;
        assert!(Config::load(&args).is_err());
        let explicit = tmp.path().join("explicit.toml");
        fs::write(&explicit, "port=6304")?;
        assert_eq!(
            Config::load(&Cli::try_parse_from([
                "rc",
                "--data-dir",
                dir.to_str().unwrap(),
                "-c",
                explicit.to_str().unwrap()
            ])?)?
            .port,
            6304
        );
        fs::write(&implicit, "port=6305")?;
        let cfg = Config::load(&args)?;
        assert_eq!(cfg.port, 6305);
        let (store, init) = Store::prepare(&cfg, false, true).await?;
        assert!(init.is_some());
        assert_eq!(fs::read_to_string(implicit)?, "port=6305");
        store.db.close().await;
        store.personal.close().await;
        Ok(())
    }
    #[tokio::test]
    async fn personal_schema_atomicity() -> Result<()> {
        let db = SqlitePoolOptions::new()
            .max_connections(1)
            .connect("sqlite::memory:")
            .await?;
        sqlx::query("CREATE TABLE reading(wrong TEXT)")
            .execute(&db)
            .await?;
        assert!(prepare_personal(&db, true).await.is_err());
        assert_eq!(
            sqlx::query_scalar::<_, i64>(
                "SELECT count(*) FROM sqlite_schema WHERE name='appearance'"
            )
            .fetch_one(&db)
            .await?,
            0
        );
        sqlx::query("DROP TABLE reading").execute(&db).await?;
        prepare_personal(&db, true).await?;
        assert_eq!(
            personal_version(&mut *db.acquire().await?).await?,
            PERSONAL_VERSION
        );
        Ok(())
    }
    #[tokio::test]
    async fn only_legacy_rust_personal_state_is_upgraded_on_exclusive_start() -> Result<()> {
        let tmp = tempfile::tempdir()?;
        let dir = tmp.path().join("private");
        let cfg = Config::load(&Cli::try_parse_from([
            "rc",
            "--data-dir",
            dir.to_str().unwrap(),
        ])?)?;
        let path = dir.join(PERSONAL);
        let (store, _) = Store::prepare(&cfg, false, true).await?;
        sqlx::raw_sql(
            "INSERT INTO reading VALUES('target','scope','thread',0,7,NULL);
             DROP TABLE plan_preferences; DROP TABLE chat_controls; DROP TABLE thread_terminals; DROP TABLE thread_mute_owners; DROP TABLE session_menus;
             DROP TABLE thread_plans;
             DROP TABLE thread_dismissals;
             DROP TABLE thread_deletions;",
        )
        .execute(&store.personal)
        .await?;
        store.personal.close().await;
        store.db.close().await;
        drop(store);

        // A database with missing tables must not be mistaken for v0.
        let damaged = fs::read(&path)?;
        assert!(Store::prepare(&cfg, false, false).await.is_err());
        assert_eq!(fs::read(&path)?, damaged);

        let db = pool(&path, false, false).await?;
        sqlx::query("PRAGMA user_version=1").execute(&db).await?;
        assert!(verify_personal(&path).await.is_err());
        sqlx::query("PRAGMA user_version=8").execute(&db).await?;
        assert!(verify_personal(&path).await.is_err());
        sqlx::query("PRAGMA user_version=7").execute(&db).await?;
        assert!(verify_personal(&path).await.is_err());
        sqlx::query("PRAGMA user_version=6").execute(&db).await?;
        assert!(verify_personal(&path).await.is_err());
        sqlx::query("PRAGMA user_version=5").execute(&db).await?;
        assert!(verify_personal(&path).await.is_err());
        sqlx::query("PRAGMA user_version=4").execute(&db).await?;
        assert!(verify_personal(&path).await.is_err());
        sqlx::query("PRAGMA user_version=3").execute(&db).await?;
        assert!(verify_personal(&path).await.is_err());
        sqlx::query("PRAGMA user_version=2").execute(&db).await?;
        assert!(verify_personal(&path).await.is_err());
        sqlx::raw_sql(
            "PRAGMA user_version=0; CREATE TABLE session_menus(workspace TEXT,user TEXT);",
        )
        .execute(&db)
        .await?;
        assert!(verify_personal(&path).await.is_err());
        sqlx::query("DROP TABLE session_menus").execute(&db).await?;
        db.close().await;
        let old = fs::read(&path)?;
        let (check, _) = Store::prepare(&cfg, true, false).await?;
        check.db.close().await;
        check.personal.close().await;
        drop(check);
        assert_eq!(fs::read(&path)?, old);

        let (upgraded, init) = Store::prepare(&cfg, false, false).await?;
        assert!(init.is_none());
        let mut tx = upgraded.personal.begin().await?;
        assert_eq!(personal_version(&mut tx).await?, PERSONAL_VERSION);
        let saved:i64=sqlx::query_scalar("SELECT revision FROM reading WHERE target='target' AND scope='scope' AND thread='thread' AND archived=0")
            .fetch_one(&mut *tx).await?;
        assert_eq!(saved, 7);
        tx.commit().await?;
        upgraded.db.close().await;
        upgraded.personal.close().await;
        drop(upgraded);
        let db = pool(&path, false, false).await?;
        sqlx::raw_sql(
            "DROP TABLE plan_preferences; DROP TABLE chat_controls; PRAGMA user_version=6;",
        )
        .execute(&db)
        .await?;
        let prior = fs::read(&path)?;
        verify_personal(&path).await?;
        assert_eq!(fs::read(&path)?, prior);
        initialize_personal(&db).await?;
        assert_eq!(
            personal_version(&mut *db.acquire().await?).await?,
            PERSONAL_VERSION
        );
        sqlx::raw_sql(
            "DROP TABLE plan_preferences; DROP TABLE chat_controls; DROP TABLE thread_terminals; PRAGMA user_version=5;",
        )
        .execute(&db)
        .await?;
        let old = fs::read(&path)?;
        verify_personal(&path).await?;
        assert_eq!(fs::read(&path)?, old);
        initialize_personal(&db).await?;
        assert_eq!(
            personal_version(&mut *db.acquire().await?).await?,
            PERSONAL_VERSION
        );
        sqlx::raw_sql(
            "DROP TABLE plan_preferences; DROP TABLE chat_controls; DROP TABLE thread_terminals; DROP TABLE thread_mute_owners; PRAGMA user_version=4;",
        )
        .execute(&db)
        .await?;
        verify_personal(&path).await?;
        initialize_personal(&db).await?;
        assert_eq!(
            personal_version(&mut *db.acquire().await?).await?,
            PERSONAL_VERSION
        );
        sqlx::raw_sql(
            "DROP TABLE plan_preferences; DROP TABLE chat_controls; DROP TABLE thread_terminals; DROP TABLE thread_mute_owners; DROP TABLE session_menus; PRAGMA user_version=3;",
        )
        .execute(&db)
        .await?;
        verify_personal(&path).await?;
        initialize_personal(&db).await?;
        let mut tx = db.begin().await?;
        assert_eq!(personal_version(&mut tx).await?, PERSONAL_VERSION);
        tx.commit().await?;
        sqlx::raw_sql("DROP TABLE plan_preferences; DROP TABLE chat_controls; DROP TABLE thread_terminals; DROP TABLE thread_mute_owners; DROP TABLE session_menus; DROP TABLE thread_plans; PRAGMA user_version=2;")
            .execute(&db)
            .await?;
        verify_personal(&path).await?;
        let mut tx = db.begin().await?;
        assert_eq!(personal_version(&mut tx).await?, 2);
        tx.commit().await?;
        initialize_personal(&db).await?;
        let mut tx = db.begin().await?;
        assert_eq!(personal_version(&mut tx).await?, PERSONAL_VERSION);
        tx.commit().await?;
        sqlx::raw_sql(
            "DROP TABLE plan_preferences; DROP TABLE chat_controls; DROP TABLE thread_terminals; DROP TABLE thread_mute_owners; DROP TABLE session_menus; DROP TABLE thread_plans; DROP TABLE thread_dismissals; PRAGMA user_version=1;",
        )
        .execute(&db)
        .await?;
        db.close().await;
        let old = fs::read(&path)?;
        verify_personal(&path).await?;
        assert_eq!(fs::read(&path)?, old);
        let (current, _) = Store::prepare(&cfg, false, false).await?;
        let mut tx = current.personal.begin().await?;
        assert_eq!(personal_version(&mut tx).await?, PERSONAL_VERSION);
        assert_eq!(
            sqlx::query_scalar::<_, i64>("SELECT revision FROM reading")
                .fetch_one(&mut *tx)
                .await?,
            7
        );
        tx.commit().await?;
        current.personal.close().await;
        current.db.close().await;
        Ok(())
    }

    #[tokio::test]
    async fn bootstrap_requires_interactive_empty_private_state_and_never_reimports() {
        let tmp = tempfile::tempdir().unwrap();
        let dir = tmp.path().join("private");
        let cfg = Config::load(&Cli::parse_from([
            "rc",
            "--data-dir",
            dir.to_str().unwrap(),
        ]))
        .unwrap();
        assert!(Store::prepare(&cfg, false, false).await.is_err());
        assert!(!dir.exists());
        let (store, init) = Store::prepare(&cfg, false, true).await.unwrap();
        assert!(init.is_some());
        assert!(Store::prepare(&cfg, false, true).await.is_err());
        store.db.close().await;
        store.personal.close().await;
        drop(store);
        let (store, init) = Store::prepare(&cfg, true, false).await.unwrap();
        assert!(init.is_none());
        drop(store);
        std::fs::remove_file(dir.join(MARKER)).unwrap();
        assert!(Store::prepare(&cfg, false, true).await.is_err());
        assert!(dir.join(DB_FILE).exists());
    }
}
