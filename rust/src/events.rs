//! Authenticated workbench stream. The shared wakeup carries only a counter.
//! Text is diffed privately for one selected session after a fresh owner check.
use crate::{
    auth::{self, User},
    connections, targets,
    web::{AUTH, Api, App, BAD, DENIED, STALE, header_value},
};
use axum::{
    extract::{
        State,
        ws::{CloseFrame, Message, WebSocket, WebSocketUpgrade},
    },
    http::HeaderMap,
    response::{IntoResponse, Response},
};
use serde::Deserialize;
use serde_json::{Value, json};
use std::time::Duration;
use tokio::time::{Instant, interval, timeout};

const TRANSPORT_LIMIT: usize = 128 * 1024;
const WORKBENCH_CHARS: usize = 2048;

pub async fn upgrade(
    State(app): State<App>,
    headers: HeaderMap,
    ws: WebSocketUpgrade,
) -> Api<Response> {
    let user = auth::identity(&app, &headers).await?.ok_or(AUTH)?;
    let protocols = header_value(&headers, "sec-websocket-protocol")
        .ok_or(DENIED)?
        .split(',')
        .map(str::trim)
        .collect::<Vec<_>>();
    if protocols != ["codex-rc-v2", &format!("device.{}", user.device)] || user.must_change {
        return Err(DENIED);
    }
    user.recheck(&app).await?;
    app.limits.take(format!("events:{}", user.device), 30, 60)?;
    // Include upgrades handed to hyper even before its callback starts.
    let workbench = app.workbenches.token();
    let writer = app.update.register();
    Ok(ws
        .protocols(["codex-rc-v2"])
        .max_frame_size(TRANSPORT_LIMIT)
        .max_message_size(TRANSPORT_LIMIT)
        .on_upgrade(move |mut socket| async move {
            let _workbench = workbench;
            let _writer = writer;
            let updating = tokio::select! {
                biased;
                _ = app.update.notified() => true,
                _ = app.draining.cancelled() => false,
                _ = async {
                    connections::restore(app.clone(), user.clone());
                    let _ = serve(&app, user.clone(), &mut socket).await;
                } => false,
            };
            if updating {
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
            } else {
                let _ = timeout(Duration::from_secs(1), socket.send(Message::Close(None))).await;
            }
        })
        .into_response())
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

#[derive(Deserialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
struct Selection {
    target: String,
    epoch: String,
    thread_id: String,
}

#[derive(Default)]
struct Stream {
    selected: Option<Selection>,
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
    async fn receive(&mut self, socket: &mut WebSocket, raw: &str) -> Api<bool> {
        let frame: Value = serde_json::from_str(raw).map_err(|_| BAD)?;
        match frame["type"].as_str() {
            Some("workbench.ping") => {
                let seq = frame["sequence"].as_u64().ok_or(BAD)?;
                send(
                    socket,
                    json!({
                        "type": "workbench.pong", "schemaVersion": 2, "sequence": seq
                    }),
                )
                .await?;
                Ok(false)
            }
            Some("workbench.visibility") if frame["visible"].is_boolean() => Ok(false),
            Some("transcript.subscribe") => {
                let n = frame["subscription"]
                    .as_u64()
                    .filter(|n| *n > self.subscription)
                    .ok_or(BAD)?;
                self.selected = serde_json::from_value(frame["scope"].clone()).map_err(|_| BAD)?;
                self.subscription = n;
                self.sent = None;
                self.token_version = None;
                Ok(true)
            }
            _ => Err(BAD),
        }
    }

    async fn publish(&mut self, app: &App, user: &User, socket: &mut WebSocket) -> Api<()> {
        let mut versions = json!({});
        let mut selected = None;
        for t in targets::list(app, user).await? {
            let Some(l) = app.hub.current(&t)? else {
                continue;
            };
            if t.binding.check(&app.cfg, &user.id).is_err() {
                continue;
            }
            let book = l.book()?;
            versions[&t.id] = json!({"epoch":l.epoch,"revision":book.revision,"catalogRevision":book.catalog,
                "preferencesRevision":book.preferences});
            if let Some(s) = &self.selected
                && s.target == t.id
                && s.epoch == l.epoch
                && let Some(thread) = book.threads.get(&s.thread_id).filter(|t| t.attached)
                && self.token_version != Some(thread.tokens)
            {
                selected = Some((l.clone(), thread.tokens, thread.live_turns()));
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
            let change = self.sent.as_ref().and_then(|prev| diff(prev, &turns));
            let reset = change.is_none();
            let frame = json!({"type":"transcript.live","schemaVersion":2,"targetId":s.target,"epoch":s.epoch,
                "threadId":s.thread_id,"subscription":self.subscription,"reset":reset,"turns":change.as_ref().unwrap_or(&turns)});
            l.recheck(app, user).await?;
            send(socket, frame).await?;
            self.token_version = Some(version);
            self.sent = Some(turns);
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
    let mut tick = interval(Duration::from_secs(10));
    let mut last = Instant::now();
    let mut dirty = true;
    loop {
        if dirty {
            changes.borrow_and_update();
            user.refresh_stream(app).await?;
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
                Some(Ok(Message::Text(raw))) if raw.chars().take(WORKBENCH_CHARS+1).count() <= WORKBENCH_CHARS => {
                    user.refresh_stream(app).await?;
                    if user.limit(app).is_err() {
                        let _ = timeout(Duration::from_secs(1), socket.send(Message::Close(Some(CloseFrame {
                            code: 1013, reason: "".into()
                        })))).await;
                        return Ok(());
                    }
                    dirty = stream.receive(socket, &raw).await?;
                }
                _ => return Ok(()),
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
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
