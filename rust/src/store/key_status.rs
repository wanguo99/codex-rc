//! Explicit offline inspection. Never bootstrap, migrate, or read key files.
use super::{Store, present};
use crate::platform;
use anyhow::{Context, Result, anyhow, ensure};
use serde::Serialize;
use sqlx::{Connection, Row, SqliteConnection, sqlite::SqliteConnectOptions};
use std::path::Path;

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub(super) struct Status {
    pub(super) vault_version: i64,
    pub(super) pending_version: Option<i64>,
    pub(super) decrypt_until: Option<f64>,
    pub(super) remaining: i64,
    pub(super) web_session_version: i64,
}

// An immutable connection cannot create SQLite sidecars, but would silently
// ignore committed WAL pages. Only accept a standalone offline file.
pub(super) fn standalone(path: &Path) -> Result<()> {
    platform::check_private(path.parent().context("Missing database directory")?, true)?;
    platform::check_private(path, false)?;
    for suffix in ["-wal", "-shm", "-journal"] {
        let mut sidecar = path.as_os_str().to_owned();
        sidecar.push(suffix);
        ensure!(
            !present(Path::new(&sidecar))?,
            "Expected a standalone offline database"
        );
    }
    Ok(())
}

pub(super) async fn open(path: &Path) -> Result<SqliteConnection> {
    standalone(path)?;
    let options = SqliteConnectOptions::new()
        .filename(path)
        .create_if_missing(false)
        .read_only(true)
        .immutable(true)
        .pragma("trusted_schema", "OFF")
        .pragma("query_only", "ON")
        .pragma("temp_store", "MEMORY");
    Ok(SqliteConnection::connect_with(&options).await?)
}

pub(super) async fn inspect(db: &mut SqliteConnection, schema: i64) -> Result<Status> {
    if schema < 16 {
        return Ok(Status {
            vault_version: 1,
            pending_version: None,
            decrypt_until: None,
            remaining: 0,
            web_session_version: 1,
        });
    }
    let tables: i64 = sqlx::query_scalar(
        "SELECT count(*) FROM pragma_table_list WHERE schema='main' AND type='table'
         AND name IN ('vault_manifest','web_auth_key','target_credentials',
                      'candidate_credentials','target_passwords')",
    )
    .fetch_one(&mut *db)
    .await?;
    ensure!(tables == 5, "Invalid key tables");
    let rows = sqlx::query("SELECT id,active,pending,decrypt_until FROM vault_manifest LIMIT 2")
        .fetch_all(&mut *db)
        .await?;
    ensure!(
        rows.len() == 1 && rows[0].try_get::<i64, _>("id")? == 1,
        "Invalid vault manifest"
    );
    let vault_version: i64 = rows[0].try_get("active")?;
    let pending_version: Option<i64> = rows[0].try_get("pending")?;
    let decrypt_until: Option<f64> = rows[0].try_get("decrypt_until")?;
    let versions = 1..=(1_i64 << 31);
    ensure!(
        versions.contains(&vault_version)
            && match (pending_version, decrypt_until) {
                (None, None) => true,
                (Some(next), Some(until)) => {
                    next == vault_version + 1
                        && versions.contains(&next)
                        && until.is_finite()
                        && until >= 0.0
                }
                _ => false,
            },
        "Invalid vault rotation state"
    );
    let browser: Vec<(i64, i64)> = sqlx::query_as("SELECT id,version FROM web_auth_key LIMIT 2")
        .fetch_all(&mut *db)
        .await?;
    let web_session_version = match browser.as_slice() {
        [] => 1,
        [(1, version)] if versions.contains(version) => *version,
        _ => anyhow::bail!("Invalid Web session key metadata"),
    };
    // Prepare all three projections even when idle. The constant guard skips
    // the scans in that case while still detecting a missing column.
    let remaining = sqlx::query_scalar(
        "SELECT
           (SELECT count(*) FROM target_credentials WHERE ?1 AND ciphertext IS NOT NULL AND key_version=?2)
          +(SELECT count(*) FROM candidate_credentials WHERE ?1 AND ciphertext IS NOT NULL AND key_version=?2)
          +(SELECT count(*) FROM target_passwords WHERE ?1 AND ciphertext IS NOT NULL AND key_version=?2)",
    )
    .bind(pending_version.is_some())
    .bind(vault_version)
    .fetch_one(db)
    .await?;
    Ok(Status {
        vault_version,
        pending_version,
        decrypt_until,
        remaining,
        web_session_version,
    })
}

