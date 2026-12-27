use std::{
    fs,
    io::IsTerminal,
    path::Path,
    time::{Duration, SystemTime, UNIX_EPOCH},
};

use anyhow::{Context, Result, bail, ensure};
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

const DB_FILE: &str = "central.sqlite3";
const PERSONAL: &str = "central.sqlite3.personal.sqlite3";
const MARKER: &str = "rust-preview-v1";
const VAULT_CONTEXT: &[u8] = b"codex-rc:vault-check";
const VAULT_MARK: &[u8] = b"codex-rc:vault-key:v1";
pub const SCHEMA: i64 = 25;

pub struct Store {
    pub db: SqlitePool,
    pub personal: SqlitePool,
    pub keys: Secrets,
    _lock: Option<fs::File>,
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

async fn pool(path: &Path, fresh: bool, check: bool) -> Result<SqlitePool> {
    if fresh {
        platform::write_new(path, b"")?;
    }
    platform::check_private(path, false)?;
    for suffix in ["-wal", "-shm", "-journal"] {
        let mut file = path.as_os_str().to_owned();
        file.push(suffix);
        let file = Path::new(&file);
        if file.symlink_metadata().is_ok() {
            platform::check_private(file, false)?;
        }
    }
    let options = SqliteConnectOptions::new()
        .filename(path)
        .read_only(check)
        .create_if_missing(false)
        .foreign_keys(true)
        .busy_timeout(Duration::from_secs(3));
    Ok(SqlitePoolOptions::new()
        .max_connections(4)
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
    let workspace = id();
    sqlx::query("INSERT INTO users(id,username,password_hash,platform_role,enabled,created_at,must_change_password) VALUES(?,?,?,?,1,?,1)")
        .bind(&user).bind(username).bind(encoded).bind(role).bind(now()).execute(&mut *conn).await?;
    sqlx::query("INSERT INTO workspaces VALUES(?,?,'个人工作区')")
        .bind(&workspace)
        .bind(&user)
        .execute(&mut *conn)
        .await?;
    sqlx::query("INSERT INTO memberships VALUES(?,?,'owner')")
        .bind(workspace)
        .bind(&user)
        .execute(&mut *conn)
        .await?;
    Ok(user)
}

impl Store {
    async fn check_schema(db: &mut SqliteConnection, minimum: i64) -> Result<i64> {
        let version: i64 = sqlx::query_scalar("PRAGMA user_version")
            .fetch_one(&mut *db)
            .await?;
        let app: i64 = sqlx::query_scalar("PRAGMA application_id")
            .fetch_one(db)
            .await?;
        ensure!(
            (minimum..=SCHEMA).contains(&version) && app == 0x43524332,
            "Unsupported database. No upgrade attempted."
        );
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

    pub async fn open(config: &Config, check: bool) -> Result<Self> {
        let interactive = std::io::stdin().is_terminal() && std::io::stdout().is_terminal();
        let (store, bootstrap) = Self::prepare(config, check, interactive).await?;
        if let Some((owner, password)) = bootstrap {
            println!("Initial Web owner id: {owner}");
            println!("Initial admin password (shown once): {}", password.as_str());
        }
        Ok(store)
    }

    async fn prepare(
        config: &Config,
        check: bool,
        interactive: bool,
    ) -> Result<(Self, Option<(String, Zeroizing<String>)>)> {
        let dir = &config.dir;
        if !dir.try_exists()? {
            ensure!(
                !check && interactive,
                "First setup requires an interactive terminal and an empty data directory"
            );
            platform::create_dir(dir)?;
        }
        platform::check_private(dir, true)?;
        let marker = dir.join(MARKER);
        let fresh = !marker.try_exists()?;
        if fresh {
            ensure!(
                !check && interactive,
                "First setup requires an interactive terminal"
            );
            for entry in fs::read_dir(dir)? {
                let entry = entry?;
                ensure!(
                    entry.file_name() == "central.toml",
                    "Refusing to open an unmarked data directory"
                );
                platform::check_private(&entry.path(), false)?;
            }
        }
        let lock = if check {
            None
        } else {
            Some(platform::lock(dir)?)
        };
        if fresh {
            if config.generate_tls {
                let names = vec!["127.0.0.1".into(), "localhost".into()];
                let pair = rcgen::generate_simple_self_signed(names)?;
                platform::write_new(&config.key, pair.signing_key.serialize_pem().as_bytes())?;
                platform::write_new(&config.cert, pair.cert.pem().as_bytes())?;
            }
            platform::write_new(&dir.join("session-key"), &crypto::random::<32>())?;
            platform::write_new(&dir.join("vault-key"), &crypto::random::<32>())?;
        }
        let keys = Secrets::new(
            &platform::read(&dir.join("session-key"))?,
            &platform::read(&dir.join("vault-key"))?,
        )?;
        let stamp = keys.digest("isolation", MARKER);
        if !fresh {
            ensure!(
                platform::read(&marker)?.as_slice() == stamp.as_bytes(),
                "State identity mismatch"
            );
        }
        crate::tls::load(config)?;
        let db = pool(&dir.join(DB_FILE), fresh, check).await?;
        let personal = pool(&dir.join(PERSONAL), fresh, check).await?;
        let bootstrap = if fresh {
            let mut tx = db.begin().await?;
            sqlx::raw_sql(include_str!("schema.sql"))
                .execute(&mut *tx)
                .await?;
            let (nonce, encrypted) = keys.seal(VAULT_CONTEXT, VAULT_MARK)?;
            sqlx::query("INSERT INTO vault_metadata VALUES(1,?,?)")
                .bind(nonce.to_vec())
                .bind(encrypted)
                .execute(&mut *tx)
                .await?;
            let password = Zeroizing::new(crypto::token());
            let hash = crypto::hash_password(&password)?;
            let owner = insert_user(&mut tx, "admin", &hash, "admin").await?;
            sqlx::raw_sql("CREATE TABLE appearance(workspace TEXT,user TEXT,data TEXT NOT NULL, PRIMARY KEY(workspace,user));
                CREATE TABLE reading(target TEXT,scope TEXT,thread TEXT,archived INTEGER,
                    revision INTEGER NOT NULL,mark TEXT,PRIMARY KEY(target,scope,thread,archived));")
                .execute(&personal).await?;
            tx.commit().await?;
            platform::write_new(&marker, stamp.as_bytes())?;
            Some((owner, password))
        } else {
            None
        };
        Self::check_schema(&mut *db.acquire().await?, SCHEMA).await?;
        let row=sqlx::query("SELECT nonce,key_check FROM vault_metadata WHERE id=1 AND EXISTS(SELECT 1 FROM vault_manifest WHERE active=1 AND pending IS NULL)").fetch_optional(&db).await?.context("Invalid key metadata")?;
        if keys
            .open(
                VAULT_CONTEXT,
                row.try_get("nonce")?,
                row.try_get("key_check")?,
            )?
            .as_slice()
            != VAULT_MARK
        {
            bail!("Failed to verify vault key");
        }
        let ready: i64 = sqlx::query_scalar(
            "SELECT count(*) FROM users WHERE platform_role='admin' AND enabled=1",
        )
        .fetch_one(&db)
        .await?;
        ensure!(ready > 0, "Missing administrator");
        if !check {
            let mut tx = db.begin_with("BEGIN IMMEDIATE").await?;
            config.audit.configure(&mut tx).await?;
            sqlx::query("UPDATE central_operations SET state='unknown', updated_at=? WHERE state IN ('submitting','awaiting_confirmation')").bind(now()).execute(&mut *tx).await?;
            tx.commit().await?;
        }
        Ok((
            Self {
                db,
                personal,
                keys,
                _lock: lock,
            },
            bootstrap,
        ))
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
