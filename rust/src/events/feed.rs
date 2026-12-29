//! Device-scoped reservations and one metadata-only task per active owner/workspace.
use super::OWNER_LIMIT;
use crate::auth::{SESSION_CHANGED, User};
use crate::web::{Api, App, DENIED, INTERNAL};
use serde::Serialize;
use std::{
    collections::HashMap,
    sync::{Arc, Mutex, RwLock},
    time::{Duration, Instant},
};
use tokio::sync::{Notify, watch};
use uuid::Uuid;

const VISIBLE: Duration = Duration::from_secs(45);
const RECHECK: Duration = Duration::from_secs(2);
const COALESCE: Duration = Duration::from_millis(100);

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub(super) struct Version {
    pub epoch: String,
    revision: u64,
    catalog_revision: u64,
    preferences_revision: u64,
}

pub(super) type Versions = HashMap<String, Version>;
type Listener = watch::Receiver<Arc<Versions>>;

#[derive(Clone)]
struct Feed {
    workspace: String,
    latest: Listener,
    appearance: watch::Sender<i64>,
    wake: Arc<Notify>,
    tick: Arc<Mutex<Instant>>,
}

struct Page {
    owner: String,
    device: String,
    // The shared feed has no authority. Keep the actual login on the page
    // that joined it, never on the owner's shared metadata.
    subscriber: Option<User>,
    feed: Option<Feed>,
    visible_until: Option<Instant>,
    tick: Instant,
}

#[derive(Clone, Default)]
pub(crate) struct Watchers {
    pages: Arc<Mutex<HashMap<Uuid, Page>>>,
    changes: watch::Sender<()>,
    preference_batch: Arc<RwLock<()>>,
}

fn active<'a>(pages: &'a HashMap<Uuid, Page>, owner: &str, workspace: &str) -> Option<&'a Feed> {
    pages.values().find_map(|p| p.active_feed(owner, workspace))
}

impl Page {
    fn active_feed(&self, owner: &str, workspace: &str) -> Option<&Feed> {
        self.feed.as_ref().filter(|f| {
            self.owner == owner && f.workspace == workspace && f.latest.has_changed().is_ok()
        })
    }
}

pub(super) struct StreamLease {
    watchers: Watchers,
    page: Uuid,
}

impl Watchers {
    pub(crate) fn observations(&self, now: Instant) -> Api<crate::monitor::Streams> {
        let stale = |tick| now.saturating_duration_since(tick) > Duration::from_secs(10);
        let pages = self.pages.lock().map_err(|_| INTERNAL)?;
        let mut stalled_feeds = std::collections::HashSet::new();
        for feed in pages.values().filter_map(|p| p.feed.as_ref()) {
            if feed.latest.has_changed().is_err() || stale(*feed.tick.lock().map_err(|_| INTERNAL)?)
            {
                stalled_feeds.insert(Arc::as_ptr(&feed.tick));
            }
        }
        Ok(crate::monitor::Streams {
            event_streams: pages.len(),
            stalled_streams: pages.values().filter(|p| stale(p.tick)).count(),
            stalled_feeds: stalled_feeds.len(),
        })
    }

    // A feed may also wake up on a timer or an unrelated native event.
    // Never let that snapshot split one committed multi-target order.
    pub(crate) fn preferences_committed(&self, lives: &[Arc<crate::connections::Live>]) {
        {
            let _batch = self
                .preference_batch
                .write()
                .unwrap_or_else(|e| e.into_inner());
            for live in lives {
                if let Ok(mut book) = live.book() {
                    book.preferences = book.preferences.wrapping_add(1);
                }
            }
        }
        for live in lives {
            live.wake();
        }
    }

    // Watch the membership of whole workspaces, not individual page pings,
    // upgrade reservations, or changes in document visibility.
    pub(crate) fn subscriptions(&self) -> watch::Receiver<()> {
        self.changes.subscribe()
    }

    pub(crate) fn subscribed(&self, owner: &str, workspace: &str) -> bool {
        self.pages
            .lock()
            .is_ok_and(|pages| active(&pages, owner, workspace).is_some())
    }

    pub(crate) fn watching(&self, page: Uuid, owner: &str, workspace: &str) -> bool {
        self.pages.lock().is_ok_and(|pages| {
            pages
                .get(&page)
                .and_then(|p| p.active_feed(owner, workspace))
                .is_some()
        })
    }

