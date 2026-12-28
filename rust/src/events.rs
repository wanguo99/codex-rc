//! Authenticated workbench stream. The shared wakeup carries only a counter.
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
use client::{Frame, Selection};
use serde_json::{Value, json};
use std::{
    sync::{Arc, Mutex},
    time::Duration,
};
use tokio::time::{Instant, interval, timeout};

const TRANSPORT_LIMIT: usize = 128 * 1024;

pub(crate) const OWNER_LIMIT: usize = 12;

#[derive(Default)]
pub(crate) struct Watchers(Arc<Mutex<Vec<(String, String)>>>);

struct StreamLease {
    watchers: Arc<Mutex<Vec<(String, String)>>>,
    device: String,
}

impl Watchers {
    pub(crate) fn count(&self, owner: &str) -> Api<usize> {
        Ok(self
            .0
            .lock()
            .map_err(|_| INTERNAL)?
            .iter()
            .filter(|(u, _)| u == owner)
            .count())
    }

    fn enter(&self, owner: &str, device: &str) -> Api<StreamLease> {
        let mut online = self.0.lock().map_err(|_| INTERNAL)?;
        if online.len() >= 64
            || online.iter().filter(|(u, _)| u == owner).count() >= OWNER_LIMIT
            || online.iter().filter(|(_, d)| d == device).count() >= 4
        {
            // The reference closes with 1013 before accepting the upgrade.
            return Err(DENIED);
        }
        online.push((owner.to_owned(), device.to_owned()));
        Ok(StreamLease {
            watchers: self.0.clone(),
            device: device.to_owned(),
        })
    }
}

