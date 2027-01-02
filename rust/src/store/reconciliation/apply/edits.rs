//! Mutations selected by the shared, in-transaction comparison. Keep only
//! primary keys, role predicates and explicit departure times in memory.
use super::{Changes, Conflicts, same_row, staged_rows};
use anyhow::{Result, ensure};
use sqlx::{Row, SqliteConnection, sqlite::SqliteRow};
use std::collections::HashSet;

struct Account {
    id: String,
    enabled: bool,
    departed_at: Option<f64>,
}

struct Grant {
    workspace: String,
    target: String,
    user: String,
    role: String,
}

#[derive(Default)]
pub(in crate::store::reconciliation) struct Edits {
    accounts: Vec<Account>,
    requests: Vec<String>,
    pub(in crate::store::reconciliation) bindings: Vec<String>,
    pub(in crate::store::reconciliation) targets: HashSet<String>,
    grants: Vec<Grant>,
}

impl Edits {
    pub(in crate::store::reconciliation) fn close(
        &mut self,
        user: &SqliteRow,
        current: Option<&SqliteRow>,
        departed: bool,
    ) -> Result<()> {
        let departed_at = if departed {
            let at = match current {
                Some(row) => row.try_get::<f64, _>("departed_at")?,
                None => crate::store::now(),
            };
            ensure!(at.is_finite() && at >= 0., "Invalid departure time");
            Some(at)
        } else {
            None
        };
        self.accounts.push(Account {
            id: user.try_get("id")?,
            enabled: user.try_get("enabled")?,
            departed_at,
        });
        Ok(())
    }

    pub(in crate::store::reconciliation) fn grant(&mut self, row: &SqliteRow) -> Result<()> {
        self.grants.push(Grant {
            workspace: row.try_get("workspace_id")?,
            target: row.try_get("target_id")?,
            user: row.try_get("user_id")?,
            role: row.try_get("role")?,
        });
        Ok(())
    }

    pub(super) fn verify_counts(&self, changes: &Changes) -> Result<()> {
        let departed = self
            .accounts
            .iter()
            .filter(|a| a.departed_at.is_some())
            .count();
        ensure!(
            departed == changes.departed_users
                && self.accounts.len() - departed == changes.disabled_users
                && self.targets.len() == changes.disabled_targets
                && self.bindings.len() == changes.revoked_bindings
                && self.grants.len() == changes.removed_grants,
            "Incomplete recovery decisions"
        );
        Ok(())
    }

    pub(super) fn empty(&self) -> bool {
        self.accounts.is_empty()
            && self.requests.is_empty()
            && self.bindings.is_empty()
            && self.targets.is_empty()
            && self.grants.is_empty()
    }

    pub(super) async fn requests(
        &mut self,
        src: &mut SqliteConnection,
        dst: &mut SqliteConnection,
        blocked: &HashSet<String>,
    ) -> Result<()> {
        staged_rows(
            src,
            dst,
            "SELECT * FROM environment_requests ORDER BY id",
            1,
            |row, now| {
                if !blocked.contains(row.try_get::<&str, _>("user_id")?)
                    && let Some(now) = now
                    && same_row(row, now)?
                {
                    return Ok(());
                }
                self.requests.push(row.try_get("id")?);
                Ok(())
            },
        )
        .await
    }

    pub(super) async fn check_scope(
        &self,
        src: &mut SqliteConnection,
        dst: &mut SqliteConnection,
        blocked: &HashSet<String>,
        conflicts: &mut Conflicts,
    ) -> Result<()> {
        // A stale workspace mapping would reassign an otherwise matching grant.
        for (query, n) in [
            (
                "SELECT id,owner_id AS user_id FROM workspaces ORDER BY id",
                1,
            ),
            (
                "SELECT workspace_id,user_id,role FROM memberships ORDER BY workspace_id,user_id",
                2,
            ),
        ] {
            staged_rows(src, dst, query, n, |row, now| {
                if !blocked.contains(row.try_get::<&str, _>("user_id")?)
                    && !now
                        .map(|now| same_row(row, now))
                        .transpose()?
                        .unwrap_or(false)
                {
                    conflicts.insert("workspace_membership");
                }
                Ok(())
            })
            .await?;
        }
        staged_rows(
            src,
            dst,
            "SELECT id,config_revision FROM targets WHERE status!='disabled' ORDER BY id",
            1,
            |row, current| {
                if !self.targets.contains(row.try_get::<&str, _>("id")?)
                    && let Some(now) = current
                    && !same_row(row, now)?
                {
                    conflicts.insert("target_configuration");
                }
                Ok(())
            },
        )
        .await
    }

