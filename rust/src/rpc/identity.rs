//! Each Live has one immutable principal and owns the entire cache. Keep
//! matching evidence only, never a second copy of native account identifiers.
use super::*;
use tokio::sync::{Mutex as AsyncMutex, Semaphore};

const TTL: Duration = Duration::from_secs(30);

#[derive(Clone, Copy)]
pub(crate) enum Purpose {
    Private,
    Operation,
}

#[derive(Default)]
struct Evidence {
    latest: Option<(Instant, Api<bool>)>,
}

impl Evidence {
    fn hit(&self, now: Instant) -> bool {
        matches!(self.latest, Some((start, Ok(true))) if now.duration_since(start) < TTL)
    }

    fn record(&mut self, start: Instant, actual: Api<bool>, fresh: bool) -> Api<bool> {
        if let Some((time, newer)) = self.latest
            && time > start
        {
            // A late mismatch cannot retire a principal verified since then,
            // and a fresh caller must not borrow another request's proof.
            return if fresh && actual != newer {
                Err(ACCOUNT)
            } else {
                newer
            };
        }
        self.latest = Some((start, actual));
        actual
    }
}

pub(crate) struct Identities {
    ordinary: AsyncMutex<()>,
    slots: Semaphore,
    evidence: Mutex<[Evidence; 2]>,
}

impl Default for Identities {
    fn default() -> Self {
        Self {
            ordinary: AsyncMutex::new(()),
            slots: Semaphore::new(4),
            evidence: Default::default(),
        }
    }
}

impl Identities {
    /// A negative fence after fresh authorization, never a substitute for it.
    /// Both caches describe the same immutable principal on this connection.
    /// Order by probe start so a late reply cannot displace newer evidence.
    pub(crate) fn latest_matches(&self) -> bool {
        let Ok(evidence) = self.evidence.lock() else {
            return false;
        };
        let mut observed = evidence.iter().filter_map(|proof| proof.latest);
        let Some(latest) = observed.clone().map(|(at, _)| at).max() else {
            return false;
        };
        observed.all(|(at, result)| at < latest || result == Ok(true))
    }

    /// Only Ok(false) proves a change. Missing fields, an unavailable RPC
    /// and superseded evidence must deny this check without closing the link.
    pub(crate) async fn verify(
        &self,
        rpc: &Rpc,
        expected: &Account,
        purpose: Purpose,
        fresh: bool,
    ) -> Api<bool> {
        self.probe(rpc, expected, purpose, fresh)
            .await
            .map(|(valid, _)| valid)
    }

    pub(crate) async fn probe(
        &self,
        rpc: &Rpc,
        expected: &Account,
        purpose: Purpose,
        fresh: bool,
    ) -> Api<(bool, Option<String>)> {
        let (_slot, _ordinary) = if fresh {
            (Some(self.slots.acquire().await.map_err(|_| LOST)?), None)
        } else {
            (None, Some(self.ordinary.lock().await))
        };
        if rpc.closed.is_cancelled() {
            return Err(STALE);
        }
        let start = Instant::now();
        if !fresh && self.evidence.lock().map_err(|_| LOST)?[purpose as usize].hit(start) {
            return Ok((true, None));
        }
        let result = rpc.identity_with_plan().await;
        if rpc.closed.is_cancelled() {
            return Err(STALE);
        }
        let mut evidence = self.evidence.lock().map_err(|_| LOST)?;
        let valid = evidence[purpose as usize].record(
            start,
            result
                .as_ref()
                .map(|(actual, _)| actual == expected)
                .map_err(|e| *e),
            fresh,
        )?;
        let plan = result
            .ok()
            .filter(|(actual, _)| actual == expected)
            .and_then(|(_, plan)| plan);
        Ok((valid, plan))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn newer_unknown_observation_vetoes_a_previous_private_check() {
        let identities = Identities::default();
        assert!(!identities.latest_matches());
        let start = Instant::now();
        let record = |purpose: Purpose, offset, value| {
            identities.evidence.lock().unwrap()[purpose as usize].record(
                start + Duration::from_millis(offset),
                value,
                true,
            )
        };
        assert_eq!(record(Purpose::Private, 2, Ok(true)), Ok(true));
        assert!(identities.latest_matches());
        assert_eq!(record(Purpose::Operation, 3, Err(ACCOUNT)), Err(ACCOUNT));
        assert!(!identities.latest_matches());
        assert_eq!(record(Purpose::Private, 3, Ok(true)), Ok(true));
        assert!(!identities.latest_matches());
        assert_eq!(record(Purpose::Private, 4, Ok(true)), Ok(true));
        assert!(identities.latest_matches());
        assert_eq!(record(Purpose::Operation, 5, Ok(false)), Ok(false));
        assert!(!identities.latest_matches());
    }

    #[test]
    fn only_positive_evidence_is_reused_for_under_thirty_seconds() {
        let mut proof = Evidence::default();
        let start = Instant::now();
        assert!(!proof.hit(start));
        assert_eq!(proof.record(start, Ok(true), true), Ok(true));
        assert!(proof.hit(start + TTL - Duration::from_millis(1)));
        assert!(!proof.hit(start + TTL));
        assert_eq!(proof.record(start + TTL, Err(ACCOUNT), true), Err(ACCOUNT));
        assert!(!proof.hit(start + TTL));
    }

    #[test]
    fn reverse_completion_never_authenticates_a_superseded_fresh_probe() {
        let mut proof = Evidence::default();
        let early = Instant::now();
        let late = early + Duration::from_millis(3);
        assert_eq!(proof.record(late, Ok(true), true), Ok(true));
        assert_eq!(proof.record(early, Ok(false), true), Err(ACCOUNT));
        assert_eq!(proof.record(early, Ok(false), false), Ok(true));
        assert!(proof.hit(late));
        assert_eq!(proof.record(late, Err(ACCOUNT), true), Err(ACCOUNT));
        assert_eq!(proof.record(early, Ok(true), true), Err(ACCOUNT));
        assert!(!proof.hit(late));
    }
}
