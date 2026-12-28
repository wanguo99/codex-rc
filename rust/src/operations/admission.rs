//! Journal ownership and target-local admission. The lookup, budget checks
//! and durable claim for a new ID must run in the same write transaction.
use super::*;
use std::{collections::HashSet, sync::Mutex};

pub(super) const CAPACITY: i64 = 10_000;
const SUBMITTING: i64 = 4;

#[derive(Default)]
pub(crate) struct Journal {
    pub(super) delete_blocks: management::Blocks,
    pub(super) active: Mutex<HashSet<String>>,
    pub(super) recovery: recovery::Recovery,
    pub(super) lanes: messages::Lanes,
}

pub(super) struct Lease<'a> {
    journal: &'a Journal,
    pub id: String,
}

impl Drop for Lease<'_> {
    fn drop(&mut self) {
        if let Ok(mut active) = self.journal.active.lock() {
            active.remove(&self.id);
        }
    }
}

impl Journal {
    pub(super) fn enter(&self) -> Api<Lease<'_>> {
        let id = crate::store::id();
        if !self.active.lock().map_err(|_| INTERNAL)?.insert(id.clone()) {
            return Err(INTERNAL);
        }
        Ok(Lease { journal: self, id })
    }

    pub(super) fn active(&self, id: &str) -> Api<bool> {
        Ok(self.active.lock().map_err(|_| INTERNAL)?.contains(id))
    }

    // A failed conditional finish may mean another executor already owns
    // the operation. Only independent recovery of an abandoned *current*
    // lease may change it. Never copy the old outcome to the new lease.
    pub(super) async fn reconcile_one(
        &self,
        db: &mut SqliteConnection,
        target: &str,
        op: &str,
    ) -> Api<()> {
        let abandoned: Option<(Option<String>, Option<String>)> = sqlx::query_as(
            "SELECT executor_id,origin_epoch FROM central_operations
             WHERE target_id=? AND operation_id=? AND state='submitting'",
        )
        .bind(target)
        .bind(op)
        .fetch_optional(&mut *db)
        .await?;
        let Some((executor, epoch)) = abandoned else {
            return Ok(());
        };
        if let Some(id) = &executor
            && self.active(id)?
        {
            return Ok(());
        }
        sqlx::query(
            "UPDATE central_operations SET state='unknown',updated_at=?
                     WHERE target_id=? AND operation_id=? AND state='submitting'
                     AND executor_id IS ? AND origin_epoch IS ?",
        )
        .bind(now())
        .bind(target)
        .bind(op)
        .bind(executor)
        .bind(epoch)
        .execute(db)
        .await?;
        Ok(())
    }
}

pub(super) async fn check(
    db: &mut SqliteConnection,
    target: &str,
    thread: &str,
    action: &str,
    owner: (&str, &str, &str),
) -> Api<()> {
    let unresolved: bool = sqlx::query_scalar(
        "SELECT EXISTS(SELECT 1 FROM central_operations
         WHERE target_id=? AND thread_id=? AND (thread_id!='' OR action=?)
         AND (state IN ('submitting','awaiting_confirmation')
           OR (state='unknown' AND reviewed_at IS NULL
             AND (action NOT IN ('plan_tool','plan_release')
               OR (workspace_id=? AND user_id=? AND account_scope=?)))))",
    )
    .bind(target)
    .bind(thread)
    .bind(action)
    .bind(owner.0)
    .bind(owner.1)
    .bind(owner.2)
    .fetch_one(&mut *db)
    .await?;
    if unresolved {
        return Err(Fault(
            StatusCode::CONFLICT,
            "WRITE_REJECTED",
            if action == "plan_tool" {
                "此环境有待核对的计划工具设置，请先查看操作记录。"
            } else {
                "此会话有待核对的操作，请先查看操作记录。"
            },
        ));
    }
    // The final unsubscribe check and a target-wide config write cannot
    // overtake one another. Only an unknown *config* result reviewable by
    // this owner can keep blocking the opposite action after submission.
    let opposite = match action {
        "plan_tool" => Some("plan_release"),
        "plan_release" => Some("plan_tool"),
        _ => None,
    };
    if let Some(other) = opposite
        && sqlx::query_scalar::<_, bool>(
            "SELECT EXISTS(SELECT 1 FROM central_operations
             WHERE target_id=? AND action=? AND
                (state='submitting' OR (action='plan_tool' AND state='unknown'
                 AND reviewed_at IS NULL AND workspace_id=? AND user_id=? AND account_scope=?)))",
        )
        .bind(target)
        .bind(other)
        .bind(owner.0)
        .bind(owner.1)
        .bind(owner.2)
        .fetch_one(&mut *db)
        .await?
    {
        return Err(Fault(
            StatusCode::CONFLICT,
            "WRITE_REJECTED",
            "请先核对计划工具操作记录。",
        ));
    }
    let count: i64 = sqlx::query_scalar(
        "SELECT count(*) FROM central_operations WHERE target_id=? AND state='submitting'",
    )
    .bind(target)
    .fetch_one(&mut *db)
    .await?;
    if count >= SUBMITTING {
        return Err(Fault(
            StatusCode::TOO_MANY_REQUESTS,
            "WRITE_BUSY",
            "此环境正在处理其他操作，请稍候。",
        ));
    }
    // Pending, skipped and rejected members still reserve IDs. An admitted
    // member is counted once via its central_operations row. No wall clock
    // or pruning policy can make an old ID available again.
    capacity(db, target, 1).await
}

