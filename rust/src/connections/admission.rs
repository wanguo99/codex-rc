//! Pending and published connections consume the same process-wide slots.
//! The guard moves into Live on publication. Cancelling a future releases it.
use super::{Api, Fault, INTERNAL, StatusCode, Target, id, vault};
use std::{
    collections::{HashMap, VecDeque},
    sync::{Arc, Mutex},
    time::{Duration, Instant},
};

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
    pub stopped: CancellationToken,
}

struct Entry {
    key: Option<Destination>,
    operation: String,
    view: Snapshot,
    published: bool,
}
#[derive(Default)]
struct State {
    entries: HashMap<String, Entry>,
    waits: HashMap<(String, String), Snapshot>,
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
    pub(super) fn reserve(
        &self,
        target: &Target,
        operation: &str,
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
        self.register(&target.id, operation, enrollment, Instant::now(), stopped)
    }
    #[cfg(test)]
    fn enter(
        &self,
        target: &str,
        operation: &str,
        enrollment: Option<Enrollment>,
        now: Instant,
    ) -> Api<Slot> {
        self.register(target, operation, enrollment, now, CancellationToken::new())
    }
    fn register(
        &self,
        target: &str,
        operation: &str,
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
                operation: operation.to_owned(),
                published: false,
                view: Snapshot {
                    epoch: epoch.clone(),
                    progress: None,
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
        let key = (
            target.id.clone(),
            target.operation.clone().ok_or(super::STALE)?,
        );
        let mut state = self.0.lock().map_err(|_| INTERNAL)?;
        if state.waits.contains_key(&key) {
            return Err(super::BUSY);
        }
        let stopped = owner.child_token();
        state.waits.insert(
            key.clone(),
            Snapshot {
                epoch: id(),
                progress: Some("waiting"),
                stopped: stopped.clone(),
            },
        );
        Ok(Waiting {
            pool: self.clone(),
            key,
            stopped,
        })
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
        let last = pool.enter("new", "op", enrolling(1, 1, 1), now).unwrap();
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
