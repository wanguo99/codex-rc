//! A saved row or a pending attachment never grants input authority.
use super::*;

fn view(app: &App, user: &User, l: &Live, t: &Thread, pending: bool) -> Json<Value> {
    let version = t
        .attached
        .then(|| crate::tokens::input_version(app, user, l, t));
    Json(json!({
        "targetId":l.target.id, "epoch":l.epoch, "thread":t.summary(),
        "projectDirectoryVersion":crate::operations::directory_version(app, user, l, t),
        "attachmentPending":pending, "inputVersion":version,
        "serialMessages":t.attached, "quotaRecovery":null,
    }))
}

pub(super) async fn read(app: &App, user: &User, target: &str, id: &str, l: &Live) -> Api {
    let (removed, revision, retry) = {
        let book = l.book()?;
        let retry = if let Some(t) = book.threads.get(id) {
            if !l.usable() {
                return Err(STALE);
            }
            if !t.attached {
                // Only automatic attachment follows a verified live scan.
                // A saved resume's replay is private until it succeeds.
                if t.discovered() {
                    return Ok(view(app, user, l, t, t.attachment_pending()));
                }
                return Ok(view(app, user, l, &Thread::new(&t.meta), true));
            }
            let Some(turn) = t.quota_retry_turn() else {
                return Ok(view(app, user, l, t, false));
            };
            Some((turn.to_owned(), t.version))
        } else {
            None
        };
        (book.removals, l.revision(), retry)
    };
    if let Some((turn, version)) = retry {
        l.identity().await?;
        let hint = super::quota::recovery(l).await;
        l.identity().await?;
        live(app, user, target, Some(&l.epoch)).await?;
        let book = l.book()?;
        let t = book.threads.get(id).filter(|t| t.attached).ok_or(STALE)?;
        if !l.usable() || l.revision() != revision || book.removed_after(id, removed) {
            return Err(STALE);
        }
        let mut response = view(app, user, l, t, false);
        if version == t.version && t.quota_retry_turn() == Some(turn.as_str()) {
            response.0["quotaRecovery"] = json!(hint);
        }
        return Ok(response);
    }
    let mut params = listing(1, None);
    params["includedThreadIds"] = json!([id]);
    params["useStateDbOnly"] = json!(true);
    l.identity().await?;
    let page_data = l.rpc.call("thread/list", params).await?;
    let (rows, _) = catalog_page(&page_data)?;
    let [row] = rows else {
        return Err(if rows.is_empty() { MISSING } else { NATIVE });
    };
    if !sessions::root(row) || row["id"] != id {
        return Err(MISSING);
    }
    l.identity().await?;
    live(app, user, target, Some(&l.epoch)).await?;
    let book = l.book()?;
    if !l.usable()
        || l.revision() != revision
        || book.removed_after(id, removed)
        || book.threads.contains_key(id)
    {
        return Err(STALE);
    }
    let mut inert = row.clone();
    inert["status"] = json!({"type":"notLoaded"});
    inert["canAcceptDirectInput"] = json!(false);
    // A saved lookup during a catalog gap is never evidence of an active
    // attachment attempt. The release still fences manual input and resume.
    let pending = !book.releases.contains_key(id)
        && !book.scan.degraded()
        && (book.scan.stale() || l.serial.try_read().is_err());
    Ok(view(app, user, l, &Thread::new(&inert), pending))
}