async fn read_status(path: &Path) -> Result<Status> {
    let mut db = open(path).await?;
    let mut tx = db.begin().await?;
    let schema = Store::check_schema(&mut tx, 1).await?;
    let status = inspect(&mut tx, schema).await?;
    tx.rollback().await?;
    standalone(path)?;
    Ok(status)
}

pub(crate) async fn read(path: &Path) -> Result<serde_json::Value> {
    // SQLite diagnostics may contain data-controlled object names.
    let status = read_status(path)
        .await
        .map_err(|_| anyhow!("Cannot inspect key status in this private offline database"))?;
    Ok(serde_json::to_value(status)?)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;
    use std::{fs, path::PathBuf};

    const TABLES: &str = "
        CREATE TABLE vault_manifest(id INTEGER,active INTEGER,pending INTEGER,decrypt_until REAL);
        INSERT INTO vault_manifest VALUES(1,1,NULL,NULL);
        CREATE TABLE web_auth_key(id INTEGER,version INTEGER,wrapped BLOB);
        CREATE TABLE target_credentials(ciphertext BLOB,key_version INTEGER);
        CREATE TABLE candidate_credentials(ciphertext BLOB,key_version INTEGER);
        CREATE TABLE target_passwords(ciphertext BLOB,key_version INTEGER);";

    async fn fixture(schema: i64) -> Result<(tempfile::TempDir, PathBuf)> {
        let tmp = tempfile::tempdir()?;
        #[cfg(unix)]
        let root = tmp.path().canonicalize()?.join("private");
        #[cfg(windows)]
        let root = tmp.path().join("private");
        platform::create_dir(&root)?;
        let file = root.join("offline copy.sqlite3");
        platform::write_new(&file, b"")?;
        let options = SqliteConnectOptions::new()
            .filename(&file)
            .pragma("application_id", "0x43524332")
            .pragma("user_version", schema.to_string());
        let mut db = SqliteConnection::connect_with(&options).await?;
        if schema >= 16 {
            sqlx::raw_sql(TABLES).execute(&mut db).await?;
        }
        db.close().await?;
        Ok((tmp, file))
    }

    async fn execute(path: &Path, sql: &'static str) -> Result<()> {
        let options = SqliteConnectOptions::new().filename(path);
        let mut db = SqliteConnection::connect_with(&options).await?;
        sqlx::raw_sql(sql).execute(&mut db).await?;
        db.close().await?;
        Ok(())
    }

    #[tokio::test]
    async fn legacy_and_initial_versions_are_read_only_without_key_files() -> Result<()> {
        for schema in [1, 15, 16, 25] {
            let (_tmp, path) = fixture(schema).await?;
            let original = fs::read(&path)?;
            let modified = path.metadata()?.modified()?;
            assert_eq!(
                read(&path).await?,
                json!({"vaultVersion":1, "pendingVersion":null, "decryptUntil":null,
                       "remaining":0, "webSessionVersion":1})
            );
            assert!(fs::read(&path)? == original);
            assert_eq!(modified, path.metadata()?.modified()?);
            assert_eq!(fs::read_dir(path.parent().unwrap())?.count(), 1);
        }
        Ok(())
    }

    #[tokio::test]
    async fn rotation_counts_only_remaining_ciphertexts_in_all_three_tables() -> Result<()> {
        let (_tmp, path) = fixture(25).await?;
        execute(
            &path,
            "UPDATE vault_manifest SET active=4,pending=5,decrypt_until=0;
             INSERT INTO web_auth_key VALUES(1,7,'private-session');
             INSERT INTO target_credentials VALUES(NULL,4),('private-a',4),('private-b',5);
             INSERT INTO candidate_credentials VALUES('private-c',4),('private-d',4);
             INSERT INTO target_passwords VALUES('private-e',4),('private-f',5);",
        )
        .await?;
        assert_eq!(
            read(&path).await?,
            json!({"vaultVersion":4,"pendingVersion":5,"decryptUntil":0.0,
                   "remaining":4,"webSessionVersion":7})
        );
        execute(
            &path,
            "UPDATE vault_manifest SET decrypt_until=4400000000.25;
             UPDATE target_credentials SET key_version=5;
             UPDATE candidate_credentials SET key_version=5;
             UPDATE target_passwords SET key_version=5;",
        )
        .await?;
        assert_eq!(
            read(&path).await?,
            json!({"vaultVersion":4,"pendingVersion":5,"decryptUntil":4400000000.25,
                   "remaining":0,"webSessionVersion":7})
        );
        execute(
            &path,
            "UPDATE vault_manifest SET active=5,pending=NULL,decrypt_until=NULL",
        )
        .await?;
        assert_eq!(read(&path).await?["remaining"], 0);
        Ok(())
    }

    #[tokio::test]
    async fn rejects_unsupported_and_malformed_metadata_without_echoing_rows() -> Result<()> {
        for sql in [
            "PRAGMA application_id=7",
            "PRAGMA user_version=0",
            "PRAGMA user_version=26",
            "DELETE FROM vault_manifest",
            "UPDATE vault_manifest SET id=2",
            "UPDATE vault_manifest SET active=0",
            "UPDATE vault_manifest SET active='private-fixture'",
            "UPDATE vault_manifest SET pending=3,decrypt_until=0",
            "UPDATE vault_manifest SET pending=2",
            "UPDATE vault_manifest SET decrypt_until=10",
            "UPDATE vault_manifest SET pending=2,decrypt_until=1e999",
            "INSERT INTO vault_manifest SELECT * FROM vault_manifest",
            "INSERT INTO web_auth_key VALUES(1,0,NULL)",
            "INSERT INTO web_auth_key VALUES(2,1,NULL)",
            "INSERT INTO web_auth_key VALUES(1,1,NULL),(1,2,NULL)",
            "DROP TABLE target_passwords",
            "ALTER TABLE candidate_credentials DROP COLUMN key_version",
            "DROP TABLE web_auth_key; CREATE VIEW web_auth_key AS SELECT 1 AS id,2 AS version",
        ] {
            let (_tmp, path) = fixture(25).await?;
            execute(&path, sql).await?;
            let err = read(&path).await.expect_err(sql);
            assert!(!format!("{err:#}").contains("private-fixture"));
        }
        Ok(())
    }

    #[tokio::test]
    async fn no_creation_or_stale_reads_of_databases_with_sidecars() -> Result<()> {
        let (_tmp, path) = fixture(25).await?;
        let missing = path.with_file_name("missing");
        assert!(read(&missing).await.is_err() && !missing.exists());
        for suffix in ["-wal", "-shm", "-journal"] {
            let extra = path.with_file_name(format!("offline copy.sqlite3{suffix}"));
            platform::write_new(&extra, b"private-fixture")?;
            assert!(read(&path).await.is_err());
            assert_eq!(fs::read(&extra)?, b"private-fixture");
            fs::remove_file(extra)?;
        }
        execute(&path, "PRAGMA journal_mode=WAL").await?;
        assert_eq!(read(&path).await?["vaultVersion"], 1);
        assert_eq!(fs::read_dir(path.parent().unwrap())?.count(), 1);
        Ok(())
    }

    #[cfg(unix)]
    #[tokio::test]
    async fn rejects_links_and_non_private_parent_or_file() -> Result<()> {
        use std::os::unix::fs::{PermissionsExt, symlink};
        let (_tmp, path) = fixture(25).await?;
        let alias = path.with_file_name("alias");
        symlink(&path, &alias)?;
        assert!(read(&alias).await.is_err());
        fs::remove_file(&alias)?;
        fs::hard_link(&path, &alias)?;
        assert!(read(&path).await.is_err());
        fs::remove_file(&alias)?;
        fs::set_permissions(&path, fs::Permissions::from_mode(0o640))?;
        assert!(read(&path).await.is_err());
        fs::set_permissions(&path, fs::Permissions::from_mode(0o400))?;
        read(&path).await?;
        fs::set_permissions(path.parent().unwrap(), fs::Permissions::from_mode(0o750))?;
        assert!(read(&path).await.is_err());
        Ok(())
    }
}
