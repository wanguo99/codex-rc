//! Internal App Server protocol. Never accepts an RPC method name from a browser.
use crate::{
    reads::{self, Reason},
    ssh::Ws,
    web::{Api, BUSY, Fault, STALE},
};
use axum::http::StatusCode;
use futures_util::{SinkExt, StreamExt};
use serde_json::{Value, json};
use std::{
    collections::HashMap,
    pin::Pin,
    sync::{Arc, Mutex},
    time::Duration,
};
use tokio::{
    io::{AsyncRead, AsyncWrite},
    sync::{Notify, mpsc, oneshot},
    time::{Instant, timeout, timeout_at},
};
use tokio_tungstenite::{WebSocketStream, tungstenite::Message};
use tokio_util::sync::CancellationToken;
mod history;
mod identity;
mod rejection;
mod wire;
pub(crate) use history::{History, HistoryRead};
pub(crate) use identity::{FIRST_LOGIN, Identities, Purpose};
pub(crate) use rejection::Rejection;
use wire::reader;

pub(crate) const HISTORY_TOO_LARGE: Fault = Fault(
    StatusCode::CONFLICT,
    "HTTP_409",
    "单条历史内容超过读取上限，请在原终端查看。",
);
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
pub const INIT: Fault = Fault(
    StatusCode::BAD_GATEWAY,
    "codex_initialize_failed",
    "SSH 已连接，但 Codex 初始化失败。",
);
pub const INIT_IO: Fault = Fault(StatusCode::SERVICE_UNAVAILABLE, INIT.1, INIT.2);
pub const INIT_TIMEOUT: Fault = Fault(
    StatusCode::GATEWAY_TIMEOUT,
    "codex_initialize_timeout",
    "Codex 初始化超时，请确认目标后台正常。",
);
pub const TIMEOUT: Fault = Fault(StatusCode::GATEWAY_TIMEOUT, LOST.1, LOST.2);
pub const CATALOG_TIMEOUT: Fault = Fault(
    StatusCode::GATEWAY_TIMEOUT,
    "codex_catalog_timeout",
    "Codex 已初始化，但读取会话目录超时。",
);
pub const CATALOG_REJECTED: Fault = Fault(
    StatusCode::BAD_GATEWAY,
    "codex_catalog_rejected",
    "目标 Codex 未接受会话目录查询，请检查 CLI 版本。",
);
pub const CATALOG_LOST: Fault = Fault(
    StatusCode::SERVICE_UNAVAILABLE,
    "codex_connection_lost",
    "Codex 连接在验证期间断开，请检查目标后台。",
);
const DEFAULT_TIMEOUT: Duration = Duration::from_secs(20);
type Response = (Api<(Value, u64)>, Option<Reason>);
type Reply = oneshot::Sender<Response>;

type Check = Pin<Box<dyn Future<Output = Api<()>> + Send>>;
pub struct Guard {
    preflight: Option<Check>,
    check: Check,
    mark: Box<dyn FnOnce() -> Api<()> + Send>,
    gate: Arc<Mutex<()>>,
}

impl Guard {
    /// The reader runs this local check after dequeueing and serialization.
    /// Never issue another RPC from the check. The mark must be synchronous.
    pub fn checked(
        check: impl Future<Output = Api<()>> + Send + 'static,
        mark: impl FnOnce() -> Api<()> + Send + 'static,
    ) -> Self {
        Self {
            preflight: None,
            check: Box::pin(check),
            mark: Box::new(mark),
            gate: Arc::new(Mutex::new(())),
        }
    }

    /// Run the request's native identity proof on the caller's task. Only
    /// local checks and the synchronous claim run under write serialization.
    pub fn with_preflight(mut self, check: impl Future<Output = Api<()>> + Send + 'static) -> Self {
        self.preflight = Some(Box::pin(check));
        self
    }

    async fn prepare(
        self,
        reply: &mut Reply,
        stop: &CancellationToken,
        deadline: Instant,
    ) -> Api<()> {
        tokio::select! {
            biased;
            _ = stop.cancelled() => return Err(LOST),
            _ = reply.closed() => return Err(LOST),
            result = self.check => result?,
        }
        let _hold = self.gate.lock().map_err(|_| LOST)?;
        if reply.is_closed() || stop.is_cancelled() || Instant::now() >= deadline {
            return Err(LOST);
        }
        (self.mark)()
    }
}

// A timeout or dropped caller must close the receiver before a later mark,
// or wait for a mark already in progress to publish the sent flag. The gate
// never spans an asynchronous check, delivery, or the wait for a response.
struct Pending {
    done: oneshot::Receiver<Response>,
    gate: Option<Arc<Mutex<()>>>,
    abandoned: Arc<Notify>,
}

impl Drop for Pending {
    fn drop(&mut self) {
        let _hold = self.gate.as_ref().map(|gate| gate.lock());
        self.done.close();
        self.abandoned.notify_one();
    }
}

