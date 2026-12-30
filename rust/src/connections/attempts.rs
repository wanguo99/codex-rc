//! Durable attempt admission. A pending row, not a successful dial, consumes
//! the budget. Only the owner of that row may settle its verification.
use super::{
    Api, App, Fault, Mode, Proof, STALE, Target, User, admission::Slot, auth, authorize, now, rpc,
    targets, vault,
};
use crate::web;
use sqlx::SqliteConnection;
use tokio_util::sync::CancellationToken;

pub(super) struct Pending {
    pub target: Target,
    pub proof: Proof,
    pub mode: Mode,
    pub round: Option<super::recovery::Round>,
    pub slot: std::sync::Arc<Slot>,
    pub stopped: CancellationToken,
}

pub(super) async fn seen(app: &App, target: &Target, operation: &str) -> Api<bool> {
    if target.operation.as_deref() == Some(operation) {
        return Ok(true);
    }
    Ok(sqlx::query_scalar(
        "SELECT EXISTS(SELECT 1 FROM connection_attempts WHERE target_id=? AND operation_id=?)",
    )
    .bind(&target.id)
    .bind(operation)
    .fetch_one(&app.store.db)
    .await?)
}

pub(super) async fn blocked_until(
    db: &mut SqliteConnection,
    target: &str,
    recovery: bool,
    time: f64,
) -> Api<Option<f64>> {
    // IDs of automatic attempts are minted by the server. HTTP operations are UUIDs.
    let limit = if recovery { 5 } else { 4 };
    let blocked: Option<f64> = sqlx::query_scalar(
        "SELECT created_at FROM connection_attempts WHERE target_id=? AND created_at>?
         AND error_code IS NOT 'manual_disconnect' AND (operation_id GLOB 'recovery-*')=?
         ORDER BY created_at DESC,rowid DESC LIMIT 1 OFFSET ?",
    )
    .bind(target)
    .bind(time - 300.)
    .bind(recovery)
    .bind(limit - 1)
    .fetch_optional(&mut *db)
    .await?;
    Ok(blocked.map(|at| at + 300.))
}

async fn record(
    db: &mut SqliteConnection,
    target: &str,
    operation: &str,
    recovery: bool,
    time: f64,
) -> Api<()> {
    if let Some(until) = blocked_until(db, target, recovery, time).await? {
        let seconds = (until - time).ceil().clamp(1., 300.) as usize;
        return Err(vault::verification_limit("此 SSH 连接的", seconds));
    }
    sqlx::query(
        "INSERT INTO connection_attempts(target_id,operation_id,created_at) VALUES (?,?,?)",
    )
    .bind(target)
    .bind(operation)
    .bind(time)
    .execute(&mut *db)
    .await?;
    sqlx::query("DELETE FROM connection_attempts WHERE target_id=? AND created_at<? AND
        rowid NOT IN (SELECT rowid FROM connection_attempts WHERE target_id=? AND
        (verified_at IS NOT NULL OR error_code='manual_disconnect') ORDER BY rowid DESC LIMIT 1) AND
        (verified_at IS NULL OR verified_at < (SELECT MAX(verified_at) FROM connection_attempts WHERE target_id=?))")
        .bind(target).bind(time-86400.).bind(target).bind(target).execute(db).await?;
    Ok(())
}

// The status endpoint reports the latest attempt, including a failed explicit
// reconnect. Only a later *verified* connection clears the owner's last stop.
// Use insertion order so late completions and clock changes cannot undo it.
async fn permits_automatic_connection(
    db: &mut SqliteConnection,
    target: &str,
    proof: Option<&str>,
) -> Api<bool> {
    Ok(sqlx::query_scalar::<_, bool>(
        "SELECT verified_at IS NOT NULL AND error_code IS NOT 'manual_disconnect'
                AND error_code IS NOT 'codex_account_changed' AND error_code IS NOT 'ssh_host_identity'
                AND (?1 IS NULL OR operation_id=?1)
         FROM connection_attempts WHERE target_id=?2
         AND (verified_at IS NOT NULL OR error_code='manual_disconnect')
         ORDER BY rowid DESC LIMIT 1",
    )
    .bind(proof)
    .bind(target)
    .fetch_optional(db)
    .await?
    .unwrap_or(false))
}

// A session refresh can change issued_at, but it cannot create a new
// device. Equal timestamps are deliberately treated as the same login.
async fn newer_device(
    db: &mut SqliteConnection,
    owner: &str,
    device: &str,
    target: &str,
    operation: Option<&str>,
) -> Api<bool> {
    Ok(sqlx::query_scalar(
        "SELECT EXISTS(SELECT 1 FROM devices d JOIN connection_attempts a
         ON a.target_id=? AND a.operation_id=?
         WHERE d.id=? AND d.user_id=? AND d.revoked_at IS NULL
         AND a.error_code IS NOT NULL AND d.created_at>a.created_at)",
    )
    .bind(target)
    .bind(operation)
    .bind(device)
    .bind(owner)
    .fetch_one(db)
    .await?)
}

