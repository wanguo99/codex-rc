use std::{
    collections::VecDeque,
    sync::{Arc, Mutex},
    time::Duration,
};
use tokio::sync::oneshot;

const TARGET: usize = 4;
const OWNER: usize = 12;
const TOTAL: usize = 32;
const WAIT: Duration = Duration::from_millis(1500);

#[derive(Clone, Copy, Debug, Eq, PartialEq, Hash)]
pub(super) enum Limit {
    Target,
    Owner,
    Process,
}

#[derive(Default)]
pub(super) struct Budget(Mutex<State>);

struct Scope {
    owner: String,
    target: String,
}
struct Waiter {
    scope: Arc<Scope>,
    reply: oneshot::Sender<Permit>,
}
#[derive(Default)]
struct State {
    // At most 32 entries. Keep each reservation in exactly one collection.
    active: Vec<Arc<Scope>>,
    waiting: VecDeque<Waiter>,
}

fn limit<'a>(scopes: impl Iterator<Item = &'a Arc<Scope>>, key: &Scope) -> Option<Limit> {
    let (mut target, mut owner, mut total) = (0, 0, 0);
    for scope in scopes {
        target += usize::from(scope.target == key.target);
        owner += usize::from(scope.owner == key.owner);
        total += 1;
    }
    if target >= TARGET {
        Some(Limit::Target)
    } else if owner >= OWNER {
        Some(Limit::Owner)
    } else if total >= TOTAL {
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
    fn state(&self) -> std::sync::MutexGuard<'_, State> {
        self.0
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner)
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
        let receiver = {
            let mut state = self.state();
            match limit(state.active.iter(), &scope) {
                None => {
                    state.active.push(scope.clone());
                    return Ok(Permit {
                        budget: self.clone(),
                        scope,
                        waited: false,
                    });
                }
                Some(Limit::Target)
                    if queue && limit(state.waiting.iter().map(|w| &w.scope), &scope).is_none() => {
                }
                Some(reason) => return Err(reason),
            }
            let (reply, receiver) = oneshot::channel();
            state.waiting.push_back(Waiter {
                scope: scope.clone(),
                reply,
            });
            receiver
        };
        let _queued = Queued(self, scope);
        tokio::time::timeout(WAIT, receiver)
            .await
            .ok()
            .and_then(Result::ok)
            .ok_or(Limit::Target)
    }
}

impl Drop for Permit {
    fn drop(&mut self) {
        let next = {
            let mut state = self.budget.state();
            state.active.retain(|s| !Arc::ptr_eq(s, &self.scope));
            let index = state.waiting.iter().position(|w| {
                !w.reply.is_closed() && limit(state.active.iter(), &w.scope).is_none()
            });
            index.map(|i| {
                let Waiter { scope, reply } = state.waiting.remove(i).expect("queued reader");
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
}
