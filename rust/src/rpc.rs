//! Internal App Server protocol. Never accepts an RPC method name from a browser.
use crate::{
    reads::{self, Reason},
    ssh::Ws,
    web::{Api, BUSY, Fault, STALE},
};
use axum::http::StatusCode;
use futures_util::{SinkExt, StreamExt};
use serde_json::{Value, json};
use std::{collections::HashMap, time::Duration};
use tokio::{
    sync::{mpsc, oneshot},
    time::{Instant, interval, timeout},
};
use tokio_tungstenite::tungstenite::Message;
use tokio_util::sync::CancellationToken;

pub const NATIVE: Fault = Fault(
    StatusCode::BAD_GATEWAY,
    "CODEX_RPC",
    "Codex 原生请求失败，请检查后台版本和连接。",
);
pub const LOST: Fault = Fault(
    StatusCode::SERVICE_UNAVAILABLE,
    "CODEX_CONNECTION_LOST",
    "Codex 连接中断，操作结果需核对。",
);
pub const ACCOUNT: Fault = Fault(
    StatusCode::CONFLICT,
    "NATIVE_ACCOUNT_CHANGED",
    "Codex 账号无法核验或已变化，请重新连接。",
);
pub type Guard = Box<dyn FnOnce() -> Api<()> + Send>;
type Reply = oneshot::Sender<(Api<Value>, Option<Reason>)>;

fn wire_failure(error: &Value) -> Reason {
    if error["code"].as_i64() == Some(-32601)
        && error["message"] == "thread/items/list is not supported yet"
    {
        Reason::ItemsUnavailable
    } else {
        Reason::Rpc
    }
}
struct Outgoing {
    frame: Value,
    reply: Reply,
    guard: Option<Guard>,
}

pub struct Rpc {
    sender: mpsc::Sender<Outgoing>,
    pub closed: CancellationToken,
}

impl Rpc {
    pub async fn open(stream: Ws, on_event: impl FnMut(Value) + Send + 'static) -> Api<Self> {
        let (sender, rx) = mpsc::channel(64);
        let closed = CancellationToken::new();
        tokio::spawn(reader(stream, rx, closed.clone(), on_event));
        let rpc = Self { sender, closed };
        let init = rpc.call("initialize",json!({
            "clientInfo": {
                "name": "codex-rc", "title": "Codex RC", "version": env!("CARGO_PKG_VERSION")
            },
            "capabilities": {"experimentalApi": true, "requiredHumanApproval": true}
        })).await?;
        if !init.is_object() {
            return Err(NATIVE);
        }
        rpc.send(json!({"method":"initialized"}), None).await?;
        Ok(rpc)
    }
    async fn send(&self, frame: Value, guard: Option<Guard>) -> Api<Value> {
        reads::note(None);
        let (reply, done) = oneshot::channel();
        self.sender
            .try_send(Outgoing {
                frame,
                reply,
                guard,
            })
            .map_err(|e| match e {
                mpsc::error::TrySendError::Closed(_) => LOST,
                mpsc::error::TrySendError::Full(_) => BUSY,
            })?;
        let (result, reason) = timeout(Duration::from_secs(15), done)
            .await
            .map_err(|_| {
                reads::note(Some(Reason::Timeout));
                LOST
            })?
            .map_err(|_| LOST)?;
        reads::note(reason);
        result
    }
    pub async fn call(&self, method: &'static str, params: Value) -> Api<Value> {
        self.guarded(method, params, None).await
    }
    pub async fn guarded(
        &self,
        method: &'static str,
        params: Value,
        guard: Option<Guard>,
    ) -> Api<Value> {
        self.send(
            json!({"id":crate::store::id(),"method":method,"params":params}),
            guard,
        )
        .await
    }
    pub async fn reply(&self, id: Value, result: Value, guard: Guard) -> Api<()> {
        self.send(json!({"id":id,"result":result}), Some(guard))
            .await
            .map(|_| ())
    }

