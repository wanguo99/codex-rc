//! An interactive connection is always authenticated separately from the RPC transport.
use super::*;
mod inventory;
use crate::{
    auth::{self, User},
    catalog::history,
    connections, targets, vault,
    web::{App, header_value},
};
use axum::{
    extract::{
        State,
        ws::{Message, WebSocket, WebSocketUpgrade},
    },
    http::HeaderMap,
    response::Response,
};
use serde_json::json;
use std::{collections::HashSet, sync::Mutex};
use uuid::Uuid;

const PROTO: &str = "codex-rc-terminal-v1";
type R<T> = Result<T, &'static str>;
type Key = (String, String, Uuid);
pub(crate) type Pages = Mutex<HashSet<Key>>;
struct Lease<'a>(&'a Pages, Key);
impl Drop for Lease<'_> {
    fn drop(&mut self) {
        if let Ok(mut pages) = self.0.lock() {
            pages.remove(&self.1);
        }
    }
}

pub async fn upgrade(State(a): State<App>, h: HeaderMap, ws: WebSocketUpgrade) -> Api<Response> {
    if !a.cfg.ssh_terminal_enabled
        || !header_value(&h, "origin").is_some_and(|s| a.cfg.origins.iter().any(|v| v == s))
    {
        return Err(DENIED);
    }
    let u = auth::identity(&a, &h).await?.ok_or(DENIED)?;
    let p = header_value(&h, "sec-websocket-protocol")
        .ok_or(DENIED)?
        .split(',')
        .map(str::trim)
        .collect::<Vec<_>>();
    if u.must_change || p != [PROTO, &format!("device.{}", u.device)] {
        return Err(DENIED);
    }
    u.recheck(&a).await?;
    let token = a.workbenches.token();
    Ok(ws
        .protocols([PROTO])
        .max_message_size(131072)
        .max_frame_size(131072)
        .on_upgrade(move |mut w| async move {
            let _token = token;
            let result = tokio::select! {
                biased;
                _ = a.draining.cancelled() => Ok(()),
                _ = a.update.notified() => Ok(()),
                r = serve(&a, &u, &mut w) => r,
            };
            let _ = timeout(Duration::from_secs(2), async {
                if let Err(code) = result {
                    let error = json!({"type":"error","code":code});
                    let _ = w.send(Message::Text(error.to_string().into())).await;
                }
                let _ = w.send(Message::Close(None)).await;
            })
            .await;
        }))
}
#[derive(serde::Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct Open {
    r#type: String,
    target_id: String,
    thread_id: String,
    epoch: String,
    page_id: Uuid,
    cols: u32,
    rows: u32,
    slot: Option<u8>,
    instance: Option<String>,
    #[serde(default)]
    default_directory: bool,
}

async fn ack(ch: &mut russh::Channel<client::Msg>) -> R<()> {
    loop {
        match ch.wait().await {
            Some(ChannelMsg::Success) => return Ok(()),
            Some(ChannelMsg::WindowAdjusted { .. }) => continue,
            _ => return Err("connection"),
        }
    }
}
async fn io<T, E>(f: impl Future<Output = Result<T, E>>) -> R<T> {
    timeout(Duration::from_secs(10), f)
        .await
        .map_err(|_| "connection")?
        .map_err(|_| "connection")
}

