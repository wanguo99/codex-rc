//! A live SSH transport belongs to one validated target, never to a browser tab.
//! Opening and replacing transports is serialized independently of the read API.
use crate::{
    auth::{self, Device, User},
    catalog,
    rpc::{self, Account, Rpc},
    sessions::Book,
    ssh::{self, Ssh},
    store::{id, now},
    targets::{self, Target},
    trust::{self, Os},
    vault::{self, Input, Proof},
    web::{Api, App, BAD, BUSY, DENIED, Fault, INTERNAL, STALE},
};
use axum::{
    Json, Router,
    extract::{Path, Query, State},
    http::StatusCode,
    routing::{delete, get, post},
};
use serde::Deserialize;
use serde_json::{Value, json};
use std::{
    collections::{HashMap, HashSet},
    sync::{
        Arc, Mutex,
        atomic::{AtomicBool, AtomicI64, Ordering},
    },
    time::Duration,
};
use tokio::{
    sync::{Notify, RwLock, watch},
    time::{Instant, sleep, timeout},
};
use tokio_util::sync::CancellationToken;

mod admission;
mod attempts;
mod durable;
mod initial;
mod login;
mod recovery;
use recovery::Round;
pub(crate) mod startup;

pub const OFFLINE: Fault = Fault(StatusCode::CONFLICT, "TARGET_OFFLINE", "请先连接运行环境。");

struct Failure {
    operation: Option<String>,
    code: &'static str,
}

#[derive(Default)]
pub struct Hub {
    pub(crate) metrics: Arc<crate::monitor::Counters>,
    pub(crate) watchers: crate::events::Watchers,
    admission: admission::Admission,
    startup: startup::Reads,
    submissions: tokio::sync::Mutex<()>,
    live: Mutex<HashMap<String, Arc<Live>>>,
    owner_tokens: Mutex<HashMap<String, CancellationToken>>,
    opening: Arc<Mutex<HashSet<String>>>,
    recovering: Arc<Mutex<HashSet<String>>>,
    errors: Mutex<HashMap<String, Failure>>,
    pub changes: watch::Sender<u64>,
}

type SessionBook = Arc<Mutex<Book>>;

/// The authenticated transport outlives the temporary principal only when
/// that same connection proves its first named login.
pub struct Transport {
    pub epoch: String,
    pub ssh: Arc<Ssh>,
    pub rpc: Rpc,
    events: Arc<Mutex<SessionBook>>,
    pub invalid: Arc<AtomicBool>,
    pub(crate) thread_scope: catalog::ThreadScope,
    rescan: Arc<Notify>,
    disconnected: CancellationToken,
    login: Arc<login::Window>,
}

pub struct Live {
    transport: Arc<Transport>,
    pub data: SessionBook,
    successor: std::sync::OnceLock<Arc<Live>>,
    pub target: Target,
    key_revision: Option<i64>,
    verified_saved: bool,
    slot: Mutex<Option<Arc<admission::Slot>>>,
    journal: Arc<crate::operations::Journal>,
    enrollment_empty: Option<bool>,
    // A label edit invalidates old selection tokens without replacing SSH.
    revision: AtomicI64,
    pub history: rpc::History,
    identities: rpc::Identities,
    pub(crate) advertisements: crate::catalog::usage::Cache,
    pub account: Account,
    pub scope: Option<String>,
    pub operation_scope: String,
    pub(crate) dismissals: crate::sessions::dismissals::StoreView,
    pub pages: crate::reads::Pages,
    pub(crate) long_pages: crate::tokens::LongPages,
    // Keep comparable HTTP cursors separate from SFTP breadcrumb eviction.
    pub(crate) positions: crate::tokens::LongPages,
    // Discovery and label changes replace shared state. Independent writes
    // use shared access, with thread-level exclusion in the durable journal.
    pub serial: RwLock<()>,
    pub(crate) manual_scan: Notify,
    pub(crate) initial_scan: CancellationToken,
    first_snapshot_deadline: Instant,
    pub closed: CancellationToken,
    pub changes: watch::Sender<u64>,
}

impl std::ops::Deref for Live {
    type Target = Transport;
    fn deref(&self) -> &Transport {
        &self.transport
    }
}

impl Drop for Live {
    fn drop(&mut self) {
        self.close();
    }
}
impl Live {
    /// All initial readers share one owner-liveness interval. No later
    /// request can restart the grace period or cause another scan.
    pub(crate) async fn first_snapshot(&self) -> Api<()> {
        tokio::select! {
            biased;
            _ = self.closed.cancelled() => Err(STALE),
            _ = self.initial_scan.cancelled() => Ok(()),
            _ = tokio::time::sleep_until(self.first_snapshot_deadline) => Ok(()),
        }
    }
    fn close(&self) {
        self.retire(false);
    }
    fn retire(&self, invalid: bool) {
        let mut slot = self.slot.lock().unwrap_or_else(|e| e.into_inner());
        if self.successor.get().is_some() {
            return;
        }
        if invalid {
            self.invalid.store(true, Ordering::Release);
        }
        self.disconnected.cancel();
        slot.take();
        self.rpc.closed.cancel();
        self.journal.disconnected(&self.target.id, &self.epoch);
    }
    pub fn revision(&self) -> i64 {
        self.revision.load(Ordering::Acquire)
    }
    fn authorized_key(&self, current: Option<&targets::Dedicated>) -> bool {
        self.key_revision.is_none_or(|revision| {
            current.is_some_and(|key| key.revision == revision)
                && self.target.dedicated.as_ref() == current
        })
    }
    pub fn matches(&self, other: &Target) -> bool {
        self.target.same_binding(other)
            && self.revision() == other.revision
            && self.authorized_key(other.dedicated.as_ref())
    }
    pub fn book(&self) -> Api<std::sync::MutexGuard<'_, Book>> {
        let mut book = self.data.lock().map_err(|_| INTERNAL)?;
        if book.expire() {
            self.wake();
        }
        Ok(book)
    }
    pub fn usable(&self) -> bool {
        !self.closed.is_cancelled()
            && !self.rpc.closed.is_cancelled()
            && !self.invalid.load(Ordering::Acquire)
    }
    pub fn invalidate(&self) {
        self.retire(true);
    }
    pub fn wake(&self) {
        wake(&self.changes)
    }
    pub(crate) fn request_scan(&self) {
        self.rescan.notify_one();
    }
    pub async fn identity(&self) -> Api<()> {
        self.verify_identity(rpc::Purpose::Operation, true).await
    }
    pub(crate) async fn account_plan(&self) -> Api<Option<String>> {
        if !self.usable() {
            return Err(STALE);
        }
        let (matched, plan) = self
            .identities
            .probe(&self.rpc, &self.account, rpc::Purpose::Operation, true)
            .await?;
        if !matched {
            self.invalidate();
            return Err(rpc::ACCOUNT);
        }
        if self.login.pending() {
            return Err(rpc::ACCOUNT);
        }
        self.usable().then_some(plan).ok_or(STALE)
    }
    pub(crate) async fn private_identity(&self, fresh: bool) -> Api<()> {
        self.verify_identity(rpc::Purpose::Private, fresh).await
    }
    /// The operation journal also supports explicitly logged-out and API-key
    /// epochs. Only private preferences require a durable account scope.
    pub(crate) fn latest_identity_matches(&self) -> bool {
        self.require_writable().is_ok() && self.identities.latest_matches()
    }
    pub(crate) fn latest_private_scope_matches(&self) -> bool {
        self.scope.is_some() && self.latest_identity_matches()
    }
    async fn verify_identity(&self, purpose: rpc::Purpose, fresh: bool) -> Api<()> {
        if !self.usable() {
            return Err(STALE);
        }
        // Missing or ambiguous data refuses this probe. Only a verified
        // mismatch can retire the existing account on this path.
        if !self
            .identities
            .verify(&self.rpc, &self.account, purpose, fresh)
            .await?
        {
            self.invalidate();
            return Err(rpc::ACCOUNT);
        }
        if !self.usable() {
            return Err(STALE);
        }
        if self.login.pending() {
            return Err(rpc::ACCOUNT);
        }
        Ok(())
    }
    pub async fn check(&self, app: &App, user: &User) -> Api<()> {
        let t = targets::get(app, user, &self.target.id).await?;
        t.binding.check(&app.cfg, &user.id)?;
        if !self.matches(&t) || t.manually_offline() || !self.usable() {
            return Err(STALE);
        }
        Ok(())
    }
    /// A published reader must still own this exact transport. check() alone
    /// is also used during discovery, before it enters the active registry.
    /// A label change alone may advance the revision on the same Live. Match
    /// the latest authorized binding and revision, never a stale Target clone.
    pub async fn recheck(&self, app: &App, user: &User) -> Api<()> {
        let target = targets::get(app, user, &self.target.id).await?;
        target.binding.check(&app.cfg, &user.id)?;
        if !app
            .hub
            .current(&target)?
            .is_some_and(|entry| std::ptr::eq(self, entry.as_ref()))
        {
            return Err(STALE);
        }
        Ok(())
    }
}

