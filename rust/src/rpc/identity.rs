//! Each Live has one immutable principal. The temporary principal retains
//! only its first named candidate until authorization or retirement.
use super::*;
use tokio::sync::{Mutex as AsyncMutex, Semaphore};

// This is a request to the authorized reader/supervisor to confirm the
// first named account. It is never proof for dispatching an operation.
pub(crate) const FIRST_LOGIN: Fault = Fault(
    StatusCode::CONFLICT,
    "NATIVE_IDENTITY_UNAVAILABLE",
    "正在核实首次登录的 Codex 账号，请稍后重试。",
);

fn same(expected: &Account, observed: &Account) -> Api<bool> {
    match (expected, observed) {
        (Account::LoggedOut, Account::Chat(..)) => Err(FIRST_LOGIN),
        _ => Ok(expected == observed),
    }
}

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
    first_login: std::sync::OnceLock<Account>,
}

impl Default for Identities {
    fn default() -> Self {
        Self {
            ordinary: AsyncMutex::new(()),
            slots: Semaphore::new(4),
            evidence: Default::default(),
            first_login: Default::default(),
        }
    }
}

impl Identities {
    pub(crate) fn candidate(&self) -> Option<&Account> {
        self.first_login.get()
    }

    fn remember(&self, candidate: Account) -> Api<bool> {
        if let Err(other) = self.first_login.set(candidate)
            && self.candidate() != Some(&other)
        {
            return Ok(false);
        }
        Err(FIRST_LOGIN)
    }

    // A delayed reply cannot nominate or withdraw a candidate. Two reads
    // explicitly confirming the same logged-out principal may both finish
    // without replacing newer evidence or carrying an old plan forward.
    fn delayed_logout(
        &self,
        evidence: &[Evidence; 2],
        start: Instant,
        observed: Option<&Account>,
    ) -> Option<Api<()>> {
        let mut newer = evidence
            .iter()
            .filter_map(|item| item.latest)
            .filter(|(time, _)| *time > start)
            .peekable();
        newer.peek()?;
        Some(
            if self.candidate().is_none()
                && matches!(observed, Some(Account::LoggedOut))
                && newer.all(|(_, proof)| proof == Ok(true))
            {
                Ok(())
            } else {
                Err(ACCOUNT)
            },
        )
    }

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
        if !fresh
            && self.candidate().is_none()
            && self.evidence.lock().map_err(|_| LOST)?[purpose as usize].hit(start)
        {
            return Ok((true, None));
        }
        let result = rpc.identity_with_plan().await;
        if rpc.closed.is_cancelled() {
            return Err(STALE);
        }
        let mut evidence = self.evidence.lock().map_err(|_| LOST)?;
        if matches!(expected, Account::LoggedOut)
            && let Some(decision) =
                self.delayed_logout(&evidence, start, result.as_ref().ok().map(|r| &r.0))
        {
            return decision.map(|()| (true, None));
        }
        let proof = &mut evidence[purpose as usize];
        let valid = proof.record(
            start,
            result.as_ref().map_err(|e| *e).and_then(|(actual, _)| {
                // A confirmed logout after the first named observation
                // is an identity change, even without account/updated.
                if self.candidate().is_some() && matches!(actual, Account::LoggedOut) {
                    return Ok(false);
                }
                same(expected, actual)
            }),
            fresh,
        );
        if valid == Err(FIRST_LOGIN) {
            let (candidate @ Account::Chat(..), _) = result? else {
                return Err(ACCOUNT);
            };
            return self.remember(candidate).map(|valid| (valid, None));
        }
        let valid = valid?;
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
    fn delayed_logout_requires_agreement_across_both_read_purposes() {
        let identities = Identities::default();
        let early = Instant::now();
        let late = early + Duration::from_millis(1);
        let logged_out = Some(&Account::LoggedOut);
        let named = Account::Chat("first".into(), "workspace".into());
        let mut proofs: [Evidence; 2] = Default::default();
        let delayed =
            |proofs: &[Evidence; 2], result| identities.delayed_logout(proofs, early, result);
        assert_eq!(delayed(&proofs, logged_out), None);
        for purpose in [Purpose::Operation, Purpose::Private] {
            proofs = Default::default();
            proofs[purpose as usize].latest = Some((late, Ok(true)));
            assert_eq!(delayed(&proofs, logged_out), Some(Ok(())));
            assert_eq!(delayed(&proofs, Some(&named)), Some(Err(ACCOUNT)));
            assert_eq!(delayed(&proofs, None), Some(Err(ACCOUNT)));
        }
        proofs[Purpose::Operation as usize].latest = Some((late, Err(ACCOUNT)));
        assert_eq!(delayed(&proofs, logged_out), Some(Err(ACCOUNT)));
        proofs[Purpose::Operation as usize].latest = Some((late, Ok(true)));
        assert_eq!(
            identities.remember(Account::Chat("first".into(), "workspace".into())),
            Err(FIRST_LOGIN)
        );
        assert_eq!(delayed(&proofs, logged_out), Some(Err(ACCOUNT)));
    }

    #[test]
    fn only_a_first_named_identity_can_complete_a_temporary_login() {
        let a = Account::Chat("one".into(), "workspace".into());
        let b = Account::Chat("two".into(), "workspace".into());
        assert_eq!(same(&Account::LoggedOut, &a), Err(FIRST_LOGIN));
        assert_eq!(same(&Account::LoggedOut, &Account::LoggedOut), Ok(true));
        assert_eq!(same(&Account::ApiKey, &a), Ok(false));
        assert_eq!(same(&a, &Account::LoggedOut), Ok(false));
        assert_eq!(same(&a, &b), Ok(false));
        assert_eq!(same(&a, &a), Ok(true));
    }

    #[test]
    fn a_second_named_candidate_cannot_replace_the_first() {
        let proof = Identities::default();
        let first = || Account::Chat("first".into(), "workspace".into());
        let other = || Account::Chat("second".into(), "workspace".into());
        assert_eq!(proof.remember(first()), Err(FIRST_LOGIN));
        assert_eq!(proof.remember(other()), Ok(false));
        assert_eq!(proof.remember(other()), Ok(false));
        assert!(proof.candidate() == Some(&first()));
    }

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