async fn serve(a: &App, u: &User, w: &mut WebSocket) -> R<()> {
    use tokio::time::{Instant, timeout_at};
    let d = Instant::now() + Duration::from_secs(15);
    u.limit(a).map_err(|_| "capacity")?;
    let Some(Ok(Message::Text(raw))) = timeout_at(d, w.recv()).await.map_err(|_| "connection")?
    else {
        return Err("frame");
    };
    if raw.len() > 4096 || !raw.trim_start().starts_with('{') {
        return Err("frame");
    }
    let mut input: serde_json::Value = serde_json::from_str(&raw).map_err(|_| "frame")?;
    let inspect = input["type"] == "inspect";
    if inspect {
        if input.as_object().is_none_or(|o| {
            o.len() != 5
                || !["type", "threadId", "targetId", "epoch", "pageId"]
                    .iter()
                    .all(|k| o.contains_key(*k))
        }) {
            return Err("frame");
        }
        // Inspect has no PTY size. Keep its allowed keys separate from open.
        input["cols"] = json!(80);
        input["rows"] = json!(24);
    }
    let b: Open = serde_json::from_value(input).map_err(|_| "frame")?;
    if !matches!(b.r#type.as_str(), "open" | "inspect")
        || ![&b.target_id, &b.thread_id, &b.epoch]
            .iter()
            .all(|s| (1..=128).contains(&s.chars().count()))
        || !(2..=500).contains(&b.cols)
        || !(1..=300).contains(&b.rows)
        || b.slot.unwrap_or(0) > 4
    {
        return Err("frame");
    }
    if let Some(instance) = &b.instance {
        if b.slot.unwrap_or_default() == 0
            || instance.len() != 32
            || !instance
                .bytes()
                .all(|c| c.is_ascii_hexdigit() && !c.is_ascii_uppercase())
        {
            return Err("frame");
        }
        return Err("unsupported");
    }
    let _page = {
        let k = (u.id.clone(), u.device.clone(), b.page_id);
        let mut p = a.terminal_pages.lock().map_err(|_| "capacity")?;
        if p.len() >= 32 || p.iter().filter(|x| x.0 == u.id).count() >= 4 || !p.insert(k.clone()) {
            return Err("capacity");
        }
        Lease(&a.terminal_pages, k)
    };
    let (l, t) = timeout_at(d, async {
        let l = connections::live(a, u, &b.target_id, Some(&b.epoch)).await?;
        let t = targets::get(a, u, &b.target_id).await?;
        Ok::<_, Fault>((l, t))
    })
    .await
    .map_err(|_| "connection")?
    .map_err(|_| "changed")?;
    if inspect && t.binding.pin.os == Os::Windows {
        return Err("platform");
    }
    let s = timeout_at(
        d,
        history::authorize(&l, &b.thread_id, history::Purpose::Transcript, false),
    )
    .await
    .map_err(|_| "connection")?
    .map_err(|_| "changed")?;
    let check = || async {
        let now = targets::get(a, u, &t.id).await.map_err(|_| "changed")?;
        now.binding.check(&a.cfg, &u.id).map_err(|_| "restricted")?;
        if t.binding != now.binding
            || t.saved_revision() != now.saved_revision()
            || !a
                .hub
                .current(&now)
                .map_err(|_| "changed")?
                .is_some_and(|v| Arc::ptr_eq(&l, &v))
        {
            return Err("changed");
        }
        s.check().map_err(|_| "changed")?;
        Ok(())
    };
    let Some((_ssh, mut ch)) = timeout_at(d, async {
        if s.attached.is_none() {
            l.identity().await.map_err(|_| "changed")?;
        }
        let proof = vault::Input::saved(&t, Uuid::new_v4())
            .map_err(|_| "credentials")?
            .resolve(a, u, &t)
            .await
            .map_err(|_| "credentials")?;
        check().await?;
        let x = &t.binding;
        let ssh = Ssh::authenticate(x, &proof.credential, &a.cfg, &u.id)
            .await
            .map_err(|e| match e {
                HOST => "host",
                CREDENTIAL => "credentials",
                _ => "connection",
            })?;
        drop(proof);
        if x.local_identity(&a.cfg).map_err(|_| "restricted")? {
            ssh.verify_local_identity(x)
                .await
                .map_err(|_| "restricted")?;
        }
        check().await?;
        if inspect {
            let space = a.store.keys.terminal_space(&t, &b.thread_id, &l);
            let slots = inventory::inspect(&ssh, &space).await?;
            check().await?;
            let body = json!({"type":"inventory","slots":slots});
            io(w.send(Message::Text(body.to_string().into()))).await?;
            return Ok(None);
        }
        let mut c = io(ssh.handle.channel_open_session()).await?;
        io(c.request_pty(true, "xterm-256color", b.cols, b.rows, 0, 0, &[])).await?;
        ack(&mut c).await?;
        check().await?;
        io(c.request_shell(true)).await?;
        ack(&mut c).await?;
        check().await?;
        let mut ready = json!({
            "type":"ready", "user":x.login, "host":x.addr.ip(),
            "port":x.addr.port(), "windows":x.pin.os==Os::Windows, "cwd":null
        });
        if b.slot.is_some() {
            ready["persistent"] = json!(false);
        }
        if !b.default_directory {
            ready["directoryIssue"] = json!("此版本仅支持账号默认目录");
        }
        io(w.send(Message::Text(ready.to_string().into()))).await?;
        Ok::<_, &'static str>(Some((ssh, c)))
    })
    .await
    .map_err(|_| "connection")??
    else {
        return Ok(());
    };
    #[derive(serde::Deserialize)]
    #[serde(tag = "type", rename_all = "lowercase", deny_unknown_fields)]
    enum Control {
        Close {},
        Resize { cols: u32, rows: u32 },
    }
    let watch = async {
        loop {
            tokio::time::sleep(Duration::from_secs(1)).await;
            check().await?;
        }
    };
    let relay = async {
        let mut idle = Instant::now() + Duration::from_secs(1800);
        loop {
            tokio::select! {
                _ = tokio::time::sleep_until(idle) => return Err("idle"),
                msg = w.recv() => {
                    check().await?;
                    match msg {
                        None | Some(Ok(Message::Close(_))) => return Ok(()),
                        Some(Ok(Message::Binary(v))) if (1..=65536).contains(&v.len()) => {
                            io(ch.data_bytes(v)).await?;
                            idle = Instant::now() + Duration::from_secs(1800);
                        }
                        Some(Ok(Message::Text(t))) if t.len() <= 4096 => {
                            match serde_json::from_str::<Control>(&t) {
                                Ok(Control::Close {}) => return Ok(()),
                                Ok(Control::Resize { cols, rows }) if (2..=500).contains(&cols)
                                    && (1..=300).contains(&rows) => io(ch.window_change(cols, rows, 0, 0)).await?,
                                _ => return Err("frame"),
                            }
                        }
                        Some(Ok(Message::Ping(_) | Message::Pong(_))) => {},
                        _ => return Err("frame"),
                    }
                }
                msg = ch.wait() => match msg {
                    Some(ChannelMsg::Data{data} | ChannelMsg::ExtendedData{data,..}) => {
                        for part in data.chunks(32768) {
                            check().await?;
                            io(w.send(Message::Binary(part.to_vec().into()))).await?;
                        }
                    }
                    None | Some(ChannelMsg::Eof | ChannelMsg::Close) => return Ok(()),
                    Some(ChannelMsg::Failure) => return Err("connection"),
                    _ => {}
                }
            }
        }
    };
    let r = tokio::select! {biased;_=l.closed.cancelled()=>Err("changed"),r=watch=>r,r=relay=>r};
    let _ = timeout(Duration::from_secs(2), ch.close()).await;
    r
}