pub fn wake(changes: &watch::Sender<u64>) {
    changes.send_modify(|x| *x = x.wrapping_add(1));
}
struct Lease(Arc<Mutex<HashSet<String>>>, String);
impl Drop for Lease {
    fn drop(&mut self) {
        if let Ok(mut locks) = self.0.lock() {
            locks.remove(&self.1);
        }
    }
}

impl Hub {
    pub(crate) fn observations(&self) -> Api<crate::monitor::Targets> {
        let entries: Vec<_> = self
            .live
            .lock()
            .map_err(|_| INTERNAL)?
            .values()
            .cloned()
            .collect();
        let mut counts = crate::monitor::Targets {
            connecting_targets: self.admission.connecting()?,
            ..Default::default()
        };
        for live in entries {
            if live.usable() {
                let book = live.book()?;
                counts.online_targets += 1;
                counts.stale_scans += usize::from(book.scan.stale());
                counts.degraded_scans += usize::from(book.scan.degraded());
            } else {
                counts.degraded_targets += 1;
            }
        }
        Ok(counts)
    }

    // Exercise the real poisoned-registry shutdown path without a live SSH
    // target. Only the synthetic service owns this lock.
    #[cfg(test)]
    pub(crate) fn poison_owner_registry(&self) {
        let failure = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            let _owners = self.owner_tokens.lock().unwrap();
            panic!("synthetic registry failure");
        }));
        assert!(failure.is_err() && self.owner_tokens.is_poisoned());
    }

    /// The service owns only these clients. Never ask a daemon or a thread
    /// to stop, or turn a local shutdown into a manual disconnect.
    pub(crate) fn close(&self) -> bool {
        let mut owners = self.owner_tokens.lock().unwrap_or_else(|e| e.into_inner());
        for (_, stop) in owners.drain() {
            stop.cancel();
        }
        let mut connections = self.live.lock().unwrap_or_else(|e| e.into_inner());
        for (_, live) in connections.drain() {
            live.close();
        }
        !self.owner_tokens.is_poisoned() && !self.live.is_poisoned()
    }

    // Shared by current attempts of one Web owner, never by SSH endpoint.
    // A later authorized login obtains a fresh token after stop_user.
    fn owner_token(&self, subject: &str) -> Api<CancellationToken> {
        Ok(self
            .owner_tokens
            .lock()
            .map_err(|_| INTERNAL)?
            .entry(subject.to_owned())
            .or_default()
            .clone())
    }

    pub fn stop_user(&self, subject: &str) -> Api<()> {
        let mut owners = self.owner_tokens.lock().map_err(|_| INTERNAL)?;
        let mut live = self.live.lock().map_err(|_| INTERNAL)?;
        if let Some(token) = owners.remove(subject) {
            token.cancel();
        }
        live.retain(|_, connection| {
            if connection.target.owner == subject {
                connection.invalidate();
                false
            } else {
                true
            }
        });
        wake(&self.changes);
        Ok(())
    }

    fn lease(&self, id: &str) -> Api<Lease> {
        let mut locks = self.opening.lock().map_err(|_| INTERNAL)?;
        if !locks.insert(id.to_owned()) {
            return Err(BUSY);
        }
        Ok(Lease(self.opening.clone(), id.to_owned()))
    }
    /// A WSS reconnect or another browser login must never skip a pending
    /// delay. A fresh explicit connection has a different verified operation.
    fn recovery_slot(&self, t: &Target) -> Api<Lease> {
        let key = format!("{}:{}", t.id, t.operation.as_deref().ok_or(STALE)?);
        let mut locks = self.recovering.lock().map_err(|_| INTERNAL)?;
        if !locks.insert(key.clone()) {
            return Err(BUSY);
        }
        Ok(Lease(self.recovering.clone(), key))
    }
    fn error(&self, id: &str, operation: Option<&str>, code: &'static str) {
        if let Ok(mut errors) = self.errors.lock() {
            errors.insert(
                id.to_owned(),
                Failure {
                    operation: operation.map(str::to_owned),
                    code,
                },
            );
        }
        wake(&self.changes);
    }
    pub(crate) fn raw(&self, id: &str) -> Api<Option<Arc<Live>>> {
        Ok(self.live.lock().map_err(|_| INTERNAL)?.get(id).cloned())
    }
    /// Shared workbench metadata only. Each subscriber still checks the
    /// current grants, binding and exact live epoch before sending a frame.
    pub(crate) fn owner_lives(&self, owner: &str, workspace: &str) -> Api<Vec<Arc<Live>>> {
        Ok(self
            .live
            .lock()
            .map_err(|_| INTERNAL)?
            .values()
            .filter(|l| l.target.owner == owner && l.target.workspace == workspace && l.usable())
            .cloned()
            .collect())
    }
    pub fn current(&self, t: &Target) -> Api<Option<Arc<Live>>> {
        Ok(self.raw(&t.id)?.filter(|l| Self::matches_attempt(l, t)))
    }
    fn matches_attempt(l: &Live, t: &Target) -> bool {
        l.matches(t) && l.target.operation == t.operation && !t.manually_offline() && l.usable()
    }
    /// Publication holds the same locks in the same order. Do not combine
    /// an old epoch with a newer verification or expose a cancelled entry.
    fn snapshot(&self, t: &Target) -> Api<(Option<Arc<Live>>, Option<admission::Snapshot>)> {
        let entries = self.live.lock().map_err(|_| INTERNAL)?;
        let live = entries
            .get(&t.id)
            .filter(|l| Self::matches_attempt(l, t))
            .cloned();
        let pending = self.admission.snapshot(&t.id, t.operation.as_deref())?;
        Ok((live, pending))
    }
    fn remove(&self, id: &str, epoch: Option<&str>) -> Api<bool> {
        let mut entries = self.live.lock().map_err(|_| INTERNAL)?;
        if let Some(l) = entries.get(id)
            && epoch.is_none_or(|s| s == l.epoch)
        {
            l.close();
            entries.remove(id);
            wake(&self.changes);
            return Ok(true);
        }
        Ok(false)
    }
    pub(crate) fn phase<'a>(
        &self,
        id: &str,
        online: bool,
        operation: Option<&str>,
        last_error: Option<&'a str>,
    ) -> Api<(&'static str, Option<&'a str>)> {
        let pending = self.admission.snapshot(id, operation)?;
        self.display_phase(id, operation, online, pending.as_ref(), last_error)
    }

    fn display_phase<'a>(
        &self,
        id: &str,
        operation: Option<&str>,
        online: bool,
        pending: Option<&admission::Snapshot>,
        last_error: Option<&'a str>,
    ) -> Api<(&'static str, Option<&'a str>)> {
        if last_error == Some("manual_disconnect") {
            return Ok(("offline", None));
        }
        if online {
            return Ok(("online", None));
        }
        if let Some(attempt) = pending {
            return Ok((
                "connecting",
                if attempt.progress == Some("waiting") {
                    last_error
                } else {
                    None
                },
            ));
        }
        let err = self
            .errors
            .lock()
            .map_err(|_| INTERNAL)?
            .get(id)
            .filter(|error| error.operation.as_deref() == operation)
            .map(|error| error.code);
        Ok(match last_error.or(err) {
            Some(e) => ("failed", Some(e)),
            None => ("offline", None),
        })
    }

    pub(crate) fn online(&self, user: &User, item: &targets::Summary) -> Api<bool> {
        let Some(binding) = &item.binding_id else {
            return Ok(false);
        };
        Ok(self.raw(&item.id)?.is_some_and(|live| {
            live.target.owner == user.id
                && live.target.workspace == user.workspace
                && live.target.binding.id == *binding
                && live.target.operation == item.operation
                && live.revision() == item.revision
                && live.authorized_key(item.dedicated.as_ref())
                && live.usable()
        }))
    }

    pub(crate) fn summary(&self, user: &User, item: &targets::Summary) -> Api<Value> {
        if item.binding_id.is_none() {
            return Ok(item.view("offline"));
        }
        let (state, _) = self.phase(
            &item.id,
            self.online(user, item)?,
            item.operation.as_deref(),
            item.error.as_deref(),
        )?;
        Ok(item.view(state))
    }

    fn show(&self, t: &Target) -> Api<Value> {
        let (live, pending) = self.snapshot(t)?;
        let (state, error) = self.display_phase(
            &t.id,
            t.operation.as_deref(),
            live.is_some(),
            pending.as_ref(),
            t.error.as_deref(),
        )?;
        // Read the epoch and phase together. Once published the slot still
        // counts against capacity but its verification progress is private.
        let stage = pending.as_ref().filter(|_| state == "connecting");
        let epoch = live
            .as_ref()
            .map(|l| l.epoch.as_str())
            .or_else(|| stage.map(|row| row.epoch.as_str()));
        let mut result = t.status(state, epoch, error);
        result["progress"] = json!(stage.and_then(|row| row.progress));
        result["catalogEmpty"] = Value::Null;
        Ok(result)
    }
}