impl Drop for StreamLease {
    fn drop(&mut self) {
        let mut online = self.watchers.lock().unwrap_or_else(|e| e.into_inner());
        if let Some(index) = online.iter().position(|(_, d)| d == &self.device) {
            online.swap_remove(index);
        }
    }
}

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
            let _stream = stream;
            let _workbench = workbench;
            let _writer = writer;
            let finished = while_running(
                app.update.notified(),
                app.draining.cancelled(),
                serve(&app, user.clone(), &mut socket),
            )
            .await;
            if let Some(result) = finished {
                let close = match result {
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

// Keep the work future lazy: an upgrade arriving after the update signal
// must never start restoration or send an ordinary version snapshot.
async fn while_running(
    updating: impl Future<Output = ()>,
    draining: impl Future<Output = ()>,
    workbench: impl Future<Output = Api<()>>,
) -> Option<Api<()>> {
    tokio::select! {
        biased;
        _ = updating => None,
        _ = draining => Some(Ok(())),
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

#[derive(Default)]
struct Stream {
    selected: Option<Selection>,
    activity: bool,
    subscription: u64,
    sent: Option<Vec<Value>>,
    versions: Value,
    token_version: Option<u64>,
}

fn diff(previous: &[Value], current: &[Value]) -> Option<Vec<Value>> {
    if previous.len() != current.len() {
        return None;
    }
    let mut changes = Vec::new();
    for (a, b) in previous.iter().zip(current) {
        if a == b {
            continue;
        }
        if a["id"] != b["id"] {
            return None;
        }
        let from = a["items"].as_array()?;
        let to = b["items"].as_array()?;
        if from.len() > to.len() {
            return None;
        }
        let mut items = Vec::new();
        for (n, row) in to.iter().enumerate() {
            let mut item = row.clone();
            if let Some(old) = from.get(n) {
                if old["id"] != item["id"] || old["type"] != item["type"] {
                    return None;
                }
                if old == &item {
                    continue;
                }
                if let Some(delta) = item["text"]
                    .as_str()?
                    .strip_prefix(old["text"].as_str()?)
                    .map(str::to_owned)
                    && !delta.is_empty()
                {
                    item.as_object_mut()?.remove("text");
                    item["delta"] = Value::String(delta);
                }
            }
            items.push(item);
        }
        let mut turn = b.clone();
        turn["items"] = Value::Array(items);
        changes.push(turn);
    }
    Some(changes)
}

impl Stream {
    /// Return true only for a new subscription that needs an initial snapshot.
    async fn receive(&mut self, socket: &mut WebSocket, frame: Frame) -> Api<bool> {
        match frame {
            Frame::Ping { sequence } => {
                send(
                    socket,
                    json!({"type":"workbench.pong","schemaVersion":2,"sequence":sequence}),
                )
                .await?;
                Ok(false)
            }
            Frame::Visibility { .. } => Ok(false),
            Frame::Subscribe {
                subscription,
                scope,
                activity,
                ..
            } => {
                if subscription <= self.subscription {
                    return Ok(false);
                }
                self.selected = scope;
                self.activity = activity;
                self.subscription = subscription;
                self.sent = None;
                self.token_version = None;
                Ok(true)
            }
        }
    }

    async fn publish(&mut self, app: &App, user: &User, socket: &mut WebSocket) -> Api<()> {
        let mut versions = json!({});
        let mut selected = None;
        let mut attached = false;
        for t in targets::list(app, user).await? {
            let Some(l) = app.hub.current(&t)? else {
                continue;
            };
            if t.binding.check(&app.cfg, &user.id).is_err() {
                continue;
            }
            let book = l.book()?;
            versions[&t.id] = json!({"epoch":l.epoch,"revision":book.last_control_seq,"catalogRevision":book.catalog,
                "preferencesRevision":book.preferences});
            if let Some(s) = &self.selected
                && s.target == t.id
                && s.epoch == l.epoch
                && let Some(thread) = book.threads.get(&s.thread_id).filter(|t| t.attached)
            {
                attached = true;
                if self.token_version != Some(thread.tokens) {
                    selected = Some((l.clone(), thread.tokens, thread.live_turns()));
                }
            }
        }
        if versions != self.versions {
            send(
                socket,
                json!({"type":"targets.changed","schemaVersion":2,"targets":versions}),
            )
            .await?;
            self.versions = versions;
        }
        if let Some((l, version, turns)) = selected
            && let Some(s) = &self.selected
        {
            let change = self
                .token_version
                .and(self.sent.as_ref())
                .and_then(|prev| diff(prev, &turns));
            let reset = change.is_none();
            let frame = json!({"type":"transcript.live","schemaVersion":2,"targetId":s.target,"epoch":s.epoch,
                "threadId":s.thread_id,"subscription":self.subscription,"reset":reset,"turns":change.as_ref().unwrap_or(&turns)});
            l.recheck(app, user).await?;
            // An intervening scan may have quarantined or detached this
            // thread while authorization was being checked.
            if !l
                .book()?
                .threads
                .get(&s.thread_id)
                .is_some_and(|t| t.attached && t.tokens == version)
            {
                return Ok(());
            }
            send(socket, frame).await?;
            self.token_version = Some(version);
            self.sent = Some(turns);
        } else if let Some(s) = &self.selected
            && !attached
            && (self.sent.is_none() || self.token_version.is_some())
        {
            // An unknown or no longer readable selection has no private
            // content. Forget any old baseline before a later reattachment.
            let mut frame = json!({"type":"transcript.live","schemaVersion":2,"targetId":s.target,"epoch":s.epoch,
                "threadId":s.thread_id,"subscription":self.subscription,"reset":true,"turns":[]});
            if self.activity {
                frame["activity"] = Value::Null;
            }
            user.recheck(app).await?;
            send(socket, frame).await?;
            self.token_version = None;
            self.sent = Some(Vec::new());
        }
        Ok(())
    }
}

async fn send(socket: &mut WebSocket, value: Value) -> Api<()> {
    timeout(
        Duration::from_secs(4),
        socket.send(Message::Text(value.to_string().into())),
    )
    .await
    .map_err(|_| STALE)?
    .map_err(|_| STALE)
}

async fn serve(app: &App, mut user: User, socket: &mut WebSocket) -> Api<()> {
    let mut changes = app.hub.changes.subscribe();
    let mut stream = Stream::default();
    let mut tick = interval(Duration::from_secs(2));
    tick.tick().await;
    let mut last = Instant::now();
    let mut dirty = true;
    loop {
        if dirty {
            changes.borrow_and_update();
            user.refresh_stream(app).await?;
            if stream.versions.is_null() {
                connections::restore(app.clone(), user.clone());
            }
            stream.publish(app, &user, socket).await?;
            dirty = false;
            last = Instant::now();
        }
        tokio::select! {
            _ = app.stop.cancelled() => return Ok(()),
            _ = tick.tick() => dirty = true,
            _ = changes.changed() => {
                // Coalesce rapid native deltas without ever buffering token queues.
                tokio::time::sleep_until(last + Duration::from_millis(60)).await;
                dirty = true;
            }
            frame = socket.recv() => match frame {
                Some(Ok(Message::Ping(_) | Message::Pong(_))) => continue,
                Some(Ok(Message::Text(raw))) => {
                    let frame = client::parse(&raw)?;
                    user.refresh_stream(app).await?;
                    user.limit(app)?;
                    dirty = stream.receive(socket, frame).await?;
                }
                Some(Ok(Message::Binary(_))) => return Err(BAD),
                _ => return Ok(()),
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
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
    fn send_only_selected_tail_and_reset_on_rotation() {
        let turn = |id: &str, text: &str| json!({"id":id,"status":"inProgress","items":[{"id":"item","type":"agentMessage","text":text}]});
        assert!(diff(&[turn("a", "x")], &[turn("b", "xy")]).is_none());
        let diff = diff(&[turn("a", "x")], &[turn("a", "xy")]).unwrap();
        assert_eq!(diff[0]["items"][0]["delta"], "y");
        assert!(diff[0]["items"][0].get("text").is_none());
    }
}
