//! Target-scoped, explicitly confirmed single-key writes on the primary
//! connection. Fresh before/after observations use the isolated reader.
use super::*;
use crate::{
    catalog::plan_tool as config,
    reads::{self, Reason},
    rpc::Rejection,
};

pub(super) async fn patch(
    State(app): State<App>,
    user: User,
    Path(target): Path<String>,
    axum::extract::RawQuery(query): axum::extract::RawQuery,
    body: Body,
) -> Submitted {
    if query.as_deref().is_some_and(|q| !q.is_empty()) {
        return Err(WriteFault::refused(Fault(
            StatusCode::UNPROCESSABLE_ENTITY,
            "WRITE_REJECTED",
            "请勿传入其他配置参数。",
        )));
    }
    submit(
        app,
        Ok(user),
        target,
        String::new(),
        "plan_tool",
        None,
        body,
    )
    .await
}

pub(super) fn parse(fields: Value) -> Api<Value> {
    if fields.as_object().is_none_or(|f| f.len() != 3)
        || !fields["enabled"].is_boolean()
        || fields["confirmed"] != true
        || !fields["expectedRevision"].as_str().is_some_and(|s| {
            s.len() == 64
                && s.bytes()
                    .all(|b| b.is_ascii_hexdigit() && !b.is_ascii_uppercase())
        })
    {
        return Err(crate::web::INVALID_BODY);
    }
    Ok(fields)
}

pub(super) async fn apply(d: &Arc<Dispatch>, v: &Value) -> Api<()> {
    let l = &d.l;
    let on = v["enabled"].as_bool().ok_or(STALE)?;
    let path = config::file(l).ok_or(STALE)?;
    d.check_account().await?;
    d.validate().await?;
    let read = || {
        let active = d.clone();
        config::read_config(l, async move { active.validate().await })
    };
    let c = read().await?;
    d.validate().await?;
    if config::revision(&d.app, &d.user, l, &c).as_deref() != v["expectedRevision"].as_str() {
        return Err(STALE);
    }
    if c.user == Some(on) {
        return d.check_account().await;
    }
    let pin = path.clone();
    let guard = d.guard(move |x| {
        if config::file(&x.l).as_ref() != Some(&pin) {
            return Err(STALE);
        }
        x.mark(false)
    });
    let p = json!({"keyPath":"tools.update_plan.enabled","value":on,
        "mergeStrategy":"replace","expectedVersion":c.version});
    let (reply, error) = reads::observe(l.rpc.guarded("config/value/write", p, Some(guard))).await;
    // Only these native rejections prove that the setting was not written.
    if reply.is_err()
        && matches!(
            error,
            Some(Reason::Rpc(
                Rejection::MethodNotFound
                    | Rejection::InvalidMethodOrParams
                    | Rejection::ConfigVersionConflict
            ))
        )
    {
        d.sent.store(false, Ordering::Release);
    }
    let r = reply?;
    let version = r["version"].as_str().ok_or(STALE)?;
    if !matches!(r["status"].as_str(), Some("ok" | "okOverridden"))
        || r["filePath"] != path
        || c.version.as_deref() == Some(version)
        || !config::valid_version(version)
    {
        return Err(STALE);
    }
    d.validate().await?;
    let after = read().await?;
    if after.user != Some(on)
        || after.version.as_deref() != Some(version)
        || config::file(l) != Some(path)
    {
        return Err(STALE);
    }
    d.check_account().await?;
    d.validate().await
}
