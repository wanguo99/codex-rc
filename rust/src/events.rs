//! Authenticated workbench stream. Only version metadata is shared by an owner’s pages.
//! Text is diffed privately for one selected session after a fresh owner check.
use crate::{
    auth::{self, User},
    connections, targets,
    web::{AUTH, Api, App, BAD, DENIED, INTERNAL, STALE, header_value},
};
use axum::{
    extract::{
        State,
        ws::{CloseFrame, Message, WebSocket, WebSocketUpgrade},
    },
    http::HeaderMap,
    response::{IntoResponse, Response},
};
mod client;
mod feed;
mod live;
use client::{Frame, Selection};
pub(crate) use feed::Watchers;
use feed::{StreamLease, Versions};
use live::{Projection, Recovery};
use serde_json::{Value, json};
use std::time::{Duration, Instant};
use tokio::time::timeout;

const TRANSPORT_LIMIT: usize = 128 * 1024;

pub(crate) const OWNER_LIMIT: usize = 12;

pub async fn upgrade(
    State(app): State<App>,
    headers: HeaderMap,
    ws: WebSocketUpgrade,
) -> Api<Response> {
    // Reject a stale login before upgrade, matching the workbench's HTTP 403.
    let user = auth::identity(&app, &headers).await?.ok_or(DENIED)?;
    let protocols = header_value(&headers, "sec-websocket-protocol")
        .ok_or(DENIED)?
        .split(',')
        .map(str::trim)
        .collect::<Vec<_>>();
    if protocols != ["codex-rc-v2", &format!("device.{}", user.device)] || user.must_change {
        return Err(DENIED);
    }
    user.recheck(&app).await?;
    // Include upgrades handed to hyper even before its callback starts.
    let stream = app.hub.watchers.enter(&user.id, &user.device)?;
    let workbench = app.workbenches.token();
    let writer = app.update.register();
    Ok(ws
        .protocols(["codex-rc-v2"])
        .max_frame_size(TRANSPORT_LIMIT)
        .max_message_size(TRANSPORT_LIMIT)
        .on_upgrade(move |mut socket| async move {
            let _workbench = workbench;
            let _writer = writer;
            let finished = while_running(
                app.update.notified(),
                app.draining.cancelled(),
                serve(&app, user.clone(), &mut socket, &stream),
            )
            .await;
            if let Some(result) = finished {
                if matches!(result, Ok(End::PeerClosed)) {
                    // Tungstenite queued the exact close reply when recv returned
                    // Close. A second send would fail before flushing that reply.
                    let _ = timeout(
                        Duration::from_secs(1),
                        futures_util::SinkExt::flush(&mut socket),
                    )
                    .await;
                    return;
                }
                let close = match result {
                    // A bare restart close carries no release/update claim.
                    Ok(End::Stopped) if app.draining.is_cancelled() => Some(1012),
                    Err(auth::SESSION_CHANGED | AUTH | DENIED | BAD) => Some(1008),
                    Err(fault) if fault.0 == axum::http::StatusCode::TOO_MANY_REQUESTS => {
                        Some(1013)
                    }
                    _ => None,
                };
                let frame = close.map(|code| CloseFrame {
                    code,
                    reason: "".into(),
                });
                let _ = timeout(Duration::from_secs(1), socket.send(Message::Close(frame))).await;
            } else {
                // Reuse this socket's sole writer. Leave immediately if the
                // shared announcement deadline elapsed during revalidation.
                tokio::select! {
                    biased;
                    result = notify_update(&app, user, &mut socket) => {
                        if result.is_err() {
                            eprintln!("Update notification incomplete, proceeding with shutdown");
                        }
                    }
                    _ = app.draining.cancelled() => {}
                }
            }
        })
        .into_response())
}

enum End {
    Stopped,
    PeerClosed,
}

// Keep the work future lazy: an upgrade arriving after the update signal
// must never start restoration or send an ordinary version snapshot.
async fn while_running(
    updating: impl Future<Output = ()>,
    draining: impl Future<Output = ()>,
    workbench: impl Future<Output = Api<End>>,
) -> Option<Api<End>> {
    tokio::select! {
        biased;
        _ = updating => None,
        _ = draining => Some(Ok(End::Stopped)),
        result = workbench => Some(result),
    }
}

async fn notify_update(app: &App, mut user: User, socket: &mut WebSocket) -> Api<()> {
    for frame in update_frames(user.refresh_stream(app).await.is_ok()) {
        socket.send(frame).await.map_err(|_| STALE)?;
    }
    Ok(())
}

