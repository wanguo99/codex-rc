//! A historical lookup is only proof for one read. It never adds a Thread to
//! the live book and cannot grant permission to attach, send or approve.
use super::*;

pub(crate) enum Purpose {
    Transcript,
    Bookmark,
}

pub(crate) struct Scope<'a> {
    entry: &'a Live,
    id: &'a str,
    pub(super) removals: u64,
    attached: Option<uuid::Uuid>,
}

// The scan publishes an entry only after native directory and thread
// verification. An attachment in progress may already hold private callbacks.
fn verified(thread: &Thread) -> bool {
    thread.attached && thread.meta["status"]["type"] != "notLoaded" && sessions::root(&thread.meta)
}

impl Scope<'_> {
    pub(crate) fn check(&self) -> Api<()> {
        let book = self.entry.book()?;
        if !self.entry.usable()
            || book.removed_after(self.id, self.removals)
            || self.attached.is_some_and(|instance| {
                !book
                    .threads
                    .get(self.id)
                    .is_some_and(|thread| thread.instance == instance && verified(thread))
            })
        {
            return Err(STALE);
        }
        Ok(())
    }
}

fn saved(id: &str, purpose: Purpose) -> Value {
    let mut params = listing(
        match purpose {
            Purpose::Transcript => 40,
            Purpose::Bookmark => 1,
        },
        None,
    );
    params["useStateDbOnly"] = json!(true);
    params["includedThreadIds"] = json!([id]);
    params
}

pub(crate) async fn authorize<'a>(
    entry: &'a Live,
    id: &'a str,
    purpose: Purpose,
) -> Api<Scope<'a>> {
    entry.thread_scope.require(id)?;
    let scope = {
        let book = entry.book()?;
        Scope {
            entry,
            id,
            removals: book.removals,
            attached: book
                .threads
                .get(id)
                .filter(|t| verified(t))
                .map(|t| t.instance),
        }
    };
    match purpose {
        Purpose::Bookmark => entry.private_identity(true).await?,
        Purpose::Transcript => entry.identity().await?,
    }
    scope.check()?;
    if scope.attached.is_none() {
        let reply = entry.rpc.call("thread/list", saved(id, purpose)).await?;
        // A removal observed before this older response invalidates even
        // a positive state-database match.
        scope.check()?;
        let (rows, _) = catalog_page(&reply)?;
        match rows {
            [row] if row["id"] == id && sessions::root(row) => {}
            [] | [_] => return Err(MISSING),
            _ => return Err(NATIVE),
        }
    }
    Ok(scope)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn lookups_are_private_and_never_include_history_bodies() {
        for (purpose, limit) in [(Purpose::Transcript, 40), (Purpose::Bookmark, 1)] {
            let req = saved("opaque", purpose);
            assert_eq!(req["limit"], limit);
            assert_eq!(req["currentAccountOnly"], true);
            assert_eq!(req["useStateDbOnly"], true);
            assert_eq!(req["includedThreadIds"], json!(["opaque"]));
            assert_eq!(req["archived"], false);
        }
    }

    #[test]
    fn pending_or_not_loaded_is_not_an_attached_read() {
        let mut t = Thread::new(&json!({"id":"opaque","status":{"type":"idle"},"source":"cli"}));
        assert!(!verified(&t));
        t.attached = true;
        assert!(verified(&t));
        t.meta["status"]["type"] = json!("notLoaded");
        assert!(!verified(&t));
    }
}
