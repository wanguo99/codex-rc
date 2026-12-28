//! Reconcile a single, fully paged account directory. A broken membership
//! page invalidates the scan, whereas a failed thread/read affects one row.
use super::*;
use crate::sessions::Book;

pub struct Report {
    pub added: usize,
    pub removed: usize,
    pub total: usize,
    pub unreadable: usize,
}

#[derive(Default)]
struct Snapshot {
    rows: Vec<(String, Value, Option<u64>)>,
    unreadable: HashSet<String>,
    materialized: HashSet<String>,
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

async fn verify(app: &App, user: &User, l: &Live) -> Api<()> {
    if l.target.manually_offline() {
        if crate::targets::get(app, user, &l.target.id).await? != l.target {
            return Err(STALE);
        }
        l.target.binding.check(&app.cfg, &user.id)?;
    } else if l.target.is_enrolling() {
        l.check_enrollment(app, user).await?;
    } else {
        l.check(app, user).await?;
    }
    if !l.usable() {
        return Err(STALE);
    }
    Ok(())
}

fn merge(book: &mut Book, snapshot: &Snapshot, before: &HashSet<String>) -> bool {
    let present: HashSet<_> = snapshot.rows.iter().map(|(key, _, _)| key).collect();
    let incomplete = !snapshot.unreadable.is_empty();
    let mut changed = book.scan_incomplete != incomplete;
    book.scan_incomplete = incomplete;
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

async fn refresh(app: &App, user: &User, l: &Live) -> Api<Report> {
    let (before, removals) = {
        let book = l.book()?;
        (known(&book), book.removals)
    };
    let snapshot = discover(l).await?;
    verify(app, user, l).await?;
    {
        let mut book = l.book()?;
        if merge(&mut book, &snapshot, &before) {
            l.wake();
        }
    }
    let mut unreadable = snapshot.unreadable.len();
    for (id, row, _) in snapshot.rows {
        if before.contains(&id) || l.book()?.removals != removals {
            continue;
        }
        verify(app, user, l).await?;
        if l.book()?.removals != removals {
            continue;
        }
        match attach(l, &id, &row, guard_active(l.closed.clone())).await {
            Err(NATIVE) if l.usable() => {
                unreadable += 1;
                let mut book = l.book()?;
                book.scan_incomplete = true;
                book.changed();
                l.wake();
            }
            result => result?,
        }
    }
    let book = l.book()?;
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

pub async fn scan(app: &App, user: &User, l: &Live) -> Api<Report> {
    let result = refresh(app, user, l).await;
    if matches!(result, Err(NATIVE | crate::rpc::LOST | crate::web::BUSY)) && l.usable() {
        let mut book = l.book()?;
        for id in book.threads.keys().cloned().collect::<Vec<_>>() {
            book.hide(&id);
        }
        book.scan_incomplete = true;
        book.changed();
        l.wake();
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
