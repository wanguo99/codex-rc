//! Revocable, in-memory tickets. Never hold a database transaction across delivery.
use super::*;
use crate::{
    auth::{self, Device},
    connections::{self, Live},
    preferences,
    web::MISSING,
};
use axum::extract::Path;
use std::time::Duration;
use tokio::time::Instant;

#[derive(Clone)]
pub(super) struct Link {
    value: String,
    user: String,
    workspace: String,
    device: String,
    notice: Notice,
    expires: Instant,
}
impl Link {
    fn valid(&self, u: &User) -> bool {
        self.user == u.id
            && self.workspace == u.workspace
            && self.device == u.device
            && Instant::now() < self.expires
    }
}

impl Alerts {
    fn link(&self, u: &User, value: &str) -> Api<Link> {
        self.pending
            .lock()
            .map_err(|_| MISSING)?
            .links
            .iter()
            .find(|v| v.value == value && v.valid(u))
            .cloned()
            .ok_or(MISSING)
    }
    fn issue(&self, u: &User, n: &Notice) -> Api<String> {
        let mut pending = self.pending.lock().map_err(|_| MISSING)?;
        if !pending.seen.contains(n) || pending.invalidated.contains(n) {
            return Err(MISSING);
        }
        let value = B64.encode(crypto::random::<24>());
        if pending.links.len() >= 2048 {
            pending.links.pop_front();
        }
        pending.links.push_back(Link {
            value: value.clone(),
            user: u.id.clone(),
            workspace: u.workspace.clone(),
            device: u.device.clone(),
            notice: n.clone(),
            expires: Instant::now() + Duration::from_secs(86400),
        });
        Ok(value)
    }
    pub(crate) fn mute_changed(&self, target: &str, thread: &str) {
        if let Ok(mut p) = self.pending.lock() {
            let matches = |n: &Notice| n.target == target && n.thread == thread;
            p.links.retain(|v| !matches(&v.notice));
            p.queue.retain(|(_, n)| !matches(n));
            // Keep the original deduplication key after either mute edge.
            let affected: Vec<_> = p.seen.iter().filter(|n| matches(n)).cloned().collect();
            for key in affected {
                p.invalidated.insert(key);
            }
        }
    }
}

impl Notice {
    fn message(&self) -> &'static str {
        match self.kind {
            "approval" => "有工具或操作等待审批",
            "question" => "有问题等待回答",
            "complete" => "任务已完成",
            "failure" => "任务执行异常",
            _ => "测试通知已送达",
        }
    }
    fn current(&self, l: &Live, display: bool) -> bool {
        if !l.usable() || self.epoch != l.epoch || !l.thread_scope.allows(&self.thread) {
            return false;
        }
        let Ok(b) = l.book() else {
            return false;
        };
        if b.scan.stale() {
            return false;
        }
        let Some(t) = b.threads.get(&self.thread) else {
            return false;
        };
        !display
            || !matches!(self.kind, "approval" | "question")
            || t.pending
                .get(&self.ident)
                .is_some_and(|r| !r.sending && r.operation.is_none())
            || t.questions.get(&self.ident).is_some_and(|r| !r.submitted)
    }
    async fn allowed(&self, a: &App, u: &User, display: bool) -> Api<bool> {
        let cfg = preferences::appearance(&mut *a.store.personal.acquire().await?, u).await?;
        let settings = &cfg["settings"];
        if settings["mutedSessions"].as_array().is_some_and(|rows| {
            rows.iter()
                .any(|m| m["target"] == self.target && m["threadId"] == self.thread)
        }) {
            return Ok(false);
        }
        Ok(!display
            || (!a
                .hub
                .watchers
                .foreground(&u.id, &u.device, std::time::Instant::now())
                && (settings["pushFollowsPopup"] != true
                    || settings["autoInteractionPopup"] == true)
                && settings["notifications"]
                    .as_array()
                    .is_none_or(|list| list.iter().any(|v| v == self.kind))))
    }
}

