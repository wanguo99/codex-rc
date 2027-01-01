//! Bind the live service to the verified, fully published vault version.
use super::*;

pub(super) async fn version(db: &mut SqliteConnection) -> Result<i64> {
    sqlx::query_scalar(
        "SELECT active FROM vault_manifest WHERE id=1 AND typeof(active)='integer'
         AND active BETWEEN 1 AND 2147483648 AND pending IS NULL AND decrypt_until IS NULL
         AND pending_nonce IS NULL AND pending_check IS NULL
         AND (SELECT count(*) FROM vault_manifest)=1",
    )
    .fetch_optional(db)
    .await?
    .context("Unsupported or pending vault key rotation")
}

// Check the complete inventory on open and snapshot. Live transactions
// authenticate just the selected credential against the pinned version.
pub(super) async fn verify_versions(db: &mut SqliteConnection, active: i64) -> Result<()> {
    let valid: bool = sqlx::query_scalar(
        "SELECT NOT EXISTS(
           SELECT 1 FROM target_credentials
           WHERE typeof(key_version)!='integer' OR key_version NOT BETWEEN 1 AND ?1
              OR (key_version!=?1 AND (kind!='public_only' OR nonce IS NOT NULL OR ciphertext IS NOT NULL))
           UNION ALL SELECT 1 FROM candidate_credentials
           WHERE typeof(key_version)!='integer' OR key_version!=?1
           UNION ALL SELECT 1 FROM target_passwords
           WHERE typeof(key_version)!='integer' OR key_version!=?1
         )",
    )
    .bind(active)
    .fetch_one(db)
    .await?;
    ensure!(valid, "Unexpected SSH credential version");
    Ok(())
}

async fn empty_vault(db: &mut SqliteConnection) -> Result<bool> {
    let active = version(db).await?;
    let empty: bool = sqlx::query_scalar("SELECT NOT EXISTS(SELECT 1 FROM vault_metadata)")
        .fetch_one(&mut *db)
        .await?;
    if empty {
        ensure!(active == 1, "Missing original vault metadata");
        let safe: bool = sqlx::query_scalar(
            "SELECT NOT EXISTS(SELECT 1 FROM target_credentials WHERE ciphertext IS NOT NULL)
              AND NOT EXISTS(SELECT 1 FROM target_passwords)
              AND NOT EXISTS(SELECT 1 FROM candidate_credentials)",
        )
        .fetch_one(db)
        .await?;
        ensure!(
            safe,
            "Existing credentials require their original vault key"
        );
    }
    Ok(empty)
}

impl Store {
    /// Authenticate the Rust state marker without scanning databases on every timer tick.
    pub(crate) fn require_stamp(dir: &Path) -> Result<()> {
        platform::check_private(dir, true)?;
        ensure!(installed(dir)?, "Missing Rust profile");
        let session = platform::read(&dir.join("session-key"))?;
        let stamp = Secrets::state_stamp(&session, MARKER)?;
        ensure!(
            platform::read(&dir.join(MARKER))?.as_slice() == stamp.as_bytes(),
            "State identity mismatch"
        );
        Ok(())
    }

    /// Read both stores without a bootstrap, migration or credential repair.
    /// A missing marker is acceptable only for an empty, uninitialized vault.
    pub(crate) async fn inspect_offline(dir: &Path) -> Result<(bool, i64)> {
        Self::require_stamp(dir)?;
        verify_personal(&dir.join(PERSONAL)).await?;
        let db = pool(&dir.join(DB_FILE), false, true).await?;
        let mut tx = db.begin().await?;
        Self::verify_layout(&mut tx, false).await?;
        let integrity: String = sqlx::query_scalar("PRAGMA integrity_check(1)")
            .fetch_one(&mut *tx)
            .await?;
        ensure!(integrity == "ok", "Database integrity check failed");
        let targets = sqlx::query_scalar("SELECT count(*) FROM targets WHERE status!='disabled'")
            .fetch_one(&mut *tx)
            .await?;
        let initialized = !empty_vault(&mut tx).await?;
        if initialized {
            let mut keys = installed_keys(dir)?;
            Self::verify_vault(&mut tx, &keys, None).await?;
            web_rotation::load(&mut tx, dir, &mut keys).await?;
        } else if present(&dir.join("vault-key"))? {
            // Interrupted initialization can leave a key without a marker.
            // It still must be private, distinct from the session key and well formed.
            installed_keys(dir)?;
            ensure!(
                platform::read(&dir.join("session-key"))?
                    != platform::read(&dir.join("vault-key"))?,
                "Duplicate key material"
            );
        }
        if !initialized {
            let rotated: bool = sqlx::query_scalar("SELECT EXISTS(SELECT 1 FROM web_auth_key)")
                .fetch_one(&mut *tx)
                .await?;
            ensure!(!rotated, "A rotated profile requires its vault");
        }
        tx.commit().await?;
        db.close().await;
        Ok((initialized, targets))
    }