    /// Select a subscribed login, not merely another login of the same owner.
    /// Take the bounded snapshot before awaiting SQLite. Normally the first
    /// candidate is current, even when multiple tabs share the same feed.
    pub(crate) async fn scanner(
        &self,
        app: &App,
        owner: &str,
        workspace: &str,
    ) -> Api<Option<(Uuid, User)>> {
        let candidates: Vec<_> = self
            .pages
            .lock()
            .map_err(|_| INTERNAL)?
            .iter()
            .filter_map(|(&id, page)| {
                page.active_feed(owner, workspace)?;
                Some((id, page.subscriber.clone()?))
            })
            .collect();
        for (page, mut user) in candidates {
            match user.refresh_stream(app).await {
                Ok(()) if self.watching(page, owner, workspace) => return Ok(Some((page, user))),
                Ok(()) | Err(SESSION_CHANGED) => continue,
                Err(error) => return Err(error),
            }
        }
        Ok(None)
    }

    // Notification delivery consumes this in a later phase. No HTTP endpoint
    // exposes another tab's presence, and the device scope is never widened.
    #[allow(dead_code)]
    pub(crate) fn foreground(&self, owner: &str, device: &str, now: Instant) -> bool {
        self.pages.lock().is_ok_and(|pages| {
            pages.values().any(|page| {
                page.owner == owner
                    && page.device == device
                    && page.visible_until.is_some_and(|until| until > now)
                    && page
                        .feed
                        .as_ref()
                        .is_some_and(|f| f.latest.has_changed().is_ok())
            })
        })
    }

    pub(crate) fn appearance_changed(&self, owner: &str, workspace: &str, revision: i64) {
        let sender = self
            .pages
            .lock()
            .ok()
            .and_then(|pages| active(&pages, owner, workspace).map(|f| f.appearance.clone()));
        if let Some(sender) = sender {
            sender.send_if_modified(|last| {
                if revision <= *last {
                    return false;
                }
                *last = revision;
                true
            });
        }
    }

    pub(crate) fn count(&self, owner: &str) -> Api<usize> {
        Ok(self
            .pages
            .lock()
            .map_err(|_| INTERNAL)?
            .values()
            .filter(|page| page.owner == owner)
            .count())
    }

    pub(super) fn enter(&self, owner: &str, device: &str) -> Api<StreamLease> {
        let mut online = self.pages.lock().map_err(|_| INTERNAL)?;
        if online.len() >= 64
            || online.values().filter(|p| p.owner == owner).count() >= OWNER_LIMIT
            || online.values().filter(|p| p.device == device).count() >= 4
        {
            // A pre-upgrade capacity refusal (1013 in ASGI) is HTTP 403.
            return Err(DENIED);
        }
        let page = Uuid::new_v4();
        online.insert(
            page,
            Page {
                owner: owner.to_owned(),
                device: device.to_owned(),
                subscriber: None,
                feed: None,
                visible_until: None,
                tick: Instant::now(),
            },
        );
        Ok(StreamLease {
            watchers: self.clone(),
            page,
        })
    }
}

impl Drop for StreamLease {
    fn drop(&mut self) {
        // Each tab has its own slot even when devices coincide. Removing the
        // last listener wakes the corresponding worker's Sender::closed().
        let mut pages = self
            .watchers
            .pages
            .lock()
            .unwrap_or_else(|e| e.into_inner());
        if let Some(page) = pages.remove(&self.page)
            && let Some(feed) = page.feed
            && active(&pages, &page.owner, &feed.workspace).is_none()
        {
            drop(pages);
            self.watchers.changes.send_replace(());
        }
    }
}

impl StreamLease {
    pub(super) fn progress(&self) -> Api<()> {
        self.watchers
            .pages
            .lock()
            .map_err(|_| INTERNAL)?
            .get_mut(&self.page)
            .ok_or(INTERNAL)?
            .tick = Instant::now();
        Ok(())
    }

    pub(super) fn visibility(&self, visible: bool, now: Instant) -> Api<()> {
        let mut pages = self.watchers.pages.lock().map_err(|_| INTERNAL)?;
        let page = pages.get_mut(&self.page).ok_or(INTERNAL)?;
        page.visible_until = visible.then(|| now + VISIBLE);
        Ok(())
    }

