//! Confirmed release of the original subscription, without a history mutation.
use super::*;
use crate::{
    catalog::plan_release::Check,
    reads::{self, Reason},
    rpc::Rejection,
};

pub(super) async fn release(
    State(app): State<App>,
    user: User,
    Path((target, id)): Path<(String, String)>,
    axum::extract::RawQuery(query): axum::extract::RawQuery,
    body: Body,
) -> Submitted {
    if query.as_deref().is_some_and(|s| !s.is_empty()) {
        return Err(WriteFault::refused(Fault(
            StatusCode::UNPROCESSABLE_ENTITY,
            "WRITE_REJECTED",
            "请勿传入其他会话参数。",
        )));
    }
    submit(app, Ok(user), target, id, "plan_release", None, body).await
}

pub(super) fn parse(v: Value) -> Api<Value> {
    if v.as_object().is_none_or(|o| o.len() != 2)
        || v["confirmed"] != true
        || !v["expectedRevision"].as_str().is_some_and(|s| {
            s.len() == 64
                && s.bytes()
                    .all(|b| b.is_ascii_hexdigit() && !b.is_ascii_uppercase())
        })
    {
        return Err(crate::web::INVALID_BODY);
    }
    Ok(v)
}

pub(super) async fn apply(d: &Arc<Dispatch>, v: &Value) -> Api<()> {
    let l = &d.l;
    d.check_account().await?;
    let check = Check::new(l, &d.thread)?;
    let review = check.inspect(&d.app, &d.user).await?;
    if review.state != "ready" || review.revision.as_deref() != v["expectedRevision"].as_str() {
        return Err(STALE);
    }
    let guard = d.guard(move |d| {
        let _messages = d.app.journal.lanes.idle(d)?;
        let mut b = d.l.book()?;
        check.verify(&b)?;
        let t = b.threads.get_mut(&d.thread).ok_or(STALE)?;
        d.mark(false)?;
        t.begin_release();
        let instance = t.instance;
        b.releases.insert(
            d.thread.clone(),
            (
                instance,
                tokio::time::Instant::now() + std::time::Duration::from_secs(75),
            ),
        );
        b.changed();
        drop(b);
        d.l.wake();
        Ok(())
    });
    let (response, reason) = reads::observe(l.rpc.guarded(
        "thread/unsubscribe",
        json!({"threadId":d.thread}),
        Some(guard),
    ))
    .await;
    if response.is_err()
        && d.sent.load(Ordering::Acquire)
        && matches!(
            reason,
            Some(
                Reason::Rpc(Rejection::MethodNotFound | Rejection::InvalidMethodOrParams)
                    | Reason::ItemsUnavailable
            )
        )
    {
        d.sent.store(false, Ordering::Release);
        let mut b = l.book()?;
        if let Some(&(instance, _)) = b.releases.get(&d.thread)
            && let Some(t) = b.threads.get(&d.thread)
            && t.releasing
            && t.instance == instance
        {
            let verified = l.usable() && !b.scan.stale() && l.thread_scope.allows(&d.thread);
            b.releases.remove(&d.thread);
            let t = b.threads.get_mut(&d.thread).ok_or(STALE)?;
            t.releasing = false;
            t.attached = verified;
            t.version += 1;
            b.changed();
        }
    }
    if d.sent.load(Ordering::Acquire) {
        l.request_scan();
    }
    if !matches!(
        response?["status"].as_str(),
        Some("unsubscribed" | "notSubscribed" | "notLoaded")
    ) {
        return Err(STALE);
    }
    d.check_account().await
}
