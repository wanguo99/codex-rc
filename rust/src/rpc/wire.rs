//! A single reader orders notifications and replies. Authorization checks run
//! in the same task without holding up inbound frames or the native heartbeat.
use super::*;
use tokio::time::sleep_until;
use tokio_tungstenite::tungstenite::{
    Error, error::CapacityError, protocol::frame::coding::CloseCode,
};

const PING: Duration = Duration::from_secs(15);
const PONG: Duration = Duration::from_secs(15);
const CLOSE: Duration = Duration::from_secs(2);

type Waiting = HashMap<String, (Reply, bool)>;

fn envelope(bytes: &[u8]) -> Option<Value> {
    let frame: Value = serde_json::from_slice(bytes).ok()?;
    let object = frame.as_object()?;
    if object
        .get("id")
        .is_some_and(|id| !id.is_string() && !id.is_i64() && !id.is_u64())
    {
        return None;
    }
    if let Some(method) = object.get("method")
        && (!method.is_string()
            || object
                .get("params")
                .is_some_and(|p| !p.is_null() && !p.is_object()))
    {
        return None;
    }
    Some(frame)
}

fn dispatch(
    mut frame: Value,
    sequence: u64,
    waiting: &mut Waiting,
    event: &mut impl FnMut(Value, u64),
) {
    if frame.get("method").is_some() {
        event(frame, sequence);
    } else if let Some(id) = frame["id"].as_str()
        && let Some((reply, _)) = waiting.remove(id)
    {
        let result = if let Some(error) = frame.get("error") {
            (Err(NATIVE), Some(wire_failure(error)))
        } else if frame["result"].is_object() {
            (Ok((frame["result"].take(), sequence)), None)
        } else {
            // The reference reader reports a non-object result as a
            // connection error. Page shape checks run later in the caller.
            (Err(NATIVE), Some(Reason::Transport))
        };
        let _ = reply.send(result);
    }
}

struct Delivery {
    reply: Reply,
    id: Option<String>,
    page: bool,
    message: Message,
}

async fn prepare(request: Outgoing, stop: CancellationToken) -> Option<Delivery> {
    let Outgoing {
        frame,
        mut reply,
        guard,
        deadline,
    } = request;
    let id = frame
        .get("method")
        .and_then(|_| frame["id"].as_str())
        .map(str::to_owned);
    let page = matches!(
        frame["method"].as_str(),
        Some("thread/turns/list" | "thread/items/list")
    );
    let message = Message::Text(frame.to_string().into());
    drop(frame);
    if let Some(guard) = guard {
        if let Err(error) = guard.prepare(&mut reply, &stop, deadline).await {
            let _ = reply.send((Err(error), None));
            return None;
        }
    } else if reply.is_closed() || stop.is_cancelled() || Instant::now() >= deadline {
        return None;
    }
    Some(Delivery {
        reply,
        id,
        page,
        message,
    })
}