    pub(super) fn subscribe(
        &self,
        app: &App,
        user: &User,
    ) -> Api<(Listener, watch::Receiver<i64>)> {
        self.join(&user.workspace, Some(user), |owner| {
            Feed::start(app, owner, &user.workspace)
        })
    }

    fn join(
        &self,
        workspace: &str,
        subscriber: Option<&User>,
        start: impl FnOnce(&str) -> Feed,
    ) -> Api<(Listener, watch::Receiver<i64>)> {
        let mut pages = self.watchers.pages.lock().map_err(|_| INTERNAL)?;
        let page = pages.get(&self.page).ok_or(INTERNAL)?;
        if page.feed.is_some()
            || subscriber.is_some_and(|user| {
                page.owner != user.id || page.device != user.device || user.workspace != workspace
            })
        {
            return Err(INTERNAL);
        }
        let existing = active(&pages, &page.owner, workspace);
        let feed = existing.cloned().unwrap_or_else(|| start(&page.owner));
        let first = existing.is_none();
        let mut latest = feed.latest.clone();
        latest.mark_unchanged();
        let appearance = feed.appearance.subscribe();
        feed.wake.notify_one();
        let page = pages.get_mut(&self.page).ok_or(INTERNAL)?;
        page.subscriber = subscriber.cloned();
        page.feed = Some(feed);
        drop(pages);
        if first {
            self.watchers.changes.send_replace(());
        }
        Ok((latest, appearance))
    }
}

impl Feed {
    fn start(app: &App, owner: &str, workspace: &str) -> Self {
        let (sender, latest) = watch::channel(Arc::new(Versions::new()));
        let feed = Self {
            workspace: workspace.to_owned(),
            latest,
            tick: Arc::new(Mutex::new(Instant::now())),
            wake: Arc::new(Notify::new()),
            appearance: watch::channel(0).0,
        };
        let hub = app.clone();
        let owner = owner.to_owned();
        let group = workspace.to_owned();
        let changes = app.hub.changes.subscribe();
        let wake = feed.wake.clone();
        let tick = feed.tick.clone();
        app.workbenches.spawn(async move {
            tokio::select! {
                _ = hub.draining.cancelled() => {},
                _ = sender.closed() => {},
                _ = collect(&sender, &wake, changes, || {
                    let data=snapshot(&hub,&owner,&group)?;
                    *tick.lock().map_err(|_|INTERNAL)?=Instant::now();
                    Ok(data)
                }) => {},
            }
        });
        feed
    }
}

// The worker never borrows a particular browser session, retains a Live,
// loads a transcript, verifies an account or starts discovery.
fn snapshot(app: &App, owner: &str, workspace: &str) -> Api<Versions> {
    let mut versions = Versions::new();
    let lives = app.hub.owner_lives(owner, workspace)?;
    let _batch = app
        .hub
        .watchers
        .preference_batch
        .read()
        .map_err(|_| INTERNAL)?;
    for live in lives {
        let book = live.book()?;
        versions.insert(
            live.target.id.clone(),
            Version {
                epoch: live.epoch.clone(),
                revision: book.last_control_seq,
                catalog_revision: book.catalog,
                preferences_revision: book.preferences,
            },
        );
    }
    Ok(versions)
}