    pub async fn identity(&self) -> Api<Account> {
        let result = self.read_identity().await;
        if matches!(result, Err(ACCOUNT | NATIVE)) {
            reads::note(Some(Reason::Identity));
        }
        result
    }
    async fn read_identity(&self) -> Api<Account> {
        let state = self
            .call("account/read", json!({"refreshToken":false}))
            .await?;
        let account = state.get("account").ok_or(ACCOUNT)?;
        if state["requiresOpenaiAuth"].is_boolean() {
            if account.is_null() {
                return Ok(Account::LoggedOut);
            }
            if account["type"] == "apiKey" {
                return Ok(Account::ApiKey);
            }
        }
        if account["type"] != "chatgpt" {
            return Err(ACCOUNT);
        }
        let user = valid(&state["userId"]);
        let workspace = valid(&state["workspaceRouting"]["chatgptAccountId"]);
        if let (Some(a), Some(b)) = (user, workspace) {
            return Ok(Account::Chat(a.into(), b.into()));
        }
        let list = self
            .call(
                "accountSession/list",
                json!({"refreshWorkspaceMetadata":false}),
            )
            .await?;
        let active = valid(&list["activeSessionId"]).ok_or(ACCOUNT)?;
        let mut sessions = list["sessions"]
            .as_array()
            .ok_or(ACCOUNT)?
            .iter()
            .filter(|r| r["isActive"] == true);
        let row = sessions.next().ok_or(ACCOUNT)?;
        if sessions.next().is_some() || row["sessionId"] != active {
            return Err(ACCOUNT);
        }
        let a = valid(&row["userId"]).ok_or(ACCOUNT)?;
        let b = valid(&row["selectedWorkspaceAccountId"]).ok_or(ACCOUNT)?;
        if user.is_some_and(|v| v != a) || workspace.is_some_and(|v| v != b) {
            return Err(ACCOUNT);
        }
        Ok(Account::Chat(a.into(), b.into()))
    }
}

fn valid(v: &Value) -> Option<&str> {
    v.as_str()
        .filter(|s| !s.trim().is_empty() && s.len() <= 512)
}

#[derive(PartialEq, Eq)]
pub enum Account {
    LoggedOut,
    ApiKey,
    Chat(String, String),
}

impl Account {
    /// Match server/device_recovery.py, including Python's JSON spaces.
    /// The credential's AEAD separately covers the full SSH destination.
    pub fn recovery_digest(&self, binding_id: &str) -> String {
        use crate::crypto::{ascii_json, sha256};
        let identity = match self {
            Self::Chat(a, b) => format!("[{}, {}]", json!(a), json!(b)),
            Self::LoggedOut => json!("none").to_string(),
            Self::ApiKey => json!("apiKey").to_string(),
        };
        let wire = format!("[{}, {identity}]", json!(binding_id));
        sha256(ascii_json(&wire).as_bytes())
    }
}

async fn deliver(socket: &mut Ws, msg: Message) -> bool {
    matches!(
        timeout(Duration::from_secs(5), socket.send(msg)).await,
        Ok(Ok(()))
    )
}