pub async fn live(app: &App, user: &User, target: &str, epoch: Option<&str>) -> Api<Arc<Live>> {
    let t = targets::get(app, user, target).await?;
    t.binding.check(&app.cfg, &user.id)?;
    let l = app.hub.current(&t)?.ok_or(OFFLINE)?;
    if epoch.is_some_and(|v| v != l.epoch) {
        return Err(STALE);
    }
    Ok(l)
}

#[derive(PartialEq, Clone, Copy)]
enum Mode {
    Enroll,
    Explicit,
    Login,
    Retry,
}

// A manual SSH verification can coexist with a change to the background
// recovery policy. All other fields, including the credentials, binding,
// operation and target version, must still agree with the original request.
fn same_verification(mut current: Target, expected: &Target, mode: Mode) -> bool {
    if mode == Mode::Explicit {
        current.recovery.clone_from(&expected.recovery);
    }
    current == *expected
}

async fn authorize(app: &App, user: &User, t: &Target, mode: Mode) -> Api<bool> {
    if app.stop.is_cancelled() {
        return Err(STALE);
    }
    if mode == Mode::Enroll {
        let mut tx = app.store.db.begin().await?;
        t.check_enrollment(&mut tx, user).await?;
        tx.commit().await?;
    } else if !same_verification(targets::get(app, user, &t.id).await?, t, mode) {
        return Err(STALE);
    }
    t.binding.check(&app.cfg, &user.id)
}

/// Keep a durable claim for this connection operation even if the client drops
/// the HTTP request while SSH is starting the daemon.
async fn claim_start(app: &App, user: &User, t: &Target, proof: &Proof, mode: Mode) -> Api<()> {
    let op = &proof.op;
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    if mode == Mode::Enroll {
        t.check_enrollment(&mut tx, user).await?;
    } else if !same_verification(targets::lookup(&mut tx, user, &t.id).await?, t, mode) {
        return Err(STALE);
    }
    proof.check_candidate(&mut tx, t).await?;
    if mode == Mode::Retry {
        if t.recovery.policy != "enabled" {
            return Err(DENIED);
        }
        let changed = sqlx::query(
            "UPDATE target_recovery SET start_claimed=1 WHERE user_id=? AND workspace_id=?
            AND target_id=? AND revision=? AND start_claimed=0 AND policy='enabled'
            AND operation_id=? AND generation=? AND next_at IS NULL",
        )
        .bind(&user.id)
        .bind(&user.workspace)
        .bind(&t.id)
        .bind(t.recovery.revision)
        .bind(op)
        .bind(&t.recovery.generation)
        .execute(&mut *tx)
        .await?;
        if changed.rows_affected() != 1 {
            return Err(STALE);
        }
    }
    let record = sqlx::query(
        "INSERT INTO audit(user_id,device_id,action,object_id,outcome,operation_id,created_at)
        SELECT ?,?,'daemon.start',?,'submitted',?,? WHERE NOT EXISTS
        (SELECT 1 FROM audit WHERE user_id=? AND action='daemon.start' AND operation_id=?)",
    )
    .bind(&user.id)
    .bind(&user.device)
    .bind(&t.id)
    .bind(op)
    .bind(now())
    .bind(&user.id)
    .bind(op)
    .execute(&mut *tx)
    .await?;
    if record.rows_affected() != 1 {
        return Err(STALE);
    }
    tx.commit().await?;
    Ok(())
}

async fn establish(
    app: &App,
    user: &User,
    t: &mut Target,
    proof: &Proof,
    mode: Mode,
    slot: &admission::Slot,
) -> Api<(Live, Arc<initial::InitialAccount>)> {
    let epoch = slot.epoch.clone();
    let alerts = app.alerts.clone();
    let notification_epoch = epoch.clone();
    let notification_owner = (t.owner.clone(), t.workspace.clone());
    authorize(app, user, t, mode).await?;
    let data = Arc::new(Mutex::new(Book {
        metrics: app.hub.metrics.clone(),
        ..Book::default()
    }));
    let closed = app.stop.child_token();
    let invalid = Arc::new(AtomicBool::new(false));
    let sink = Arc::new(Mutex::new(data.clone()));
    let events = sink.clone();
    let signals = app.hub.changes.clone();
    let changed = invalid.clone();
    let token = closed.clone();
    let journal = app.journal.clone();
    let target = t.id.clone();
    let rescan = Arc::new(Notify::new());
    let trigger = rescan.clone();
    let proof_window = Arc::new(initial::InitialAccount::default());
    let account_window = proof_window.clone();
    let login = Arc::new(login::Window::default());
    let announcement = login.clone();
    let (ssh, rpc) = timeout(Duration::from_secs(20), async {
        let ssh = Ssh::authenticate(&t.binding, &proof.credential, &app.cfg, &user.id).await?;
        if t.binding.local_identity(&app.cfg)? {
            ssh.verify_local_identity(&t.binding).await?;
        }
        authorize(app, user, t, mode).await?;
        slot.checking()?;
        let stream = match ssh.websocket(&t.binding, Duration::from_secs(5)).await {
            Ok(ws) => ws,
            Err(error) => {
                let allowed = matches!(mode, Mode::Enroll | Mode::Explicit | Mode::Login)
                    || (t.recovery.policy == "enabled" && !t.recovery.claimed);
                ssh.check_start(&t.binding, error, allowed).await?;
                authorize(app, user, t, mode)
                    .await
                    .map_err(|_| ssh::CHANGED)?;
                claim_start(app, user, t, proof, mode).await?;
                if mode == Mode::Retry {
                    t.recovery.claimed = true;
                }
                authorize(app, user, t, mode)
                    .await
                    .map_err(|_| ssh::CHANGED)?;
                slot.starting()?;
                let started = ssh.start(t.binding.pin.os).await;
                authorize(app, user, t, mode)
                    .await
                    .map_err(|_| ssh::CHANGED)?;
                started?;
                slot.checking()?;
                ssh.reopen(&t.binding).await?
            }
        };
        let rpc = Rpc::open(
            stream,
            &app.tasks.connections,
            &app.stop,
            move |frame, sequence| {
                // Keep evidence received before shutdown, but a detached transport
                // can no longer settle an interaction for a retired target.
                let Ok(current) = events.lock() else {
                    changed.store(true, Ordering::Release);
                    token.cancel();
                    return;
                };
                let Ok(mut book) = current.lock() else {
                    changed.store(true, Ordering::Release);
                    token.cancel();
                    return;
                };
                if token.is_cancelled() || !book.accept(&frame, sequence) {
                    return;
                }
                if matches!(
                    frame["method"].as_str(),
                    Some("thread/started" | "thread/unarchived")
                ) || book.needs_child_scan(&frame)
                {
                    // The event alone never authorizes attachment. Trigger the same
                    // loaded + current account intersection as periodic discovery.
                    trigger.notify_one();
                }
                if rpc::account_changed(&frame) {
                    if announcement.request(&frame) {
                        trigger.notify_one();
                        return;
                    }
                    if account_window.announced() {
                        // No thread is attached during the bounded read-only
                        // verification. Discard any early state but keep the
                        // transport fence across the account transition.
                        *book = Book {
                            metrics: book.metrics.clone(),
                            last_seq: sequence,
                            last_control_seq: sequence,
                            ..Book::default()
                        };
                        return;
                    }
                    changed.store(true, Ordering::Release);
                    token.cancel();
                    wake(&signals);
                    return;
                }
                let released = frame["params"]["threadId"]
                    .as_str()
                    .filter(|id| book.releases.contains_key(*id))
                    .map(str::to_owned);
                let notice = crate::notifications::Event::capture(&frame);
                if book.event(frame) {
                    if let Some(event) = notice {
                        alerts.record(
                            (&notification_owner.0, &notification_owner.1),
                            &target,
                            &notification_epoch,
                            &book,
                            event,
                        );
                    }
                    if released
                        .as_ref()
                        .and_then(|id| book.threads.get(id))
                        .is_some_and(|t| t.releasing && !t.quiet_release())
                    {
                        trigger.notify_one();
                    }
                    for (thread, submission) in book.resolved.drain(..) {
                        journal.resolved(&target, &thread, submission);
                    }
                    wake(&signals);
                }
            },
        )
        .await?;
        Ok::<_, Fault>((ssh, rpc))
    })
    .await
    .map_err(|_| rpc::INIT_TIMEOUT)??;
    let thread_scope = catalog::ThreadScope::new(Default::default());
    let (enrollment_empty, account) = proof_window
        .verify(app, user, t, mode, &rpc, &thread_scope)
        .await?;
    if closed.is_cancelled() {
        return Err(rpc::ACCOUNT);
    }
    // An SSH login alone cannot prove that the same native user is still
    // signed in. Check before attaching or publishing any thread.
    if matches!(mode, Mode::Retry | Mode::Login)
        && t.recovery.digest.as_ref() != Some(&account.recovery_digest(&t.binding.id))
    {
        return Err(rpc::ACCOUNT);
    }
    let transport = Arc::new(Transport {
        epoch,
        ssh: Arc::new(ssh),
        rpc,
        events: sink,
        invalid,
        thread_scope,
        rescan,
        disconnected: closed,
        login,
    });
    let key_revision = match proof.storage {
        vault::Storage::Dedicated { revision, .. } => Some(revision),
        _ => None,
    };
    let l = login::principal(
        app,
        t,
        transport,
        data,
        account,
        key_revision,
        enrollment_empty,
    );
    authorize(app, user, t, mode).await?;
    proof_window.check_publication(l.usable(), rpc::CATALOG_LOST)?;
    Ok((l, proof_window))
}

