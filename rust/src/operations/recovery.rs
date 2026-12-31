//! The service owns a single registry of live submissions. Recovery has no
//! RPC client. It can only apply a matching resolution or mark a result unknown.
use super::*;
use crate::interaction::Submission;
use sqlx::SqlitePool;
use std::{collections::BTreeMap, sync::Mutex, time::Duration};
use tokio::sync::Notify;

#[cfg(test)]
mod tests;

const CHECK_LIMIT: usize = 64;
const CONFIRMATION_SECONDS: f64 = 60.0;
const INTERVAL: Duration = Duration::from_secs(10);
const STORAGE: Fault = Fault(
    StatusCode::SERVICE_UNAVAILABLE,
    "HTTP_503",
    "Codex RC 数据服务暂不可用。",
);

type Key = (String, String);

#[derive(Clone, PartialEq)]
struct Claim {
    thread: String,
    executor: String,
    epoch: String,
    outcome: Option<&'static str>,
}

#[derive(Default)]
struct State {
    claims: BTreeMap<Key, Claim>,
    // A new failure, even on the same target, invalidates an earlier probe.
    blocked: BTreeMap<String, Arc<()>>,
}

#[derive(Default)]
pub(super) struct Recovery {
    state: Mutex<State>,
    wake: Notify,
}

struct Transition {
    key: Key,
    change: Change,
}

enum Change {
    Evidence(Claim),
    Abandoned {
        executor: Option<String>,
        epoch: Option<String>,
        previous: String,
        updated: f64,
    },
    Batch {
        executor: String,
        epoch: String,
    },
}

impl Dispatch {
    // Mark at the last synchronous boundary, while the RPC writer has the
    // transport. No other dispatch can pass a known journal failure here.
    pub(super) fn mark(&self, interaction: bool) -> Api<()> {
        let mut state = self
            .app
            .journal
            .recovery
            .state
            .lock()
            .map_err(|_| INTERNAL)?;
        // Includes the first-login fence, even if the announcement arrived
        // after the asynchronous identity preflight.
        self.current()?;
        if !state.blocked.is_empty() {
            return Err(STORAGE);
        }
        self.sent
            .compare_exchange(false, true, Ordering::AcqRel, Ordering::Acquire)
            .map_err(|_| STALE)?;
        if interaction {
            state.claims.insert(
                (self.l.target.id.clone(), self.op.clone()),
                Claim {
                    thread: self.thread.clone(),
                    executor: self.executor.clone(),
                    epoch: self.l.epoch.clone(),
                    outcome: None,
                },
            );
        }
        Ok(())
    }
}

impl Journal {
    pub(crate) fn resolved(&self, target: &str, thread: &str, op: Submission) {
        let Ok(mut state) = self.recovery.state.lock() else {
            return;
        };
        let key = (target.to_owned(), op.operation);
        if let Some(claim) = state.claims.get_mut(&key)
            && claim.outcome.is_none()
            && claim.executor == op.executor
            && claim.epoch == op.epoch
            && claim.thread == thread
        {
            claim.outcome = Some("confirmed");
            self.recovery.wake.notify_one();
        }
    }

    pub(crate) fn disconnected(&self, target: &str, epoch: &str) {
        let Ok(mut state) = self.recovery.state.lock() else {
            return;
        };
        let mut changed = false;
        for ((id, _), claim) in &mut state.claims {
            if id == target && claim.epoch == epoch && claim.outcome.is_none() {
                claim.outcome = Some("unknown");
                changed = true;
            }
        }
        if changed {
            self.recovery.wake.notify_one();
        }
    }

    pub(super) fn failed(&self, target: &str, executor: Option<&str>) {
        if let Ok(mut state) = self.recovery.state.lock() {
            state.blocked.insert(target.to_owned(), Arc::new(()));
            // The failed executor has no further native work. Retire it
            // together with the barrier, before another probe can run.
            if let Some(executor) = executor
                && let Ok(mut active) = self.active.lock()
            {
                active.remove(executor);
            }
        }
    }

    pub(super) fn ensure_healthy(&self) -> Api<()> {
        if self
            .recovery
            .state
            .lock()
            .map_err(|_| INTERNAL)?
            .blocked
            .is_empty()
        {
            Ok(())
        } else {
            Err(STORAGE)
        }
    }

    pub(super) async fn verify_storage(self: &Arc<Self>, app: &App) -> Api<()> {
        let first = self
            .recovery
            .state
            .lock()
            .map_err(|_| INTERNAL)?
            .blocked
            .keys()
            .next()
            .cloned();
        if let Some(target) = first {
            self.reconcile(app, Some(&target)).await?;
        }
        self.ensure_healthy()
    }

