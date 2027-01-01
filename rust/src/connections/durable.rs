//! The persisted deadline belongs to exactly one grant and one outage.
//! Preparing a wait never spends a slot. Admission advances both the operation
//! and its step inside the same transaction as the attempt, before any SSH I/O.
use super::{
    Api, App, Duration, STALE, Target, User, attempts, id, now, recovery::OFFSETS, targets,
};
use sqlx::SqliteConnection;

fn interval(step: usize, jitter: f64) -> f64 {
    match step {
        0 => OFFSETS[0] as f64,
        i if i < OFFSETS.len() => (OFFSETS[i] - OFFSETS[i - 1]) as f64,
        i if i == OFFSETS.len() => 120. + jitter,
        _ => 300. + jitter,
    }
}

fn remaining(due: f64, time: f64) -> Api<Duration> {
    if !due.is_finite() {
        return Err(STALE);
    }
    Duration::try_from_secs_f64((due - time).max(0.)).map_err(|_| STALE)
}

pub(super) async fn prepare(
    app: &App,
    user: &User,
    target: &mut Target,
    reset: bool,
    deferred: bool,
) -> Api<Duration> {
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    if targets::lookup(&mut tx, user, &target.id).await? != *target || !target.extended_candidate()
    {
        return Err(STALE);
    }
    let time = now();
    let r = &mut target.recovery;
    if reset || r.generation.is_none() {
        r.generation = Some(id());
        r.next = None;
        r.step = 0;
        if reset {
            r.claimed = false;
        }
    }
    let due = if deferred {
        // Capacity or a more recent rate-window check prevented admission.
        time + 30.
    } else if let Some(deadline) = r.next {
        deadline
    } else {
        let step = usize::try_from(r.step).map_err(|_| STALE)?;
        let jitter =
            f64::from(u32::from_le_bytes(crate::crypto::random())) / f64::from(u32::MAX) * 10.;
        let release = attempts::blocked_until(&mut tx, &target.id, true, time).await?;
        (time + interval(step, jitter)).max(release.unwrap_or(time))
    };
    let wait = remaining(due, time)?;
    if r.next != Some(due) {
        let changed = sqlx::query(
            "UPDATE target_recovery SET generation=?,step=?,next_at=?,start_claimed=?
            WHERE workspace_id=? AND user_id=? AND target_id=? AND policy='enabled'
            AND revision=? AND operation_id=?",
        )
        .bind(&r.generation)
        .bind(r.step)
        .bind(due)
        .bind(r.claimed)
        .bind(&target.workspace)
        .bind(&target.owner)
        .bind(&target.id)
        .bind(r.revision)
        .bind(&target.operation)
        .execute(&mut *tx)
        .await?;
        if changed.rows_affected() != 1 {
            return Err(STALE);
        }
        r.next = Some(due);
    }
    tx.commit().await?;
    Ok(wait)
}

pub(super) async fn consume(
    db: &mut SqliteConnection,
    t: &Target,
    operation: &str,
    admitted: f64,
) -> Api<()> {
    let r = &t.recovery;
    if !t.extended_candidate() || r.step == i64::MAX {
        return Err(STALE);
    }
    let updated = sqlx::query(
        "UPDATE target_recovery SET operation_id=?,step=step+1,next_at=NULL
          WHERE workspace_id=? AND user_id=? AND target_id=? AND policy='enabled' AND revision=?
          AND generation=? AND operation_id=? AND step=? AND next_at=? AND next_at<=?",
    )
    .bind(operation)
    .bind(&t.workspace)
    .bind(&t.owner)
    .bind(&t.id)
    .bind(r.revision)
    .bind(&r.generation)
    .bind(&t.operation)
    .bind(r.step)
    .bind(r.next)
    .bind(admitted)
    .execute(db)
    .await?;
    if updated.rows_affected() != 1 {
        return Err(STALE);
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn early_steps_are_relative_and_only_late_steps_have_jitter() {
        for (step, expected) in [3., 2., 10., 15., 30., 120., 300., 300.]
            .into_iter()
            .enumerate()
        {
            assert_eq!(interval(step, 0.), expected);
            assert_eq!(
                interval(step, 10.),
                expected + if step < 5 { 0. } else { 10. }
            );
        }
    }

    #[test]
    fn reopen_preserves_long_deadlines_and_rejects_invalid_values() {
        assert_eq!(remaining(341., 32.), Ok(Duration::from_secs(309)));
        assert_eq!(remaining(11., 32.), Ok(Duration::ZERO));
        for due in [f64::INFINITY, f64::NAN, f64::MAX] {
            assert_eq!(remaining(due, 0.), Err(STALE));
        }
    }
}