/// A verified connection replaces all previous identity-bound state atomically.
/// No lifetime is tied to a transient HTTP request or to a closed browser tab.
async fn connect(
    app: &App,
    user: &User,
    t: Target,
    proof: Proof,
    mode: Mode,
    round: Option<Round>,
) -> Api<Arc<Live>> {
    let attempt = attempts::admit(app, user, t, proof, mode, round).await?;
    verify(app, user, attempt).await
}

async fn verify(app: &App, user: &User, attempt: attempts::Pending) -> Api<Arc<Live>> {
    let _verification = app.hub.startup.observe(&attempt);
    // Keep the in-flight epoch visible until the terminal failure is durable.
    // Otherwise a concurrent status poll can observe a spurious offline gap.
    let _registration = attempt.slot.clone();
    let target = attempt.target.clone();
    let stopped = attempt.stopped.clone();
    let mode = attempt.mode;
    let mut result = publish(app, user, attempt).await;
    if matches!(result, Err(STALE))
        && mode == Mode::Retry
        && target.recovery.generation.is_some()
        && let Ok(current) = targets::get(app, user, &target.id).await
        && target.operation == current.operation
        && target.same_binding(&current)
        && target.recovery.generation != current.recovery.generation
    {
        result = Err(rpc::NATIVE);
    }
    if let Err(error) = &result
        && mode != Mode::Enroll
        && !stopped.is_cancelled()
        && !app.draining.is_cancelled()
    {
        attempts::failed(
            app,
            &target,
            Some(&user.device),
            *error,
            mode == Mode::Retry && transient(*error),
        )
        .await?;
    }
    result
}

async fn verify_permissions(
    app: &App,
    user: &User,
    expected: Target,
    mode: Mode,
    proof: &Proof,
) -> Api<()> {
    loop {
        sleep(Duration::from_secs(1)).await;
        if mode == Mode::Enroll {
            authorize(app, user, &expected, mode).await?;
        } else {
            let mut current = targets::get(app, user, &expected.id).await?;
            current.binding.check(&app.cfg, &user.id)?;
            // The only internal grant mutation while verifying is the one-way
            // start claim. Publication still compares the exact post-claim row.
            if mode == Mode::Retry && !expected.recovery.claimed {
                current.recovery.claimed = false;
            }
            if !same_verification(current.clone(), &expected, mode) {
                return Err(STALE);
            }
            if proof.candidate().is_some() {
                let mut db = app.store.db.acquire().await?;
                proof.check_candidate(&mut db, &current).await?;
            }
        }
    }
}

