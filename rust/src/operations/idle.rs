//! Idle-only replacement and activation share a narrow native tail and queue read.
use super::*;
use crate::rpc::HistoryRead;

#[derive(Clone)]
pub(super) struct Idle {
    pub(super) instance: uuid::Uuid,
    pub(super) version: String,
    pub(super) starts: u64,
    pub(super) goals: u64,
    pub(super) activity: u64,
    pub(super) settings: u64,
    pub(super) events: u64,
    input_at: Option<f64>,
    pub(super) tail: Option<String>,
    pub(super) mode: Option<String>,
    pub(super) revision: Option<String>,
    pub(super) model: Value,
    pub(super) replacing: bool,
}

impl Idle {
    pub(super) fn new(d: &Dispatch, t: &Thread, replacing: bool) -> Api<Self> {
        let info = t.summary();
        let point = Self {
            instance: t.instance,
            version: crate::tokens::input_version(&d.app, &d.user, &d.l, t),
            starts: t.turn_starts,
            goals: t.goal_seq,
            activity: t.activity_seq,
            settings: t.settings_seq,
            events: t.event_seq,
            input_at: t.last_input(),
            tail: t.last_turn().map(str::to_owned),
            mode: t.input_mode().map(str::to_owned),
            revision: info["modeRevision"].as_str().map(str::to_owned),
            model: json!([info["model"], info["reasoningEffort"]]),
            replacing,
        };
        point.check(t)?;
        Ok(point)
    }

    pub(super) fn check(&self, t: &Thread) -> Api<()> {
        if t.instance != self.instance
            || t.turn_starts != self.starts
            || t.goal_seq != self.goals
            || t.activity_seq != self.activity
            || t.settings_seq != self.settings
            || t.meta["status"]["type"] != "idle"
            || !t.can_input()
            || t.attachment_pending()
            || t.has_attention()
            || t.last_input() != self.input_at
            || t.projected_active().is_some()
            || t.input_mode() == Some("plan")
            || t.input_mode() != self.mode.as_deref()
            || t.event_seq != self.events
            || (!self.replacing
                && (!t.idle_mode(self.mode.as_deref(), self.revision.as_deref().ok_or(STALE)?)
                    || t.last_turn() != self.tail.as_deref()))
        {
            return Err(STALE);
        }
        Ok(())
    }

    pub(super) fn current(&self, d: &Dispatch) -> Api<()> {
        let _lane = d.app.journal.lanes.idle(d)?;
        let book = d.l.book()?;
        if book.scan.stale() {
            return Err(STALE);
        }
        self.check(book.attached_root(&d.thread).ok_or(STALE)?)
    }

    pub(super) fn guard(&self, d: &Arc<Dispatch>) -> Guard {
        let point = self.clone();
        d.guard(move |d| point.current(d))
    }

    pub(super) async fn verify(
        &self,
        d: &Arc<Dispatch>,
        check_tail: bool,
        prior: &std::sync::OnceLock<Option<String>>,
    ) -> Api<()> {
        let (l, id) = (&d.l, &d.thread);
        self.current(d)?;
        if check_tail {
            let page = l
                .rpc
                .guarded(
                    "thread/turns/list",
                    json!({"threadId":id,"limit":1,"itemsView":"notLoaded","sortDirection":"desc"}),
                    Some(self.guard(d)),
                )
                .await?;
            let (rows, next) = catalog::page(&page)?;
            let tail = match rows {
                [] if next.is_none() => None,
                [row]
                    if matches!(
                        row["status"].as_str(),
                        Some("completed" | "failed" | "interrupted")
                    ) =>
                {
                    Some(ident(&row["id"])?.to_owned())
                }
                _ => return Err(STALE),
            };
            if ((!self.replacing || self.tail.is_some()) && tail != self.tail)
                || prior.get_or_init(|| tail.clone()) != &tail
            {
                return Err(STALE);
            }
            self.current(d)?;
            let (active, point) = (d.clone(), self.clone());
            let request = HistoryRead::new("thread/queue/list", json!({"threadId":id,"limit":1}))?
                .with_check(async move {
                    active.validate().await?;
                    point.current(&active)
                });
            let removed = l.book()?.removals;
            let result = l.history.read(l, request, removed).await?;
            if !matches!(catalog::page(&result)?, ([], None)) {
                return Err(STALE);
            }
            self.current(d)?;
        }
        let latest = catalog::read(l, id).await?;
        let book = l.book()?;
        let t = book.attached_root(id).ok_or(STALE)?;
        self.check(t)?;
        if latest["status"]["type"] != "idle"
            || latest["canAcceptDirectInput"] != true
            || !catalog::profiles::ready(&latest)
            || (!self.replacing && !t.matches_idle_settings(&latest))
            || (self.replacing
                && !latest["collaborationMode"].is_null()
                && latest["collaborationMode"]["mode"] != "default")
        {
            return Err(STALE);
        }
        Ok(())
    }
}
