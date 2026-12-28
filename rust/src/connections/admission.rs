//! Pending and published connections consume the same process-wide slots.
//! The guard moves into Live on publication. Cancelling a future releases it.
use super::{Api, Fault, INTERNAL, StatusCode, Target, id, vault};
use std::{
    collections::{HashMap, VecDeque},
    sync::{Arc, Mutex},
    time::{Duration, Instant},
};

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
}

struct Entry {
    key: Option<Destination>,
    operation: String,
    view: Snapshot,
}
#[derive(Default)]
struct State {
    entries: HashMap<String, Entry>,
    waits: HashMap<(String, String), String>,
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
    fn set_progress(&self, progress: &'static str) -> Api<()> {
        let mut state = self.pool.0.lock().map_err(|_| INTERNAL)?;
        let slot = state
            .entries
            .get_mut(&self.target)
            .filter(|slot| slot.view.epoch == self.epoch)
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
    pub(super) fn reserve(&self, target: &Target, operation: &str) -> Api<Slot> {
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
        self.enter(&target.id, operation, enrollment, Instant::now())
    }
    fn enter(
        &self,
        target: &str,
        operation: &str,
        enrollment: Option<Enrollment>,
        now: Instant,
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
                view: Snapshot {
                    epoch: epoch.clone(),
                    progress: None,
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
            .filter(|slot| Some(slot.operation.as_str()) == operation)
            .map(|s| s.view.epoch.clone()))
    }
    pub(super) fn waiting(&self, target: &Target) -> Api<Waiting> {
        let key = (
            target.id.clone(),
            target.operation.clone().ok_or(super::STALE)?,
        );
        let mut state = self.0.lock().map_err(|_| INTERNAL)?;
        if state.waits.contains_key(&key) {
            return Err(super::BUSY);
        }
        state.waits.insert(key.clone(), id());
        Ok(Waiting {
            pool: self.clone(),
            key,
        })
    }
    pub(super) fn snapshot(&self, target: &str, operation: Option<&str>) -> Api<Option<Snapshot>> {
        let Some(op) = operation else { return Ok(None) };
        let state = self.0.lock().map_err(|_| INTERNAL)?;
        if let Some(slot) = state.entries.get(target).filter(|s| s.operation == op) {
            return Ok(Some(slot.view.clone()));
        }
        Ok(state
            .waits
            .get(&(target.to_owned(), op.to_owned()))
            .map(|epoch| Snapshot {
                epoch: epoch.clone(),
                progress: Some("waiting"),
            }))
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
