//! Slots only cover a real first-use lookup. Reading a configured pin is free.
use super::*;
use crate::web::Fault;
use axum::http::StatusCode;
use std::collections::{HashSet, VecDeque};

#[derive(Default)]
pub(super) struct Budget {
    active: HashSet<String>,
    attempts: VecDeque<(Instant, String)>,
}

const LIMIT: Fault = Fault(
    StatusCode::TOO_MANY_REQUESTS,
    "HTTP_429",
    "SSH 主机核验次数过多，请稍后重试。",
);

pub(super) struct Slot<'a> {
    budget: &'a Mutex<Budget>,
    owner: &'a str,
}

impl<'a> Slot<'a> {
    pub(super) fn acquire(
        budget: &'a Mutex<Budget>,
        owner: &'a str,
        clock: impl FnOnce() -> Instant,
    ) -> Api<Self> {
        let mut b = budget.lock().map_err(|_| INTERNAL)?;
        let now = clock();
        while b
            .attempts
            .front()
            .is_some_and(|(at, _)| now.duration_since(*at) >= Duration::from_secs(300))
        {
            b.attempts.pop_front();
        }
        if b.active.len() >= 4
            || b.active.contains(owner)
            || b.attempts.len() >= 32
            || b.attempts.iter().filter(|(_, user)| user == owner).count() >= 4
        {
            return Err(LIMIT);
        }
        b.active.insert(owner.to_owned());
        b.attempts.push_back((now, owner.to_owned()));
        Ok(Self { budget, owner })
    }
}

impl Drop for Slot<'_> {
    fn drop(&mut self) {
        if let Ok(mut b) = self.budget.lock() {
            b.active.remove(self.owner);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn active_slots_and_rolling_window_are_independent() {
        let budget = Mutex::new(Budget::default());
        let now = Instant::now();
        let start = |user| Slot::acquire(&budget, user, || now);
        let group = ["a", "b", "c", "d"].map(|u| start(u).unwrap());
        assert_eq!(start("other").err(), Some(LIMIT));
        drop(group);
        let one = start("a").unwrap();
        assert_eq!(start("a").err(), Some(LIMIT));
        drop(one);
        for user in ["a", "b", "c", "d", "e", "f", "g", "h"] {
            while start(user).is_ok() {}
            assert_eq!(
                budget
                    .lock()
                    .unwrap()
                    .attempts
                    .iter()
                    .filter(|(_, u)| u == user)
                    .count(),
                4
            );
        }
        assert_eq!(
            Slot::acquire(&budget, "next", || now + Duration::from_millis(299999)).err(),
            Some(LIMIT)
        );
        assert!(Slot::acquire(&budget, "a", || now + Duration::from_secs(300)).is_ok());
        assert_eq!(budget.lock().unwrap().attempts.len(), 1);
    }

    #[tokio::test]
    async fn cancellation_releases_only_the_live_slot() {
        let budget = std::sync::Arc::new(Mutex::new(Budget::default()));
        let state = budget.clone();
        let (ready, wait) = tokio::sync::oneshot::channel();
        let task = tokio::spawn(async move {
            let _slot = Slot::acquire(&state, "user", Instant::now).unwrap();
            ready.send(()).unwrap();
            std::future::pending::<()>().await
        });
        wait.await.unwrap();
        task.abort();
        assert!(task.await.unwrap_err().is_cancelled());
        assert!(Slot::acquire(&budget, "user", Instant::now).is_ok());
        assert_eq!(budget.lock().unwrap().attempts.len(), 2);
    }
}
