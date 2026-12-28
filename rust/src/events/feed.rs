//! Device-scoped reservations and one metadata-only task per active owner/workspace.
use super::OWNER_LIMIT;
use crate::web::{Api, App, DENIED, INTERNAL};
use serde::Serialize;
use std::{
    collections::HashMap,
    sync::{Arc, Mutex},
    time::Duration,
};
use tokio::sync::{Notify, watch};
use uuid::Uuid;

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
    wake: Arc<Notify>,
}

struct Page {
    owner: String,
    device: String,
    feed: Option<Feed>,
}

#[derive(Clone, Default)]
pub(crate) struct Watchers(Arc<Mutex<HashMap<Uuid, Page>>>);

pub(super) struct StreamLease {
    watchers: Watchers,
    page: Uuid,
}

impl Watchers {
    pub(crate) fn count(&self, owner: &str) -> Api<usize> {
        Ok(self
            .0
            .lock()
            .map_err(|_| INTERNAL)?
            .values()
            .filter(|page| page.owner == owner)
            .count())
    }

    pub(super) fn enter(&self, owner: &str, device: &str) -> Api<StreamLease> {
        let mut online = self.0.lock().map_err(|_| INTERNAL)?;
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
                feed: None,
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
        self.watchers
            .0
            .lock()
            .unwrap_or_else(|e| e.into_inner())
            .remove(&self.page);
    }
}

impl StreamLease {
    pub(super) fn subscribe(&self, app: &App, workspace: &str) -> Api<Listener> {
        self.join(workspace, |owner| Feed::start(app, owner, workspace))
    }

    fn join(&self, workspace: &str, start: impl FnOnce(&str) -> Feed) -> Api<Listener> {
        let mut pages = self.watchers.0.lock().map_err(|_| INTERNAL)?;
        let owner = &pages.get(&self.page).ok_or(INTERNAL)?.owner;
        let feed = pages
            .values()
            .filter(|p| p.owner == *owner)
            .filter_map(|p| p.feed.as_ref())
            .find(|f| f.workspace == workspace && f.latest.has_changed().is_ok())
            .cloned()
            .unwrap_or_else(|| start(owner));
        let mut latest = feed.latest.clone();
        latest.mark_unchanged();
        feed.wake.notify_one();
        pages.get_mut(&self.page).ok_or(INTERNAL)?.feed = Some(feed);
        Ok(latest)
    }
}

impl Feed {
    fn start(app: &App, owner: &str, workspace: &str) -> Self {
        let (sender, latest) = watch::channel(Arc::new(Versions::new()));
        let feed = Self {
            workspace: workspace.to_owned(),
            latest,
            wake: Arc::new(Notify::new()),
        };
        let hub = app.clone();
        let owner = owner.to_owned();
        let group = workspace.to_owned();
        let changes = app.hub.changes.subscribe();
        let wake = feed.wake.clone();
        app.workbenches.spawn(async move {
            tokio::select! {
                _ = hub.draining.cancelled() => {},
                _ = sender.closed() => {},
                _ = collect(&sender, &wake, changes, || snapshot(&hub, &owner, &group)) => {},
            }
        });
        feed
    }
}

// The worker never borrows a particular browser session, retains a Live,
// loads a transcript, verifies an account or starts discovery.
fn snapshot(app: &App, owner: &str, workspace: &str) -> Api<Versions> {
    let mut versions = Versions::new();
    for live in app.hub.owner_lives(owner, workspace)? {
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
                wake: Arc::new(Notify::new()),
            },
        )
    }

    #[tokio::test]
    async fn share_by_owner_and_workspace_until_last_page_exits() {
        let pages = Watchers::default();
        let first = pages.enter("one", "a").unwrap();
        let next = pages.enter("one", "b").unwrap();
        let tab = pages.enter("one", "b").unwrap();
        let other = pages.enter("two", "c").unwrap();
        let (tx, feed) = fixture("current");
        let a = first.join("current", |_| feed).unwrap();
        let mut b = next
            .join("current", |_| panic!("duplicate worker"))
            .unwrap();
        let (other_workspace, feed) = fixture("later");
        let c = tab.join("later", |_| feed).unwrap();
        let (other_owner, feed) = fixture("current");
        let d = other.join("current", |_| feed).unwrap();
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