// WebKit can report a 1012 close as generic network loss. Send the explicit
// event first, and never advertise an update to a revoked device.
fn update_frames(authorized: bool) -> impl Iterator<Item = Message> {
    let notice = authorized.then(|| {
        Message::Text(
            json!({"type":"service.updating", "schemaVersion":2})
                .to_string()
                .into(),
        )
    });
    let close = Message::Close(Some(CloseFrame {
        code: if authorized { 1012 } else { 1008 },
        reason: "".into(),
    }));
    notice.into_iter().chain([close])
}

/// Counters restart on reattachment even when the target, epoch and raw
/// thread ID stay the same. Never diff across two distinct native lifetimes.
#[derive(Clone, Copy, PartialEq, Eq)]
struct PublicationKey {
    instance: uuid::Uuid,
    tokens: u64,
}

impl From<&crate::sessions::Thread> for PublicationKey {
    fn from(thread: &crate::sessions::Thread) -> Self {
        Self {
            instance: thread.instance,
            tokens: thread.tokens,
        }
    }
}

#[derive(Default)]
struct Stream {
    metrics: std::sync::Arc<crate::monitor::Counters>,
    selected: Option<Selection>,
    activity: bool,
    subscription: u64,
    appearance_revision: i64,
    sent: Option<Projection>,
    versions: Value,
    token_version: Option<PublicationKey>,
    recovery: Option<Recovery>,
}

impl Stream {
    fn baseline(&self, key: PublicationKey) -> Option<&Projection> {
        let previous = self.token_version?;
        if previous.instance != key.instance {
            return None;
        }
        self.sent.as_ref()
    }

    async fn send_live(
        &self,
        socket: &mut WebSocket,
        s: &Selection,
        mut frame: Value,
        previous: Option<&Projection>,
    ) -> Api<Option<Recovery>> {
        let next = self
            .recovery
            .map(|stream| stream.stamp(previous, &mut frame))
            .transpose()?;
        frame["type"] = json!("transcript.live");
        frame["schemaVersion"] = json!(2);
        frame["targetId"] = json!(s.target);
        frame["epoch"] = json!(s.epoch);
        frame["threadId"] = json!(s.thread_id);
        frame["subscription"] = json!(self.subscription);
        let text = frame.to_string();
        // Also bound the complete serialized frame, including the scope
        // and execution metadata. Never send an invalid partial JSON frame.
        if text.len() > live::MAX_FRAME {
            return Err(STALE);
        }
        bounded_send(
            Duration::from_secs(5),
            socket.send(Message::Text(text.into())),
        )
        .await
        .inspect_err(|_| self.metrics.event_send_failures.inc())?;
        if previous.is_some() && frame["reset"] == true {
            self.metrics.transcript_resets.inc();
        }
        Ok(next)
    }

    fn subscribe(
        &mut self,
        subscription: u64,
        scope: Option<Selection>,
        activity: bool,
        recovery: bool,
    ) -> bool {
        if subscription <= self.subscription {
            return false;
        }
        // Every explicit selection has its own lifetime, even when the
        // authorized thread ID did not change. Null is an unsubscribe.
        self.recovery = (recovery && scope.is_some()).then(Recovery::new);
        self.selected = scope;
        self.activity = activity;
        self.subscription = subscription;
        self.sent = None;
        self.token_version = None;
        true
    }

    /// Return true only for a new subscription that needs an initial snapshot.
    async fn receive(
        &mut self,
        socket: &mut WebSocket,
        frame: Frame,
        lease: &StreamLease,
    ) -> Api<bool> {
        match frame {
            Frame::Ping { sequence } => {
                send(
                    &self.metrics,
                    socket,
                    json!({"type":"workbench.pong","schemaVersion":2,"sequence":sequence}),
                )
                .await?;
                Ok(false)
            }
            Frame::Visibility { visible } => {
                lease.visibility(visible, Instant::now())?;
                Ok(false)
            }
            Frame::Subscribe {
                subscription,
                scope,
                activity,
                recovery,
            } => Ok(self.subscribe(subscription, scope, activity, recovery)),
        }
    }

