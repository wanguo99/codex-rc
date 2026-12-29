use std::{
    collections::{HashMap, VecDeque},
    sync::{Arc, Mutex},
    time::Duration,
};
use tokio::{sync::oneshot, time::Instant};

pub(crate) const TARGET: usize = 4;
pub(crate) const OWNER: usize = 12;
const TOTAL: usize = 32;
const WAIT: Duration = Duration::from_millis(1500);

#[derive(Clone, Copy, Debug, Eq, PartialEq, Hash)]
pub(super) enum Limit {
    Target,
    Owner,
    Process,
}

#[derive(Default)]
pub(super) struct Budget(Mutex<State>, bool);

struct Scope {
    owner: String,
    target: String,
}
struct Waiter {
    scope: Arc<Scope>,
    reply: oneshot::Sender<Permit>,
    deadline: Instant,
}
#[derive(Default)]
struct State {
    // At most 32 entries. Keep each reservation in exactly one collection.
    active: Vec<Arc<Scope>>,
    waiting: VecDeque<Waiter>,
}

impl State {
    // A timeout future may not have been polled yet. Never hand a reservation
    // to an expired waiter, or count it against a new caller's queue limit.
    fn prune(&mut self) {
        let now = Instant::now();
        self.waiting
            .retain(|w| !w.reply.is_closed() && w.deadline > now);
    }
}

#[derive(Clone, Copy)]
struct Caps(usize, usize, usize);
const NATIVE: Caps = Caps(TARGET, OWNER, TOTAL);
fn limit<'a>(
    scopes: impl Iterator<Item = &'a Arc<Scope>>,
    key: &Scope,
    Caps(per_target, per_owner, global): Caps,
) -> Option<Limit> {
    let (mut target, mut owner, mut total) = (0, 0, 0);
    for scope in scopes {
        target += usize::from(scope.target == key.target);
        owner += usize::from(scope.owner == key.owner);
        total += 1;
    }
    if target >= per_target {
        Some(Limit::Target)
    } else if owner >= per_owner {
        Some(Limit::Owner)
    } else if total >= global {
        Some(Limit::Process)
    } else {
        None
    }
}

pub(super) struct Permit {
    budget: Arc<Budget>,
    scope: Arc<Scope>,
    pub(super) waited: bool,
}

struct Queued<'a>(&'a Budget, Arc<Scope>);
impl Drop for Queued<'_> {
    fn drop(&mut self) {
        self.0
            .state()
            .waiting
            .retain(|w| !Arc::ptr_eq(&w.scope, &self.1));
    }
}

impl Budget {
    pub(super) fn preferences() -> Arc<Budget> {
        Arc::new(Self(Mutex::default(), true))
    }
    fn active_caps(&self) -> Caps {
        if self.1 { Caps(2, 16, 16) } else { NATIVE }
    }
    fn waiting_caps(&self) -> Caps {
        if self.1 { Caps(4, 8, 32) } else { NATIVE }
    }
    fn state(&self) -> std::sync::MutexGuard<'_, State> {
        self.0
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner)
    }

    pub(super) fn active_len(&self) -> usize {
        self.state().active.len()
    }

    pub(super) fn count_active(&self, owner: &str, counts: &mut HashMap<String, usize>) {
        for scope in &self.state().active {
            if scope.owner == owner {
                *counts.entry(scope.target.clone()).or_default() += 1;
            }
        }
    }

    pub(super) async fn acquire(
        self: &Arc<Self>,
        owner: &str,
        target: &str,
        queue: bool,
    ) -> Result<Permit, Limit> {
        let scope = Arc::new(Scope {
            owner: owner.into(),
            target: target.into(),
        });
        let (receiver, deadline) = {
            let mut state = self.state();
            match limit(state.active.iter(), &scope, self.active_caps()) {
                None => {
                    state.active.push(scope.clone());
                    return Ok(Permit {
                        budget: self.clone(),
                        scope,
                        waited: false,
                    });
                }
                Some(reason) if queue && (self.1 || reason == Limit::Target) => {
                    state.prune();
                    if limit(
                        state.waiting.iter().map(|w| &w.scope),
                        &scope,
                        self.waiting_caps(),
                    )
                    .is_some()
                    {
                        return Err(Limit::Target);
                    }
                }
                Some(reason) => return Err(reason),
            }
            let (reply, receiver) = oneshot::channel();
            let deadline = Instant::now()
                + if self.1 {
                    Duration::from_millis(750)
                } else {
                    WAIT
                };
            state.waiting.push_back(Waiter {
                deadline,
                scope: scope.clone(),
                reply,
            });
            (receiver, deadline)
        };
        let _queued = Queued(self, scope);
        // Tokio polls a ready receiver first, even when its timer is due.
        // Dropping a late permit hands the slot to the next eligible waiter.
        tokio::time::timeout_at(deadline, receiver)
            .await
            .ok()
            .and_then(Result::ok)
            .filter(|_| Instant::now() < deadline)
            .ok_or(Limit::Target)
    }
}