async fn reader(
    mut ws: Ws,
    mut requests: mpsc::Receiver<Outgoing>,
    stop: CancellationToken,
    mut event: impl FnMut(Value),
) {
    use tokio_tungstenite::tungstenite::{
        Error, error::CapacityError, protocol::frame::coding::CloseCode,
    };
    let _cancel = stop.clone().drop_guard();
    let mut waiting: HashMap<String, (Reply, bool)> = HashMap::new();
    let mut ping = interval(Duration::from_secs(15));
    ping.tick().await;
    let mut heard = Instant::now();
    loop {
        tokio::select! {
            _ = stop.cancelled() => break,
            _ = ping.tick() => {
                waiting.retain(|_, (tx, _)| !tx.is_closed());
                if heard.elapsed() > Duration::from_secs(35)
                    || !deliver(&mut ws, Message::Ping(Default::default())).await
                {
                    break;
                }
            }
            request = requests.recv() => {
                let Some(Outgoing { frame, reply, guard }) = request else { break };
                if reply.is_closed() {
                    continue;
                }
                waiting.retain(|_, (tx, _)| !tx.is_closed());
                if waiting.len() >= 128 {
                    let _ = reply.send((Err(BUSY), None));
                    continue;
                }
                if let Some(check) = guard && let Err(error) = check() {
                    let _ = reply.send((Err(error), None));
                    continue;
                }
                let call_id = frame.get("method").and_then(|_| frame["id"].as_str());
                if !deliver(&mut ws, Message::Text(frame.to_string().into())).await {
                    break;
                }
                if let Some(id) = call_id {
                    let page = matches!(frame["method"].as_str(), Some("thread/turns/list" | "thread/items/list"));
                    waiting.insert(id.to_owned(), (reply, page));
                } else {
                    // Notifications and server-request replies have no peer response.
                    let _ = reply.send((Ok(Value::Null), None));
                }
            }
            received = ws.next() => {
                if matches!(&received,Some(Ok(Message::Close(Some(frame)))) if frame.code==CloseCode::Size)
                    || matches!(&received,Some(Err(Error::Capacity(CapacityError::MessageTooLong{..})))) {
                    // A shared socket cannot identify which reply exceeded the
                    // frame cap when multiple requests are outstanding.
                    if waiting.len() == 1 && let Some((_, (reply, true)))=waiting.drain().next() {
                        let _ = reply.send((Err(LOST), Some(Reason::TooLarge)));
                    }
                    break;
                }
                let Some(Ok(msg)) = received else { break };
                heard = Instant::now();
                let text = match msg {
                    Message::Text(body) => body,
                    Message::Pong(_) => continue,
                    Message::Ping(_) => {
                        if !matches!(timeout(Duration::from_secs(5), ws.flush()).await, Ok(Ok(()))) {
                            break;
                        }
                        continue;
                    }
                    _ => break,
                };
                let Ok(frame) = serde_json::from_str::<Value>(&text) else { break };
                if !frame.is_object() {
                    break;
                }
                if let Some(method) = frame.get("method") {
                    if !method.is_string()
                        || frame.get("id").is_some_and(|v| !v.is_string() && !v.is_i64())
                    {
                        break;
                    }
                    event(frame);
                } else if let Some(id) = frame["id"].as_str() && let Some((reply, _)) = waiting.remove(id) {
                    let result = if let Some(error) = frame.get("error") {
                        (Err(NATIVE), Some(wire_failure(error)))
                    } else {
                        (frame.get("result").cloned().ok_or(NATIVE), None)
                    };
                    let _ = reply.send(result);
                }
            }
        }
    }
    if !stop.is_cancelled() {
        for (reply, _) in waiting.into_values() {
            let _ = reply.send((Err(LOST), Some(Reason::Transport)));
        }
    }
    stop.cancel();
    let _ = timeout(Duration::from_secs(1), ws.close(None)).await;
}

pub fn guard_active(token: CancellationToken) -> Guard {
    Box::new(move || {
        if token.is_cancelled() {
            Err(STALE)
        } else {
            Ok(())
        }
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn recovery_stays_bound_to_the_verified_account() {
        // Vectors from device_recovery.digest (Python json.dumps + SHA-256).
        for (identity, digest) in [
            (
                Account::LoggedOut,
                "01b475f352f3c69445b963813ee52ff365f862379bc5234f0a7d377c08a5c95a",
            ),
            (
                Account::ApiKey,
                "7a34543ecd6fa55886d0e35fb7a17acd7e35d1ec8379e9e507632ecb308ca366",
            ),
            (
                Account::Chat("example".into(), "测试🙂".into()),
                "08ec0e8b0690094294dc54897c02751adffcbadbe1062c6fc29559a3e256b6d9",
            ),
        ] {
            assert_eq!(identity.recovery_digest("binding"), digest);
            assert_ne!(identity.recovery_digest("another-binding"), digest);
        }
    }
}