    pub(crate) async fn check_active_vault(
        &self,
        db: &mut SqliteConnection,
        dir: &Path,
    ) -> Result<()> {
        platform::check_private(dir, true)?;
        ensure!(installed(dir)?, "Incomplete Rust state directory");
        // Both the current key file and the live service must authenticate
        // the same marker from the caller's credential transaction.
        let active = Self::verify_vault(db, &installed_keys(dir)?, Some(&self.keys)).await?;
        ensure!(active == self.vault_version, "Vault version changed");
        Ok(())
    }

    pub async fn init_vault(config: &Config) -> Result<()> {
        let dir = &config.dir;
        platform::check_private(dir, true)?;
        ensure!(
            installed(dir)?,
            "An installed Rust state directory is required"
        );
        let _lock = platform::lock(dir)?;
        ensure!(installed(dir)?, "Incomplete Rust state directory");
        let session = platform::read(&dir.join("session-key"))?;
        let stamp = Secrets::state_stamp(&session, MARKER)?;
        ensure!(
            platform::read(&dir.join(MARKER))?.as_slice() == stamp.as_bytes(),
            "State identity mismatch"
        );
        let key = dir.join("vault-key");
        let existing = present(&key)?;
        let path = dir.join(DB_FILE);
        let inspected = pool(&path, false, true).await?;
        let mut tx = inspected.begin().await?;
        Self::verify_layout(&mut tx, true).await?;
        if !empty_vault(&mut tx).await? {
            ensure!(existing, "Missing original vault key");
            Self::verify_vault(&mut tx, &installed_keys(dir)?, None).await?;
            tx.commit().await?;
            inspected.close().await;
            return Ok(());
        }
        tx.commit().await?;
        inspected.close().await;

        let db = pool(&path, false, false).await?;
        let mut tx = db.begin_with("BEGIN IMMEDIATE").await?;
        Self::verify_layout(&mut tx, true).await?;
        ensure!(
            empty_vault(&mut tx).await?,
            "Vault changed during initialization"
        );
        if !existing {
            // No overwrite. If the SQL commit fails, the next explicit
            // init-vault can reuse this private key for the still-empty vault.
            let bytes = Zeroizing::new(crypto::random::<32>());
            platform::write_new(&key, bytes.as_slice())?;
        }
        let keys = installed_keys(dir)?;
        let (nonce, encrypted) = keys.seal(VAULT_CONTEXT, VAULT_MARK)?;
        sqlx::query("INSERT INTO vault_metadata VALUES(1,?,?)")
            .bind(nonce.to_vec())
            .bind(encrypted)
            .execute(&mut *tx)
            .await?;
        Self::verify_vault(&mut tx, &keys, None).await?;
        tx.commit().await?;
        db.close().await;
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::config::Cli;
    use clap::Parser;
    use sqlx::Connection;

    #[tokio::test]
    async fn only_a_complete_manifest_can_select_a_runtime_key() -> Result<()> {
        let mut db = SqliteConnection::connect("sqlite::memory:").await?;
        sqlx::raw_sql(
            "CREATE TABLE vault_manifest(id,active,pending,decrypt_until,pending_nonce,pending_check);
             CREATE TABLE vault_metadata(id);
             CREATE TABLE target_credentials(ciphertext);
             CREATE TABLE target_passwords(ciphertext);
             CREATE TABLE candidate_credentials(ciphertext);
             INSERT INTO vault_manifest(id,active) VALUES(1,2147483648)",
        )
        .execute(&mut db)
        .await?;
        assert_eq!(version(&mut db).await?, 1_i64 << 31);
        assert!(empty_vault(&mut db).await.is_err());
        for change in [
            "UPDATE vault_manifest SET active=0",
            "UPDATE vault_manifest SET active=2.5",
            "UPDATE vault_manifest SET active=2147483649",
            "UPDATE vault_manifest SET pending=2",
            "UPDATE vault_manifest SET decrypt_until=0",
            "UPDATE vault_manifest SET pending_nonce=X'00'",
            "UPDATE vault_manifest SET pending_check=X'00'",
            "INSERT INTO vault_manifest(id,active) VALUES(2,1)",
            "DELETE FROM vault_manifest",
        ] {
            let mut tx = db.begin().await?;
            sqlx::query(change).execute(&mut *tx).await?;
            assert!(version(&mut tx).await.is_err());
            tx.rollback().await?;
        }
        Ok(())
    }

    #[tokio::test]
    async fn unmarked_data_and_pending_rotation_never_allow_a_new_key() -> Result<()> {
        let mut db = SqliteConnection::connect("sqlite::memory:").await?;
        sqlx::raw_sql(
            "CREATE TABLE vault_manifest(id,active,pending,decrypt_until,pending_nonce,pending_check);
             CREATE TABLE vault_metadata(id);
             CREATE TABLE target_credentials(ciphertext);
             CREATE TABLE target_passwords(ciphertext);
             CREATE TABLE candidate_credentials(ciphertext);
             INSERT INTO vault_manifest(id,active,pending) VALUES (1,1,2)",
        )
        .execute(&mut db)
        .await?;
        assert!(empty_vault(&mut db).await.is_err());
        sqlx::query("UPDATE vault_manifest SET pending=NULL")
            .execute(&mut db)
            .await?;
        sqlx::query("INSERT INTO target_credentials VALUES(NULL)")
            .execute(&mut db)
            .await?;
        assert!(empty_vault(&mut db).await?);
        for statement in [
            "INSERT INTO target_credentials VALUES (X'01')",
            "INSERT INTO target_passwords VALUES (X'01')",
            "INSERT INTO candidate_credentials VALUES (X'01')",
        ] {
            let mut tx = db.begin().await?;
            sqlx::query(statement).execute(&mut *tx).await?;
            assert!(empty_vault(&mut tx).await.is_err());
            tx.rollback().await?;
        }
        Ok(())
    }

    #[tokio::test]
    async fn interrupted_vault_init_reuses_the_published_key_and_checks_live_material() -> Result<()>
    {
        let tmp = tempfile::tempdir()?;
        let dir = tmp.path().join("profile");
        let args = Cli::try_parse_from(["rc", "--data-dir", dir.to_str().unwrap(), "init-vault"])?;
        let cfg = Config::load(&args)?;
        assert!(Store::init_vault(&cfg).await.is_err());
        assert!(!dir.exists());
        let (store, _) = Store::prepare(&cfg, false, true).await?;
        let path = dir.join("vault-key");
        let old = platform::read(&path)?;
        let mut db = store.db.acquire().await?;
        store.check_active_vault(&mut db, &dir).await?;
        fs::rename(&path, dir.join("original"))?;
        assert!(store.check_active_vault(&mut db, &dir).await.is_err());
        sqlx::raw_sql(
            "DELETE FROM vault_metadata;
             CREATE TRIGGER fail_marker BEFORE INSERT ON vault_metadata
             BEGIN SELECT RAISE(ABORT,'fixture'); END;",
        )
        .execute(&mut *db)
        .await?;
        drop(db);
        store.db.close().await;
        store.personal.close().await;
        drop(store);

        assert!(Store::init_vault(&cfg).await.is_err());
        let published = platform::read(&path)?;
        assert!(published.len() == 32 && published != old);
        let db = pool(&dir.join(DB_FILE), false, false).await?;
        sqlx::query("DROP TRIGGER fail_marker").execute(&db).await?;
        db.close().await;
        Store::init_vault(&cfg).await?;
        assert!(published == platform::read(&path)?);
        Store::prepare(&cfg, true, false).await?;
        Ok(())
    }
}