fn wire_failure(error: &Value) -> Reason {
    match Rejection::from_wire(error) {
        Rejection::ItemsUnavailable => Reason::ItemsUnavailable,
        Rejection::Other if error["code"] == -32601 => Reason::Rpc(Rejection::MethodNotFound),
        Rejection::Other if error["code"] == -32602 => {
            Reason::Rpc(Rejection::InvalidMethodOrParams)
        }
        other => Reason::Rpc(other),
    }
}
struct Outgoing {
    frame: Value,
    reply: Reply,
    guard: Option<Guard>,
    deadline: Instant,
}

pub struct Rpc {
    history: bool,
    sender: mpsc::Sender<Outgoing>,
    pub closed: CancellationToken,
    abandoned: Arc<Notify>,
    pub codex_home: Option<String>,
    pub server_version: Option<(u32, u32, u32)>,
}

impl Drop for Rpc {
    fn drop(&mut self) {
        self.closed.cancel();
    }
}

pub(crate) fn account_changed(frame: &Value) -> bool {
    frame["method"] == "account/updated" && !routing_ready(frame)
}

pub(crate) fn routing_ready(frame: &Value) -> bool {
    frame["method"] == "account/updated"
        && frame.get("id").is_none()
        && frame["params"]["reason"] == "workspaceRoutingReady"
        && matches!(
            frame["params"]["authMode"].as_str(),
            Some("chatgpt" | "chatgptAuthTokens")
        )
}

fn version(agent: &str) -> Option<(u32, u32, u32)> {
    let (name, rest) = agent.split_once('/')?;
    if name.is_empty() || name.contains(char::is_whitespace) {
        return None;
    }
    let mut parts = rest.split(char::is_whitespace).next()?.split('.');
    let mut number = || {
        let digits = parts.next()?;
        if !(1..=6).contains(&digits.len()) || !digits.bytes().all(|c| c.is_ascii_digit()) {
            return None;
        }
        digits.parse::<u32>().ok()
    };
    let build = (number()?, number()?, number()?);
    parts.next().is_none().then_some(build)
}

impl Rpc {
    pub async fn open(
        stream: Ws,
        tasks: &tokio_util::task::TaskTracker,
        stop: &CancellationToken,
        on_event: impl FnMut(Value, u64) + Send + 'static,
    ) -> Api<Self> {
        Self::initialize(
            stream,
            tasks,
            stop,
            stop,
            false,
            CancellationToken::new(),
            on_event,
        )
        .await
        .map_err(|failure| match failure {
            LOST => INIT_IO,
            NATIVE => INIT,
            other => other,
        })
    }

