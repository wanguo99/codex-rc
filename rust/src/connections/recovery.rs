//! A default round follows absolute deadlines, including across short-lived
//! successful reconnects. Only the extended policy may keep a durable plan.
use super::{
    Api, App, BAD, Duration, Fault, Instant, Json, Path, STALE, State, StatusCode, User, now, rpc,
    status, targets, wake,
};
use serde::Deserialize;

pub(super) const OFFSETS: [u64; 5] = [3, 5, 15, 30, 60];
pub(super) const STABLE: Duration = Duration::from_secs(30);
pub(super) const EXHAUSTED: Fault = Fault(
    StatusCode::CONFLICT,
    "codex_recovery_exhausted",
    "本轮自动重连次数已用完，请手动重连。",
);

/// Return a terminal failure only when discovery itself ended the connection.
pub(super) fn discovery_failure(
    error: Fault,
    rpc_closed: bool,
    invalidated: bool,
) -> Option<Fault> {
    // account/updated can retire this epoch while the initial scan is
    // completing. Its stale result must not replace the account-change cause.
    if invalidated {
        return None;
    }
    // An abrupt transport loss may first surface as a failed catalog check.
    let transport_lost =
        rpc_closed && matches!(error, STALE | rpc::LOST | rpc::NATIVE | rpc::ACCOUNT);
    (!transport_lost && error.1 != rpc::LOST.1).then_some(error)
}

#[derive(Clone, Copy)]
pub(super) struct Round {
    start: Instant,
    pub(super) step: usize,
    extended: bool,
}

impl Round {
    pub(super) fn after_loss(
        previous: Option<Self>,
        at: Instant,
        online: Duration,
        extended: bool,
    ) -> Self {
        previous
            .filter(|round| online < STABLE && round.extended == extended)
            .unwrap_or(Self {
                start: at,
                step: 0,
                extended,
            })
    }

    pub(super) fn resume(step: usize) -> Self {
        Self {
            start: Instant::now(),
            step,
            extended: true,
        }
    }

    pub(super) fn exhausted(self) -> bool {
        !self.extended && self.step >= OFFSETS.len()
    }

