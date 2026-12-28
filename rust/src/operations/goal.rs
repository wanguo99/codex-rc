//! Bind goal mutations to the existing durable per-thread operation lane.
use super::*;
use crate::{
    catalog::goal::{get, is_reference, revision},
    web::INVALID_BODY as BAD,
};

pub(super) async fn patch(
    State(app): State<App>,
    user: User,
    Path((target, thread)): Path<(String, String)>,
    body: Body,
) -> Submitted {
    submit(app, Ok(user), target, thread, "goal", None, body).await
}

fn hex(v: &Value, n: usize) -> bool {
    v.as_str().is_some_and(|s| {
        s.len() == n
            && s.bytes()
                .all(|b| b.is_ascii_hexdigit() && !b.is_ascii_uppercase())
    })
}

pub(super) fn parse(mut v: Value) -> Api<Value> {
    let fields = v.as_object().ok_or(BAD)?;
    if fields.keys().any(|k| {
        !matches!(
            k.as_str(),
            "change"
                | "replaceIfIdle"
                | "creationMode"
                | "expectedUpdatedAt"
                | "expectedRevision"
                | "expectedModeRevision"
                | "expectedProposalRevision"
                | "expectedSwitchRevision"
                | "objective"
                | "useAttachment"
        )
    }) {
        return Err(BAD);
    }
    let change = v["change"].as_str().ok_or(BAD)?;
    let create = change == "create";
    let edit = change == "edit";
    let proof = [
        "expectedModeRevision",
        "expectedProposalRevision",
        "expectedSwitchRevision",
    ];
    if !matches!(change, "create" | "edit" | "pause" | "resume" | "clear")
        || (if create {
            !v["expectedUpdatedAt"].is_null() || fields.contains_key("expectedRevision")
        } else {
            v["expectedUpdatedAt"].as_u64().is_none()
        })
        || (!v["expectedRevision"].is_null() && !hex(&v["expectedRevision"], 64))
        || (fields.contains_key("replaceIfIdle")
            && (!edit || v["replaceIfIdle"] != true || v["expectedRevision"].is_null()))
        || (fields.contains_key("creationMode")
            && (!create || !matches!(v["creationMode"].as_str(), Some("paused" | "start"))))
        || (proof.iter().any(|k| fields.contains_key(*k))
            && (!create
                || !hex(&v[proof[0]], 32)
                || !hex(&v[proof[1]], 64)
                || (fields.contains_key(proof[2]) && !hex(&v[proof[2]], 32))))
    {
        return Err(BAD);
    }
    let text = if create || edit {
        let text = v["objective"].as_str().ok_or(BAD)?.trim();
        if text.is_empty()
            || text.contains('\0')
            || is_reference(text)
            || text.chars().count() > 30_000
        {
            return Err(BAD);
        }
        Some(text.to_owned())
    } else if v["objective"].is_null() {
        None
    } else {
        return Err(BAD);
    };
    if text.as_ref().is_some_and(|s| s.chars().count() > 4000) {
        if v["useAttachment"] != true {
            return Err(BAD);
        }
    } else if fields.contains_key("useAttachment") {
        return Err(BAD);
    }
    // An absent revision was not part of the original operation fingerprint.
    let fields = v.as_object_mut().ok_or(BAD)?;
    if fields.get("expectedRevision").is_some_and(Value::is_null) {
        fields.remove("expectedRevision");
    }
    fields.entry("expectedUpdatedAt").or_insert(Value::Null);
    fields.insert("objective".into(), json!(text));
    Ok(v)
}

fn boundary(t: &Thread, activate: bool) -> Api<(uuid::Uuid, u64)> {
    if t.meta["status"]["type"] == "notLoaded" || (activate && t.input_mode() == Some("plan")) {
        return Err(STALE);
    }
    Ok((t.instance, t.goal_seq))
}

fn check_current(g: &Value, v: &Value, change: &str) -> Api<()> {
    let file = is_reference(g["objective"].as_str().ok_or(STALE)?);
    if g["updatedAt"] != v["expectedUpdatedAt"]
        || (!v["expectedRevision"].is_null() && v["expectedRevision"] != revision(g))
        || (file && (v["expectedRevision"].is_null() || matches!(change, "edit" | "resume")))
        || (change == "pause" && g["status"] != "active")
        || (change == "resume" && g["status"] != "paused")
    {
        return Err(STALE);
    }
    Ok(())
}

pub(super) async fn apply(d: &Arc<Dispatch>, v: &Value) -> Api<()> {
    let change = v["change"].as_str().ok_or(BAD)?;
    let create = change == "create";
    let activate = create || change == "resume";
    // These intents require extra native guards. Never silently perform a simpler edit.
    if v["creationMode"] == "start"
        || v["replaceIfIdle"] == true
        || v["useAttachment"] == true
        || !v["expectedModeRevision"].is_null()
    {
        return Err(STALE);
    }
    let (l, id) = (&d.l, &d.thread);
    l.thread_scope.require(id)?;
    let stamp = || boundary(l.book()?.attached_root(id).ok_or(STALE)?, activate);
    let pin = stamp()?;
    catalog::review(l, id).await?;
    if stamp()? != pin {
        return Err(STALE);
    }
    let current = get(l, id).await?;
    if stamp()? != pin || current.is_none() != create {
        return Err(STALE);
    }
    if let Some(g) = &current {
        check_current(g, v, change)?;
    }
    let mut args = json!({"threadId":id,"origin":"user"});
    let paused = v["creationMode"] == "paused";
    match change {
        "create" | "edit" => {
            args["objective"] = v["objective"].clone();
            if paused {
                args["status"] = json!("paused");
            }
        }
        "pause" => args["status"] = json!("paused"),
        "resume" => args["status"] = json!("active"),
        "clear" => (),
        _ => return Err(BAD),
    }
    let method = if change == "clear" {
        "thread/goal/clear"
    } else {
        "thread/goal/set"
    };
    d.validate().await?;
    let guard = d.guard(move |dispatch| {
        let book = dispatch.l.book()?;
        let t = book.attached_root(&dispatch.thread).ok_or(STALE)?;
        if boundary(t, activate)? != pin {
            return Err(STALE);
        }
        dispatch.mark(false)
    });
    let reply = l.rpc.guarded(method, args, Some(guard)).await?;
    d.validate().await?;
    let mut book = l.book()?;
    let t = book
        .attached_root(id)
        .filter(|t| t.instance == pin.0)
        .ok_or(STALE)?;
    let g = &reply["goal"];
    let confirmed = if change == "clear" {
        reply["cleared"] == true
    } else {
        g["threadId"] == *id
            && (!paused
                || (g["objective"] == v["objective"]
                    && g["status"] == "paused"
                    && (t.goal_seq == pin.1
                        || (t.goal_notice.is_some() && t.goal_notice == t.goal_identity(g)))))
    };
    if !confirmed {
        return Err(rpc::NATIVE);
    }
    book.changed();
    drop(book);
    l.wake();
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn long_objective_requires_explicit_confirmation_and_preserves_unicode() {
        for n in [4000, 4001, 30000, 30001] {
            let text = "🙂".repeat(n);
            let mut raw = json!({"change":"create","objective":format!("  {text}  ")});
            assert_eq!(parse(raw.clone()).is_ok(), n == 4000);
            for flag in [Value::Null, json!(false), json!("true"), json!(true)] {
                raw["useAttachment"] = flag.clone();
                let result = parse(raw.clone());
                if flag == true && (4001..=30000).contains(&n) {
                    assert_eq!(result.unwrap()["objective"], text);
                } else {
                    assert!(result.is_err());
                }
            }
        }
    }
}
