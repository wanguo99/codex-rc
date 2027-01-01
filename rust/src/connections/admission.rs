//! Pending and published connections consume the same process-wide slots.
//! The guard moves into Live on publication. Cancelling a future releases it.
use super::{Api, Fault, INTERNAL, StatusCode, Target, id, vault};
use std::{
    collections::{HashMap, VecDeque},
    sync::{Arc, Mutex},
    time::{Duration, Instant},
};

use tokio::sync::{Mutex as AsyncMutex, MutexGuard};
use tokio_util::sync::CancellationToken;

const MAX: usize = 128;
const WINDOW: Duration = Duration::from_secs(300);
const FULL: Fault = Fault(
    StatusCode::TOO_MANY_REQUESTS,
    "HTTP_429",
    "服务器的 128 个 SSH 连接名额已用完，请先断开闲置连接。",
);
const ENROLLING: Fault = Fault(
    StatusCode::TOO_MANY_REQUESTS,
    "HTTP_429",
    "此 SSH 连接正在验证，请等待本次验证完成。",
);

#[derive(PartialEq, Eq, Clone)]
enum Destination {
    Inventory(String),
    Personal(String, String, String, String),
}
struct Enrollment {
    key: Destination,
    owner: String,
    host: String,
}
#[derive(Clone)]
pub(super) struct Snapshot {
    pub epoch: String,
    pub progress: Option<&'static str>,
    pub automatic: bool,
    pub stopped: CancellationToken,
}

struct Entry {
    key: Option<Destination>,
    candidate: Option<String>,
    operation: String,
    view: Snapshot,
    published: bool,
}
struct Scheduled {
    owner: String,
    workspace: String,
    view: Snapshot,
}

#[derive(Default)]
struct State {
    entries: HashMap<String, Entry>,
    waits: HashMap<(String, String), Scheduled>,
    enrollments: VecDeque<(Instant, String, String)>,
}

impl State {
    fn check_enrollment(&mut self, now: Instant, enrolling: &Enrollment) -> Api<()> {
        while self
            .enrollments
            .front()
            .is_some_and(|item| now.duration_since(item.0) >= WINDOW)
        {
            self.enrollments.pop_front();
        }
        let mut blocked = None;
        for (label, limit, category) in [
            ("当前账号的新增连接", 4, 0),
            ("此 SSH 主机的", 12, 1),
            ("服务器的新增连接", 120, 2),
        ] {
            let mut times =
                self.enrollments
                    .iter()
                    .rev()
                    .filter(|(_, user, host)| match category {
                        0 => user == &enrolling.owner,
                        1 => host == &enrolling.host,
                        _ => true,
                    });
            if let Some((last, _, _)) = times.nth(limit - 1) {
                blocked = blocked.max(Some((*last + WINDOW, label)));
            }
        }
        if let Some((until, label)) = blocked {
            return Err(vault::verification_limit(
                label,
                (until - now).as_secs_f64().ceil() as usize,
            ));
        }
        self.enrollments
            .push_back((now, enrolling.owner.clone(), enrolling.host.clone()));
        Ok(())
    }
}

#[derive(Default, Clone)]
pub(super) struct Admission(Arc<Mutex<State>>);

pub(super) struct Slot {
    pool: Admission,
    target: String,
    pub epoch: String,
}
impl Slot {
    pub(super) fn mark_automatic(&self) -> Api<()> {
        let mut state = self.pool.0.lock().map_err(|_| INTERNAL)?;
        let slot = state
            .entries
            .get_mut(&self.target)
            .filter(|entry| entry.view.epoch == self.epoch)
            .ok_or(super::STALE)?;
        slot.view.automatic = true;
        Ok(())
    }
    pub(super) fn checking(&self) -> Api<()> {
        self.set_progress("checking")
    }
    pub(super) fn starting(&self) -> Api<()> {
        self.set_progress("starting")
    }
    pub(super) fn published(&self) -> Api<()> {
        let mut state = self.pool.0.lock().map_err(|_| INTERNAL)?;
        let slot = state
            .entries
            .get_mut(&self.target)
            .filter(|s| s.view.epoch == self.epoch && !s.view.stopped.is_cancelled())
            .ok_or(super::STALE)?;
        slot.candidate = None;
        slot.published = true;
        Ok(())
    }
    fn set_progress(&self, progress: &'static str) -> Api<()> {
        let mut state = self.pool.0.lock().map_err(|_| INTERNAL)?;
        let slot = state
            .entries
            .get_mut(&self.target)
            .filter(|slot| slot.view.epoch == self.epoch && !slot.view.stopped.is_cancelled())
            .ok_or(super::STALE)?;
        slot.view.progress = Some(progress);
        Ok(())
    }
}