    async fn candidates(
        &self,
        pool: &SqlitePool,
        target: Option<&str>,
        time: f64,
    ) -> Api<Vec<Transition>> {
        let mut rows: Vec<_> = self
            .recovery
            .state
            .lock()
            .map_err(|_| INTERNAL)?
            .claims
            .iter()
            .filter(|((id, _), c)| target.is_none_or(|t| id == t) && c.outcome.is_some())
            .take(CHECK_LIMIT)
            .map(|(key, claim)| Transition {
                key: key.clone(),
                change: Change::Evidence(claim.clone()),
            })
            .collect();
        if rows.len() == CHECK_LIMIT {
            return Ok(rows);
        }
        // Active executors have at most one submitting operation each. Do
        // not let an active prefix starve an orphan farther down the table.
        // Only interaction responses can await confirmation. Turning an
        // invalid batch state into "unknown" would conceal a damaged receipt.
        let limit = (CHECK_LIMIT + self.active.lock().map_err(|_| INTERNAL)?.len()) as i64;
        let mut query = sqlx::QueryBuilder::<sqlx::Sqlite>::new(
            "SELECT target_id,operation_id,executor_id,origin_epoch,state,updated_at
             FROM central_operations WHERE (state='submitting' OR
             (state='awaiting_confirmation' AND action='interaction' AND updated_at<=",
        );
        query.push_bind(time - CONFIRMATION_SECONDS).push(
            ")) AND typeof(target_id)='text' AND typeof(operation_id)='text'
            AND typeof(executor_id) IN ('text','null') AND typeof(origin_epoch) IN ('text','null')
            AND typeof(updated_at) IN ('real','integer')",
        );
        if let Some(target) = target {
            query.push(" AND target_id=").push_bind(target);
        }
        query.push(" LIMIT ").push_bind(limit);
        for row in query.build().fetch_all(pool).await? {
            let (Ok(target), Ok(operation), Ok(executor), Ok(epoch), Ok(previous), Ok(updated)) = (
                row.try_get("target_id"),
                row.try_get("operation_id"),
                row.try_get::<Option<String>, _>("executor_id"),
                row.try_get("origin_epoch"),
                row.try_get("state"),
                row.try_get::<f64, _>("updated_at"),
            ) else {
                continue;
            };
            let key = (target, operation);
            if !updated.is_finite()
                || executor
                    .as_deref()
                    .map(|id| self.active(id))
                    .transpose()?
                    .unwrap_or(false)
                || rows.iter().any(|r| r.key == key)
            {
                continue;
            }
            rows.push(Transition {
                key,
                change: Change::Abandoned {
                    executor,
                    epoch,
                    previous,
                    updated,
                },
            });
            if rows.len() == CHECK_LIMIT {
                return Ok(rows);
            }
        }
        // Never retire a pending batch on undecodable executor evidence.
        // Exclude malformed storage classes before LIMIT so other batches
        // can still settle. The scoped batch reader rejects the damaged row.
        let mut query = sqlx::QueryBuilder::<sqlx::Sqlite>::new(
            "SELECT target_id,batch_id,b.executor_id,b.origin_epoch FROM central_batch_members m
             JOIN central_batches b USING(target_id,batch_id) WHERE m.decision='pending'
             AND typeof(b.target_id)='text' AND typeof(b.batch_id)='text'
             AND typeof(b.executor_id)='text' AND typeof(b.origin_epoch)='text'",
        );
        if let Some(target) = target {
            query.push(" AND m.target_id=").push_bind(target);
        }
        query
            .push(" GROUP BY target_id,batch_id LIMIT ")
            .push_bind(limit);
        for row in query.build().fetch_all(pool).await? {
            let (Ok(target), Ok(batch), Ok(executor), Ok(epoch)) = (
                row.try_get("target_id"),
                row.try_get("batch_id"),
                row.try_get::<String, _>("executor_id"),
                row.try_get("origin_epoch"),
            ) else {
                // SQLite TEXT can still contain invalid UTF-8.
                continue;
            };
            if self.active(&executor)? {
                continue;
            }
            rows.push(Transition {
                key: (target, batch),
                change: Change::Batch { executor, epoch },
            });
            if rows.len() == CHECK_LIMIT {
                break;
            }
        }
        Ok(rows)
    }

    async fn settle(db: &mut SqliteConnection, rows: &[Transition]) -> Api<()> {
        let time = now();
        for row in rows {
            let (target, op) = &row.key;
            match &row.change {
                Change::Evidence(claim) => {
                    let outcome = claim.outcome.ok_or(INTERNAL)?;
                    sqlx::query(
                        "UPDATE central_operations SET state=?1,updated_at=?2
                         WHERE target_id=?3 AND operation_id=?4 AND thread_id=?5
                         AND executor_id=?6 AND origin_epoch=?7 AND action='interaction'
                         AND (state IN ('submitting','awaiting_confirmation')
                              OR (state='unknown' AND ?1='confirmed'))",
                    )
                    .bind(outcome)
                    .bind(time)
                    .bind(target)
                    .bind(op)
                    .bind(&claim.thread)
                    .bind(&claim.executor)
                    .bind(&claim.epoch)
                    .execute(&mut *db)
                    .await?;
                }
                Change::Abandoned {
                    executor,
                    epoch,
                    previous,
                    updated,
                } => {
                    sqlx::query(
                        "UPDATE central_operations SET state='unknown',updated_at=?
                         WHERE target_id=? AND operation_id=? AND executor_id IS ?
                           AND origin_epoch IS ? AND state=? AND updated_at=?
                           AND (state='submitting' OR action='interaction')",
                    )
                    .bind(time)
                    .bind(target)
                    .bind(op)
                    .bind(executor)
                    .bind(epoch)
                    .bind(previous)
                    .bind(updated)
                    .execute(&mut *db)
                    .await?;
                }
                Change::Batch { executor, epoch } => {
                    sqlx::query(
                        "UPDATE central_batch_members SET decision='skipped',updated_at=?1
                         WHERE target_id=?2 AND batch_id=?3 AND decision='pending'
                           AND EXISTS(SELECT 1 FROM central_batches WHERE target_id=?2
                           AND batch_id=?3 AND executor_id=?4 AND origin_epoch=?5)",
                    )
                    .bind(time)
                    .bind(target)
                    .bind(op)
                    .bind(executor)
                    .bind(epoch)
                    .execute(&mut *db)
                    .await?;
                }
            }
        }
        Ok(())
    }

    pub(super) async fn reconcile(self: &Arc<Self>, app: &App, target: Option<&str>) -> Api<usize> {
        self.recover(&app.store.db, &app.writer, target, now())
            .await
            .inspect(|count| {
                if *count != 0 {
                    crate::connections::wake(&app.hub.changes)
                }
            })
    }

    async fn recover(
        self: &Arc<Self>,
        pool: &SqlitePool,
        writer: &Writer,
        target: Option<&str>,
        time: f64,
    ) -> Api<usize> {
        let generation = {
            let state = self.recovery.state.lock().map_err(|_| INTERNAL)?;
            target.and_then(|t| state.blocked.get(t).cloned())
        };
        let rows = Arc::new(self.candidates(pool, target, time).await?);
        if !rows.is_empty() {
            let registry = self.clone();
            let selected = rows.clone();
            let attempted = rows.clone();
            writer
                .guarded(
                    move |db| Box::pin(async move { Self::settle(db, &selected).await }),
                    move || {
                        for row in attempted.iter() {
                            registry.failed(&row.key.0, None);
                        }
                    },
                )
                .await?;
            let mut state = self.recovery.state.lock().map_err(|_| INTERNAL)?;
            for row in rows.iter() {
                if let Change::Evidence(claim) = &row.change
                    && state.claims.get(&row.key) == Some(claim)
                {
                    state.claims.remove(&row.key);
                }
            }
        }
        if rows.len() == CHECK_LIMIT {
            self.recovery.wake.notify_one();
        } else if let (Some(target), Some(generation)) = (target, generation)
            && (rows.is_empty() || self.candidates(pool, Some(target), time).await?.is_empty())
        {
            let mut state = self.recovery.state.lock().map_err(|_| INTERNAL)?;
            if state
                .blocked
                .get(target)
                .is_some_and(|v| Arc::ptr_eq(v, &generation))
            {
                state.blocked.remove(target);
            }
        }
        Ok(rows.len())
    }

    pub(crate) fn start(app: &App) {
        let running = app.clone();
        app.tasks.settlements.spawn(async move {
            loop {
                tokio::select! {
                    biased;
                    _=running.stop.cancelled()=>break,
                    _=running.journal.recovery.wake.notified()=>(),
                    _=tokio::time::sleep(INTERVAL)=>(),
                }
                // Keep evidence and the admission barrier if the store is
                // unavailable. The timer and scoped receipt reads retry it.
                let _ = running.journal.reconcile(&running, None).await;
            }
        });
    }

    pub(crate) async fn drain(self: &Arc<Self>, app: &App) -> Api<()> {
        while self.reconcile(app, None).await? == CHECK_LIMIT {}
        Ok(())
    }
}