impl Drop for Permit {
    fn drop(&mut self) {
        let next = {
            let mut state = self.budget.state();
            state.active.retain(|s| !Arc::ptr_eq(s, &self.scope));
            state.prune();
            let index = state.waiting.iter().position(|w| {
                limit(state.active.iter(), &w.scope, self.budget.active_caps()).is_none()
            });
            index.map(|i| {
                let Waiter { scope, reply, .. } = state.waiting.remove(i).expect("queued reader");
                state.active.push(scope.clone());
                (
                    reply,
                    Permit {
                        budget: self.budget.clone(),
                        scope,
                        waited: true,
                    },
                )
            })
        };
        // A cancelled receiver drops its reserved permit. Never invoke that
        // destructor while holding the accounting lock.
        if let Some((reply, permit)) = next {
            let _ = reply.send(permit);
        }
    }
}

#[cfg(test)]
mod tests {
    #[tokio::test]
    async fn preference_reservations_are_independent_and_cancellation_safe() {
        let b = Budget::preferences();
        let mut active = Vec::new();
        for i in 0..16 {
            active.push(b.acquire("one", &(i / 2).to_string(), true).await.unwrap());
        }
        assert!(b.acquire("other", "new", false).await.is_err());
        let mut jobs = Vec::new();
        for i in 0..8 {
            let q = b.clone();
            jobs.push(tokio::spawn(async move {
                q.acquire("one", &(i / 4).to_string(), true).await
            }));
        }
        tokio::task::yield_now().await;
        assert_eq!(b.state().waiting.len(), 8);
        assert!(b.acquire("two", "0", true).await.is_err());
        assert!(b.acquire("one", "new", true).await.is_err());
        let q = b.clone();
        let other = tokio::spawn(async move { q.acquire("other", "new", true).await });
        tokio::task::yield_now().await;
        active.pop();
        let permit = other.await.unwrap().unwrap();
        assert!(permit.waited);
        for job in jobs {
            job.abort();
            let _ = job.await;
        }
        drop((permit, active));
        assert!(b.state().waiting.is_empty());
        assert!(b.state().active.is_empty());
    }
    use super::*;
    use futures_util::poll;
    use std::task::Poll;

    #[tokio::test]
    async fn independent_scopes_reject_only_the_exhausted_dimension() {
        let budgets = crate::reads::Reads::default();
        let mut readers = Vec::new();
        for budget in [&budgets.native, &budgets.snapshots] {
            for i in 0..TOTAL {
                let owner = format!("owner-{}", i / OWNER);
                let target = format!("target-{}", i / TARGET);
                readers.push(budget.acquire(&owner, &target, false).await.unwrap());
                if i == 3 {
                    assert_eq!(
                        budget.acquire(&owner, &target, false).await.err(),
                        Some(Limit::Target)
                    );
                }
                if i == 11 {
                    assert_eq!(
                        budget.acquire(&owner, "unused", true).await.err(),
                        Some(Limit::Owner)
                    );
                }
            }
            assert_eq!(
                budget.acquire("other", "unused", true).await.err(),
                Some(Limit::Process)
            );
        }
        drop(readers);
        for budget in [&budgets.native, &budgets.snapshots] {
            assert!(budget.state().active.is_empty());
        }
    }

    #[tokio::test]
    async fn cancellation_before_and_after_reservation_releases_every_slot() {
        let budget = Arc::new(Budget::default());
        let mut readers = Vec::new();
        for _ in 0..TARGET {
            readers.push(budget.acquire("o", "t", true).await.unwrap());
        }
        let mut queued = Vec::new();
        for _ in 0..TARGET {
            let mut waiter = Box::pin(budget.acquire("o", "t", true));
            assert!(matches!(poll!(&mut waiter), Poll::Pending));
            queued.push(waiter);
        }
        assert_eq!(
            budget.acquire("o", "t", true).await.err(),
            Some(Limit::Target)
        );
        drop(queued.pop());
        assert_eq!(budget.state().waiting.len(), 3);
        drop(readers.pop());
        assert_eq!(budget.state().waiting.len(), 2);
        drop(queued.remove(0));
        assert_eq!(budget.state().waiting.len(), 1);
        let permit = queued.remove(0).await.unwrap();
        assert!(permit.waited);
        drop(permit);
        drop(queued);
        drop(readers);
        assert!(budget.state().waiting.is_empty());
        assert!(budget.state().active.is_empty());
    }