/// Backoff has a cancellable public epoch but is not a dialing connection.
/// Its lifetime is tied to the sleep, including early returns and shutdown.
pub(super) struct Waiting {
    pool: Admission,
    key: (String, String),
    pub stopped: CancellationToken,
}
impl Waiting {
    // A deadline can fire while an explicit attempt is being recorded. Keep
    // the wait visible until that transaction has either committed (cancel)
    // or rolled back (resume). Never hold this guard during an SSH handshake.
    pub(super) async fn resume(self, submissions: &AsyncMutex<()>) -> Option<MutexGuard<'_, ()>> {
        tokio::select! {
            biased;
            _ = self.stopped.cancelled() => None,
            guard = submissions.lock() => (!self.stopped.is_cancelled()).then_some(guard),
        }
    }
}
impl Drop for Waiting {
    fn drop(&mut self) {
        self.pool
            .0
            .lock()
            .unwrap_or_else(|e| e.into_inner())
            .waits
            .remove(&self.key);
    }
}

impl Drop for Slot {
    fn drop(&mut self) {
        self.pool
            .0
            .lock()
            .unwrap_or_else(|e| e.into_inner())
            .entries
            .remove(&self.target);
    }
}

impl Admission {
    pub(super) fn connecting(&self) -> Api<usize> {
        Ok(self
            .0
            .lock()
            .map_err(|_| INTERNAL)?
            .entries
            .values()
            .filter(|entry| !entry.published && !entry.view.stopped.is_cancelled())
            .count())
    }

    // Only a hint for stopping the owner restore pass. register still checks
    // the limit under the same lock as the pending-slot insertion.
    pub(super) fn at_capacity(&self) -> bool {
        self.0
            .lock()
            .map_or(true, |state| state.entries.len() >= MAX)
    }

    pub(super) fn candidate(&self, target: &str) -> Api<Option<String>> {
        let state = self.0.lock().map_err(|_| INTERNAL)?;
        Ok(state
            .entries
            .get(target)
            .and_then(|entry| entry.candidate.clone()))
    }

    pub(super) fn cancel_candidate(&self, target: &str, candidate: &str) -> Api<()> {
        let state = self.0.lock().map_err(|_| INTERNAL)?;
        if let Some(entry) = state.entries.get(target)
            && !entry.published
            && entry.candidate.as_deref() == Some(candidate)
        {
            entry.view.stopped.cancel();
        }
        Ok(())
    }