    async fn publish(
        &mut self,
        app: &App,
        user: &User,
        socket: &mut WebSocket,
        shared: &Versions,
        revision: i64,
    ) -> Api<()> {
        let mut versions = json!({});
        let mut selected = None;
        let mut attached = false;
        // Shared counters are never authority. Re-check this page's owner,
        // grants, binding and exact live generation before projecting them.
        for t in targets::list(app, user).await? {
            let Some(version) = shared.get(&t.id) else {
                continue;
            };
            let Some(l) = app.hub.current(&t)? else {
                continue;
            };
            if version.epoch != l.epoch || t.binding.check(&app.cfg, &user.id).is_err() {
                continue;
            }
            versions[&t.id] = json!(version);
            if let Some(s) = &self.selected
                && s.target == t.id
                && s.epoch == l.epoch
                && l.thread_scope.allows(&s.thread_id)
                && let book = l.book()?
                && let Some(thread) = book.attached_root(&s.thread_id)
            {
                attached = true;
                let key = PublicationKey::from(thread);
                if self.token_version != Some(key) {
                    selected = Some((l.clone(), key, Projection::capture(thread, self.activity)?));
                }
            }
        }
        if versions != self.versions {
            user.recheck(app).await?;
            send(
                &self.metrics,
                socket,
                json!({"type":"targets.changed","schemaVersion":2,"targets":versions,"transcriptRecoveryV1":true}),
            )
            .await?;
            self.versions = versions;
        }
        if revision > self.appearance_revision {
            user.recheck(app).await?;
            send(
                &self.metrics,
                socket,
                json!({"type":"mutes.changed","schemaVersion":2,"revision":revision}),
            )
            .await?;
            self.appearance_revision = revision;
        }
        if let Some((l, version, next)) = selected
            && let Some(s) = &self.selected
        {
            let previous = self.baseline(version);
            let Some(frame) = next.update(previous) else {
                // Changes outside this page's selection (e.g. a tool output
                // when activity is off) have no client-visible consequences.
                self.token_version = Some(version);
                return Ok(());
            };
            l.recheck(app, user).await?;
            // An intervening scan may have quarantined or detached this
            // thread while authorization was being checked.
            if !l.thread_scope.allows(&s.thread_id)
                || l.book()?
                    .attached_root(&s.thread_id)
                    .map(PublicationKey::from)
                    != Some(version)
            {
                return Ok(());
            }
            self.recovery = self.send_live(socket, s, frame, previous).await?;
            self.token_version = Some(version);
            self.sent = Some(next);
        } else if let Some(s) = &self.selected
            && !attached
            && (self.sent.is_none() || self.token_version.is_some())
        {
            // An unknown or no longer readable selection has no private
            // content. Forget any old baseline before a later reattachment.
            let mut frame = json!({"reset":true,"turns":[]});
            if self.activity {
                frame["activity"] = Value::Null;
            }
            user.recheck(app).await?;
            self.recovery = self.send_live(socket, s, frame, None).await?;
            self.token_version = None;
            self.sent = Some(Projection::default());
        }
        Ok(())
    }
}

async fn bounded_send<E>(
    duration: Duration,
    write: impl Future<Output = Result<(), E>>,
) -> Api<()> {
    timeout(duration, write)
        .await
        .map_err(|_| STALE)?
        .map_err(|_| STALE)
}

async fn send(metrics: &crate::monitor::Counters, socket: &mut WebSocket, value: Value) -> Api<()> {
    bounded_send(
        Duration::from_secs(5),
        socket.send(Message::Text(value.to_string().into())),
    )
    .await
    .inspect_err(|_| metrics.event_send_failures.inc())
}

