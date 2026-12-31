//! A logged-out connection may acquire exactly one named principal.
//! Old tasks keep their immutable operation scope and lose their authority.
use super::*;
use std::sync::atomic::AtomicU8;

const CLOSED: u8 = 0;
const TEMPORARY: u8 = 1;
const REQUESTED: u8 = 2;

#[derive(Default)]
pub(super) struct Window(AtomicU8);

impl Window {
    pub(super) fn open(&self, account: &Account) {
        if matches!(account, Account::LoggedOut) {
            self.0.store(TEMPORARY, Ordering::Release);
        }
    }

    // A login announcement can invalidate old evidence but can never
    // authorize a principal. A second change closes the connection.
    pub(super) fn request(&self, frame: &Value) -> bool {
        matches!(
            frame["params"]["authMode"].as_str(),
            Some("chatgpt" | "chatgptAuthTokens")
        ) && self
            .0
            .compare_exchange(TEMPORARY, REQUESTED, Ordering::AcqRel, Ordering::Acquire)
            .is_ok()
    }

    pub(super) fn pending(&self) -> bool {
        self.0.load(Ordering::Acquire) == REQUESTED
    }
}

pub(super) fn principal(
    app: &App,
    t: &Target,
    transport: Arc<Transport>,
    data: SessionBook,
    account: Account,
    key_revision: Option<i64>,
    enrollment_empty: Option<bool>,
) -> Live {
    let keys = &app.store.keys;
    let operation = |a: &str, b: &str| {
        keys.account_scope(&["central-operations-v1", &t.workspace, &t.owner, &t.id, a, b])
    };
    let (scope, operation_scope) = match &account {
        Account::Chat(a, b) => (
            Some(keys.account_scope(&[
                "central-preferences-v1",
                &t.workspace,
                &t.owner,
                &t.id,
                &format!("{a}:{b}"),
            ])),
            operation(a, b),
        ),
        Account::ApiKey => (
            None,
            format!("connection:{}", operation(&transport.epoch, "apiKey")),
        ),
        Account::LoggedOut => (
            None,
            format!("connection:{}", operation(&transport.epoch, "none")),
        ),
    };
    Live {
        dismissals: crate::sessions::dismissals::StoreView::new(&app.store, t),
        closed: transport.disconnected.child_token(),
        transport,
        data,
        successor: Default::default(),
        slot: Mutex::new(None),
        target: t.clone(),
        verified_saved: false,
        key_revision,
        journal: app.journal.clone(),
        enrollment_empty,
        initial_scan: CancellationToken::new(),
        first_snapshot_deadline: Instant::now() + Duration::from_secs(1),
        revision: AtomicI64::new(t.revision),
        operation_scope,
        history: rpc::History::new(&app.tasks.connections, &app.stop),
        identities: Default::default(),
        advertisements: Default::default(),
        account,
        scope,
        pages: Default::default(),
        long_pages: Default::default(),
        positions: Default::default(),
        serial: RwLock::new(()),
        manual_scan: Notify::new(),
        changes: app.hub.changes.clone(),
    }
}