    pub(super) fn reserve(
        &self,
        target: &Target,
        proof: &vault::Proof,
        stopped: CancellationToken,
    ) -> Api<Slot> {
        let enrollment = target.is_enrolling().then(|| {
            let host = target.binding.pin.key.clone();
            let key = match target.enrollment_socket() {
                Some(socket) => Destination::Inventory(socket.to_owned()),
                None => Destination::Personal(
                    target.workspace.clone(),
                    target.owner.clone(),
                    host.clone(),
                    target.binding.persisted_socket(),
                ),
            };
            Enrollment {
                key,
                owner: target.owner.clone(),
                host,
            }
        });
        self.register(
            &target.id,
            &proof.op,
            proof.candidate(),
            enrollment,
            Instant::now(),
            stopped,
        )
    }
    #[cfg(test)]
    fn enter(
        &self,
        target: &str,
        operation: &str,
        enrollment: Option<Enrollment>,
        now: Instant,
    ) -> Api<Slot> {
        self.register(
            target,
            operation,
            None,
            enrollment,
            now,
            CancellationToken::new(),
        )
    }
    fn register(
        &self,
        target: &str,
        operation: &str,
        candidate: Option<&str>,
        enrollment: Option<Enrollment>,
        now: Instant,
        stopped: CancellationToken,
    ) -> Api<Slot> {
        let mut state = self.0.lock().map_err(|_| INTERNAL)?;
        if state.entries.contains_key(target)
            || enrollment.as_ref().is_some_and(|value| {
                state
                    .entries
                    .values()
                    .any(|slot| slot.key.as_ref() == Some(&value.key))
            })
        {
            return Err(ENROLLING);
        }
        if state.entries.len() >= MAX {
            return Err(FULL);
        }
        if let Some(item) = &enrollment {
            state.check_enrollment(now, item)?;
        }
        let epoch = id();
        state.entries.insert(
            target.to_owned(),
            Entry {
                key: enrollment.map(|v| v.key),
                candidate: candidate.map(str::to_owned),
                operation: operation.to_owned(),
                published: false,
                view: Snapshot {
                    epoch: epoch.clone(),
                    progress: None,
                    automatic: false,
                    stopped,
                },
            },
        );
        Ok(Slot {
            pool: self.clone(),
            target: target.to_owned(),
            epoch,
        })
    }
    pub(super) fn epoch(&self, target: &str, operation: Option<&str>) -> Api<Option<String>> {
        let state = self.0.lock().map_err(|_| INTERNAL)?;
        Ok(state
            .entries
            .get(target)
            .filter(|slot| {
                !slot.published
                    && !slot.view.stopped.is_cancelled()
                    && Some(slot.operation.as_str()) == operation
            })
            .map(|s| s.view.epoch.clone()))
    }
    pub(super) fn waiting(&self, target: &Target, owner: &CancellationToken) -> Api<Waiting> {
        self.schedule(
            &target.id,
            target.operation.as_deref().ok_or(super::STALE)?,
            (&target.owner, &target.workspace),
            owner,
        )
    }

    fn schedule(
        &self,
        target: &str,
        operation: &str,
        (user, workspace): (&str, &str),
        owner: &CancellationToken,
    ) -> Api<Waiting> {
        let key = (target.to_owned(), operation.to_owned());
        let mut state = self.0.lock().map_err(|_| INTERNAL)?;
        if state.waits.contains_key(&key) {
            return Err(super::BUSY);
        }
        let stopped = owner.child_token();
        state.waits.insert(
            key.clone(),
            Scheduled {
                owner: user.to_owned(),
                workspace: workspace.to_owned(),
                view: Snapshot {
                    epoch: id(),
                    progress: Some("waiting"),
                    automatic: true,
                    stopped: stopped.clone(),
                },
            },
        );
        Ok(Waiting {
            pool: self.clone(),
            key,
            stopped,
        })
    }

    pub(super) fn supersede(
        &self,
        target: &str,
        previous: &str,
        (owner, workspace): (&str, &str),
    ) -> Api<()> {
        let state = self.0.lock().map_err(|_| INTERNAL)?;
        if let Some(wait) = state.waits.get(&(target.to_owned(), previous.to_owned()))
            && wait.owner == owner
            && wait.workspace == workspace
        {
            wait.view.stopped.cancel();
        }
        Ok(())
    }

