//! Reconcile a single, fully paged account directory. A broken membership
//! page invalidates the scan, whereas a failed thread/read affects one row.
use super::*;
use crate::sessions::Book;
use std::{sync::Arc, time::Duration};

const SCAN_TIMEOUT: Duration = Duration::from_secs(20);

#[derive(Copy, Clone, PartialEq, Eq)]
pub enum ScanSource {
    Initial,
    Manual,
    Workbench,
}

impl ScanSource {
    pub(super) fn check(self, app: &App, l: &Live) -> Api<()> {
        if !l.usable()
            || app.draining.is_cancelled()
            || (self == Self::Workbench
                && !app
                    .hub
                    .watchers
                    .subscribed(&l.target.owner, &l.target.workspace))
        {
            return Err(STALE);
        }
        Ok(())
    }

    pub(super) async fn verify(self, app: &App, user: &User, l: &Live) -> Api<()> {
        l.recheck(app, user).await?;
        self.check(app, l)
    }

    fn guard(self, app: &App, user: &User, l: &Arc<Live>, id: &str, removals: u64) -> Guard {
        let (state, actor, entry) = (app.clone(), user.clone(), l.clone());
        let (app, live, thread) = (app.clone(), l.clone(), id.to_owned());
        // Revalidate after the native writer dequeues the request. The last
        // synchronous check cannot call back into the RPC reader.
        Guard::checked(
            async move { self.verify(&state, &actor, &entry).await },
            move || {
                self.check(&app, &live)?;
                let book = live.book()?;
                if book.removed_after(&thread, removals)
                    || !book
                        .threads
                        .get(&thread)
                        .is_some_and(Thread::attachment_pending)
                {
                    return Err(STALE);
                }
                Ok(())
            },
        )
    }
}

pub struct Report {
    pub added: usize,
    pub removed: usize,
    pub total: usize,
    pub unreadable: usize,
}

#[derive(Default)]
struct Snapshot {
    spawns: children::Spawns,
    rows: Vec<(String, Value, Option<u64>)>,
    unreadable: HashSet<String>,
    materialized: HashSet<String>,
    malformed: bool,
}

fn prior<'a>(book: &'a Book, id: &str) -> Option<&'a Thread> {
    book.threads
        .get(id)
        .or_else(|| book.held.get(id).map(|(_, t)| t))
}

fn known(book: &Book) -> HashSet<String> {
    book.threads
        .keys()
        .chain(book.held.keys())
        .cloned()
        .collect()
}

async fn discover(l: &Live) -> Api<Snapshot> {
    let ids = loaded(l).await?;
    let mut snapshot = Snapshot::default();
    let mut allowed = BTreeSet::new();
    for chunk in ids
        .iter()
        .map(String::as_str)
        .collect::<Vec<_>>()
        .chunks(100)
    {
        for row in accessible(l, chunk, true).await? {
            let id = sessions::thread_id(&row["id"])?;
            snapshot.materialized.insert(id.to_owned());
            snapshot.spawns.observe(id, &row);
            if sessions::root(&row) {
                allowed.insert(id.to_owned());
            }
        }
    }
    // Directory membership must be complete before the first individual read.
    for id in ids {
        let version = {
            let book = l.book()?;
            let thread = prior(&book, &id);
            if !allowed.contains(&id)
                && (snapshot.materialized.contains(&id)
                    || !thread.is_some_and(|t| t.created_here && t.attached))
            {
                continue;
            }
            thread.map(|t| t.version)
        };
        let result = l
            .rpc
            .call("thread/read", json!({"threadId":id,"includeTurns":false}))
            .await;
        match result {
            Ok(mut result) => {
                let row = result
                    .get_mut("thread")
                    .map(Value::take)
                    .unwrap_or_default();
                if row["id"] != id || !sessions::metadata(&row) {
                    snapshot.unreadable.insert(id);
                    snapshot.malformed = true;
                } else if row["status"]["type"] != "notLoaded" && sessions::root(&row) {
                    snapshot.rows.push((id, row, version));
                }
            }
            Err(NATIVE) if l.usable() => {
                snapshot.unreadable.insert(id);
            }
            Err(err) => return Err(err),
        }
    }
    Ok(snapshot)
}

fn merge(book: &mut Book, snapshot: &Snapshot, before: &HashSet<String>) -> bool {
    let present: HashSet<_> = snapshot.rows.iter().map(|(key, _, _)| key).collect();
    let mut changed = false;
    for id in before {
        if snapshot.unreadable.contains(id) {
            changed |= book.threads.contains_key(id);
            book.hide(id);
        } else if !present.contains(id) {
            changed |= book.threads.remove(id).is_some();
            book.held.remove(id);
        } else if let Some((_, thread)) = book.held.remove(id) {
            book.threads.insert(id.clone(), thread);
            changed = true;
        }
        if snapshot.materialized.contains(id) {
            if let Some(t) = book.threads.get_mut(id) {
                t.created_here = false;
            }
            if let Some((_, t)) = book.held.get_mut(id) {
                t.created_here = false;
            }
        }
    }
    for (id, row, version) in &snapshot.rows {
        if let Some(t) = book.threads.get_mut(id)
            && Some(t.version) == *version
        {
            t.update(row);
            changed |= Some(t.version) != *version;
        }
    }
    if changed {
        book.changed();
    }
    changed
}