pub(super) async fn reader<S: AsyncRead + AsyncWrite + Unpin>(
    mut ws: WebSocketStream<S>,
    mut requests: mpsc::Receiver<Outgoing>,
    stop: CancellationToken,
    shutdown: CancellationToken,
    abandoned: Arc<Notify>,
    mut event: impl FnMut(Value, u64),
) {
    let _cancel = stop.clone().drop_guard();
    let mut waiting = Waiting::new();
    let mut preparing = None;
    let mut next_ping = Instant::now() + PING;
    let mut pong: Option<([u8; 16], Instant)> = None;
    let mut sequence = 0;
    let mut warned = false;
    let mut normal = false;
    let mut peer_closed = false;
    loop {
        // Do not let a burst of events starve outbound RPCs, or let a late
        // Pong win against its timeout when both futures have become ready.
        if stop.is_cancelled() || pong.is_some_and(|(_, until)| Instant::now() >= until) {
            break;
        }
        tokio::select! {
            _ = stop.cancelled() => break,
            _ = sleep_until(pong.as_ref().map_or(next_ping, |(_, deadline)| *deadline)) => {
                if pong.is_some() {
                    break;
                }
                let value = uuid::Uuid::new_v4().into_bytes();
                if !deliver(&mut ws, Message::Ping(value.to_vec().into()), &stop).await {
                    break;
                }
                let sent = Instant::now();
                pong = Some((value, sent + PONG));
                next_ping = sent + PING;
            }
            _ = abandoned.notified() => waiting.retain(|_, (tx, _)| !tx.is_closed()),
            prepared = async { preparing.as_mut().unwrap().await }, if preparing.is_some() => {
                preparing = None;
                let Some(Delivery { reply, id, page, message }) = prepared else { continue };
                if !deliver(&mut ws, message, &stop).await {
                    break;
                }
                if let Some(id) = id {
                    waiting.insert(id, (reply, page));
                } else {
                    let _ = reply.send((Ok((Value::Null, sequence)), None));
                }
            }
            received = ws.next() => {
                peer_closed = matches!(&received, Some(Ok(Message::Close(_))));
                if matches!(&received, Some(Ok(Message::Close(Some(frame)))) if frame.code == CloseCode::Size)
                    || matches!(&received, Some(Err(Error::Capacity(CapacityError::MessageTooLong { .. })))) {
                    if waiting.len() == 1 && let Some((_, (reply, true))) = waiting.drain().next() {
                        let _ = reply.send((Err(LOST), Some(Reason::TooLarge)));
                    }
                    break;
                }
                let Some(Ok(msg)) = received else { break };
                let frame = match msg {
                    Message::Text(body) => envelope(body.as_bytes()),
                    Message::Binary(body) => envelope(&body),
                    Message::Pong(value) => {
                        if pong.as_ref().is_some_and(|(expected, until)| value.as_ref() == expected && Instant::now() < *until) {
                            pong = None;
                        }
                        continue;
                    }
                    Message::Ping(_) => {
                        tokio::select! {
                            _ = stop.cancelled() => break,
                            result = timeout(Duration::from_secs(5), ws.flush()) => {
                                if !matches!(result, Ok(Ok(()))) { break; }
                            }
                        }
                        continue;
                    }
                    Message::Close(frame) => {
                        normal = frame.is_none_or(|close| matches!(close.code, CloseCode::Normal | CloseCode::Away));
                        break;
                    }
                    _ => break,
                };
                let Some(frame) = frame else {
                    if !warned {
                        eprintln!("Ignored malformed App Server envelope");
                        warned = true;
                    }
                    continue;
                };
                sequence += 1;
                dispatch(frame, sequence, &mut waiting, &mut event);
            }
            request = requests.recv(), if preparing.is_none() => {
                let Some(request) = request else { break };
                if request.reply.is_closed() {
                    continue;
                }
                if waiting.len() >= 128 {
                    let _ = request.reply.send((Err(BUSY), None));
                    continue;
                }
                preparing = Some(Box::pin(prepare(request, stop.clone())));
            }
        }
    }
    if !stop.is_cancelled() {
        if !normal {
            eprintln!("App Server connection ended");
        }
        for (_, (reply, _)) in waiting.drain() {
            let _ = reply.send((Err(LOST), Some(Reason::Transport)));
        }
    }
    stop.cancel();
    drop(preparing);
    drop(requests);
    // An explicit disconnect retires the epoch. Wake waiters without
    // attributing an unrelated transport error to their requests.
    drop(waiting);
    if peer_closed {
        // Tungstenite has already queued the reply to the peer's Close.
        let _ = timeout(Duration::from_millis(500), ws.flush()).await;
        return;
    }
    // The service has already drained HTTP at shutdown. A silent native
    // peer must not hold the remaining service cleanup budget.
    let until = Instant::now() + CLOSE;
    if matches!(
        timeout(Duration::from_millis(500), ws.close(None)).await,
        Ok(Ok(()))
    ) {
        tokio::select! {
            _ = shutdown.cancelled() => {},
            _ = sleep_until(until) => {},
            _ = async {
                while let Some(Ok(frame)) = ws.next().await {
                    if frame.is_close() {
                        break;
                    }
                }
            } => {},
        }
    }
}