pub(super) async fn capacity(db: &mut SqliteConnection, target: &str, count: i64) -> Api<()> {
    let used: i64 = sqlx::query_scalar(
        "SELECT (SELECT count(*) FROM central_operations WHERE target_id=?1)
             + (SELECT count(*) FROM central_batch_members WHERE target_id=?1 AND decision!='admitted')",
    ).bind(target).fetch_one(db).await?;
    if used + count > CAPACITY {
        return Err(Fault(
            StatusCode::SERVICE_UNAVAILABLE,
            "WRITE_CAPACITY",
            "操作记录容量已满，请联系维护人员核对。",
        ));
    }
    Ok(())
}

impl Intent {
    pub(super) async fn claim(
        &self,
        db: &mut SqliteConnection,
        app: &App,
        user: &User,
        scope: &Scope,
        executor: &str,
    ) -> Api<bool> {
        scope.authorize(db, app, user).await?;
        if let Some(reservation) = &self.reservation {
            reservation.admit(db, user, scope, self).await?;
        } else if self.existing(db, app, user, scope).await? {
            return Ok(true);
        }
        app.journal.ensure_healthy()?;
        // Only an older, already recorded Rust receipt may refer to an
        // opaque interaction key. New requests use the v2 UUID shape.
        if let Write::Answer(key, _) = &self.write
            && uuid::Uuid::parse_str(key).is_err()
        {
            return Err(crate::web::INVALID_BODY);
        }
        let l = scope.live()?;
        let t = &scope.target;
        if self.epoch != l.epoch {
            return Err(Fault(
                STALE.0,
                STALE.1,
                "环境连接已变化，请刷新后重新操作。",
            ));
        }
        // Do not create a receipt for an operation that has no Rust adapter.
        if let Write::Answer(_, form) = &self.write
            && form.dismiss
        {
            return Err(crate::stubs::UNAVAILABLE);
        }
        check(
            db,
            &t.id,
            &self.thread,
            self.action,
            (&user.workspace, &user.id, &l.operation_scope),
        )
        .await?;
        let time = now();
        sqlx::query(
            "INSERT INTO central_operations
            (target_id,workspace_id,user_id,operation_id,thread_id,action,fingerprint,state,
             created_at,updated_at,account_scope,actor_device,origin_epoch,executor_id)
            VALUES(?,?,?,?,?,?,?,'submitting',?,?,?,?,?,?)",
        )
        .bind(&t.id)
        .bind(&user.workspace)
        .bind(&user.id)
        .bind(&self.op)
        .bind(&self.thread)
        .bind(self.action)
        .bind(&self.fingerprint)
        .bind(time)
        .bind(time)
        .bind(&l.operation_scope)
        .bind(&user.device)
        .bind(&l.epoch)
        .bind(executor)
        .execute(db)
        .await?;
        Ok(false)
    }
}

#[cfg(test)]
mod plan;

#[cfg(test)]
mod tests {
    use super::*;
    use sqlx::Connection;

    #[tokio::test]
    async fn a_retired_executor_cannot_settle_another_live_lease_or_terminal_row() {
        let mut db = SqliteConnection::connect("sqlite::memory:").await.unwrap();
        sqlx::query("CREATE TABLE central_operations(target_id,operation_id,executor_id,origin_epoch,state,updated_at)")
            .execute(&mut db).await.unwrap();
        let journal = Journal::default();
        let old = journal.enter().unwrap();
        let current = journal.enter().unwrap();
        sqlx::query(
            "INSERT INTO central_operations VALUES('t','op',?,'epoch','submitting',1),
                    ('t','done',?,'epoch','confirmed',1)",
        )
        .bind(&current.id)
        .bind(&old.id)
        .execute(&mut db)
        .await
        .unwrap();
        drop(old);
        for id in ["op", "done"] {
            journal.reconcile_one(&mut db, "t", id).await.unwrap();
        }
        let states = "SELECT state FROM central_operations ORDER BY operation_id";
        assert_eq!(
            sqlx::query_scalar::<_, String>(states)
                .fetch_all(&mut db)
                .await
                .unwrap(),
            ["confirmed", "submitting"]
        );
        drop(current);
        journal.reconcile_one(&mut db, "t", "op").await.unwrap();
        assert_eq!(
            sqlx::query_scalar::<_, String>(states)
                .fetch_all(&mut db)
                .await
                .unwrap(),
            ["confirmed", "unknown"]
        );
    }
}