async fn refresh(app: &App, user: &User, l: &Arc<Live>, source: ScanSource) -> Api<Report> {
    source.verify(app, user, l).await?;
    let (before, removals) = {
        let book = l.book()?;
        (known(&book), book.removals)
    };
    let snapshot = discover(l).await?;
    source.verify(app, user, l).await?;
    {
        let mut book = l.book()?;
        if merge(&mut book, &snapshot, &before) {
            l.wake();
        }
    }
    let mut unreadable = snapshot.unreadable.len();
    let mut malformed = snapshot.malformed;
    // Earlier attachments spend the shared history allowance. Even when it
    // is exhausted, later roots must still receive their live subscription.
    let mut history = Duration::from_secs(4).min(SCAN_TIMEOUT / 4);
    let roots = snapshot.rows.iter().map(|(id, _, _)| id.clone()).collect();
    for (id, row, _) in snapshot.rows {
        if l.book()?.removed_after(&id, removals) {
            continue;
        }
        if l.book()?.releases.contains_key(&id) {
            continue;
        }
        if let Some(thread) = l.book()?.threads.get(&id) {
            if !thread.retry_ready() {
                unreadable += usize::from(!thread.attached);
                continue;
            }
        } else if before.contains(&id) {
            continue;
        }
        source.verify(app, user, l).await?;
        if l.book()?.removed_after(&id, removals) {
            continue;
        }
        let guard = source.guard(app, user, l, &id, removals);
        let started = tokio::time::Instant::now();
        let result = attach_inner(l, &id, &row, guard, Some(history)).await;
        history = history.saturating_sub(started.elapsed());
        match result {
            Ok(()) => {
                unreadable += usize::from(l.book()?.threads.get(&id).is_some_and(|t| !t.attached));
            }
            Err(NATIVE) if l.usable() => {
                unreadable += 1;
                malformed = true;
            }
            Err(STALE) if l.usable() && l.book()?.removed_after(&id, removals) => continue,
            result => result?,
        }
    }
    source.verify(app, user, l).await?;
    {
        let mut book = l.book()?;
        let paths = snapshot.spawns.paths(&book, &roots, removals);
        if book.replace_paths(paths) {
            l.wake();
        }
    }
    snapshot.spawns.replay(app, user, l, source).await?;
    source.verify(app, user, l).await?;
    let mut book = l.book()?;
    let partial = (unreadable > 0).then_some(if malformed {
        "invalid_response"
    } else {
        "partial"
    });
    if book.scanned(partial) {
        l.wake();
    }
    l.initial_scan.cancel();
    let after = known(&book);
    Ok(Report {
        added: book
            .threads
            .keys()
            .filter(|id| !before.contains(*id))
            .count(),
        removed: before.difference(&after).count(),
        total: book.threads.len(),
        unreadable,
    })
}

pub async fn scan(app: &App, user: &User, l: &Arc<Live>, source: ScanSource) -> Api<Report> {
    let bounded = tokio::time::timeout(SCAN_TIMEOUT, refresh(app, user, l, source));
    let (result, reason) = reads::observe(bounded).await;
    let (result, reason) = match result {
        Ok(outcome) => (outcome, reason),
        Err(_) => {
            reads::note(Some(reads::Reason::Timeout));
            (Err(NATIVE), Some(reads::Reason::Timeout))
        }
    };
    if matches!(result, Err(NATIVE | crate::rpc::LOST | crate::web::BUSY)) && l.usable() {
        source.check(app, l)?;
        let code = match reason {
            Some(reads::Reason::Timeout) => "timeout",
            Some(reads::Reason::Rpc(_) | reads::Reason::ItemsUnavailable) => "rpc_error",
            Some(reads::Reason::Transport) => "transport",
            _ if matches!(result, Err(NATIVE)) => "invalid_response",
            _ => "internal",
        };
        l.book()?.scan_failed(code);
        l.wake();
    }
    if source == ScanSource::Manual {
        // A manual failure changes the next retry. A success also unblocks
        // a supervisor that has exhausted its entire automatic budget.
        l.manual_scan.notify_one();
    }
    result
}

#[cfg(test)]
mod tests {
    use super::*;
    fn sample(id: &str) -> Value {
        json!({"id":id,"source":"cli","status":{"type":"idle"}})
    }

    #[test]
    fn metadata_is_checked_before_choosing_roots() {
        let id = "合".repeat(128);
        let mut row = sample(&id);
        row["source"] = json!({"custom":"tool"});
        assert!(sessions::valid(&row, &id));
        let summary = Thread::new(&row).summary();
        assert_eq!(summary["source"], "custom");
        assert_eq!(summary["cwd"], "");
        row["source"] = json!({"subAgent":"other"});
        assert!(!sessions::root(&row));
        assert!(catalog_page(&json!({"data":[row]})).is_ok());
        row["gitInfo"] = json!({"branch":false});
        assert!(catalog_page(&json!({"data":[row]})).is_err());
        assert!(!sessions::metadata(&sample(&"合".repeat(129))));
    }

    #[test]
    fn bad_reads_cannot_drop_or_renew_an_attachment() {
        let mut book = Book::default();
        let row = sample("live");
        let mut thread = Thread::new(&row);
        thread.attached = true;
        book.threads.insert("live".into(), thread);
        let before = known(&book);
        let mut snapshot = Snapshot::default();
        snapshot.unreadable.insert("live".into());
        assert!(merge(&mut book, &snapshot, &before));
        assert!(book.threads.is_empty());
        let until = book.held["live"].0;
        assert!(!merge(&mut book, &snapshot, &before));
        assert_eq!(book.held["live"].0, until);
        snapshot.unreadable.clear();
        snapshot.rows.push(("live".into(), row, None));
        assert!(merge(&mut book, &snapshot, &before));
        assert!(book.threads["live"].attached);
        book.hide("live");
        assert!(book.event(json!({"method":"thread/closed","params":{"threadId":"live"}})));
        assert!(known(&book).is_empty());
    }
}