struct Delivery<'a> {
    a: &'a App,
    u: &'a User,
    ticket: &'a str,
    alert: Option<(&'a Notice, &'a Live, Instant)>,
}
impl Delivery<'_> {
    async fn valid(&self, data: &Value) -> Api<bool> {
        let (a, u) = (self.a, self.u);
        if let Some((n, l, created)) = self.alert {
            if !n.allowed(a, u, true).await? {
                return Ok(false);
            }
            l.recheck(a, u).await?;
            if created.elapsed() > Duration::from_secs(60)
                || !n.current(l, true)
                || a.alerts.link(u, self.ticket).is_err()
            {
                return Ok(false);
            }
        }
        let mut tx = a.store.db.begin().await?;
        u.validate(&mut tx, false).await?;
        let same = load(&mut tx, &a.store.keys, &u.id, &u.device).await? == *data;
        tx.rollback().await?;
        if a.draining.is_cancelled() || !same {
            return Ok(false);
        }
        Ok(self.alert.is_none_or(|(n, l, created)| {
            created.elapsed() <= Duration::from_secs(60)
                && n.current(l, true)
                && !a
                    .hub
                    .watchers
                    .foreground(&u.id, &u.device, std::time::Instant::now())
                && a.alerts.link(u, self.ticket).is_ok()
        }))
    }
    async fn send(&self, mut data: Value) -> Api<&'static str> {
        let (a, u) = (self.a, self.u);
        let text = self.alert.map_or("测试通知已送达", |(n, _, _)| n.message());
        if data["subscription"].is_object() {
            let key = signer(a, u).await?;
            if !self.valid(&data).await? {
                return Ok("failed");
            }
            let code = match serde_json::from_value::<Subscription>(data["subscription"].clone()) {
                Ok(s) => provider::web(key, &s, &u.device, self.ticket, text).await,
                Err(_) => 0,
            };
            if (200..300).contains(&code) {
                return Ok("web");
            }
            if matches!(code, 404 | 410) {
                let mut tx = a.store.db.begin_with("BEGIN IMMEDIATE").await?;
                u.validate(&mut tx, false).await?;
                if load(&mut tx, &a.store.keys, &u.id, &u.device).await? != data {
                    return Ok("failed");
                }
                data.as_object_mut()
                    .ok_or(UNREADABLE)?
                    .remove("subscription");
                save(&mut tx, &a.store.keys, u, &data).await?;
                tx.commit().await?;
            }
        }
        if let Some(k) = data["barkKey"].as_str()
            && self.valid(&data).await?
        {
            let jump = data["origin"]
                .as_str()
                .filter(|s| !self.ticket.is_empty() && a.cfg.origins.iter().any(|v| v == s))
                .map(|v| format!("{v}/#notice={}", self.ticket));
            if provider::bark(k, text, jump.as_deref()).await {
                return Ok("bark");
            }
        }
        Ok("failed")
    }
}
async fn deliver(a: &App, created: Instant, n: Notice) -> Api<()> {
    let l = a.hub.raw(&n.target)?.ok_or(MISSING)?;
    if !n.current(&l, true) {
        return Ok(());
    }
    let devices:Vec<String>=sqlx::query_scalar("SELECT p.device_id FROM central_push_subscriptions p WHERE p.user_id=? AND EXISTS(SELECT 1 FROM web_sessions s WHERE s.device_id=p.device_id AND s.user_id=p.user_id AND s.expires_at>?)")
        .bind(&l.target.owner).bind(now()).fetch_all(&a.store.db).await?;
    let mut verified = false;
    for device in devices {
        let Ok(u) = auth::active(&a.store.db, &l.target.owner, Device::Login(&device)).await else {
            continue;
        };
        if u.workspace != l.target.workspace || !n.allowed(a, &u, true).await? {
            continue;
        }
        l.recheck(a, &u).await?;
        if !n.current(&l, true) || created.elapsed() > Duration::from_secs(60) {
            break;
        }
        if !verified {
            l.identity().await?;
            verified = true;
        }
        let data = load(
            &mut *a.store.db.acquire().await?,
            &a.store.keys,
            &u.id,
            &device,
        )
        .await?;
        if data.as_object().is_none_or(|m| m.is_empty()) {
            continue;
        }
        let ticket = a.alerts.issue(&u, &n)?;
        let _ = Delivery {
            a,
            u: &u,
            ticket: &ticket,
            alert: Some((&n, &l, created)),
        }
        .send(data)
        .await;
    }
    Ok(())
}
pub(crate) fn start(app: &App) {
    let a = app.clone();
    app.tasks.connections.spawn(async move {
        let worker = async {
            loop {
                let next = a
                    .alerts
                    .pending
                    .lock()
                    .ok()
                    .and_then(|mut p| p.queue.pop_front());
                if let Some((created, n)) = next {
                    let _ = deliver(&a, created, n).await;
                } else {
                    a.alerts.ready.notified().await;
                }
            }
        };
        tokio::select! {biased;_=a.draining.cancelled()=>(),_=worker=>()}
    });
}
pub(super) async fn test(State(a): State<App>, u: User) -> Api {
    let data = load(
        &mut *a.store.db.acquire().await?,
        &a.store.keys,
        &u.id,
        &u.device,
    )
    .await?;
    let channel = Delivery {
        a: &a,
        u: &u,
        ticket: "",
        alert: None,
    }
    .send(data)
    .await?;
    Ok(Json(json!({"channel":channel})))
}
pub(super) async fn open_link(
    State(a): State<App>,
    u: User,
    h: HeaderMap,
    Path(value): Path<String>,
) -> Api {
    let n = a.alerts.link(&u, &value)?.notice;
    let display = header_value(&h, "x-rc-notification-check") == Some("display");
    if !n.allowed(&a, &u, display).await? {
        return Err(MISSING);
    }
    let l = connections::live(&a, &u, &n.target, Some(&n.epoch))
        .await
        .map_err(|_| MISSING)?;
    a.alerts.link(&u, &value)?;
    if !n.current(&l, display) {
        return Err(MISSING);
    }
    Ok(Json(json!({"target":n.target,"thread":n.thread})))
}
