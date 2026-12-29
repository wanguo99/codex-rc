//! During initialization the daemon may announce its current account. Only a
//! catalog and account proof from one observation window may be published.
//! After sealing that window any real account change retires this client.
use super::{Api, App, Fault, Mode, Rpc, StatusCode, Target, User, authorize, catalog, rpc};
use std::sync::atomic::{AtomicU64, Ordering};

pub(super) const CHANGING: Fault = Fault(
    StatusCode::CONFLICT,
    "HTTP_409",
    "Codex 账号状态持续变化，请稍后再连接。",
);

const SEALED: u64 = u64::MAX - 1;
const RETIRED: u64 = u64::MAX;
#[derive(Default)]
pub(super) struct InitialAccount(AtomicU64);

impl InitialAccount {
    /// Return false once sealed, including while publication waits for SQLite.
    pub(super) fn announced(&self) -> bool {
        // The transport reader serializes notifications. The only
        // concurrent writer is seal(), which can only close this window.
        let current = self.0.load(Ordering::Acquire);
        if current < SEALED
            && self
                .0
                .compare_exchange(current, current + 1, Ordering::AcqRel, Ordering::Acquire)
                .is_ok()
        {
            return true;
        }
        // Either the proof was already sealed or seal() won the race.
        self.0.store(RETIRED, Ordering::Release);
        false
    }

    fn seal(&self, observed: u64) -> bool {
        observed < SEALED
            && self
                .0
                .compare_exchange(observed, SEALED, Ordering::AcqRel, Ordering::Acquire)
                .is_ok()
    }

    /// Sample the transport first. Only a late account event can retire this
    /// proof. A closed socket alone must retain the caller's original error.
    pub(super) fn check_publication(&self, usable: bool, offline: Fault) -> Api<()> {
        if self.0.load(Ordering::Acquire) != SEALED {
            return Err(rpc::ACCOUNT);
        }
        if !usable {
            return Err(offline);
        }
        Ok(())
    }

    pub(super) async fn verify(
        &self,
        app: &App,
        user: &User,
        target: &Target,
        mode: Mode,
        client: &Rpc,
        scope: &catalog::ThreadScope,
    ) -> Api<(Option<bool>, rpc::Account)> {
        for _ in 0..3 {
            authorize(app, user, target, mode).await?;
            let generation = self.0.load(Ordering::Acquire);
            let empty = catalog::verify_catalog(client, scope).await?;
            authorize(app, user, target, mode).await?;
            if generation != self.0.load(Ordering::Acquire) {
                continue;
            }
            let account = client.identity().await;
            if self.seal(generation) {
                return Ok((empty, account?));
            }
        }
        Err(CHANGING)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{auth::SESSION_CHANGED, web::STALE};

    #[test]
    fn a_late_announcement_cannot_validate_a_stale_page_or_reopen_a_sealed_epoch() {
        let account = InitialAccount::default();
        assert!(account.announced());
        assert!(!account.seal(0));
        assert!(account.announced());
        assert!(!account.seal(1));
        assert!(account.seal(2));
        assert!(!account.announced());
        assert!(!account.seal(2));
        assert!(!account.seal(SEALED));
        assert!(!account.seal(RETIRED));
    }

    #[test]
    fn a_late_account_event_and_a_lost_transport_have_distinct_publication_errors() {
        let account = InitialAccount::default();
        assert!(account.seal(0));
        assert_eq!(account.check_publication(true, rpc::CATALOG_LOST), Ok(()));
        for error in [rpc::CATALOG_LOST, STALE, SESSION_CHANGED] {
            assert_eq!(account.check_publication(false, error), Err(error));
        }
        assert!(!account.announced());
        for usable in [true, false] {
            assert_eq!(account.check_publication(usable, STALE), Err(rpc::ACCOUNT));
        }
    }
}
