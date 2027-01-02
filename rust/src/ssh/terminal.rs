//! An interactive connection is always authenticated separately from the RPC transport.
use super::*;
mod inventory;
mod observer;
pub(crate) mod persistence;
mod startup;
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
use tokio::time::Instant;
use uuid::Uuid;

const PROTO: &str = "codex-rc-terminal-v1";
type R<T> = Result<T, &'static str>;
type Key = (String, String, Uuid);
#[derive(Default)]
pub(crate) struct Pages {
    pages: Mutex<HashSet<Key>>,
    opening: Mutex<HashSet<String>>,
}
struct Lease<'a, T: Eq + std::hash::Hash>(&'a Mutex<HashSet<T>>, T);
impl<T: Eq + std::hash::Hash> Drop for Lease<'_, T> {
    fn drop(&mut self) {
        if let Ok(mut keys) = self.0.lock() {
            keys.remove(&self.1);
        }
    }
}

async fn output<S, F, Fut>(w: &mut S, data: &[u8], check: &F) -> R<()>
where
    S: futures_util::Sink<Message> + Unpin,
    F: Fn() -> Fut,
    Fut: Future<Output = R<()>>,
{
    use futures_util::SinkExt;
    for part in data.chunks(32768) {
        check().await?;
        io(w.send(Message::Binary(part.to_vec().into()))).await?;
    }
    Ok(())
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
            let mut closing = None;
            let result = tokio::select! {
                biased;
                _ = a.draining.cancelled() => Ok(()),
                _ = a.update.notified() => Ok(()),
                r = serve(&a, &u, &mut w, &mut closing) => r,
            };
            let finish = async {
                if let Err(code) = result {
                    let error = json!({"type":"error","code":code});
                    let _ = w.send(Message::Text(error.to_string().into())).await;
                }
                // The UI can send the detach control immediately followed by
                // a WebSocket close. Dropping TLS with that frame unread can
                // reset the connection. Finish the handshake within the same
                // shutdown budget, without forwarding any more input.
                if w.send(Message::Close(None)).await.is_ok() {
                    while let Some(Ok(frame)) = w.recv().await {
                        if matches!(frame, Message::Close(_)) {
                            break;
                        }
                    }
                } else {
                    // A peer-initiated close already queued its response.
                    let _ = futures_util::SinkExt::flush(&mut w).await;
                }
            };
            let record = async {
                if let Some((target, action)) = closing {
                    let _ = audit(&a, &u, &target, action, result.err().unwrap_or("closed")).await;
                }
            };
            let _ = timeout(Duration::from_secs(2), async {
                tokio::join!(finish, record)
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

async fn audit(
    a: &App,
    u: &User,
    target: &str,
    action: &'static str,
    outcome: &'static str,
) -> R<()> {
    sqlx::query("INSERT INTO audit(user_id,device_id,action,object_id,outcome,created_at) VALUES(?,?,?,?,?,?)")
        .bind(&u.id).bind(&u.device).bind(action).bind(target).bind(outcome).bind(crate::store::now())
        .execute(&a.store.db).await.map_err(|_|"connection")?;
    Ok(())
}

#[derive(serde::Deserialize)]
#[serde(tag = "type", rename_all = "lowercase", deny_unknown_fields)]
enum Control {
    Close {},
    Inspect {},
    End {
        #[serde(deserialize_with = "instance")]
        instance: String,
    },
    Resize {
        cols: u32,
        rows: u32,
    },
}

fn instance<'de, D: serde::Deserializer<'de>>(d: D) -> Result<String, D::Error> {
    let id: String = serde::Deserialize::deserialize(d)?;
    if !valid_instance(&id) {
        return Err(serde::de::Error::custom("invalid terminal instance"));
    }
    Ok(id)
}
fn valid_instance(id: &str) -> bool {
    id.len() == 32
        && id
            .bytes()
            .all(|c| c.is_ascii_hexdigit() && !c.is_ascii_uppercase())
}

enum Exit {
    Detach,
    Eof,
    End,
}

struct Idle {
    last: Instant,
    warned: bool,
}
impl Idle {
    fn new(now: Instant) -> Self {
        Self {
            last: now,
            warned: false,
        }
    }
    fn deadline(&self) -> Instant {
        self.last + Duration::from_secs(if self.warned { 1800 } else { 1740 })
    }
    fn check(&self, now: Instant) -> R<()> {
        if now >= self.last + Duration::from_secs(1800) {
            return Err("idle");
        }
        Ok(())
    }
    fn warn(&mut self, now: Instant) -> R<()> {
        self.check(now)?;
        self.warned = true;
        Ok(())
    }
}

async fn serve(
    a: &App,
    u: &User,
    w: &mut WebSocket,
    closing: &mut Option<(String, &'static str)>,
) -> R<()> {
    use tokio::time::timeout_at;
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
    if b.instance
        .as_ref()
        .is_some_and(|instance| b.slot.unwrap_or_default() == 0 || !valid_instance(instance))
    {
        return Err("frame");
    }
    let _page = {
        let k = (u.id.clone(), u.device.clone(), b.page_id);
        let mut p = a.terminal_pages.pages.lock().map_err(|_| "capacity")?;
        if p.len() >= 32 || p.iter().filter(|x| x.0 == u.id).count() >= 4 || !p.insert(k.clone()) {
            return Err("capacity");
        }
        Lease(&a.terminal_pages.pages, k)
    };
    let (l, t) = timeout_at(d, async {
        let l = connections::live(a, u, &b.target_id, Some(&b.epoch)).await?;
        let t = targets::get(a, u, &b.target_id).await?;
        Ok::<_, Fault>((l, t))
    })
    .await
    .map_err(|_| "connection")?
    .map_err(|_| "changed")?;
    *closing = Some((
        t.id.clone(),
        if inspect {
            "terminal.inspect"
        } else {
            "terminal.close"
        },
    ));
    if inspect && t.binding.pin.os == Os::Windows {
        return Err("platform");
    }
    let (s, historical) = timeout_at(
        d,
        history::authorized_row(&l, &b.thread_id, history::Purpose::Transcript, false),
    )
    .await
    .map_err(|_| "connection")?
    .map_err(|_| "changed")?;
    let cwd = if let Some(row) = historical {
        row["cwd"].as_str().unwrap_or_default().to_owned()
    } else {
        l.book()
            .map_err(|_| "changed")?
            .attached_root(&b.thread_id)
            .filter(|t| Some(t.instance) == s.attached)
            .ok_or("changed")?
            .meta["cwd"]
            .as_str()
            .unwrap_or_default()
            .to_owned()
    };
    let check = || async {
        let now = targets::get(a, u, &t.id).await.map_err(|_| "changed")?;
        now.binding.check(&a.cfg, &u.id).map_err(|_| "restricted")?;
        if l.revision() != t.revision
            || t.binding != now.binding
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
    let connect = async {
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
        let space = a.store.keys.terminal_space(&t, &b.thread_id, &l);
        let at = (crate::store::now() * 1000.0) as i64;
        if inspect {
            let list = inventory::discover(&ssh, &space).await?.ok_or("probe")?;
            let slots = inventory::scan(&ssh, &space, list, at).await;
            check().await?;
            let slots = persistence::reconcile(a, &l, t.revision, &b.thread_id, at, slots).await?;
            check().await?;
            let body = json!({"type":"inventory","slots":slots});
            io(w.send(Message::Text(body.to_string().into()))).await?;
            return Ok(None);
        }
        let windows = x.pin.os == Os::Windows;
        let mut slots = std::collections::BTreeMap::new();
        let mut opening = None;
        let managed = if b.slot.is_some() && !windows {
            let keys = &a.terminal_pages.opening;
            if !keys.lock().map_err(|_| "slot")?.insert(space.clone()) {
                return Err("slot");
            }
            opening = Some(Lease(keys, space.clone()));
            let found = inventory::discover(&ssh, &space).await?;
            check().await?;
            if let Some(found) = found {
                slots = found;
                Some(inventory::Managed::select(&space, &mut slots, &b)?)
            } else {
                None
            }
        } else {
            None
        };
        if managed.is_none() && b.instance.is_some() {
            return Err("unsupported");
        }
        let mut c = io(ssh.handle.channel_open_session()).await?;
        io(c.request_pty(true, "xterm-256color", b.cols, b.rows, 0, 0, &[])).await?;
        ack(&mut c).await?;
        check().await?;
        let started = tokio::select! {
            biased;
            _=l.closed.cancelled()=>return Err("changed"),
            msg=w.recv()=>return match msg {
                None|Some(Ok(Message::Close(_)))=>Ok(None),
                _=>Err("frame"),
            },
            result=startup::start(&mut c,&b,&cwd,windows,managed.as_ref())=>result?,
        };
        check().await?;
        let mut ready = json!({"type":"ready","user":x.login,"host":x.addr.ip(),"port":x.addr.port(),"windows":windows,"cwd":started.cwd});
        if let Some(issue) = started.issue {
            ready["directoryIssue"] = json!(issue);
        }
        if b.slot.is_some() {
            ready["persistent"] = json!(managed.is_some());
        }
        if let Some(m) = &managed {
            ready["inspect"] = json!(true);
            ready["slot"] = json!(m.slot);
            ready["instances"] = json!(slots);
            ready["resumed"] = json!(m.existing);
            let now=slots.iter().map(|(slot,id)|json!({"slot":slot,"instance":id,"state":"unknown","confirmedAt":at})).collect();
            let saved = persistence::reconcile(a, &l, t.revision, &b.thread_id, at, now).await?;
            check().await?;
            if !saved.iter().any(|s| {
                s["slot"] == m.slot && s["instance"] == m.instance && s["state"] != "ended"
            }) {
                return Err("slot");
            }
        }
        drop(opening);
        check().await?;
        audit(a, u, &t.id, "terminal.open", "success").await?;
        check().await?;
        // A delayed writer or admission check must not queue pre-ready keystrokes.
        tokio::select! {
            biased;
            msg=w.recv()=>return match msg {
                None|Some(Ok(Message::Close(_)))=>Ok(None),
                _=>Err("frame"),
            },
            _=std::future::ready(())=>{}
        }
        io(w.send(Message::Text(ready.to_string().into()))).await?;
        Ok::<_, &'static str>(Some((ssh, c, started.output, managed, space, (slots, at))))
    };
    let Some((ssh, mut ch, started_output, managed, space, initial)) =
        timeout_at(d, connect).await.map_err(|_| "connection")??
    else {
        return Ok(());
    };
    let refresh = || async {
        let read = async {
            check().await?;
            if l.identity().await.is_err() {
                check().await?;
                return Ok(None);
            }
            check().await?;
            let at = (crate::store::now() * 1000.0) as i64;
            let Ok(Some(found)) = inventory::discover(&ssh, &space).await else {
                return Ok(None);
            };
            let rows = inventory::scan(&ssh, &space, found, at).await;
            check().await?;
            persistence::reconcile(a, &l, t.revision, &b.thread_id, at, rows)
                .await
                .map(Some)
        };
        timeout(Duration::from_secs(12), read)
            .await
            .unwrap_or(Ok(None))
    };
    let watch = async {
        loop {
            tokio::time::sleep(Duration::from_secs(1)).await;
            check().await?;
        }
    };
    let (request, requests) = tokio::sync::mpsc::channel(1);
    let (events, mut notices) = tokio::sync::mpsc::channel(1);
    let observe = async {
        let Some(pane) = managed.as_ref() else {
            return std::future::pending().await;
        };
        observer::Observer {
            app: a,
            live: &l,
            revision: t.revision,
            thread: &b.thread_id,
            ssh: &ssh,
            space: &space,
            pane,
            initial,
            requests,
            events,
        }
        .run(&check, &refresh)
        .await
    };
    let relay = async {
        let mut idle = Idle::new(Instant::now());
        output(w, &started_output, &check).await?;
        loop {
            tokio::select! {
                biased;
                _ = tokio::time::sleep_until(idle.deadline()) => {
                    check().await?;
                    idle.warn(Instant::now())?;
                    io(w.send(Message::Text(r#"{"type":"idle"}"#.into()))).await?;
                },
                Some((msg,ack))=notices.recv()=>{
                    check().await?;
                    io(w.send(Message::Text(msg.to_string().into()))).await?;
                    let _=ack.send(());
                },
                msg = w.recv() => {
                    check().await?;
                    match msg {
                        None | Some(Ok(Message::Close(_))) => return Ok(Exit::Detach),
                        Some(Ok(Message::Binary(v))) if (1..=65536).contains(&v.len()) => {
                            idle.check(Instant::now())?;
                            io(ch.data_bytes(v)).await?;
                            idle = Idle::new(Instant::now());
                        }
                        Some(Ok(Message::Text(t))) if t.len() <= 4096 => {
                            match serde_json::from_str::<Control>(&t) {
                                Ok(Control::Inspect {}) if managed.is_some()=>{let _=request.try_send(());},
                                Ok(Control::Close {}) => return Ok(Exit::Detach),
                                Ok(Control::End { instance }) if managed.as_ref().is_some_and(|m|m.instance == instance) => return Ok(Exit::End),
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
                        output(w,&data,&check).await?;
                    }
                    None | Some(ChannelMsg::Eof | ChannelMsg::Close) => return Ok(Exit::Eof),
                    Some(ChannelMsg::Failure) => return Err("connection"),
                    _ => {}
                }
            }
        }
    };
    let r = tokio::select! {biased;_=l.closed.cancelled()=>Err("changed"),r=watch=>r,r=observe=>r,r=relay=>r};
    let _ = timeout(Duration::from_secs(2), ch.close()).await;
    let exit = r?;
    let Some(pane) = &managed else { return Ok(()) };
    let at = match exit {
        Exit::Detach => return Ok(()),
        Exit::End => {
            check().await?;
            l.identity().await.map_err(|_| "changed")?;
            check().await?;
            pane.end(&ssh, check()).await?;
            audit(a, u, &t.id, "terminal.end", "success").await?;
            let at = (crate::store::now() * 1000.0) as i64;
            check().await?;
            // A concurrent replacement retains its own state. The receipt
            // acknowledges only the exact instance whose exit we confirmed.
            persistence::record(a, &l, t.revision, &b.thread_id, pane, "ended", at).await?;
            at
        }
        Exit::Eof => {
            // PTY EOF can be a detached client or a broken transport.
            let Some(slots) = refresh().await? else {
                return Ok(());
            };
            let Some(at) = slots
                .iter()
                .find(|s| {
                    s["slot"] == pane.slot
                        && s["instance"] == pane.instance
                        && s["state"] == "ended"
                })
                .and_then(|s| s["confirmedAt"].as_i64())
            else {
                return Ok(());
            };
            at
        }
    };
    check().await?;
    let ended = json!({"type":"ended","confirmedAt":at});
    io(w.send(Message::Text(ended.to_string().into()))).await
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn only_input_restarts_the_warning_clock() {
        let start = Instant::now();
        let at = |n| start + Duration::from_secs(n);
        let mut timer = Idle::new(start);
        assert_eq!(timer.deadline(), at(1740));
        timer.warn(at(1740)).unwrap();
        assert_eq!(timer.deadline(), at(1800));
        assert_eq!(timer.check(at(1799)), Ok(()));
        assert_eq!(timer.check(at(1800)), Err("idle"));
        timer = Idle::new(at(1799));
        assert_eq!(timer.deadline(), at(3539));
        timer.warn(at(3539)).unwrap();
        assert_eq!(timer.deadline(), at(3599));
        assert_eq!(timer.warn(at(3600)), Err("idle"));
    }
    #[test]
    fn control_messages_are_closed_shapes() {
        for frame in [
            r#"{"type":"close","targetId":"x"}"#,
            r#"{"type":"inspect","targetId":"x"}"#,
            r#"{"type":"end","instance":"wrong"}"#,
            r#"{"type":"resize","cols":80,"rows":24,"extra":true}"#,
            r#"{"type":"resize","cols":2.1,"rows":1}"#,
        ] {
            assert!(serde_json::from_str::<Control>(frame).is_err());
        }
    }

    use std::sync::atomic::{AtomicUsize, Ordering};
    #[tokio::test]
    async fn stalled_output_never_prefetches_a_second_chunk() {
        let count = AtomicUsize::new(0);
        let sink = futures_util::sink::unfold((), |(), frame| {
            assert!(matches!(frame,Message::Binary(v) if v.len()==32768));
            count.fetch_add(1, Ordering::SeqCst);
            std::future::pending::<Result<(), ()>>()
        });
        tokio::pin!(sink);
        let data = vec![0; 65536];
        assert!(
            timeout(
                Duration::from_millis(20),
                output(&mut sink, &data, &|| async { Ok(()) })
            )
            .await
            .is_err()
        );
        assert_eq!(count.load(Ordering::SeqCst), 1);
        assert_eq!(
            output(&mut sink, &data, &|| async { Err("changed") }).await,
            Err("changed")
        );
        assert_eq!(count.load(Ordering::SeqCst), 1);
    }
}