async fn serve(app: &App, mut user: User, socket: &mut WebSocket, lease: &StreamLease) -> Api<End> {
    user.refresh_stream(app).await?;
    connections::restore(app.clone(), user.clone());
    let (mut updates, mut appearance) = lease.subscribe(app, &user.workspace)?;
    updates.changed().await.map_err(|_| INTERNAL)?;
    let mut stream = Stream {
        metrics: app.hub.metrics.clone(),
        ..Stream::default()
    };
    let mut dirty = true;
    loop {
        if dirty {
            user.refresh_stream(app).await?;
            // Drop the watch borrow before awaiting the database or socket.
            let shared = updates.borrow_and_update().clone();
            let revision = *appearance.borrow_and_update();
            stream
                .publish(app, &user, socket, &shared, revision)
                .await?;
            dirty = false;
        }
        lease.progress()?;
        tokio::select! {
            _ = app.stop.cancelled() => return Ok(End::Stopped),
            changed = appearance.changed() => {
                changed.map_err(|_| INTERNAL)?;
                dirty = true;
            }
            changed = updates.changed() => {
                changed.map_err(|_| INTERNAL)?;
                dirty = true;
            }
            frame = socket.recv() => match frame {
                Some(Ok(Message::Ping(_) | Message::Pong(_))) => continue,
                Some(Ok(Message::Text(raw))) => {
                    let frame = client::parse(&raw)?;
                    user.refresh_stream(app).await?;
                    user.limit(app)?;
                    dirty = stream.receive(socket, frame, lease).await?;
                }
                Some(Ok(Message::Binary(_))) => return Err(BAD),
                Some(Ok(Message::Close(_))) => return Ok(End::PeerClosed),
                _ => return Ok(End::Stopped),
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn negotiation_is_replaced_only_by_a_newer_subscription() {
        let selected = || {
            Some(Selection {
                target: "selected".into(),
                epoch: "online".into(),
                thread_id: "thread".into(),
            })
        };
        let mut stream = Stream::default();
        assert!(stream.subscribe(1, selected(), false, true));
        let first = stream.recovery.unwrap();
        stream.sent = Some(Projection::default());
        assert!(!stream.subscribe(1, None, true, false));
        assert_eq!(stream.recovery, Some(first));
        assert!(stream.selected.is_some() && stream.sent.is_some() && !stream.activity);
        assert!(stream.subscribe(2, selected(), true, true));
        assert_ne!(stream.recovery.unwrap(), first);
        assert!(stream.sent.is_none() && stream.activity);
        assert!(stream.subscribe(3, None, false, true));
        assert!(stream.selected.is_none() && stream.recovery.is_none());
        assert!(stream.subscribe(4, selected(), true, false));
        assert!(stream.recovery.is_none());
    }

    #[tokio::test]
    async fn stalled_write_times_out_only_its_own_page() {
        let slow = bounded_send(
            Duration::from_millis(30),
            std::future::pending::<Result<(), ()>>(),
        );
        tokio::pin!(slow);
        tokio::select! {
            _ = &mut slow => panic!("healthy peer stalled"),
            fast = bounded_send(Duration::from_secs(5), async {Ok::<(), ()>(())}) => assert!(fast.is_ok()),
        }
        assert_eq!(slow.await, Err(STALE));
    }

    #[tokio::test]
    async fn update_preempts_restoration_even_when_draining() {
        assert!(
            while_running(async {}, async {}, async {
                panic!("restored during update")
            })
            .await
            .is_none()
        );
    }

    #[test]
    fn concurrent_stream_limits_release_on_drop() {
        let streams = Watchers::default();
        let mut active = Vec::new();
        for owner in 0..16 {
            let key = owner.to_string();
            for _ in 0..4 {
                active.push(streams.enter(&key, &key).unwrap());
            }
            assert!(streams.enter(&key, &key).is_err());
            assert_eq!(streams.count(&key).unwrap(), 4);
        }
        assert!(streams.enter("next", "new").is_err());
        active.clear();
        for device in 0..OWNER_LIMIT {
            active.push(streams.enter("owner", &device.to_string()).unwrap());
        }
        assert!(streams.enter("owner", "new").is_err());
        assert_eq!(streams.count("next").unwrap(), 0);
        active.pop();
        assert!(streams.enter("owner", "new").is_ok());
    }

    #[test]
    fn send_notice_before_restart_close_only_to_authorized_workbenches() {
        let close = |code| {
            Message::Close(Some(CloseFrame {
                code,
                reason: "".into(),
            }))
        };
        assert!(update_frames(false).eq([close(1008)]));
        let mut frames = update_frames(true);
        let Message::Text(text) = frames.next().unwrap() else {
            panic!("expected the update event first");
        };
        assert_eq!(
            serde_json::from_str::<Value>(&text).unwrap(),
            json!({"type":"service.updating", "schemaVersion":2})
        );
        assert!(frames.eq([close(1012)]));
    }

    #[test]
    fn replacement_with_the_same_counter_cannot_reuse_a_baseline() {
        use crate::sessions::{Book, Thread};
        let meta = json!({"id":"root","source":"cli","status":{"type":"active"}});
        let mut book = Book::default();
        book.threads.insert("root".into(), Thread::new(&meta));
        assert!(book.attached_root("root").is_none());
        book.threads.get_mut("root").unwrap().attached = true;
        let key = PublicationKey::from(book.attached_root("root").unwrap());
        let stream = Stream {
            token_version: Some(key),
            sent: Some(Projection::default()),
            ..Default::default()
        };
        assert!(stream.baseline(key).is_some());
        let mut replacement = Thread::new(&meta);
        replacement.attached = true;
        let next = PublicationKey::from(&replacement);
        assert_eq!(key.tokens, next.tokens);
        assert!(key != next && stream.baseline(next).is_none());
        for invalid in [
            json!({"id":"other"}),
            json!({"ephemeral":true}),
            json!({"source":{"subAgent":"review"}}),
            json!({"parentThreadId":"other"}),
            json!({"status":{"type":"notLoaded"}}),
            json!({"status":{"type":"invalid"}}),
        ] {
            let mut row = meta.clone();
            row.as_object_mut()
                .unwrap()
                .extend(invalid.as_object().unwrap().clone());
            book.threads.get_mut("root").unwrap().update(&row);
            assert!(book.attached_root("root").is_none());
        }
    }
}