pub(super) async fn admit(
    app: &App,
    user: &User,
    mut target: Target,
    proof: Proof,
    mode: Mode,
    round: Option<super::recovery::Round>,
) -> Api<Pending> {
    if app.draining.is_cancelled() || (mode == Mode::Login && !target.login_candidate()) {
        return Err(STALE);
    }
    let stopped = app.hub.owner_token(&user.id)?.child_token();
    let previous = if mode == Mode::Explicit {
        target.operation.clone()
    } else {
        None
    };
    if mode == Mode::Explicit {
        let current = targets::get(app, user, &target.id).await?;
        if !current.same_manual_admission(&target) {
            return Err(STALE);
        }
        current.binding.check(&app.cfg, &user.id)?;
        target = current;
    } else {
        authorize(app, user, &target, mode).await?;
    }
    if app.hub.raw(&target.id)?.is_some_and(|l| l.usable()) {
        return Err(STALE);
    }
    let slot = app
        .hub
        .admission
        .reserve(&target, &proof, stopped.clone())?;
    if matches!(mode, Mode::Retry | Mode::Login) {
        slot.mark_automatic()?;
    }
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    if mode == Mode::Enroll {
        target.check_enrollment(&mut tx, user).await?;
    } else {
        let current = targets::lookup(&mut tx, user, &target.id).await?;
        if current != target {
            if mode != Mode::Explicit || !current.same_manual_admission(&target) {
                return Err(STALE);
            }
            target = current;
        }
        if matches!(mode, Mode::Login | Mode::Retry) {
            // A fresh login must still prove the exact last successful operation.
            // An extended round instead tracks its latest admitted retry, which
            // may have been interrupted before verification.
            let verified = if target.recovery.policy == "legacy" {
                Some(target.recovery.operation.as_deref().ok_or(STALE)?)
            } else {
                None
            };
            if !permits_automatic_connection(&mut tx, &target.id, verified).await? {
                return Err(STALE);
            }
        }
        if mode == Mode::Login
            && !target.verified_credentials()
            && !newer_device(
                &mut tx,
                &user.id,
                &user.device,
                &target.id,
                target.operation.as_deref(),
            )
            .await?
        {
            return Err(STALE);
        }
        proof.check_candidate(&mut tx, &target).await?;
        let admitted = now();
        record(
            &mut tx,
            &target.id,
            &proof.op,
            mode == Mode::Retry,
            admitted,
        )
        .await?;
        if mode == Mode::Retry && target.recovery.policy == "enabled" {
            super::durable::consume(&mut tx, &target, &proof.op, admitted).await?;
        }
        target = targets::lookup(&mut tx, user, &target.id).await?;
        if target.operation.as_ref() != Some(&proof.op) {
            return Err(STALE);
        }
    }
    if matches!(mode, Mode::Enroll | Mode::Explicit) {
        sqlx::query(
            "INSERT INTO audit(user_id,device_id,action,object_id,outcome,operation_id,created_at)
                    VALUES(?,?,'ssh.connect',?,'attempt',?,?)",
        )
        .bind(&user.id)
        .bind(&user.device)
        .bind(&target.id)
        .bind(&proof.op)
        .bind(now())
        .execute(&mut *tx)
        .await?;
    }
    if stopped.is_cancelled() || app.draining.is_cancelled() {
        return Err(STALE);
    }
    tx.commit().await?;
    // The caller still owns submissions. Rejections (including audit or
    // budget failures) must leave the previous owner's retry untouched.
    if let Some(previous) = previous {
        app.hub
            .admission
            .supersede(&target.id, &previous, (&user.id, &user.workspace))?;
    }
    app.hub
        .errors
        .lock()
        .map_err(|_| web::INTERNAL)?
        .remove(&target.id);
    super::wake(&app.hub.changes);
    Ok(Pending {
        target,
        proof,
        mode,
        round,
        slot: std::sync::Arc::new(slot),
        stopped,
    })
}

