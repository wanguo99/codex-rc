//! A settings reply acknowledges the write. Only a matching native event
//! on this same attachment can confirm the requested collaboration mode.
use super::*;
use crate::{
    reads::{self, Reason},
    rpc::Rejection,
};
use std::time::Duration;

pub(super) fn parse(v: Value) -> Api<Value> {
    let bad = crate::web::INVALID_BODY;
    let map = v.as_object().ok_or(bad)?;
    let hex = |key: &str, n| {
        v[key].as_str().is_some_and(|s| {
            s.len() == n
                && s.bytes()
                    .all(|c| c.is_ascii_hexdigit() && !c.is_ascii_uppercase())
        })
    };
    if !matches!(v["collaborationMode"].as_str(), Some("default" | "plan"))
        || !hex("expectedModeRevision", 32)
        || map.keys().any(|k| {
            !matches!(
                k.as_str(),
                "collaborationMode" | "expectedModeRevision" | "expectedProposalRevision"
            )
        })
        || (map.contains_key("expectedProposalRevision")
            && (v["collaborationMode"] != "default" || !hex("expectedProposalRevision", 64)))
    {
        return Err(bad);
    }
    Ok(v)
}

#[derive(Clone)]
struct Switch {
    id: uuid::Uuid,
    from: Option<String>,
    revision: String,
    proposal: Option<String>,
    target: String,
    settings: u64,
    activity: u64,
}

impl Switch {
    fn check(&self, t: &Thread) -> Api<()> {
        if t.instance != self.id
            || (t.settings_seq, t.activity_seq) != (self.settings, self.activity)
            || !t.idle_mode(self.from.as_deref(), &self.revision)
            || self
                .proposal
                .as_ref()
                .is_some_and(|p| t.current_proposal(p).is_none())
        {
            return Err(STALE);
        }
        Ok(())
    }
    fn guard(&self, d: &Arc<Dispatch>, write: bool) -> Guard {
        let expected = self.clone();
        d.guard(move |a| {
            let book = a.l.book()?;
            expected.check(book.attached_root(&a.thread).ok_or(STALE)?)?;
            if write {
                a.mark(false)?;
            }
            Ok(())
        })
    }
}

struct Pending<'a>(&'a Dispatch, &'a Switch);
impl Drop for Pending<'_> {
    fn drop(&mut self) {
        let Self(d, s) = self;
        if d.sent.load(Ordering::Acquire)
            && let Ok(mut book) = d.l.book()
            && let Some(t) = book.threads.get_mut(&d.thread)
            && t.instance == s.id
            && t.settings_seq == s.settings
        {
            t.invalidate_mode(t.activity_seq != s.activity);
            book.changed();
            drop(book);
            d.l.wake();
        }
    }
}

pub(super) async fn apply(d: &Arc<Dispatch>, v: &Value) -> Api<()> {
    let (l, id) = (&d.l, &d.thread);
    let s = {
        let book = l.book()?;
        let t = book.attached_root(id).ok_or(STALE)?;
        let target = v["collaborationMode"].as_str().ok_or(STALE)?;
        let from = match (target, t.input_mode()) {
            ("plan", None) => None,
            ("plan", _) => Some("default".into()),
            _ => Some("plan".into()),
        };
        Switch {
            id: t.instance,
            from,
            revision: v["expectedModeRevision"].as_str().ok_or(STALE)?.into(),
            proposal: v["expectedProposalRevision"].as_str().map(str::to_owned),
            target: target.into(),
            settings: t.settings_seq,
            activity: t.activity_seq,
        }
    };
    let check = || s.check(l.book()?.attached_root(id).ok_or(STALE)?);
    check()?;
    catalog::review(l, id).await?;
    let scope =
        catalog::history::authorize(l, id, catalog::history::Purpose::Transcript, false).await?;
    if !catalog::profiles::supports_modes(l, &scope).await? {
        return Err(STALE);
    }
    check()?;
    let get = catalog::goal::get(l, id, s.guard(d, false));
    match reads::observe(get).await {
        (
            Err(rpc::NATIVE),
            Some(Reason::Rpc(Rejection::MethodNotFound | Rejection::GoalsDisabled)),
        ) if s.proposal.is_none() => (),
        (Err(e), _) => return Err(e),
        (Ok(Some(g)), _)
            if s.proposal.is_some()
                || !matches!(
                    g["status"].as_str(),
                    Some("paused" | "blocked" | "usageLimited" | "budgetLimited" | "complete")
                ) =>
        {
            return Err(STALE);
        }
        _ => (),
    }
    check()?;
    let latest = catalog::read(l, id).await?;
    {
        let book = l.book()?;
        let t = book.attached_root(id).ok_or(STALE)?;
        s.check(t)?;
        if !t.matches_idle_settings(&latest) {
            return Err(STALE);
        }
    }
    let args = json!({"threadId":id,"collaborationMode":{"mode":s.target,"settings":{
        "model":latest["model"],"reasoning_effort":latest["reasoningEffort"],"developer_instructions":null}}});
    let mut events = l.changes.subscribe();
    let _pending = Pending(d, &s);
    l.rpc
        .guarded("thread/settings/update", args, Some(s.guard(d, true)))
        .await?;
    tokio::time::timeout(Duration::from_secs(2), async {
        loop {
            {
                let mut book = l.book()?;
                let t = book
                    .threads
                    .get_mut(id)
                    .filter(|t| t.attached_as(id) && t.instance == s.id)
                    .ok_or(STALE)?;
                if t.activity_seq != s.activity {
                    return Err(STALE);
                }
                if t.settings_seq != s.settings {
                    if t.settings_seq != s.settings.wrapping_add(1)
                        || !t.confirm_mode(&s.target, &s.revision, &latest)
                    {
                        return Err(STALE);
                    }
                    return Ok(());
                }
            }
            tokio::select! {
                _=l.closed.cancelled()=>return Err(STALE),
                result=events.changed()=>result.map_err(|_|STALE)?,
            }
        }
    })
    .await
    .map_err(|_| STALE)??;
    d.validate().await
}