    pub(super) fn snapshot(&self, target: &str, operation: Option<&str>) -> Api<Option<Snapshot>> {
        let Some(op) = operation else { return Ok(None) };
        let state = self.0.lock().map_err(|_| INTERNAL)?;
        if let Some(slot) = state
            .entries
            .get(target)
            .filter(|s| !s.published && !s.view.stopped.is_cancelled() && s.operation == op)
        {
            return Ok(Some(slot.view.clone()));
        }
        Ok(state
            .waits
            .get(&(target.to_owned(), op.to_owned()))
            .map(|wait| &wait.view)
            .filter(|wait| !wait.stopped.is_cancelled())
            .cloned())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn enrolling(owner: usize, host: usize, key: usize) -> Option<Enrollment> {
        Some(Enrollment {
            owner: owner.to_string(),
            host: host.to_string(),
            key: Destination::Inventory(key.to_string()),
        })
    }
    #[tokio::test]
    async fn a_committed_manual_attempt_cancels_only_its_predecessor() -> Api<()> {
        let pool = Admission::default();
        let owner = CancellationToken::new();
        let scope = ("user", "workspace");
        let submissions = AsyncMutex::new(());
        let previous = pool.schedule("target", "old", scope, &owner)?;
        let other = pool.schedule("other", "old", scope, &owner)?;
        let token = previous.stopped.clone();
        for subject in [("another", "workspace"), ("user", "another")] {
            pool.supersede("target", "old", subject)?;
        }
        pool.supersede("target", "stale", scope)?;
        assert!(!token.is_cancelled());

        // The deadline has fired, but the manual transaction is still open.
        let manual = submissions.lock().await;
        let retry = previous.resume(&submissions);
        tokio::pin!(retry);
        tokio::select! {
            biased;
            _ = &mut retry => panic!("retry passed a pending manual admission"),
            _ = std::future::ready(()) => {}
        }
        assert!(pool.snapshot("target", Some("old"))?.is_some());
        let slot = pool.enter("target", "new", None, Instant::now())?;
        pool.supersede("target", "old", scope)?;
        assert!(token.is_cancelled());
        assert!(!other.stopped.is_cancelled() && !owner.is_cancelled());
        assert!(pool.snapshot("target", Some("old"))?.is_none());
        drop(manual);
        assert!(retry.await.is_none());
        assert_eq!(pool.epoch("target", Some("new"))?, Some(slot.epoch.clone()));
        drop(slot);
        let next = pool.schedule("target", "new", scope, &owner)?;
        pool.supersede("target", "old", scope)?;
        assert!(!next.stopped.is_cancelled());
        Ok(())
    }

    #[tokio::test]
    async fn rolled_back_admission_preserves_retry_and_retry_can_win_the_next_race() -> Api<()> {
        let pool = Admission::default();
        let owner = CancellationToken::new();
        let submissions = AsyncMutex::new(());
        let wait = pool.schedule("target", "old", ("user", "workspace"), &owner)?;
        let epoch = pool.snapshot("target", Some("old"))?.unwrap().epoch;
        let manual = submissions.lock().await;
        let provisional = pool.enter("target", "manual", None, Instant::now())?;
        let retry = wait.resume(&submissions);
        tokio::pin!(retry);
        tokio::select! {
            biased;
            _ = &mut retry => panic!("retry acquired the provisional slot"),
            _ = std::future::ready(()) => {}
        }
        drop(provisional);
        assert_eq!(pool.snapshot("target", Some("old"))?.unwrap().epoch, epoch);
        drop(manual);
        let recovered = retry
            .await
            .expect("rollback cannot consume the waiting retry");
        assert!(submissions.try_lock().is_err());
        let slot = pool.enter("target", "retry", None, Instant::now())?;
        drop(recovered);
        // The next explicit request sees the admitted retry, never a free slot.
        let _next = submissions.lock().await;
        assert!(pool.snapshot("target", Some("old"))?.is_none());
        assert_eq!(
            pool.epoch("target", Some("retry"))?,
            Some(slot.epoch.clone())
        );
        Ok(())
    }

    #[test]
    fn cancelled_or_published_attempt_is_not_a_pending_connection() {
        let pool = Admission::default();
        let now = Instant::now();
        let slot = pool.enter("one", "op", None, now).unwrap();
        let current = pool.snapshot("one", Some("op")).unwrap().unwrap();
        assert_eq!(current.epoch, slot.epoch);
        current.stopped.cancel();
        assert!(pool.snapshot("one", Some("op")).unwrap().is_none());
        assert!(slot.published().is_err());
        drop(slot);
        let next = pool.enter("one", "op2", None, now).unwrap();
        current.stopped.cancel();
        next.checking().unwrap();
        next.starting().unwrap();
        assert_eq!(
            pool.snapshot("one", Some("op2")).unwrap().unwrap().progress,
            Some("starting")
        );
        next.published().unwrap();
        assert!(pool.snapshot("one", Some("op2")).unwrap().is_none());
        assert!(pool.epoch("one", Some("op2")).unwrap().is_none());
        assert_eq!(pool.enter("one", "op3", None, now).err(), Some(ENROLLING));
    }

    #[test]
    fn pending_enrollments_share_the_final_slot_with_other_users() {
        let pool = Admission::default();
        let now = Instant::now();
        let mut slots = (0..127)
            .map(|i| pool.enter(&i.to_string(), "op", None, now).unwrap())
            .collect::<Vec<_>>();
        assert!(!pool.at_capacity());
        let last = pool.enter("new", "op", enrolling(1, 1, 1), now).unwrap();
        assert!(pool.at_capacity());
        assert_eq!(
            pool.enter("same", "other", enrolling(2, 1, 1), now).err(),
            Some(ENROLLING)
        );
        assert_eq!(pool.enter("full", "op", None, now).err(), Some(FULL));
        assert_eq!(
            pool.enter("full", "op", enrolling(2, 1, 2), now).err(),
            Some(FULL)
        );
        assert_eq!(
            pool.epoch("new", Some("op")).unwrap().as_deref(),
            Some(last.epoch.as_str())
        );
        assert!(pool.epoch("new", Some("stale")).unwrap().is_none());
        drop(last);
        assert!(!pool.at_capacity());
        slots.push(pool.enter("other", "op", enrolling(2, 1, 1), now).unwrap());
        assert_eq!(pool.enter("full", "op", None, now).err(), Some(FULL));
        slots.clear();
        assert!(pool.enter("full", "op", None, now).is_ok());
    }
    #[test]
    fn overlapping_limits_wait_for_the_later_deadline_and_release_one_slot_at_a_time() {
        let pool = Admission::default();
        let start = Instant::now();
        let attempt = |owner, host, millis| {
            let now = start + Duration::from_millis(millis);
            pool.enter("new", "op", enrolling(owner, host, 1), now)
                .map(drop)
        };
        for i in 0..4 {
            attempt(0, 0, i * 1000).unwrap();
        }
        for i in 0..12 {
            attempt(1 + i / 4, 1, (100 + i as u64) * 1000).unwrap();
        }
        assert_eq!(
            attempt(0, 1, 299_500),
            Err(vault::verification_limit("此 SSH 主机的", 101))
        );
        attempt(0, 0, 300_000).unwrap();
        assert_eq!(
            attempt(0, 0, 300_000),
            Err(vault::verification_limit("当前账号的新增连接", 1))
        );
        attempt(4, 1, 400_000).unwrap();
        assert_eq!(
            attempt(4, 1, 400_000),
            Err(vault::verification_limit("此 SSH 主机的", 1))
        );
        attempt(4, 1, 401_000).unwrap();
    }

    #[test]
    fn enrollment_reservations_release_but_failed_attempts_consume_their_window() {
        let pool = Admission::default();
        let now = Instant::now();
        for i in 0..120 {
            drop(
                pool.enter("new", "op", enrolling(i / 4, i / 12, i), now)
                    .unwrap(),
            );
            if i == 3 {
                assert_eq!(
                    pool.enter("user", "op", enrolling(0, 2, 1), now).err(),
                    Some(vault::verification_limit("当前账号的新增连接", 300))
                );
            }
            if i == 11 {
                assert_eq!(
                    pool.enter("host", "op", enrolling(10, 0, 1), now).err(),
                    Some(vault::verification_limit("此 SSH 主机的", 300))
                );
            }
        }
        assert_eq!(
            pool.enter(
                "next",
                "op",
                enrolling(51, 51, 1),
                now + Duration::from_millis(299500)
            )
            .err(),
            Some(vault::verification_limit("服务器的新增连接", 1))
        );
        assert!(
            pool.enter("next", "op", enrolling(1, 1, 1), now + WINDOW)
                .is_ok()
        );
    }
}