async fn collect(
    sender: &watch::Sender<Arc<Versions>>,
    wake: &Notify,
    mut changes: watch::Receiver<u64>,
    snapshot: impl Fn() -> Api<Versions>,
) -> Api<()> {
    loop {
        tokio::select! {
            _ = wake.notified() => {},
            _ = tokio::time::sleep(RECHECK) => {},
            changed = changes.changed() => {
                changed.map_err(|_| INTERNAL)?;
                tokio::time::sleep(COALESCE).await;
                changes.borrow_and_update();
            }
        }
        // Even an unchanged version map can mean new text for a private
        // selection. Every page gets a wakeup, never a queue of deltas.
        if sender.send(Arc::new(snapshot()?)).is_err() {
            return Ok(());
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::atomic::{AtomicUsize, Ordering};
    use tokio::time::timeout;

    fn fixture(workspace: &str) -> (watch::Sender<Arc<Versions>>, Feed) {
        let (tx, latest) = watch::channel(Arc::new(Versions::new()));
        (
            tx,
            Feed {
                workspace: workspace.to_owned(),
                latest,
                tick: Arc::new(Mutex::new(Instant::now())),
                wake: Arc::new(Notify::new()),
                appearance: watch::channel(0).0,
            },
        )
    }

    #[test]
    fn subscriptions_track_first_and_last_join_independent_of_visibility() {
        let pages = Watchers::default();
        let mut signal = pages.subscriptions();
        let a = pages.enter("one", "device").unwrap();
        let b = pages.enter("one", "device").unwrap();
        assert!(!pages.subscribed("one", "w"));
        assert!(!signal.has_changed().unwrap());
        let (_tx, feed) = fixture("w");
        let _a = a.join("w", None, |_| feed).unwrap();
        assert!(signal.has_changed().unwrap());
        signal.borrow_and_update();
        assert!(pages.subscribed("one", "w"));
        assert!(!pages.subscribed("two", "w"));
        assert!(!pages.subscribed("one", "other"));
        let _b = b
            .join("w", None, |_| panic!("unexpected new feed"))
            .unwrap();
        let start = Instant::now();
        let visible =
            |seconds| pages.foreground("one", "device", start + Duration::from_secs(seconds));
        assert!(!visible(0));
        a.visibility(true, start).unwrap();
        assert!(visible(44));
        assert!(!visible(45));
        a.visibility(true, start + Duration::from_secs(20)).unwrap();
        assert!(visible(64));
        assert!(!visible(65));
        assert!(!pages.foreground("two", "device", start));
        assert!(!pages.foreground("one", "other", start));
        b.visibility(true, start).unwrap();
        a.visibility(false, start).unwrap();
        assert!(visible(1));
        drop(b);
        assert!(!visible(1));
        assert!(pages.subscribed("one", "w"));
        assert!(!signal.has_changed().unwrap());
        drop(a);
        assert!(signal.has_changed().unwrap());
        assert!(!pages.subscribed("one", "w"));
    }

    #[test]
    fn a_scan_cannot_borrow_another_tabs_subscription() {
        let watchers = Watchers::default();
        let first = watchers.enter("owner", "device").unwrap();
        let id = first.page;
        let next = watchers.enter("owner", "device").unwrap();
        let (sender, feed) = fixture("workspace");
        assert!(!watchers.watching(id, "owner", "workspace"));
        let _first = first.join("workspace", None, |_| feed).unwrap();
        let _next = next
            .join("workspace", None, |_| panic!("shared feed"))
            .unwrap();
        assert!(watchers.watching(id, "owner", "workspace"));
        assert!(!watchers.watching(id, "other", "workspace"));
        assert!(!watchers.watching(id, "owner", "other"));
        drop(first);
        assert!(watchers.subscribed("owner", "workspace"));
        assert!(!watchers.watching(id, "owner", "workspace"));
        assert!(watchers.watching(next.page, "owner", "workspace"));
        drop(sender);
        assert!(!watchers.watching(next.page, "owner", "workspace"));
    }

    #[test]
    fn subscriptions_fail_closed_on_worker_exit_and_lock_failure() {
        let pages = Watchers::default();
        let a = pages.enter("one", "device").unwrap();
        let (tx, feed) = fixture("w");
        let _a = a.join("w", None, |_| feed).unwrap();
        drop(tx);
        assert!(!pages.subscribed("one", "w"));
        let b = pages.enter("one", "device").unwrap();
        let (_tx, feed) = fixture("w");
        let _b = b.join("w", None, |_| feed).unwrap();
        assert!(pages.subscribed("one", "w"));
        let _ = std::panic::catch_unwind(|| {
            let _guard = pages.pages.lock().unwrap();
            panic!("simulated lock failure");
        });
        assert!(!pages.subscribed("one", "w"));
    }

    #[test]
    fn only_newer_committed_appearance_revisions_reach_the_same_active_group() {
        let pages = Watchers::default();
        let a = pages.enter("one", "device").unwrap();
        let b = pages.enter("one", "device").unwrap();
        let (_tx, feed) = fixture("w");
        let (_, mut revision) = a.join("w", None, |_| feed).unwrap();
        pages.appearance_changed("two", "w", 3);
        pages.appearance_changed("one", "other", 4);
        assert!(!revision.has_changed().unwrap());
        pages.appearance_changed("one", "w", 1);
        pages.appearance_changed("one", "w", 5);
        assert_eq!(*revision.borrow_and_update(), 5);
        pages.appearance_changed("one", "w", 4);
        pages.appearance_changed("one", "w", 5);
        assert!(!revision.has_changed().unwrap());
        let (_, joined) = b
            .join("w", None, |_| panic!("unexpected new feed"))
            .unwrap();
        assert_eq!(*joined.borrow(), 5);
        drop((a, b));
        let c = pages.enter("one", "device").unwrap();
        let (_tx, feed) = fixture("w");
        let (_, fresh) = c.join("w", None, |_| feed).unwrap();
        assert_eq!(*fresh.borrow(), 0);
    }

    #[tokio::test]
    async fn cancelling_a_visible_socket_releases_the_worker_and_device_lease() {
        let pages = Watchers::default();
        let page = pages.enter("owner", "device").unwrap();
        let (sender, feed) = fixture("workspace");
        let listeners = page.join("workspace", None, |_| feed).unwrap();
        let now = Instant::now();
        page.visibility(true, now).unwrap();
        assert!(pages.foreground("owner", "device", now));
        let task = tokio::spawn(async move {
            let _owned = (page, listeners);
            std::future::pending::<()>().await;
        });
        task.abort();
        assert!(task.await.unwrap_err().is_cancelled());
        timeout(Duration::from_secs(1), sender.closed())
            .await
            .unwrap();
        assert!(!pages.subscribed("owner", "workspace"));
        assert!(!pages.foreground("owner", "device", now));
        assert_eq!(pages.count("owner"), Ok(0));
    }

    #[tokio::test]
    async fn share_by_owner_and_workspace_until_last_page_exits() {
        let pages = Watchers::default();
        let first = pages.enter("one", "a").unwrap();
        let next = pages.enter("one", "b").unwrap();
        let tab = pages.enter("one", "b").unwrap();
        let other = pages.enter("two", "c").unwrap();
        let (tx, feed) = fixture("current");
        let (a, _) = first.join("current", None, |_| feed).unwrap();
        let (mut b, _) = next
            .join("current", None, |_| panic!("duplicate worker"))
            .unwrap();
        let (other_workspace, feed) = fixture("later");
        let (c, _) = tab.join("later", None, |_| feed).unwrap();
        let (other_owner, feed) = fixture("current");
        let (d, _) = other.join("current", None, |_| feed).unwrap();
        assert!(a.same_channel(&b));
        assert!(!b.same_channel(&c));
        assert!(!b.same_channel(&d));
        drop((a, first));
        tx.send(Arc::new(Versions::new())).unwrap();
        b.changed().await.unwrap();
        assert_eq!(pages.count("one"), Ok(2));
        drop((b, next));
        assert!(tx.is_closed());
        assert!(!other_workspace.is_closed());
        assert!(!other_owner.is_closed());
    }

    #[tokio::test]
    async fn one_slot_coalesces_bursts_and_skips_a_slow_pages_backlog() {
        let (signal, changes) = watch::channel(0);
        let (tx, mut fast) = watch::channel(Arc::new(Versions::new()));
        let mut slow = fast.clone();
        let reads = Arc::new(AtomicUsize::new(0));
        let count = reads.clone();
        let worker = tokio::spawn(async move {
            collect(&tx, &Notify::new(), changes, || {
                count.fetch_add(1, Ordering::Relaxed);
                Ok(Versions::new())
            })
            .await
        });
        for batch in 0..2 {
            for i in 1..=256 {
                signal.send(batch * 256 + i).unwrap();
            }
            timeout(Duration::from_secs(2), fast.changed())
                .await
                .unwrap()
                .unwrap();
        }
        assert_eq!(reads.load(Ordering::Relaxed), 2);
        assert!(Arc::ptr_eq(&fast.borrow(), &slow.borrow_and_update()));
        assert!(!slow.has_changed().unwrap());
        drop(signal);
        assert_eq!(worker.await.unwrap(), Err(INTERNAL));
    }
}