    pub(super) async fn apply(&self, db: &mut SqliteConnection) -> Result<()> {
        for id in &self.requests {
            one(sqlx::query("DELETE FROM environment_requests WHERE id=?")
                .bind(id)
                .execute(&mut *db)
                .await?
                .rows_affected())?;
        }
        for user in &self.accounts {
            one(sqlx::query(
                "UPDATE users SET enabled=0,password_hash='!restore-closed',departed_at=?
                WHERE id=? AND enabled=? AND platform_role='user' AND departed_at IS NULL",
            )
            .bind(user.departed_at)
            .bind(&user.id)
            .bind(user.enabled)
            .execute(&mut *db)
            .await?
            .rows_affected())?;
            let saved: bool = sqlx::query_scalar(
                "SELECT enabled=0 AND password_hash='!restore-closed'
                AND departed_at IS ? FROM users WHERE id=?",
            )
            .bind(user.departed_at)
            .bind(&user.id)
            .fetch_one(&mut *db)
            .await?;
            ensure!(saved, "Recovery account closure did not persist");
        }
        for id in &self.bindings {
            one(
                sqlx::query("UPDATE approved_bindings SET enabled=0 WHERE id=? AND enabled=1")
                    .bind(id)
                    .execute(&mut *db)
                    .await?
                    .rows_affected(),
            )?;
            ensure!(
                sqlx::query("SELECT 1 FROM socket_claims WHERE binding_id=?")
                    .bind(id)
                    .fetch_optional(&mut *db)
                    .await?
                    .is_none(),
                "Socket claim still present"
            );
        }
        for id in &self.targets {
            // Remove passwords before the status trigger can implicitly
            // remove them, so each explicit deletion has a known row count.
            clear_credentials(db, id, None).await?;
            one(
                sqlx::query("UPDATE targets SET status='disabled' WHERE id=?")
                    .bind(id)
                    .execute(&mut *db)
                    .await?
                    .rows_affected(),
            )?;
        }
        for grant in &self.grants {
            if !self.targets.contains(&grant.target) {
                clear_credentials(db, &grant.target, Some(grant)).await?;
            }
            one(sqlx::query(
                "DELETE FROM target_grants WHERE workspace_id=? AND target_id=?
                AND user_id=? AND role=?",
            )
            .bind(&grant.workspace)
            .bind(&grant.target)
            .bind(&grant.user)
            .bind(&grant.role)
            .execute(&mut *db)
            .await?
            .rows_affected())?;
        }
        Ok(())
    }
}

fn one(count: u64) -> Result<()> {
    ensure!(count == 1, "Unexpected recovery mutation count");
    Ok(())
}

async fn clear_credentials(
    db: &mut SqliteConnection,
    target: &str,
    grant: Option<&Grant>,
) -> Result<()> {
    for (select, remove) in [
        (
            "SELECT workspace_id,user_id FROM target_passwords WHERE target_id=?",
            "DELETE FROM target_passwords WHERE target_id=? AND workspace_id=? AND user_id=?",
        ),
        (
            "SELECT workspace_id,user_id FROM target_credentials WHERE target_id=?",
            "DELETE FROM target_credentials WHERE target_id=? AND workspace_id=? AND user_id=?",
        ),
    ] {
        let owner: Option<(String, String)> = sqlx::query_as(select)
            .bind(target)
            .fetch_optional(&mut *db)
            .await?;
        if let Some((workspace, user)) = owner
            && grant.is_none_or(|grant| grant.workspace == workspace && grant.user == user)
        {
            one(sqlx::query(remove)
                .bind(target)
                .bind(workspace)
                .bind(user)
                .execute(&mut *db)
                .await?
                .rows_affected())?;
        }
    }
    Ok(())
}
