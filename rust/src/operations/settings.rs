//! Model preferences apply only to subsequent turns. A missing tier and
//! an explicitly cleared tier are different actions in the journal.
use super::*;

pub(super) fn parse(fields: Value) -> Api<Value> {
    if fields.get("collaborationMode").is_some() {
        return collaboration::parse(fields);
    }
    let invalid = crate::web::INVALID_BODY;
    let map = fields.as_object().ok_or(invalid)?;
    if map.is_empty() {
        return Err(invalid);
    }
    for (key, value) in map {
        let range = match key.as_str() {
            "permissions" if map.len() == 1 => 1..=150,
            "model" => 1..=150,
            "effort" => 1..=80,
            "serviceTier" if value.is_null() => continue,
            "serviceTier" => 0..=80,
            _ => return Err(invalid),
        };
        if !value
            .as_str()
            .is_some_and(|s| range.contains(&s.chars().count()))
        {
            return Err(invalid);
        }
    }
    Ok(fields)
}

fn current(d: &Dispatch) -> Api<(uuid::Uuid, Value)> {
    d.l.thread_scope.require(&d.thread)?;
    let book = d.l.book()?;
    let thread = book.attached_root(&d.thread).ok_or(STALE)?;
    let summary = thread.summary();
    if summary["blockingAttention"] != false || thread.dispatching {
        return Err(STALE);
    }
    Ok((
        thread.instance,
        json!([
            summary["model"],
            summary["modelProvider"],
            thread.settings_seq
        ]),
    ))
}

fn permission_scope(d: &Dispatch) -> Api<(uuid::Uuid, String)> {
    d.l.thread_scope.require(&d.thread)?;
    let book = d.l.book()?;
    let t = book.attached_root(&d.thread).ok_or(STALE)?;
    if t.dispatching
        || !catalog::profiles::ready(&t.meta)
        || t.summary()["blockingAttention"] != false
    {
        return Err(STALE);
    }
    let cwd = t.meta["cwd"]
        .as_str()
        .filter(|v| !v.is_empty())
        .ok_or(STALE)?;
    Ok((t.instance, cwd.to_owned()))
}

async fn permission(d: &Arc<Dispatch>, name: &str) -> Api<()> {
    let checked = permission_scope(d)?;
    catalog::review(&d.l, &d.thread).await?;
    let Json(options) = catalog::profiles::permission_list(&d.l, &d.thread, true).await?;
    if !options["items"].as_array().is_some_and(|items| {
        items
            .iter()
            .any(|v| v["id"] == name && v["allowed"] == true)
    }) {
        return Err(STALE);
    }
    let latest = catalog::read(&d.l, &d.thread).await?;
    if latest["cwd"] != checked.1 || !catalog::profiles::ready(&latest) {
        return Err(STALE);
    }
    let guard = d.guard(move |current| {
        if permission_scope(current)? != checked {
            return Err(STALE);
        }
        current.mark(false)
    });
    d.l.rpc
        .guarded(
            "thread/settings/update",
            json!({"threadId":d.thread,"permissions":name}),
            Some(guard),
        )
        .await?;
    d.validate().await?;
    d.l.book()?.changed();
    d.l.wake();
    Ok(())
}

pub(super) async fn apply(d: &Arc<Dispatch>, fields: &Value) -> Api<()> {
    if fields.get("collaborationMode").is_some() {
        return collaboration::apply(d, fields).await;
    }
    if let Some(name) = fields["permissions"].as_str() {
        return permission(d, name).await;
    }
    let l = &d.l;
    let checked = current(d)?;
    catalog::review(l, &d.thread).await?;
    let items = catalog::models::list(l, checked.1[1].as_str()).await?;
    let meta = catalog::read(l, &d.thread).await?;
    if meta["status"]["type"] == "notLoaded"
        || meta["status"]["activeFlags"]
            .as_array()
            .is_some_and(|flags| !flags.is_empty())
        || meta["modelProvider"]
            .as_str()
            .is_some_and(|p| checked.1[1] != p)
    {
        return Err(STALE);
    }
    let name = fields["model"]
        .as_str()
        .or_else(|| meta["model"].as_str())
        .or_else(|| checked.1[0].as_str())
        .ok_or(STALE)?;
    let model = items.iter().find(|m| m["model"] == name).ok_or(STALE)?;
    for (field, choices, key) in [
        ("effort", "supportedReasoningEfforts", "reasoningEffort"),
        ("serviceTier", "serviceTiers", "id"),
    ] {
        if let Some(value) = fields[field].as_str()
            && !model[choices]
                .as_array()
                .is_some_and(|rows| rows.iter().any(|row| row[key] == value))
        {
            return Err(STALE);
        }
    }
    let mut params = fields.clone();
    params["threadId"] = json!(d.thread);
    let guard = d.guard(move |dispatch| {
        if current(dispatch)? != checked {
            return Err(STALE);
        }
        dispatch.mark(false)
    });
    l.rpc
        .guarded("thread/settings/update", params, Some(guard))
        .await
        .map(drop)
}

pub(super) async fn patch(
    State(app): State<App>,
    user: User,
    Path((target, thread)): Path<(String, String)>,
    body: Body,
) -> Submitted {
    let action = if body
        .as_ref()
        .is_ok_and(|Json(v)| v.get("permissions").is_some())
    {
        "permissions"
    } else {
        "settings"
    };
    submit(app, Ok(user), target, thread, action, None, body).await
}