    async fn initialize<S: AsyncRead + AsyncWrite + Unpin + Send + 'static>(
        stream: WebSocketStream<S>,
        tasks: &tokio_util::task::TaskTracker,
        stop: &CancellationToken,
        shutdown: &CancellationToken,
        history: bool,
        retired: CancellationToken,
        on_event: impl FnMut(Value, u64) + Send + 'static,
    ) -> Api<Self> {
        let (sender, rx) = mpsc::channel(64);
        let closed = stop.child_token();
        let abandoned = Arc::new(Notify::new());
        let reading = reader(
            stream,
            rx,
            closed.clone(),
            shutdown.clone(),
            abandoned.clone(),
            history,
            on_event,
        );
        let retire = retired.drop_guard();
        tasks.spawn(async move {
            let _retire = retire;
            reading.await;
        });
        let mut rpc = Self {
            history,
            sender,
            closed,
            abandoned,
            codex_home: None,
            server_version: None,
        };
        let mut capabilities = json!({"experimentalApi":true});
        if !history {
            capabilities["requiredHumanApproval"] = json!(true);
        }
        let params = json!({
            "clientInfo": {
                "name": "codex-rc", "title": "Codex RC", "version": env!("CARGO_PKG_VERSION")
            },
            "capabilities": capabilities
        });
        let init = rpc.call("initialize", params).await.map_err(|failure| {
            if history && failure == INIT_TIMEOUT {
                LOST
            } else {
                failure
            }
        })?;
        rpc.send(json!({"method":"initialized"}), None).await?;
        rpc.codex_home = init["codexHome"].as_str().map(str::to_owned);
        rpc.server_version = init["userAgent"].as_str().and_then(version);
        Ok(rpc)
    }
    async fn send(&self, frame: Value, guard: Option<Guard>) -> Api<(Value, u64)> {
        self.send_until(frame, guard, Instant::now() + DEFAULT_TIMEOUT)
            .await
    }
    async fn send_until(
        &self,
        frame: Value,
        mut guard: Option<Guard>,
        deadline: Instant,
    ) -> Api<(Value, u64)> {
        reads::note(None);
        history::validate_frame(self.history, &frame)?;
        if let Some(check) = guard.as_mut().and_then(|g| g.preflight.take()) {
            tokio::select! {
                biased;
                _ = self.closed.cancelled() => return Err(LOST),
                result = timeout_at(deadline, check) => result.map_err(|_| LOST)??,
            }
        }
        let timeout_error = if frame["method"] == "initialize" {
            INIT_TIMEOUT
        } else {
            LOST
        };
        let (reply, done) = oneshot::channel();
        let mut pending = Pending {
            done,
            gate: guard.as_ref().map(|g| g.gate.clone()),
            abandoned: self.abandoned.clone(),
        };
        self.sender
            .try_send(Outgoing {
                frame,
                reply,
                guard,
                deadline,
            })
            .map_err(|e| match e {
                mpsc::error::TrySendError::Closed(_) => LOST,
                mpsc::error::TrySendError::Full(_) => BUSY,
            })?;
        let (result, reason) = timeout_at(deadline, &mut pending.done)
            .await
            .map_err(|_| {
                reads::note(Some(Reason::Timeout));
                timeout_error
            })?
            .map_err(|_| LOST)?;
        reads::note(reason);
        result
    }
    pub async fn call(&self, method: &'static str, params: Value) -> Api<Value> {
        self.guarded(method, params, None).await
    }
    pub async fn call_timeout(
        &self,
        method: &'static str,
        params: Value,
        wait: Duration,
    ) -> Api<Value> {
        timeout(wait, self.call(method, params))
            .await
            .map_err(|_| {
                reads::note(Some(Reason::Timeout));
                TIMEOUT
            })?
    }
    pub async fn guarded(
        &self,
        method: &'static str,
        params: Value,
        guard: Option<Guard>,
    ) -> Api<Value> {
        self.request(method, params, guard)
            .await
            .map(|(result, _)| result)
    }
    pub async fn request(
        &self,
        method: &'static str,
        params: Value,
        guard: Option<Guard>,
    ) -> Api<(Value, u64)> {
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
        self.identity_with_plan().await.map(|(account, _)| account)
    }
    pub(crate) async fn identity_with_plan(&self) -> Api<(Account, Option<String>)> {
        let result = self
            .read_identity()
            .await
            .map_err(|error| if error == TIMEOUT { LOST } else { error });
        if matches!(result, Err(ACCOUNT | NATIVE)) {
            reads::note(Some(Reason::Identity));
        }
        result
    }
    async fn read_identity(&self) -> Api<(Account, Option<String>)> {
        let state = self
            .call("account/read", json!({"refreshToken":false}))
            .await?;
        let account = state.get("account").ok_or(ACCOUNT)?;
        if state["requiresOpenaiAuth"].is_boolean() {
            if account.is_null() {
                return Ok((Account::LoggedOut, None));
            }
            if account["type"] == "apiKey" {
                return Ok((Account::ApiKey, None));
            }
        }
        if account["type"] != "chatgpt" {
            return Err(ACCOUNT);
        }
        // A subscription is display metadata, never part of a principal.
        let plan = account["planType"].as_str().map(str::to_owned);
        let user = valid(&state["userId"]);
        let workspace = valid(&state["workspaceRouting"]["chatgptAccountId"]);
        if let (Some(a), Some(b)) = (user, workspace) {
            return Ok((Account::Chat(a.into(), b.into()), plan));
        }
        let list = self
            .call_timeout(
                "accountSession/list",
                json!({"refreshWorkspaceMetadata":false}),
                Duration::from_secs(3),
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
        Ok((Account::Chat(a.into(), b.into()), plan))
    }
}

fn valid(v: &Value) -> Option<&str> {
    v.as_str().filter(|s| !s.trim().is_empty())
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

async fn deliver<S: AsyncRead + AsyncWrite + Unpin>(
    socket: &mut WebSocketStream<S>,
    msg: Message,
    stop: &CancellationToken,
) -> bool {
    tokio::select! {
        biased;
        _ = stop.cancelled() => false,
        result = timeout(Duration::from_secs(5), socket.send(msg)) => matches!(result, Ok(Ok(()))),
    }
}

pub fn guard_active(token: CancellationToken) -> Guard {
    Guard::checked(async { Ok(()) }, move || {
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
    fn only_a_routing_notice_can_keep_the_account_binding() {
        let mut frame = json!({"method":"account/updated", "params":{"reason":"workspaceRoutingReady","authMode":"chatgpt"}});
        assert!(!account_changed(&frame));
        frame["params"]["authMode"] = json!("chatgptAuthTokens");
        assert!(!account_changed(&frame));
        frame["id"] = json!(1);
        assert!(account_changed(&frame));
        frame.as_object_mut().unwrap().remove("id");
        frame["params"]["authMode"] = json!("apiKey");
        assert!(account_changed(&frame));
    }

    #[test]
    fn native_build_is_three_bounded_ascii_components() {
        assert_eq!(version("fixture/0.180.1 host"), Some((0, 180, 1)));
        assert_eq!(version("fixture/001.2.999999"), Some((1, 2, 999999)));
        for agent in [
            "bad name/0.1.2",
            "/0.1.2",
            "name/1.2",
            "name/1.2.3.4",
            "name/1.2.3-preview",
            "name/1.2.1234567",
            "name/1.2.３",
        ] {
            assert_eq!(version(agent), None);
        }
    }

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

#[cfg(test)]
mod delivery_tests;
