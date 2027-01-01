//! A missing cwd or patch may be filled only from the precise native item.
//! The request owns the cooldown. Revisions and live evidence revoke it.
use super::*;
use std::time::Duration;
use tokio::time::Instant;

// A successful metadata read cannot revalidate a quarantined request.
// The H091 read boundary maps NATIVE to TARGET_READ_UNAVAILABLE.
pub(super) fn require_unquarantined(book: &sessions::Book, id: &str) -> Api<()> {
    if book.held.contains_key(id) {
        return Err(NATIVE);
    }
    Ok(())
}

pub(super) async fn recover(app: &App, user: &User, l: &Live, id: &str) -> Api<()> {
    let keys = l.book()?.missing_contexts(id);
    for key in keys {
        l.recheck(app, user).await?;
        let retry = Instant::now() + Duration::from_secs(5);
        let (kind, args) = {
            let mut b = l.book()?;
            if !b.missing_contexts(id).contains(&key) {
                continue;
            }
            let req = b
                .threads
                .get_mut(id)
                .and_then(|t| t.pending.get_mut(&key))
                .ok_or(STALE)?;
            let Some(kind) = req.missing_evidence() else {
                continue;
            };
            let p = &req.params;
            l.thread_scope
                .require(sessions::thread_id(&p["threadId"])?)?;
            req.context_retry = Some(retry);
            (
                kind,
                json!({"threadId":p["threadId"],"turnId":p["turnId"],"itemIds":[p["itemId"]]}),
            )
        };
        let removals = l.book()?.removals;
        let request = HistoryRead::new("thread/items/read", args.clone())?;
        let result =
            tokio::time::timeout(Duration::from_secs(2), l.history.read(l, request, removals))
                .await;
        l.recheck(app, user).await?;
        let Ok(Ok(result)) = result else { continue };
        let Some(rows) = result["data"].as_array() else {
            continue;
        };
        let mut matching = rows.iter().filter(|entry| {
            let item = &entry["item"];
            entry["turnId"] == args["turnId"]
                && item["id"] == args["itemIds"][0]
                && item["type"] == kind
        });
        let Some(row) = matching.next().filter(|_| matching.next().is_none()) else {
            continue;
        };
        let mut b = l.book()?;
        require_unquarantined(&b, id)?;
        if b.attached_root(id).is_none() {
            return Err(STALE);
        }
        if b.threads
            .get_mut(id)
            .ok_or(STALE)?
            .fill_context(&key, retry, &row["item"])
        {
            b.changed();
            l.wake();
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn scan_quarantine_blocks_only_that_threads_detail() {
        let mut book = sessions::Book::default();
        book.threads
            .insert("root".into(), Thread::new(&json!({"id":"root"})));
        assert_eq!(require_unquarantined(&book, "root"), Ok(()));
        book.hide("root");
        assert_eq!(require_unquarantined(&book, "root"), Err(NATIVE));
        assert_eq!(require_unquarantined(&book, "other"), Ok(()));
    }
}
