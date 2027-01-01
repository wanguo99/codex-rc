//! Owner-only diagnostics. Never acquire a journal executor or reconcile a
//! receipt. Probe only already-online targets with outstanding local records.
use super::admission::CAPACITY;
use super::*;
use crate::connections::live;
use crate::reads;
use futures_util::future::join_all;
use std::{
    collections::{HashMap, HashSet},
    time::Duration,
};

const ACCOUNT_TIMEOUT: Duration = Duration::from_millis(500);

async fn identify(app: &App, user: &User, target: &str) -> Option<Arc<Live>> {
    let _permit = app.reads.try_native(&user.id, target).await?;
    tokio::time::timeout(ACCOUNT_TIMEOUT, async {
        let entry = live(app, user, target, None).await.ok()?;
        entry.identity().await.ok()?;
        entry.recheck(app, user).await.ok()?;
        Some(entry)
    })
    .await
    .ok()?
}

struct Operations {
    used: i64,
    pending: i64,
    submitting: i64,
    awaiting: i64,
    unknown: i64,
    oldest: Option<f64>,
}

impl Operations {
    async fn read(
        db: &mut SqliteConnection,
        user: &User,
        target: &str,
        account: Option<&str>,
    ) -> Api<Self> {
        // Reservations become part of central_operations on admission.
        // Capacity includes all principals, even when no account was verified.
        let row = sqlx::query(
            "SELECT
                (SELECT count(*) FROM central_operations WHERE target_id=?1)
                + (SELECT count(*) FROM central_batch_members WHERE target_id=?1 AND decision!='admitted') AS used,
                count(*) AS pending,
                count(*) FILTER (WHERE account_scope=?4 AND state='submitting') AS submitting,
                count(*) FILTER (WHERE account_scope=?4 AND state='awaiting_confirmation') AS awaiting,
                count(*) FILTER (WHERE account_scope=?4 AND state='unknown') AS unknown,
                min(created_at) FILTER (WHERE account_scope=?4) AS oldest
             FROM central_operations WHERE target_id=?1 AND workspace_id=?2 AND user_id=?3
             AND state IN ('submitting','awaiting_confirmation','unknown') AND reviewed_at IS NULL",
        )
        .bind(target)
        .bind(&user.workspace)
        .bind(&user.id)
        .bind(account)
        .fetch_one(db)
        .await?;
        Ok(Self {
            used: row.try_get("used")?,
            pending: row.try_get("pending")?,
            submitting: row.try_get("submitting")?,
            awaiting: row.try_get("awaiting")?,
            unknown: row.try_get("unknown")?,
            oldest: row.try_get("oldest")?,
        })
    }

    fn view(&self, verified: bool) -> Value {
        let visible = verified || self.pending == 0;
        json!({
            "used": self.used,
            "limit": CAPACITY,
            "remaining": (CAPACITY - self.used).max(0),
            "submitting": visible.then_some(self.submitting),
            "awaitingConfirmation": visible.then_some(self.awaiting),
            "unknown": visible.then_some(self.unknown),
            "oldestUnresolvedSeconds": self.oldest.filter(|_| verified).map(|t| (now() - t).max(0.0)),
        })
    }
}

pub(super) async fn snapshot(State(app): State<App>, user: User) -> Api {
    let unresolved: HashSet<String> = sqlx::query_scalar(
        "SELECT DISTINCT target_id FROM central_operations WHERE workspace_id=? AND user_id=?
         AND state IN ('submitting','awaiting_confirmation','unknown') AND reviewed_at IS NULL",
    )
    .bind(&user.workspace)
    .bind(&user.id)
    .fetch_all(&app.store.db)
    .await?
    .into_iter()
    .collect();

    let mut verified = HashMap::new();
    if !unresolved.is_empty() {
        let visible = targets::visible(&app, &user, None).await?;
        let mut probes = Vec::new();
        for item in &visible {
            if unresolved.contains(&item.id) && app.hub.online(&user, item)? {
                probes.push(identify(&app, &user, &item.id));
            }
        }
        for entry in join_all(probes).await.into_iter().flatten() {
            verified.insert(entry.target.id.clone(), entry);
        }
    }

    // No SQL transaction across a native read. Recheck all current grants
    // and the initiating device together before exposing any aggregates.
    let visible = targets::visible(&app, &user, None).await?;
    let mut tx = app.store.db.begin().await?;
    user.validate(&mut tx, false).await?;
    let mut rows = Vec::new();
    for item in visible.into_iter().filter(|item| item.binding_id.is_some()) {
        let target = match targets::lookup(&mut tx, &user, &item.id).await {
            Err(MISSING) => continue,
            other => other?,
        };
        let scope = verified.get(&target.id).map(|l| l.operation_scope.as_str());
        let counts = Operations::read(&mut tx, &user, &target.id, scope).await?;
        rows.push((target, counts));
    }
    tx.commit().await?;
    if app.stop.is_cancelled() {
        return Err(STALE);
    }

    let reads = app.reads.in_flight(&user.id);
    let mut targets = Vec::new();
    let mut active = 0;
    for (target, counts) in rows {
        let current = app.hub.current(&target)?;
        let (state, _) = app.hub.phase(
            &target.id,
            current.is_some(),
            target.operation.as_deref(),
            target.error.as_deref(),
        )?;
        active += usize::from(matches!(state, "online" | "connecting"));
        let trusted = current
            .as_ref()
            .filter(|_| target.binding.check(&app.cfg, &user.id).is_ok());
        let scan = trusted
            .map(|live| {
                let listening = app
                    .hub
                    .watchers
                    .subscribed(&target.owner, &target.workspace);
                live.book()
                    .map(|book| book.scan.view(&live.epoch, listening))
            })
            .transpose()?;
        // A slower sibling probe may have kept this snapshot waiting after
        // another reader observed an unknown account on the same connection.
        // API-key and logged-out receipts are local to the verified epoch.
        let same = verified
            .get(&target.id)
            .zip(trusted)
            .is_some_and(|(probe, live)| {
                Arc::ptr_eq(probe, live) && live.latest_identity_matches()
            });
        targets.push(json!({
            "targetId": target.id,
            "state": state,
            "inFlightReads": reads.get(&target.id).copied().unwrap_or(0),
            "readLimit": reads::TARGET_LIMIT,
            "scan": scan,
            "operations": counts.view(same),
        }));
    }
    Ok(Json(json!({
        "targets": targets,
        "activeConnections": active,
        "connectionLimit": 4,
        "inFlightReads": reads.values().sum::<usize>(),
        "readLimit": reads::OWNER_LIMIT,
        "eventStreams": app.hub.watchers.count(&user.id)?,
        "eventStreamLimit": crate::events::OWNER_LIMIT,
        "requestLimitPerMinute": 1800,
    })))
}