impl Live {
    /// Called only under the exclusive scan lock. A write can refuse a
    /// temporary identity but must never authorize its own principal change.
    pub(super) async fn confirm(&self, app: &App, user: &User, purpose: rpc::Purpose) -> Api<()> {
        let fresh = matches!(purpose, rpc::Purpose::Operation) || self.login.pending();
        let proof = self.verify_identity(purpose, fresh).await;
        if proof != Err(rpc::FIRST_LOGIN) || self.account != Account::LoggedOut {
            return proof;
        }
        // The observed candidate already fences writes. Only an actual
        // account/updated consumes the first announcement, which may arrive
        // during the catalog check. A second notice still retires the link.
        self.recheck(app, user).await?;
        let before = self.rpc.identity().await?;
        if self.identities.candidate() != Some(&before) {
            self.invalidate();
            return Err(rpc::ACCOUNT);
        }
        let empty = catalog::verify_catalog(&self.rpc, &self.thread_scope).await?;
        self.recheck(app, user).await?;
        if self.rpc.identity().await? != before {
            self.invalidate();
            return Err(rpc::ACCOUNT);
        }
        // No native waits under the database writer lock.
        let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
        let mut target = targets::lookup(&mut tx, user, &self.target.id).await?;
        target.binding.check(&app.cfg, &user.id)?;
        if !Hub::matches_attempt(self, &target) || app.draining.is_cancelled() {
            return Err(STALE);
        }
        // Complete only this operation's existing default recovery proof.
        // Never create a grant or revise an explicit extended authorization.
        if self.verified_saved
            && target.recovery.policy == "legacy"
            && target.verified_credentials()
            && target.saved_revision() == self.target.saved_revision()
            && target.recovery.digest.as_ref()
                == Some(&self.account.recovery_digest(&target.binding.id))
        {
            let changed = sqlx::query(
                "UPDATE target_recovery SET binding_digest=?
                 WHERE workspace_id=? AND user_id=? AND target_id=? AND operation_id=?
                 AND policy='legacy' AND binding_digest=?",
            )
            .bind(before.recovery_digest(&target.binding.id))
            .bind(&target.workspace)
            .bind(&target.owner)
            .bind(&target.id)
            .bind(&target.operation)
            .bind(&target.recovery.digest)
            .execute(&mut *tx)
            .await?;
            if changed.rows_affected() != 1 || !self.usable() {
                return Err(STALE);
            }
            tx.commit().await?;
            // A competing disconnect or logout after commit must still veto
            // publication of the principal.
            tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
            target = targets::lookup(&mut tx, user, &self.target.id).await?;
            target.binding.check(&app.cfg, &user.id)?;
        }
        let mut entries = app.hub.live.lock().map_err(|_| INTERNAL)?;
        let current = entries.get_mut(&target.id).ok_or(STALE)?;
        let mut slot = self.slot.lock().map_err(|_| INTERNAL)?;
        let mut sink = self.events.lock().map_err(|_| INTERNAL)?;
        let book = self.data.lock().map_err(|_| INTERNAL)?;
        if !std::ptr::eq(current.as_ref(), self)
            || !Hub::matches_attempt(self, &target)
            || app.draining.is_cancelled()
        {
            return Err(STALE);
        }
        // Discard all temporary account state. Keep only the transport
        // sequence and advance the revisions seen by existing WSS clients.
        let data = Arc::new(Mutex::new(Book {
            metrics: book.metrics.clone(),
            last_seq: book.last_seq,
            last_control_seq: book.last_control_seq,
            catalog: book.catalog.wrapping_add(1),
            preferences: book.preferences.wrapping_add(1),
            revision: book.revision.wrapping_add(1),
            ..Book::default()
        }));
        let mut next = principal(
            app,
            &target,
            self.transport.clone(),
            data.clone(),
            before,
            self.key_revision,
            empty,
        );
        next.verified_saved =
            self.verified_saved && self.target.saved_revision() == target.saved_revision();
        next.slot = Mutex::new(slot.take());
        self.login.0.store(CLOSED, Ordering::Release);
        let next = Arc::new(next);
        self.successor.set(next.clone()).map_err(|_| INTERNAL)?;
        self.closed.cancel();
        self.journal.disconnected(&self.target.id, &self.epoch);
        *sink = data;
        *current = next;
        self.wake();
        Err(STALE)
    }

    // A login announcement or a first named observation fences writes
    // immediately. The transport must stay readable to finish confirmation.
    pub(crate) fn require_writable(&self) -> Api<()> {
        if !self.usable() {
            return Err(STALE);
        }
        if self.login.pending() || self.identities.candidate().is_some() {
            return Err(rpc::ACCOUNT);
        }
        Ok(())
    }

    pub(crate) async fn read_identity(&self, app: &App, user: &User) -> Api<()> {
        if self.account != Account::LoggedOut {
            return self.private_identity(false).await;
        }
        let _guard = self.serial.write().await;
        self.confirm(app, user, rpc::Purpose::Private).await
    }

    pub(crate) fn first_login(&self) -> Option<&Arc<Live>> {
        self.successor.get()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn announcements_cannot_reopen_an_existing_account_or_authorize_a_second_login() {
        let login = Window::default();
        let notice = json!({"params":{"authMode":"chatgpt"}});
        assert!(!login.request(&notice));
        login.open(&Account::ApiKey);
        assert!(!login.request(&notice));
        login.open(&Account::Chat("a".into(), "w".into()));
        assert!(!login.request(&notice));
        login.open(&Account::LoggedOut);
        assert!(!login.request(&json!({"params":{"authMode":"apiKey"}})));
        assert!(login.request(&notice));
        assert!(login.pending());
        assert!(!login.request(&notice));
    }
}
