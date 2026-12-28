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

const SEALED: u64 = u64::MAX;
#[derive(Default)]
pub(super) struct InitialAccount(AtomicU64);

impl InitialAccount {
    /// Return false once published. A late event can never reopen a sealed
    /// proof or revive an invalidated epoch.
    pub(super) fn announced(&self) -> bool {
        // The transport reader serializes notifications. The only
        // concurrent writer is seal(), which can only close this window.
        let current = self.0.load(Ordering::Acquire);
        current != SEALED
            && self
                .0
                .compare_exchange(current, current + 1, Ordering::AcqRel, Ordering::Acquire)
                .is_ok()
    }

    fn seal(&self, observed: u64) -> bool {
        observed != SEALED
            && self
                .0
                .compare_exchange(observed, SEALED, Ordering::AcqRel, Ordering::Acquire)
                .is_ok()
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
    }
}