pub(super) async fn verified(
    db: &mut SqliteConnection,
    t: &Target,
    operation: &str,
    mode: Mode,
) -> Api<()> {
    if mode == Mode::Enroll {
        return t.attempt(db, operation, None).await;
    }
    let changed = sqlx::query(
        "UPDATE connection_attempts SET verified_at=? WHERE target_id=? AND operation_id=?
         AND verified_at IS NULL AND error_code IS NULL",
    )
    .bind(now())
    .bind(&t.id)
    .bind(operation)
    .execute(db)
    .await?;
    if changed.rows_affected() != 1 {
        return Err(STALE);
    }
    Ok(())
}

pub(super) fn error_code(error: Fault) -> &'static str {
    match error {
        auth::SESSION_CHANGED
        | web::AUTH
        | web::MISSING
        | web::DENIED
        | super::ssh::CHANGED
        | STALE => "authorization_changed",
        rpc::ACCOUNT | super::initial::CHANGING => "codex_account_changed",
        rpc::LOST => "codex_connection_lost",
        other if other.1.starts_with("ssh_") || other.1.starts_with("codex_") => other.1,
        _ => "codex_verification",
    }
}

/// Record a failure once on its own operation. Only the latest operation can
/// end durable recovery. Don't clear a paused policy on loss of a Web grant.
pub(super) async fn failed(
    app: &App,
    target: &Target,
    device: Option<&str>,
    error: Fault,
    continuing: bool,
) -> Api<()> {
    let Some(operation) = target.operation.as_deref() else {
        return Ok(());
    };
    if target.manually_offline() {
        return Ok(());
    }
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    let code = error_code(error);
    let update = sqlx::query(
        "UPDATE connection_attempts SET error_code=? WHERE target_id=? AND operation_id=?
         AND error_code IS NULL",
    )
    .bind(code)
    .bind(&target.id)
    .bind(operation)
    .execute(&mut *tx)
    .await?;
    if update.rows_affected() == 0 {
        return Ok(());
    }
    // A lost Web session can pause a grant. Object revocation, changed
    // credentials and a rejected host binding must retire it instead.
    if !continuing && !matches!(error, web::AUTH | auth::SESSION_CHANGED) {
        // A failed dial can be retried by a later login using the previous
        // legacy proof. A changed identity or binding retires that proof,
        // even if a later failed manual attempt replaces the visible error.
        // Switching a live link back to legacy clears its prior generation.
        // Only a non-legacy round still needs the generation fence.
        let retired = matches!(
            code,
            "authorization_changed" | "ssh_host_identity" | "codex_account_changed"
        );
        sqlx::query(
            "UPDATE target_recovery SET operation_id=NULL, next_at=NULL
             WHERE workspace_id=? AND user_id=? AND target_id=?
             AND ((policy='legacy' AND ?) OR (policy!='legacy' AND generation IS ?))
             AND ?=(
                SELECT operation_id FROM connection_attempts WHERE target_id=?
                ORDER BY created_at DESC,rowid DESC LIMIT 1)",
        )
        .bind(&target.workspace)
        .bind(&target.owner)
        .bind(&target.id)
        .bind(retired)
        .bind(&target.recovery.generation)
        .bind(operation)
        .bind(&target.id)
        .execute(&mut *tx)
        .await?;
    }
    sqlx::query(
        "INSERT INTO audit(user_id,device_id,action,object_id,outcome,operation_id,created_at)
         VALUES(?,?,'target.connect',?,?,?,?)",
    )
    .bind(&target.owner)
    .bind(device)
    .bind(&target.id)
    .bind(code)
    .bind(operation)
    .bind(now())
    .execute(&mut *tx)
    .await?;
    tx.commit().await?;
    super::wake(&app.hub.changes);
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use sqlx::Connection;

    async fn attempts_db() -> SqliteConnection {
        let mut db = SqliteConnection::connect("sqlite::memory:").await.unwrap();
        sqlx::query("CREATE TABLE connection_attempts(target_id TEXT,operation_id TEXT,created_at REAL,verified_at REAL,error_code TEXT,PRIMARY KEY(target_id,operation_id))")
            .execute(&mut db).await.unwrap();
        db
    }

    #[tokio::test]
    async fn only_a_fresh_device_can_follow_its_predecessors_failure() -> Api<()> {
        let mut db = attempts_db().await;
        sqlx::query("CREATE TABLE devices(id TEXT,user_id TEXT,created_at REAL,revoked_at REAL)")
            .execute(&mut db)
            .await?;
        sqlx::query("INSERT INTO devices VALUES ('a','owner',2,NULL),('b','owner',3,NULL),('c','owner',4,5)")
            .execute(&mut db).await?;
        sqlx::query(
            "INSERT INTO connection_attempts VALUES ('t','op',2,NULL,'ssh_authentication')",
        )
        .execute(&mut db)
        .await?;
        for (owner, device, expected) in [
            ("owner", "a", false),
            ("owner", "b", true),
            ("other", "b", false),
            ("owner", "c", false),
        ] {
            assert_eq!(
                newer_device(&mut db, owner, device, "t", Some("op")).await?,
                expected
            );
        }
        Ok(())
    }

    #[tokio::test]
    async fn only_a_newer_verified_attempt_can_clear_a_manual_stop() -> Api<()> {
        let mut db = attempts_db().await;
        assert!(!permits_automatic_connection(&mut db, "a", None).await?);
        sqlx::query(
            "INSERT INTO connection_attempts VALUES
             ('a','prior',9,10,NULL),('a','slow',11,NULL,NULL),
             ('a','stop',12,NULL,'manual_disconnect'),('b','other',13,14,NULL)",
        )
        .execute(&mut db)
        .await?;
        sqlx::query("UPDATE connection_attempts SET verified_at=15 WHERE operation_id='slow'")
            .execute(&mut db)
            .await?;
        assert!(!permits_automatic_connection(&mut db, "a", None).await?);
        assert!(!permits_automatic_connection(&mut db, "a", Some("slow")).await?);
        assert!(permits_automatic_connection(&mut db, "b", None).await?);
        assert!(permits_automatic_connection(&mut db, "b", Some("other")).await?);
        // Past the replay window the outstanding intent must survive pruning.
        record(&mut db, "a", "wrong", false, 90_000.).await?;
        sqlx::query("UPDATE connection_attempts SET error_code='ssh_authentication' WHERE operation_id='wrong'")
            .execute(&mut db).await?;
        assert!(!permits_automatic_connection(&mut db, "a", None).await?);
        record(&mut db, "a", "explicit", false, 90_001.).await?;
        assert!(!permits_automatic_connection(&mut db, "a", None).await?);
        sqlx::query(
            "UPDATE connection_attempts SET verified_at=90002 WHERE operation_id='explicit'",
        )
        .execute(&mut db)
        .await?;
        assert!(permits_automatic_connection(&mut db, "a", None).await?);
        assert!(permits_automatic_connection(&mut db, "a", Some("explicit")).await?);
        assert!(!permits_automatic_connection(&mut db, "a", Some("slow")).await?);
        assert!(!permits_automatic_connection(&mut db, "a", Some("other")).await?);
        Ok(())
    }

    #[tokio::test]
    async fn a_later_refusal_cannot_hide_a_retired_verification() -> Api<()> {
        let mut db = attempts_db().await;
        sqlx::query(
            "INSERT INTO connection_attempts VALUES
             ('t','old',1,2,NULL),('t','current',3,4,NULL),
             ('t','failed',5,NULL,'ssh_authentication')",
        )
        .execute(&mut db)
        .await?;
        assert!(!permits_automatic_connection(&mut db, "t", Some("old")).await?);
        assert!(!permits_automatic_connection(&mut db, "t", Some("failed")).await?);
        assert!(permits_automatic_connection(&mut db, "t", Some("current")).await?);
        for code in ["codex_account_changed", "ssh_host_identity"] {
            sqlx::query("UPDATE connection_attempts SET error_code=? WHERE operation_id='current'")
                .bind(code)
                .execute(&mut db)
                .await?;
            assert!(!permits_automatic_connection(&mut db, "t", Some("current")).await?);
        }
        Ok(())
    }

    #[tokio::test]
    async fn isolated_windows_count_pending_and_release_at_exact_boundary() {
        let mut db = attempts_db().await;
        for i in 0..5 {
            record(&mut db, "a", &format!("recovery-{i}"), true, 10.)
                .await
                .unwrap();
        }
        assert_eq!(
            record(&mut db, "a", "recovery-denied", true, 11.).await,
            Err(vault::verification_limit("此 SSH 连接的", 299))
        );
        for i in 0..4 {
            record(&mut db, "a", &i.to_string(), false, 20. + i as f64)
                .await
                .unwrap();
        }
        assert_eq!(
            record(&mut db, "a", "denied", false, 319.9).await,
            Err(vault::verification_limit("此 SSH 连接的", 1))
        );
        record(&mut db, "b", "other", false, 30.).await.unwrap();
        record(&mut db, "a", "recovery-ok", true, 310.)
            .await
            .unwrap();
        record(&mut db, "a", "ordinary-ok", false, 320.)
            .await
            .unwrap();
        let total: i64 = sqlx::query_scalar("SELECT COUNT(*) FROM connection_attempts")
            .fetch_one(&mut db)
            .await
            .unwrap();
        assert_eq!(total, 12);
    }
}