    pub(super) fn delay(self, at: Instant) -> Duration {
        debug_assert!(!self.extended);
        (self.start + Duration::from_secs(OFFSETS[self.step])).saturating_duration_since(at)
    }
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub(super) struct Policy {
    expected_revision: i64,
    // Required even when the target has no active epoch and the value is null.
    #[serde(deserialize_with = "Option::<String>::deserialize")]
    connection_epoch: Option<String>,
    policy: String,
}

const CHANGED: Fault = Fault(
    StatusCode::CONFLICT,
    "HTTP_409",
    "连接或恢复设置已变化，请刷新。",
);
const OFFLINE: Fault = Fault(StatusCode::CONFLICT, "HTTP_409", "请先连接此运行环境。");
const IDENTITY: Fault = Fault(StatusCode::CONFLICT, "HTTP_409", "无法核验 Codex 账号。");
const UNVERIFIED: Fault = Fault(
    StatusCode::CONFLICT,
    "HTTP_409",
    "请先验证并保存当前 SSH 凭据。",
);

pub(super) async fn configure(
    State(app): State<App>,
    user: User,
    Path(target): Path<String>,
    Json(form): Json<Policy>,
) -> Api {
    if !matches!(form.policy.as_str(), "legacy" | "enabled" | "disabled")
        || !(0..=9_007_199_254_740_991).contains(&form.expected_revision)
        || form
            .connection_epoch
            .as_ref()
            .is_some_and(|s| s.chars().count() > 128)
    {
        return Err(BAD);
    }
    // Network waits must not prevent another device from disabling recovery.
    let proof = if form.policy == "enabled" {
        let t = targets::get(&app, &user, &target).await?;
        t.binding.check(&app.cfg, &user.id)?;
        let live = app.hub.current(&t)?.ok_or(OFFLINE)?;
        live.identity().await.map_err(|_| IDENTITY)?;
        Some((live.epoch.clone(), t))
    } else {
        None
    };
    let serial = app.hub.submissions.lock().await;
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    let t = targets::lookup(&mut tx, &user, &target).await?;
    let (live, pending) = app.hub.snapshot(&t)?;
    let epoch = live
        .as_ref()
        .map(|l| &l.epoch)
        .or_else(|| pending.as_ref().map(|p| &p.epoch));
    if form.expected_revision != t.recovery.revision || epoch != form.connection_epoch.as_ref() {
        return Err(CHANGED);
    }
    let mut grant = t.recovery.clone();
    if let Some((epoch, original)) = &proof {
        t.binding.check(&app.cfg, &user.id)?;
        if live.as_ref().is_none_or(|l| l.epoch != *epoch)
            || t.operation != original.operation
            || !t.same_recovery_grant(original)
        {
            return Err(CHANGED);
        }
    }
    // Only a deliberate policy write can bind a previously paused grant
    // to the credential and account verified by this exact live link.
    if let Some(live) = live.as_ref()
        && live.verified_saved
        && let Some(saved) = t.saved_revision()
        && live.target.saved_revision() == Some(saved)
    {
        (grant.password, grant.key_revision) = match saved {
            targets::SavedRevision::Password(version) => (Some(version.to_owned()), None),
            targets::SavedRevision::Dedicated(revision) => (None, Some(revision)),
        };
        grant.digest = Some(live.account.recovery_digest(&t.binding.id));
        grant.operation.clone_from(&t.operation);
    } else if proof.is_some() {
        return Err(UNVERIFIED);
    }
    sqlx::query("INSERT INTO target_recovery(workspace_id,user_id,target_id,policy,revision,binding_digest,password_revision,key_revision,operation_id)
        VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(workspace_id,user_id,target_id) DO UPDATE SET policy=excluded.policy,revision=excluded.revision,
        binding_digest=excluded.binding_digest,password_revision=excluded.password_revision,key_revision=excluded.key_revision,operation_id=excluded.operation_id,
        generation=NULL,step=0,next_at=NULL,start_claimed=0")
        .bind(&t.workspace).bind(&user.id).bind(&target).bind(&form.policy).bind(t.recovery.revision+1)
        .bind(&grant.digest).bind(&grant.password).bind(grant.key_revision).bind(&grant.operation).execute(&mut *tx).await?;
    sqlx::query(
        "INSERT INTO audit(user_id,device_id,action,object_id,outcome,created_at)
        VALUES(?,?,'target.recovery',?,?,?)",
    )
    .bind(&user.id)
    .bind(&user.device)
    .bind(&target)
    .bind(&form.policy)
    .bind(now())
    .execute(&mut *tx)
    .await?;
    tx.commit().await?;
    if proof.is_none()
        && let Some(pending) = pending
        && pending.automatic
    {
        pending.stopped.cancel();
    }
    wake(&app.hub.changes);
    drop(serial);
    status(State(app), user, Path(target)).await
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn invalidated_epoch_keeps_its_cause_when_discovery_finishes() {
        for closed in [false, true] {
            for error in [STALE, rpc::NATIVE, rpc::ACCOUNT, rpc::LOST, rpc::TIMEOUT] {
                assert_eq!(discovery_failure(error, closed, true), None);
            }
        }
        assert_eq!(discovery_failure(STALE, false, false), Some(STALE));
        assert_eq!(
            discovery_failure(rpc::ACCOUNT, false, false),
            Some(rpc::ACCOUNT)
        );
        for error in [STALE, rpc::NATIVE, rpc::ACCOUNT, rpc::LOST] {
            assert_eq!(discovery_failure(error, true, false), None);
        }
        assert_eq!(discovery_failure(rpc::TIMEOUT, false, false), None);
        assert_eq!(
            discovery_failure(crate::web::AUTH, true, false),
            Some(crate::web::AUTH)
        );
    }

    #[test]
    fn elapsed_verification_and_flapping_share_the_initial_deadline() {
        let origin = Instant::now();
        let mut round = Round::after_loss(None, origin, Duration::ZERO, false);
        for (i, seconds) in OFFSETS.iter().enumerate() {
            let spent = Duration::from_secs(i as u64);
            assert_eq!(
                round.delay(origin + spent) + spent,
                Duration::from_secs(*seconds)
            );
            assert_eq!(
                round.delay(origin + Duration::from_secs(80)),
                Duration::ZERO
            );
            round.step += 1;
            round = Round::after_loss(
                Some(round),
                origin + spent,
                STABLE - Duration::from_millis(1),
                false,
            );
        }
        assert!(round.exhausted());
        let now = origin + Duration::from_secs(91);
        let next = Round::after_loss(Some(round), now, STABLE, false);
        assert_eq!(next.delay(now), Duration::from_secs(3));
        assert!(!Round::after_loss(Some(round), now, Duration::ZERO, true).exhausted());
    }
}