async fn publish(app: &App, user: &User, attempt: attempts::Pending) -> Api<Arc<Live>> {
    let attempts::Pending {
        target: mut t,
        proof,
        mode,
        round,
        slot,
        stopped,
    } = attempt;
    let cancelled = if mode == Mode::Enroll {
        auth::SESSION_CHANGED
    } else {
        STALE
    };
    let (mut l, proof_window) = tokio::select! {
        biased;
        _ = stopped.cancelled() => return Err(cancelled),
        _ = app.draining.cancelled() => return Err(cancelled),
        // A second device cannot take over an in-flight verification, even
        // if the SSH peer stalls before the next authorization checkpoint.
        error = verify_permissions(app,user,t.clone(),mode,&proof) => return Err(error.err().unwrap_or(STALE)),
        result = timeout(Duration::from_secs(25), establish(app, user, &mut t, &proof, mode,&slot)) =>
            result.map_err(|_| rpc::NATIVE)??,
    };
    authorize(app, user, &t, mode).await?;
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    user.validate(&mut tx, false).await?;
    if mode == Mode::Enroll {
        t.insert(&mut tx, user).await?
    } else {
        let current = targets::lookup(&mut tx, user, &t.id).await?;
        if !same_verification(current.clone(), &t, mode) {
            return Err(STALE);
        }
        t.recovery = current.recovery;
    }
    proof_window.check_publication(l.usable(), STALE)?;
    let verified = vault::save(app, &mut tx, &t, &proof).await?;
    attempts::verified(&mut tx, &t, &proof.op, mode).await?;
    if t.import_pending {
        if mode != Mode::Explicit {
            return Err(STALE);
        }
        // Compare the credential actually used with the selected revision
        // after promotion, before applying the usual password preference.
        // A one-off login must leave the saved credential unverified.
        let used = verified
            .as_deref()
            .map(targets::SavedRevision::Password)
            .or_else(|| l.key_revision.map(targets::SavedRevision::Dedicated));
        if used.is_some()
            && targets::lookup(&mut tx, user, &t.id)
                .await?
                .saved_revision()
                == used
        {
            let cleared = sqlx::query(
                "DELETE FROM restore_connection_checks
                 WHERE workspace_id=? AND user_id=? AND target_id=?",
            )
            .bind(&t.workspace)
            .bind(&t.owner)
            .bind(&t.id)
            .execute(&mut *tx)
            .await?;
            if cleared.rows_affected() != 1 {
                return Err(STALE);
            }
        }
    }
    if mode == Mode::Enroll {
        vault::audit(&mut tx, user, &t.id, "target.self_enroll").await?;
    } else if proof.candidate().is_some() {
        vault::audit(&mut tx, user, &t.id, "credential.rotate").await?;
    }
    // Keep the signed key on the live link for revocation checks. A
    // previously verified, still eligible password has priority for future
    // recovery even if the owner just tested the dedicated key explicitly.
    let verified = match (l.key_revision, t.saved_revision()) {
        (Some(_), Some(targets::SavedRevision::Password(version))) => Some(version.to_owned()),
        _ => verified,
    };
    let saved_key = l.key_revision.filter(|_| verified.is_none());
    l.verified_saved = verified.is_some() || saved_key.is_some();
    if l.verified_saved || t.recovery.revision > 0 || t.recovery.digest.is_some() {
        // A new credential version invalidates an extended grant. Continuing
        // the same recovery round keeps the sole daemon-start claim.
        let digest = l
            .verified_saved
            .then(|| l.account.recovery_digest(&t.binding.id));
        let retain = matches!(
            proof.storage,
            vault::Storage::Saved | vault::Storage::Dedicated { .. }
        ) && t.recovery.policy == "enabled"
            && t.recovery.password == verified
            && t.recovery.key_revision == saved_key
            && digest == t.recovery.digest;
        // Verifying a credential must not advance the owner's policy revision.
        // A change to the authorized proof pauses the existing extended grant.
        let policy = &t.recovery.policy;
        let revision = t.recovery.stored_revision();
        if mode == Mode::Retry && policy == "enabled" {
            // The claim already advanced the operation and step atomically.
            // Keep this generation and any one-time start across a short link.
            if !retain
                || t.recovery.operation.as_ref() != Some(&proof.op)
                || t.recovery.generation.is_none()
                || t.recovery.next.is_some()
            {
                return Err(STALE);
            }
        } else if policy == "enabled" && !retain {
            // A manual login with a different account or credential cannot
            // rewrite the owner's grant, even on a second successful login.
            sqlx::query(
                "UPDATE target_recovery SET operation_id=NULL,next_at=NULL
                         WHERE workspace_id=? AND user_id=? AND target_id=?",
            )
            .bind(&t.workspace)
            .bind(&t.owner)
            .bind(&t.id)
            .execute(&mut *tx)
            .await?;
        } else {
            sqlx::query("INSERT INTO target_recovery(workspace_id,user_id,target_id,policy,revision,
            binding_digest,password_revision,key_revision,operation_id,step,start_claimed) VALUES(?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(workspace_id,user_id,target_id) DO UPDATE SET policy=excluded.policy,
            revision=excluded.revision,binding_digest=excluded.binding_digest,password_revision=excluded.password_revision,
            key_revision=excluded.key_revision,operation_id=excluded.operation_id,step=excluded.step,start_claimed=excluded.start_claimed,
            generation=NULL,next_at=NULL")
            .bind(&t.workspace).bind(&user.id).bind(&t.id).bind(policy).bind(revision)
            .bind(digest).bind(verified).bind(saved_key).bind(&proof.op)
            .bind(0).bind(false).execute(&mut *tx).await?;
        }
    }
    l.target = targets::lookup(&mut tx, user, &t.id).await?;
    if stopped.is_cancelled() || app.draining.is_cancelled() {
        return Err(cancelled);
    }
    proof_window.check_publication(l.usable(), cancelled)?;
    tx.commit().await?;
    app.hub.errors.lock().map_err(|_| INTERNAL)?.remove(&t.id);
    let live = {
        // stop_user takes the same lock. If revocation committed while this
        // task was awaiting its commit, never publish the old transport.
        let mut entries = app.hub.live.lock().map_err(|_| INTERNAL)?;
        if stopped.is_cancelled() || app.draining.is_cancelled() {
            return Err(cancelled);
        }
        slot.published()?;
        l.slot = Mutex::new(Some(slot));
        let live = Arc::new(l);
        live.login.open(&live.account);
        if let Some(old) = entries.insert(t.id.clone(), live.clone()) {
            old.invalidate();
        }
        live
    };
    monitor(
        app.clone(),
        live.clone(),
        user.device.clone(),
        round,
        stopped,
    );
    live.wake();
    Ok(live)
}

fn background<F>(app: App, run: impl FnOnce(App) -> F)
where
    F: Future<Output = ()> + Send + 'static,
{
    let stop = app.stop.clone();
    let tasks = app.tasks.connections.clone();
    let job = run(app);
    tasks.spawn(async move {
        tokio::select! {
            biased;
            _ = stop.cancelled() => {}
            _ = job => {}
        }
    });
}

async fn active_owner(app: &App, t: &Target, preferred: &str) -> Api<User> {
    auth::active(
        &app.store.db,
        &t.owner,
        Device::Owner {
            workspace: &t.workspace,
            preferred: Some(preferred),
        },
    )
    .await
}

fn monitor(
    app: App,
    live: Arc<Live>,
    device: String,
    previous: Option<Round>,
    stopped: CancellationToken,
) {
    crate::operations::management::subscribe(&app, &live);
    crate::sessions::checklist::history::subscribe(&app, &live);
    // Never keep serving snapshots if the synchronization task was aborted.
    let watching = live.closed.clone().drop_guard();
    background(app, |app| async move {
        let _watching = watching;
        let start = Instant::now();
        let t = &live.target;
        let mut retryable = true;
        let mut failure = rpc::ACCOUNT;
        // Device liveness is independent of the five-second discovery
        // cadence, a busy writer, or a stalled native account/catalog read.
        let lost_owner = async {
            loop {
                let owner_check = Instant::now() + Duration::from_secs(1);
                // Expire old snapshots and hints even without readers. New
                // hints last 30 seconds, longer than this owner interval.
                // Earlier deadlines never delay or multiply owner checks.
                while Instant::now() < owner_check {
                    let expiry = match live.book() {
                        Ok(book) => book.next_expiry().unwrap_or(owner_check),
                        Err(error) => return error,
                    };
                    tokio::time::sleep_until(expiry.min(owner_check)).await;
                }
                if let Err(error) = live.book() {
                    break error;
                }
                let user = match active_owner(&app, t, &device).await {
                    Ok(user) => user,
                    Err(error) => break error,
                };
                // Even an idle password connection must lose its transport
                // when the owner grant or binding is revoked. A new label or
                // forgetting a password alone does not change that binding.
                match targets::get(&app, &user, &t.id).await {
                    Ok(current)
                        if t.same_binding(&current)
                            && live.authorized_key(current.dedicated.as_ref()) => {}
                    // Re-select a device if the checked session just changed.
                    Err(auth::SESSION_CHANGED) => continue,
                    _ => break STALE,
                }
            }
        };
        let discovery = async {
            let watches = &app.hub.watchers;
            let mut changes = watches.subscriptions();
            let subscribed = || watches.subscribed(&t.owner, &t.workspace);
            let mut first = true;
            let mut observing = false;
            loop {
                let initial = std::mem::take(&mut first);
                if !initial {
                    // The initial snapshot belongs to the connection. After
                    // that, only a subscribed owner may drive discovery.
                    let mut due = Instant::now() + Duration::from_secs(5);
                    loop {
                        changes.borrow_and_update();
                        let listening = subscribed();
                        let (degraded, retry) = match live.book() {
                            Ok(book) => (book.scan.degraded(), book.scan.retry()),
                            Err(_) => return,
                        };
                        if listening && !observing {
                            due = Instant::now();
                        }
                        observing = listening;
                        // Neither re-subscribing nor a stream of native events
                        // resets a failed scan's monotonic retry deadline.
                        tokio::select! {
                            _ = live.closed.cancelled() => return,
                            _ = live.rpc.closed.cancelled() => return,
                            result = changes.changed() => if result.is_err() {return},
                            _ = live.manual_scan.notified() => {
                                due = Instant::now() + Duration::from_secs(5);
                            }
                            _ = tokio::time::sleep_until(retry.unwrap_or(due)), if listening && !degraded => break,
                            _ = live.rescan.notified(), if listening && !degraded && retry.is_none() => {
                                due = due.min(Instant::now() + Duration::from_millis(100));
                            }
                        }
                    }
                    if !subscribed() {
                        observing = false;
                        continue;
                    }
                }
                let _guard = tokio::select! {
                    _ = live.rpc.closed.cancelled() => break,
                    serial = live.serial.write() => serial,
                };
                if !initial && !subscribed() {
                    observing = false;
                    continue;
                }
                // A manual scan could have changed health while we waited
                // for the same lock. Never dispatch early in that case.
                if !initial {
                    let Ok(book) = live.book() else { break };
                    if book.scan.degraded()
                        || book.scan.retry().is_some_and(|at| at > Instant::now())
                    {
                        continue;
                    }
                }
                let (source, user) = if initial {
                    match active_owner(&app, t, &device).await {
                        Ok(user) => (catalog::ScanSource::Initial, user),
                        Err(error) => {
                            failure = error;
                            retryable = false;
                            break;
                        }
                    }
                } else {
                    match watches.scanner(&app, &t.owner, &t.workspace).await {
                        Ok(Some((page, user))) => (catalog::ScanSource::Workbench(page), user),
                        Ok(None) => {
                            // An expired stream can outlive its login until the
                            // next feed wake. Do not spin on an overdue retry
                            // or block a manual scan while the lease retires.
                            drop(_guard);
                            observing = false;
                            tokio::select! {
                                _ = live.closed.cancelled() => return,
                                _ = live.rpc.closed.cancelled() => return,
                                result = changes.changed() => if result.is_err() {return},
                                _ = tokio::time::sleep(Duration::from_secs(1)) => {}
                            }
                            continue;
                        }
                        Err(error) => {
                            failure = error;
                            retryable = false;
                            break;
                        }
                    }
                };
                if let Err(error) = live.check(&app, &user).await {
                    if error == auth::SESSION_CHANGED {
                        // Re-select on the next pass. A logout between the two
                        // checks is not evidence that the target was revoked.
                        continue;
                    }
                    retryable = live.rpc.closed.is_cancelled();
                    if !retryable && !live.invalid.load(Ordering::Acquire) {
                        failure = error;
                        live.invalidate();
                    }
                    break;
                }
                // Stability is evaluated on actual transport loss. A normal
                // service restart must not mint a second daemon-start claim.
                let result = match live.confirm(&app, &user, rpc::Purpose::Operation).await {
                    // A failed read does not establish an account transition.
                    Err(rpc::ACCOUNT | rpc::NATIVE | rpc::LOST | BUSY) if live.usable() => {
                        // A failed identity probe during retry must consume a
                        // delay too, or the expired deadline would spin.
                        if (source == catalog::ScanSource::Initial || subscribed())
                            && let Ok(mut book) = live.book()
                        {
                            book.scan_failed("internal");
                            live.wake();
                        }
                        continue;
                    }
                    Err(error) => Err(error),
                    Ok(()) => match catalog::scan(&app, &user, &live, source).await {
                        Ok(_) => Ok(()),
                        // A first-login notice may arrive after the scan's
                        // preflight. Stop attaching and let confirm recheck it.
                        Err(rpc::ACCOUNT) if live.usable() => continue,
                        // Invalid directory pages hide the projection. They do
                        // not prove that the authenticated transport was lost.
                        Err(rpc::NATIVE | rpc::LOST | BUSY) if live.usable() => continue,
                        Err(STALE) if !initial && live.usable() => {
                            continue;
                        }
                        Err(error) => Err(error),
                    },
                };
                if result == Err(auth::SESSION_CHANGED) {
                    // The selected device may have retired during discovery.
                    // Never use it to attach. Re-check the owner from scratch.
                    continue;
                }
                if let Err(error) = result {
                    if let Some(error) = recovery::discovery_failure(
                        error,
                        live.rpc.closed.is_cancelled(),
                        live.invalid.load(Ordering::Acquire),
                    ) {
                        failure = error;
                        retryable = false;
                        live.invalidate();
                    }
                    break;
                }
            }
        };
        tokio::select! {
            biased;
            // Stop discovery immediately without cutting off a native write
            // that was already admitted before HTTPS began draining.
            _ = app.draining.cancelled() => {
                app.stop.cancelled().await;
                return;
            }
            // An account change must retire this epoch even while discovery
            // awaits a native reply. Manual disconnect removes the entry
            // itself, and ordinary transport loss leaves this token intact.
            _ = live.closed.cancelled() => {}
            error = lost_owner => {
                failure = error;
                retryable = false;
            }
            _ = discovery => {}
        }
        let lost_at = Instant::now();
        let invalid = live.invalid.load(Ordering::Acquire);
        let lost =
            !live.closed.is_cancelled() && !app.draining.is_cancelled() && retryable && !invalid;
        {
            let _slot = live.slot.lock().unwrap_or_else(|e| e.into_inner());
            if let Some(next) = live.successor.get() {
                // Only this supervisor can start the new scanner. Keep the
                // outage budget and the original owner cancellation token.
                monitor(app.clone(), next.clone(), device, previous, stopped);
                return;
            }
            // Prevent a late first login from taking ownership while this
            // supervisor removes the current epoch.
            live.closed.cancel();
        }
        let slot = app.hub.recovery_slot(t);
        if app.hub.remove(&t.id, Some(&live.epoch)).ok() != Some(true) {
            return;
        }
        if invalid || !retryable {
            let _ = attempts::failed(&app, t, Some(&device), failure, false).await;
            return;
        }
        if lost && let Ok(_slot) = slot {
            // The owner may have changed recovery policy while this link was
            // healthy. Bind the loss to the current grant on this exact link.
            let Ok(user) = active_owner(&app, t, &device).await else {
                return;
            };
            let Ok(target) = targets::get(&app, &user, &t.id).await else {
                return;
            };
            if !live.matches(&target) || t.operation != target.operation {
                return;
            }
            let round = Round::after_loss(
                previous,
                lost_at,
                lost_at.duration_since(start),
                target.recovery.policy == "enabled",
            );
            let reason = if round.exhausted() {
                recovery::EXHAUSTED
            } else {
                rpc::LOST
            };
            if attempts::failed(&app, &target, Some(&device), reason, !round.exhausted())
                .await
                .is_err()
                || round.exhausted()
            {
                return;
            }
            drop(live);
            let _ = recover(app, target, device, round, false, stopped).await;
        }
    });
}

async fn recover(
    app: App,
    original: Target,
    mut device: String,
    mut round: Round,
    restart: bool,
    stopped: CancellationToken,
) -> Api<()> {
    let extended = original.recovery.policy == "enabled";
    if !(original.can_restore() || extended && restart && original.extended_candidate()) {
        return Ok(());
    }
    let mut expected = original;
    if !restart {
        expected.error = Some(attempts::error_code(rpc::LOST).to_owned());
    }
    let mut reset = !restart && round.step == 0;
    let mut deferred = false;
    loop {
        if stopped.is_cancelled() || app.draining.is_cancelled() || round.exhausted() {
            return Ok(());
        }
        let user = active_owner(&app, &expected, &device).await?;
        // Serialize the last-operation check, schedule and wait registration
        // with manual admission. Never keep this lock across a deadline.
        let registration = app.hub.submissions.lock().await;
        let mut t = targets::get(&app, &user, &expected.id).await?;
        // A retry can reach the start claim and then lose the transport
        // before verification completes. The claim only moves forward.
        if extended && expected.recovery.generation.is_some() && t.recovery.claimed {
            expected.recovery.claimed = true;
        }
        if !t.same_recovery_grant(&expected)
            || t.recovery != expected.recovery
            || t.operation != expected.operation
            || t.error != expected.error
            || t.manually_offline()
            || app.hub.current(&t)?.is_some()
            || app
                .hub
                .admission
                .snapshot(&t.id, t.operation.as_deref())?
                .is_some()
        {
            return Ok(());
        }
        t.binding.check(&app.cfg, &user.id)?;
        let delay = if extended {
            let delay = durable::prepare(&app, &user, &mut t, reset, deferred).await?;
            reset = false;
            deferred = false;
            round.step = usize::try_from(t.recovery.step).map_err(|_| STALE)?;
            delay
        } else {
            round.delay(Instant::now())
        };
        let waiting = app.hub.admission.waiting(&t, &stopped)?;
        drop(registration);
        wake(&app.hub.changes);
        tokio::select! {
            _ = app.draining.cancelled() => return Ok(()),
            _ = waiting.stopped.cancelled() => return Ok(()),
            _ = sleep(delay) => {}
        }
        let user = active_owner(&app, &t, &device).await?;
        let current = targets::get(&app, &user, &t.id).await?;
        if current != t || app.hub.current(&current)?.is_some() {
            return Ok(());
        }
        current.binding.check(&app.cfg, &user.id)?;
        let mut proof = Input::restore(&app, &user, &current).await?;
        proof.op.insert_str(0, "recovery-");
        round.step = round.step.checked_add(1).ok_or(STALE)?;
        device.clone_from(&user.device);
        // Credential loading stays outside submissions. Once admitted, a
        // racing manual request observes the new attempt and reuses it.
        let Some(serial) = waiting.resume(&app.hub.submissions).await else {
            return Ok(());
        };
        let _lease = app.hub.lease(&t.id)?;
        let pending = attempts::admit(&app, &user, current, proof, Mode::Retry, Some(round)).await;
        drop(serial);
        let attempt = match pending {
            Ok(attempt) => attempt,
            Err(e) if e.0 == StatusCode::TOO_MANY_REQUESTS => {
                app.hub
                    .error(&t.id, t.operation.as_deref(), attempts::error_code(e));
                if !extended {
                    return Ok(());
                }
                expected = t;
                deferred = true;
                continue;
            }
            // Admission did not commit. The previous operation and any
            // persisted wait still belong to the preceding verification.
            Err(e) => return Err(e),
        };
        expected = attempt.target.clone();
        match verify(&app, &user, attempt).await {
            Ok(_) => return Ok(()),
            Err(_) if stopped.is_cancelled() => return Ok(()),
            Err(e) if transient(e) => {
                let code = attempts::error_code(e);
                expected.error = Some(code.to_owned());
                app.hub.error(&t.id, expected.operation.as_deref(), code);
            }
            Err(e) => return Err(e),
        }
    }
}

fn transient(e: Fault) -> bool {
    ssh::retryable(e) || e == rpc::LOST
}
pub fn upon_login(app: App, owner: String, device: String) {
    background(app, |app| async move {
        if let Ok(user) = auth::active(&app.store.db, &owner, Device::Login(&device)).await {
            restore(app, user);
        }
    });
}
pub fn restore(app: App, user: User) {
    let Ok(stopped) = app.hub.owner_token(&user.id) else {
        return;
    };
    background(app, |app| async move {
        let Ok(all) = targets::list(&app, &user).await else {
            return;
        };
        for t in all {
            if stopped.is_cancelled() || app.draining.is_cancelled() {
                return;
            }
            if !(t.login_candidate() || t.extended_candidate())
                || !matches!(app.hub.raw(&t.id), Ok(None))
            {
                continue;
            }
            if app.hub.admission.at_capacity() {
                break;
            }
            let Ok(slot) = app.hub.recovery_slot(&t) else {
                continue;
            };
            if t.extended_candidate() {
                resume_extended(app.clone(), t, user.device.clone(), slot);
                continue;
            }
            let Ok(lease) = app.hub.lease(&t.id) else {
                continue;
            };
            let Ok(proof) = Input::restore(&app, &user, &t).await else {
                continue;
            };
            // Enqueue one admitted target at a time. A slow remote handshake
            // must not hold up other verified targets on the same login.
            let pending = match attempts::admit(&app, &user, t.clone(), proof, Mode::Login, None)
                .await
            {
                Ok(pending) => pending,
                Err(error) => {
                    if transient(error) || error.0 == StatusCode::TOO_MANY_REQUESTS {
                        app.hub
                            .error(&t.id, t.operation.as_deref(), attempts::error_code(error));
                    }
                    continue;
                }
            };
            let actor = user.clone();
            background(app.clone(), |app| async move {
                let _guards = (lease, slot);
                // verify settles only the newly registered operation. Never
                // mark the preceding successful verification as failed.
                let target = pending.target.id.clone();
                let operation = pending.proof.op.clone();
                if matches!(verify(&app, &actor, pending).await, Err(INTERNAL)) {
                    app.hub
                        .error(&target, Some(&operation), "codex_verification");
                }
                wake(&app.hub.changes);
            });
        }
    });
}
fn resume_extended(app: App, t: Target, device: String, slot: Lease) {
    let Ok(stopped) = app.hub.owner_token(&t.owner) else {
        return;
    };
    background(app, |app| async move {
        let _slot = slot;
        let step = t.recovery.step.max(0) as usize;
        let _ = recover(app, t, device, Round::resume(step), true, stopped).await;
    });
}

pub async fn restart(app: &App) -> Api<()> {
    let owners: Vec<(String, String, String)> = sqlx::query_as(
        "SELECT user_id,workspace_id,target_id FROM target_recovery WHERE policy='enabled'",
    )
    .fetch_all(&app.store.db)
    .await?;
    for (owner, workspace, target) in owners {
        let Ok(user) = auth::active(
            &app.store.db,
            &owner,
            Device::Owner {
                workspace: &workspace,
                preferred: None,
            },
        )
        .await
        else {
            continue;
        };
        let Ok(t) = targets::get(app, &user, &target).await else {
            continue;
        };
        if !t.extended_candidate() {
            continue;
        }
        if let Ok(slot) = app.hub.recovery_slot(&t) {
            resume_extended(app.clone(), t, user.device.clone(), slot);
        }
    }
    Ok(())
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct Enrollment {
    label: String,
    address: String,
    port: u16,
    linux_user: Option<String>,
    windows_user: Option<String>,
    macos_user: Option<String>,
    confirmation_id: Option<String>,
    credential: Input,
}

async fn enroll(
    State(app): State<App>,
    user: User,
    axum::extract::OriginalUri(uri): axum::extract::OriginalUri,
    Json(form): Json<Enrollment>,
) -> Api<(StatusCode, Json<Value>)> {
    if !matches!(
        form.credential,
        Input::Password { .. } | Input::PrivateKey { .. }
    ) {
        return Err(BAD);
    }
    let (os, login) = match (
        uri.path().rsplit('/').next(),
        form.linux_user,
        form.windows_user,
        form.macos_user,
    ) {
        (Some("enroll-ssh"), Some(name), None, None) => (Os::Linux, name),
        (Some("enroll-windows-ssh"), None, Some(name), None) => (Os::Windows, name),
        (Some("enroll-macos-ssh"), None, None, Some(name)) => (Os::Macos, name),
        _ => return Err(BAD),
    };
    let addr =
        crate::config::address(&form.address, form.port).map_err(|_| crate::web::INVALID_BODY)?;
    if form.confirmation_id.is_some() {
        trust::require_first_use(&app, &user).await?;
    }
    let binding = trust::approve(&app, &user, addr, &login, os, form.confirmation_id)?;
    let mut t = Target::new(&user, binding, form.label)?;
    let mut tx = app.store.db.begin().await?;
    t.prepare(&mut tx, &user).await?;
    tx.commit().await?;
    let proof = form
        .credential
        .resolve(&app, &user, &t)
        .await
        .map_err(vault::enrollment_error)?;
    let l = connect(&app, &user, t, proof, Mode::Enroll, None)
        .await
        .map_err(ssh::enrollment_error)?;
    l.first_snapshot().await?;
    let mut view = app.hub.show(&l.target)?;
    view["catalogEmpty"] = json!(l.enrollment_empty);
    l.check(&app, &user).await?;
    Ok((StatusCode::CREATED, Json(view)))
}

async fn list(State(app): State<App>, user: User) -> Api {
    let items = targets::visible(&app, &user, None)
        .await?
        .iter()
        .map(|t| app.hub.summary(&user, t))
        .collect::<Api<Vec<_>>>()?;
    Ok(Json(json!({"items":items})))
}
async fn view(State(app): State<App>, user: User, Path(target): Path<String>) -> Api {
    let item = targets::visible(&app, &user, Some(&target))
        .await?
        .pop()
        .ok_or(Fault(StatusCode::NOT_FOUND, "HTTP_404", "运行环境不可用。"))?;
    Ok(Json(app.hub.summary(&user, &item)?))
}
async fn status(State(app): State<App>, user: User, Path(target): Path<String>) -> Api {
    let t = targets::get(&app, &user, &target).await?;
    let mut status = app.hub.show(&t)?;
    if status["state"] == "offline" && t.needs_import_verification(app.store.imported_python) {
        status["errorCode"] = json!("import_verification_required");
    }
    Ok(Json(status))
}
#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct Reconnect {
    operation_id: uuid::Uuid,
}
async fn reconnect(
    State(app): State<App>,
    user: User,
    Path(target): Path<String>,
    Json(form): Json<Reconnect>,
) -> Api<(StatusCode, Json<Value>)> {
    let t = targets::get(&app, &user, &target).await?;
    if attempts::seen(&app, &t, &form.operation_id.to_string()).await?
        || app.hub.current(&t)?.is_some()
        || app
            .hub
            .admission
            .epoch(&t.id, t.operation.as_deref())?
            .is_some()
    {
        return Ok((StatusCode::ACCEPTED, Json(app.hub.show(&t)?)));
    }
    let input = Input::saved(&t, form.operation_id)?;
    begin_target(app, user, t, input)
        .await
        .map_err(vault::restore_error)
}

async fn begin(
    State(app): State<App>,
    user: User,
    Path(target): Path<String>,
    Json(form): Json<Input>,
) -> Api<(StatusCode, Json<Value>)> {
    let t = targets::get(&app, &user, &target).await?;
    begin_target(app, user, t, form).await
}

async fn begin_target(
    app: App,
    user: User,
    t: Target,
    form: Input,
) -> Api<(StatusCode, Json<Value>)> {
    let target = t.id.clone();
    t.binding.check(&app.cfg, &user.id).map_err(|error| {
        if t.binding.pin.os == Os::Windows {
            return Fault(
                StatusCode::CONFLICT,
                "HTTP_409",
                "此 Windows 环境不在可信 SSH 范围内，或当前部署启用了独立 Socket 归属策略。",
            );
        }
        if error == trust::WINDOWS_CONFLICT {
            return error;
        }
        Fault(
            StatusCode::CONFLICT,
            "HTTP_409",
            "SSH 主机信任配置已变化，请核对当前公钥。",
        )
    })?;
    let operation = form.operation_id().to_string();
    // Only a retry of the currently displayed operation can reuse its
    // snapshot before credential validation. A prior operation still has to
    // present a valid revision, then the serialized check prevents replay.
    if t.operation.as_deref() == Some(operation.as_str()) {
        return Ok((StatusCode::ACCEPTED, Json(app.hub.show(&t)?)));
    }
    let proof = form.resolve(&app, &user, &t).await?;
    // Serialize admission separately from the SSH verification. While a
    // verification owns this target the original epoch is safe to return.
    let _serial = app.hub.submissions.lock().await;
    let current = targets::get(&app, &user, &target).await?;
    current.binding.check(&app.cfg, &user.id)?;
    if attempts::seen(&app, &current, &operation).await? {
        return Ok((StatusCode::ACCEPTED, Json(app.hub.show(&current)?)));
    }
    if app.hub.current(&current)?.is_some()
        || app
            .hub
            .admission
            .epoch(&target, current.operation.as_deref())?
            .is_some()
    {
        if proof.candidate() != app.hub.admission.candidate(&target)?.as_deref() {
            return Err(Fault(
                StatusCode::CONFLICT,
                "HTTP_409",
                "请先断开当前环境连接，再验证新密钥。",
            ));
        }
        return Ok((StatusCode::ACCEPTED, Json(app.hub.show(&current)?)));
    }
    if !current.same_manual_admission(&t) {
        return Err(STALE);
    }
    let lease = app.hub.lease(&target)?;
    let attempt = attempts::admit(&app, &user, current, proof, Mode::Explicit, None).await?;
    let snapshot = app.hub.show(&attempt.target)?;
    drop(_serial);
    let tasks = app.tasks.connections.clone();
    tasks.spawn(async move {
        let result = verify(&app, &user, attempt).await;
        drop(lease);
        wake(&app.hub.changes);
        if matches!(result, Err(INTERNAL)) {
            app.hub
                .error(&target, Some(&operation), "codex_verification");
        }
    });
    Ok((StatusCode::ACCEPTED, Json(snapshot)))
}

async fn cancel_rotation(
    State(app): State<App>,
    user: User,
    Path((target, candidate)): Path<(String, String)>,
) -> Api {
    // Serialize with admission, but never hold up an SSH verification.
    // Removing a candidate and promoting it compete in the same database.
    let _serial = app.hub.submissions.lock().await;
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    targets::lookup(&mut tx, &user, &target).await?;
    vault::remove_candidate(&mut tx, &target, &candidate).await?;
    vault::audit(&mut tx, &user, &target, "credential.cancel").await?;
    tx.commit().await?;
    app.hub.admission.cancel_candidate(&target, &candidate)?;
    wake(&app.hub.changes);
    Ok(Json(json!({"accepted":true})))
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct Disconnect {
    connection_epoch: Option<String>,
}
async fn disconnect(
    State(app): State<App>,
    user: User,
    Path(target): Path<String>,
    Json(form): Json<Disconnect>,
) -> Api {
    // Admission may still be waiting for SSH. Serialize only the short
    // registration boundary, not the entire network verification.
    let serial = app.hub.submissions.lock().await;
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    let t = targets::lookup(&mut tx, &user, &target).await?;
    let (current, pending) = app.hub.snapshot(&t)?;
    let epoch = current
        .as_ref()
        .map(|l| &l.epoch)
        .or_else(|| pending.as_ref().map(|p| &p.epoch));
    if form
        .connection_epoch
        .as_ref()
        .is_some_and(|expected| Some(expected) != epoch)
    {
        return Err(STALE);
    }
    if !t.manually_offline() {
        t.attempt(&mut tx, &id(), Some("manual_disconnect")).await?;
    }
    sqlx::query("UPDATE target_recovery SET operation_id=NULL,generation=NULL,step=0,next_at=NULL WHERE target_id=? AND user_id=?")
        .bind(&target).bind(&user.id).execute(&mut *tx).await?;
    sqlx::query(
        "INSERT INTO audit(user_id,device_id,action,object_id,outcome,created_at)
        VALUES(?,?,'target.disconnect',?,'success',?)",
    )
    .bind(&user.id)
    .bind(&user.device)
    .bind(&target)
    .bind(now())
    .execute(&mut *tx)
    .await?;
    tx.commit().await?;
    if let Some(attempt) = &pending {
        attempt.stopped.cancel();
    }
    if let Some(epoch) = epoch {
        app.hub.remove(&target, Some(epoch))?;
    }
    app.hub.errors.lock().map_err(|_| INTERNAL)?.remove(&target);
    wake(&app.hub.changes);
    drop(serial);
    status(State(app), user, Path(target)).await
}

#[derive(Deserialize)]
struct Forget {
    revision: uuid::Uuid,
}
async fn forget(
    State(app): State<App>,
    user: User,
    Path(target): Path<String>,
    Query(form): Query<Forget>,
) -> Api {
    // Deletion can win while an SSH verification waits on the remote host.
    // Its publication must still match this password revision. A healthy
    // transport keeps its epoch and the owner's recovery preference.
    let revision = form.revision.to_string();
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    let t = targets::lookup(&mut tx, &user, &target).await?;
    let removed = sqlx::query(
        "DELETE FROM target_passwords WHERE target_id=? AND binding_id=?
         AND user_id=? AND workspace_id=? AND revision=?",
    )
    .bind(&target)
    .bind(&t.binding.id)
    .bind(&user.id)
    .bind(&user.workspace)
    .bind(&revision)
    .execute(&mut *tx)
    .await?;
    if removed.rows_affected() != 1 {
        return Err(Fault(
            StatusCode::CONFLICT,
            "HTTP_409",
            "已保存密码已变化，请刷新。",
        ));
    }
    sqlx::query(
        "UPDATE target_recovery SET password_revision=NULL,operation_id=NULL,generation=NULL,
         step=0,next_at=NULL WHERE target_id=? AND user_id=? AND workspace_id=? AND password_revision=?")
        .bind(&target).bind(&user.id).bind(&user.workspace).bind(&revision).execute(&mut *tx).await?;
    vault::audit(&mut tx, &user, &target, "password.forget").await?;
    tx.commit().await?;
    Ok(Json(json!({"accepted":true})))
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct Rename {
    label: String,
    expected_revision: i64,
}
async fn rename(
    State(app): State<App>,
    user: User,
    Path(target): Path<String>,
    Json(form): Json<Rename>,
) -> Api {
    const CHANGED: Fault = Fault(
        StatusCode::CONFLICT,
        "HTTP_409",
        "环境名称已变化，请刷新后重试。",
    );
    if form.expected_revision < 1 {
        return Err(crate::web::INVALID_BODY);
    }
    let label = targets::label_text(&form.label)?;
    let owned = targets::get(&app, &user, &target).await?;
    let lease = app
        .hub
        .lease(&target)
        .map_err(|e| if e == BUSY { CHANGED } else { e })?;
    let current = app.hub.current(&owned)?;
    let _guard = match &current {
        Some(l) => Some(l.serial.write().await),
        None => None,
    };
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    let t = targets::lookup(&mut tx, &user, &target).await?;
    let changed = sqlx::query(
        "UPDATE targets SET label=?,config_revision=config_revision+1
        WHERE id=? AND workspace_id=? AND config_revision=?",
    )
    .bind(&label)
    .bind(&target)
    .bind(&user.workspace)
    .bind(form.expected_revision)
    .execute(&mut *tx)
    .await?;
    if changed.rows_affected() != 1 {
        return Err(CHANGED);
    }
    // The deployment's approval label is independent of the user's display name.
    sqlx::query(
        "INSERT INTO audit(user_id,device_id,action,object_id,outcome,created_at)
        VALUES(?,?,'target.rename',?,'success',?)",
    )
    .bind(&user.id)
    .bind(&user.device)
    .bind(&target)
    .bind(now())
    .execute(&mut *tx)
    .await?;
    tx.commit().await?;
    if let Some(l) = &current
        && l.matches(&t)
    {
        let mut book = l.book()?;
        l.revision.store(t.revision + 1, Ordering::Release);
        book.dismissed.clear();
        for thread in book.threads.values_mut() {
            thread.questions.restore(None);
        }
        for (_, thread) in book.held.values_mut() {
            thread.questions.restore(None);
        }
    }
    drop(lease);
    wake(&app.hub.changes);
    view(State(app), user, Path(target)).await
}

async fn remove(State(app): State<App>, user: User, Path(target): Path<String>) -> Api {
    let _lease = app.hub.lease(&target)?;
    let mut tx = app.store.db.begin_with("BEGIN IMMEDIATE").await?;
    targets::lookup(&mut tx, &user, &target).await?;
    sqlx::query("UPDATE targets SET status='disabled' WHERE id=? AND workspace_id=?")
        .bind(&target)
        .bind(&user.workspace)
        .execute(&mut *tx)
        .await?;
    sqlx::query("UPDATE approved_bindings SET enabled=0 WHERE target_id=? AND user_id=?")
        .bind(&target)
        .bind(&user.id)
        .execute(&mut *tx)
        .await?;
    for statement in [
        "DELETE FROM target_credentials WHERE target_id=?",
        "DELETE FROM target_grants WHERE target_id=?",
    ] {
        sqlx::query(statement)
            .bind(&target)
            .execute(&mut *tx)
            .await?;
    }
    sqlx::query(
        "INSERT INTO audit(user_id,device_id,action,object_id,outcome,created_at)
        VALUES(?,?,'target.remove',?,'success',?)",
    )
    .bind(&user.id)
    .bind(&user.device)
    .bind(&target)
    .bind(now())
    .execute(&mut *tx)
    .await?;
    tx.commit().await?;
    app.hub.remove(&target, None)?;
    app.hub.errors.lock().map_err(|_| INTERNAL)?.remove(&target);
    Ok(Json(json!({"accepted":true})))
}

pub fn routes() -> Router<App> {
    Router::new()
        .route("/targets", get(list).post(targets::claim::submit))
        .route("/approved-bindings", get(targets::panel::bindings))
        .route(
            "/environment-requests",
            get(targets::panel::requests).post(targets::proposal::submit),
        )
        .route(
            "/environment-requests/{request_id}",
            delete(targets::proposal::cancel),
        )
        .route("/targets/{target}", get(view).patch(rename).delete(remove))
        .route("/enroll-ssh", post(enroll))
        .route("/enroll-windows-ssh", post(enroll))
        .route("/enroll-macos-ssh", post(enroll))
        .route("/targets/{target}/status", get(status))
        .route(
            "/targets/{target}/credentials",
            get(vault::credentials).post(vault::generate),
        )
        .route(
            "/targets/{target}/credentials/rotate",
            post(vault::prepare_rotation),
        )
        .route(
            "/targets/{target}/credentials/candidates/{candidate_id}",
            delete(cancel_rotation),
        )
        .route("/targets/{target}/connect", post(begin))
        .route("/targets/{target}/reconnect", post(reconnect))
        .route("/targets/{target}/disconnect", post(disconnect))
        .route("/targets/{target}/recovery", post(recovery::configure))
        .route("/targets/{target}/saved-password", delete(forget))
}
