//! Offline binding and policy writes. Never run service startup
//! maintenance, initialize state or open SSH from this subcommand.
use super::*;

impl Store {
    pub(crate) async fn target_write(
        config: &Config,
    ) -> Result<(
        platform::InstanceLock,
        SqlitePool,
        Transaction<'static, Sqlite>,
    )> {
        let dir = &config.dir;
        platform::check_private(dir, true)?;
        ensure!(
            installed(dir)?,
            "An installed Rust state directory is required"
        );
        let lock = platform::lock(dir)?;
        ensure!(installed(dir)?, "Incomplete Rust state directory");
        let keys = installed_keys(dir)?;
        let path = dir.join(DB_FILE);
        let inspected = pool(&path, false, true).await?;
        Self::verify_installed(&inspected, &keys).await?;
        inspected.close().await;
        let db = pool(&path, false, false).await?;
        let mut tx = db.begin_with("BEGIN IMMEDIATE").await?;
        Self::verify_layout(&mut tx, true).await?;
        Self::verify_vault(&mut tx, &keys, None).await?;
        Ok((lock, db, tx))
    }

    pub async fn revoke_target(config: &Config, approval: uuid::Uuid) -> Result<()> {
        let (_lock, db, mut tx) = Self::target_write(config).await?;
        let id = approval.to_string();
        let row = sqlx::query(
            "SELECT enabled, workspace_id, target_id FROM approved_bindings WHERE id=?",
        )
        .bind(&id)
        .fetch_optional(&mut *tx)
        .await?
        .context("Approval unavailable")?;
        if row.try_get::<bool, _>("enabled")? {
            sqlx::query("UPDATE approved_bindings SET enabled=0 WHERE id=?")
                .bind(&id)
                .execute(&mut *tx)
                .await?;
            if let Some(target) = row.try_get::<Option<String>, _>("target_id")? {
                let updated = sqlx::query("UPDATE targets SET status='disabled' WHERE id=? AND workspace_id=? AND kind='ssh'")
                    .bind(target).bind(row.try_get::<&str,_>("workspace_id")?).execute(&mut *tx).await?;
                ensure!(updated.rows_affected() == 1, "Approval target unavailable");
            }
            sqlx::query("INSERT INTO audit(action,object_id,outcome,created_at) VALUES('binding.revoke',?,'success',?)")
                .bind(id).bind(now()).execute(&mut *tx).await?;
        }
        tx.commit().await?;
        db.close().await;
        Ok(())
    }
}
