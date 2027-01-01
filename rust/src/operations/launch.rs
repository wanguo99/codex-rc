//! Only the HTTP task that committed this goal may initiate one follow-up.
//! It has a separate receipt, and is never reconstructed from stored data.
use super::idle::Idle;
use super::*;
use std::sync::OnceLock;

const TEXT: &str = concat!(
    "请按刚确认的任务目标开始实施，先核对当前进度，避免重复执行。",
    "如有阶段计划且可用，请用 update_plan 跟踪进度，每完成一个阶段更新一次。",
    "没有该工具时请继续实施，在对话里汇报进度。"
);

#[derive(Default)]
pub(super) struct Request {
    pub(super) armed: OnceLock<Box<Launch>>,
    pub(super) sending: Option<Arc<Follow>>,
}
pub(super) struct Launch {
    pub(super) point: Idle,
    pub(super) goal: Value,
    pub(super) live: Arc<Live>,
}
pub(super) struct Follow {
    pub(super) point: Idle,
    goal: Value,
    pub(super) sent: AtomicBool,
}

impl Follow {
    pub(super) async fn verify(&self, d: &Arc<Dispatch>) -> Api<()> {
        self.point.current(d)?;
        let text = self.goal["objective"].as_str().ok_or(STALE)?;
        if catalog::goal::is_reference(text) {
            let guard = || self.point.guard(d);
            catalog::goal::files::Files::new(&d.app, &d.l, &d.thread, &guard)?
                .read(text)
                .await?;
        }
        self.point.verify(d, true, &OnceLock::new()).await?;
        catalog::goal::verify(&d.l, &d.thread, Some(&self.goal), self.point.guard(d)).await?;
        self.point.current(d)
    }
}

impl Launch {
    fn observed(&self, id: &str) -> bool {
        self.live.book().ok().is_some_and(|b| {
            b.attached_root(id).is_some_and(|t| {
                t.instance == self.point.instance && t.turn_starts != self.point.starts
            })
        })
    }
    fn follow(&self, app: &App, user: &User, id: &str) -> Api<Arc<Follow>> {
        let l = &self.live;
        let book = l.book()?;
        let t = book.attached_root(id).ok_or(STALE)?;
        let mut point = self.point.clone();
        let diff = t.goal_seq.checked_sub(point.goals).ok_or(STALE)?;
        let fields = t.summary();
        if diff > 1
            || t.activity_seq.checked_sub(point.activity) != Some(diff)
            || point.model != json!([fields["model"], fields["reasoningEffort"]])
            || point.version != crate::tokens::input_version(app, user, l, t)
        {
            return Err(STALE);
        }
        point.events = t.event_seq;
        point.goals = t.goal_seq;
        point.activity = t.activity_seq;
        point.revision = fields["modeRevision"].as_str().map(str::to_owned);
        point.check(t)?;
        Ok(Arc::new(Follow {
            point,
            goal: self.goal.clone(),
            sent: AtomicBool::new(false),
        }))
    }
    pub(super) async fn finish(
        &self,
        app: &App,
        user: &User,
        target: &str,
        id: &str,
    ) -> &'static str {
        if self.observed(id) {
            return "observed";
        }
        if self.goal["status"] != "active" || self.goal["updatedAt"].as_i64().is_none() {
            return "skipped";
        }
        let body = json!({"connectionEpoch":self.live.epoch,"operationId":uuid::Uuid::new_v4().to_string(),"text":TEXT,"expectedTurnId":null,"inputVersion":self.point.version});
        let Ok((op, epoch, write)) = parse(app, "message", None, &body) else {
            return "skipped";
        };
        tokio::time::sleep(std::time::Duration::from_secs(2)).await;
        if self.observed(id) {
            return "observed";
        }
        let Ok(sending) = self.follow(app, user, id) else {
            return "skipped";
        };
        let Ok(fingerprint) = fingerprint::compute(
            &app.store.keys,
            (&user.workspace, &user.id),
            target,
            id,
            "message",
            write.normalized(&op, &epoch),
            None,
        ) else {
            return "skipped";
        };
        let intent = Intent {
            reservation: None,
            epoch,
            original: body,
            op,
            action: "message",
            thread: id.into(),
            fingerprint,
            write,
            launch: Request {
                sending: Some(sending.clone()),
                ..Default::default()
            },
        };
        let result = Arc::new(intent).run(app, user, target, None).await;
        if result.is_ok_and(|r| r["state"] == "confirmed") {
            "sent"
        } else if sending.sent.load(Ordering::Acquire) {
            "unknown"
        } else if self.observed(id) {
            "observed"
        } else {
            "skipped"
        }
    }
}