    #[tokio::test]
    async fn held_native_lease_is_released_when_work_is_cancelled_or_fails() {
        let budget = Arc::new(Budget::default());
        let operation = async {
            let _permit = budget.acquire("o", "t", true).await.unwrap();
            std::future::pending::<()>().await;
        };
        assert!(
            tokio::time::timeout(Duration::from_millis(5), operation)
                .await
                .is_err()
        );
        assert!(budget.state().active.is_empty());
        let operation = async {
            let _permit = budget.acquire("o", "t", true).await.unwrap();
            Err::<(), _>(crate::web::STALE)
        };
        assert_eq!(operation.await, Err(crate::web::STALE));
        assert!(budget.state().active.is_empty());
    }

    #[tokio::test]
    async fn expired_waiter_cannot_take_the_next_reservation() {
        let budget = Arc::new(Budget::default());
        let mut active = Vec::new();
        for _ in 0..TARGET {
            active.push(budget.acquire("owner", "target", true).await.unwrap());
        }
        let mut expired = Box::pin(budget.acquire("owner", "target", true));
        let mut next = Box::pin(budget.acquire("owner", "target", true));
        assert!(poll!(&mut expired).is_pending());
        assert!(poll!(&mut next).is_pending());
        // Simulate timer delivery lag. The old receiver still looks open.
        budget.state().waiting[0].deadline = Instant::now();
        drop(active.pop());
        assert_eq!(expired.await.err(), Some(Limit::Target));
        let permit = next.await.unwrap();
        assert!(permit.waited);
        assert!(budget.state().waiting.is_empty());
        drop(permit);
        drop(active);
        assert!(budget.state().active.is_empty());
    }

    #[tokio::test]
    async fn queued_owner_and_process_caps_are_separate_from_active_slots() {
        let budget = Arc::new(Budget::default());
        let owners: Vec<_> = (0..TOTAL).map(|i| format!("owner-{}", i / OWNER)).collect();
        let targets: Vec<_> = (0..TOTAL)
            .map(|i| format!("target-{}", i / TARGET))
            .collect();
        let mut active = Vec::new();
        let mut waiting = Vec::new();
        for (owner, target) in owners.iter().zip(&targets) {
            active.push(budget.acquire(owner, target, true).await.unwrap());
        }
        for (index, target) in targets.iter().enumerate() {
            if index == OWNER {
                assert_eq!(
                    budget.acquire(&owners[0], target, true).await.err(),
                    Some(Limit::Target)
                );
            }
            let mut waiter = Box::pin(budget.acquire(&owners[index], target, true));
            assert!(poll!(&mut waiter).is_pending());
            waiting.push(waiter);
        }
        assert_eq!(budget.state().waiting.len(), TOTAL);
        let fresh = Scope {
            owner: "fresh".into(),
            target: "fresh".into(),
        };
        assert_eq!(
            limit(
                budget.state().waiting.iter().map(|w| &w.scope),
                &fresh,
                NATIVE
            ),
            Some(Limit::Process)
        );
        drop(waiting);
        drop(active);
        assert!(budget.state().waiting.is_empty());
        assert!(budget.state().active.is_empty());
    }

    #[tokio::test]
    async fn full_snapshot_budget_never_queues_or_delays_native_reads() {
        let reads = crate::reads::Reads::default();
        let mut snapshots = Vec::new();
        for _ in 0..TARGET {
            snapshots.push(reads.snapshots.acquire("a", "x", false).await.unwrap());
        }
        let mut excess = Box::pin(reads.snapshots.acquire("a", "x", false));
        assert!(matches!(
            poll!(&mut excess),
            Poll::Ready(Err(Limit::Target))
        ));
        assert!(reads.snapshots.state().waiting.is_empty());
        let native = reads.native.acquire("a", "x", true).await.unwrap();
        let peer = reads.snapshots.acquire("a", "y", false).await.unwrap();
        assert!(!native.waited && !peer.waited);
        drop((snapshots, native, peer));
        assert!(reads.snapshots.state().active.is_empty());
        assert!(reads.native.state().active.is_empty());
    }

    #[test]
    fn retry_hints_distinguish_brief_contention_from_ordinary_throttles() {
        use axum::{
            http::{StatusCode, header::RETRY_AFTER},
            response::IntoResponse,
        };
        for limit in [Limit::Target, Limit::Owner, Limit::Process] {
            let response = crate::reads::Refusal::limited(limit).into_response();
            assert_eq!(response.status(), StatusCode::TOO_MANY_REQUESTS);
            assert_eq!(response.headers()[RETRY_AFTER], "1");
        }
        let ordinary =
            crate::web::Fault(StatusCode::TOO_MANY_REQUESTS, "HTTP_429", "rate").into_response();
        assert!(!ordinary.headers().contains_key(RETRY_AFTER));
        let busy = crate::web::BUSY.into_response();
        assert_eq!(busy.headers()[RETRY_AFTER], "5");
    }
}
