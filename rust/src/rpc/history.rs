//! One lazy, serialized, read-only client per Live. Its raw Rpc never escapes.
use super::*;
use crate::{connections::Live, ssh, web::DENIED};
use std::sync::atomic::{AtomicBool, Ordering};
use tokio_util::task::TaskTracker;

#[derive(Clone, Copy, PartialEq, Eq)]
enum Method {
    Items,
    Item,
    Config,
    Queue,
}

impl Method {
    fn parse(name: &str) -> Option<Self> {
        match name {
            "thread/items/list" => Some(Self::Items),
            "thread/items/read" => Some(Self::Item),
            "config/read" => Some(Self::Config),
            "thread/queue/list" => Some(Self::Queue),
            _ => None,
        }
    }

    fn accepts(self, params: &Value) -> bool {
        match self {
            Self::Config => *params == json!({"includeLayers":true,"excludeOrigins":true}),
            Self::Queue => {
                params.as_object().is_some_and(|p| p.len() == 2)
                    && params["limit"].as_u64() == Some(1)
                    && params["threadId"]
                        .as_str()
                        .is_some_and(|s| !s.is_empty() && s.trim() == s && s.chars().count() <= 128)
            }
            Self::Items | Self::Item => params.is_object(),
        }
    }

    fn protected(self) -> bool {
        matches!(self, Self::Config | Self::Queue)
    }
}

/// Enforce isolation even if another internal caller reaches Rpc directly.
/// Replies have no method and can only travel on the live client.
pub(super) fn validate_frame(history: bool, frame: &Value) -> Api<()> {
    let method = frame["method"].as_str().unwrap_or_default();
    let params = &frame["params"];
    let read = Method::parse(method);
    let allowed = if !history {
        read.is_none()
    } else {
        match method {
            "initialize" => params["capabilities"] == json!({"experimentalApi":true}),
            "initialized" => frame.get("id").is_none() && params.is_null(),
            "account/read" => *params == json!({"refreshToken":false}),
            "accountSession/list" => *params == json!({"refreshWorkspaceMetadata":false}),
            _ => read.is_some_and(|m| m.accepts(params)),
        }
    };
    allowed.then_some(()).ok_or(DENIED)
}

pub(crate) struct HistoryRead {
    method: Method,
    name: &'static str,
    params: Value,
    attempt: Option<uuid::Uuid>,
    check: Option<Check>,
}

impl HistoryRead {
    // Validate before opening the channel or requesting either identity.
    pub(crate) fn new(name: &'static str, params: Value) -> Api<Self> {
        let method = Method::parse(name)
            .filter(|kind| kind.accepts(&params))
            .ok_or(DENIED)?;
        Ok(Self {
            method,
            name,
            params,
            attempt: None,
            check: None,
        })
    }

    pub(crate) fn with_check(
        mut self,
        check: impl Future<Output = Api<()>> + Send + 'static,
    ) -> Self {
        self.check = Some(Box::pin(check));
        self
    }

    pub(crate) fn during_attachment(mut self, attempt: Option<uuid::Uuid>) -> Self {
        self.attempt = attempt;
        self
    }
}

struct Client {
    rpc: Rpc,
    changed: Arc<AtomicBool>,
}

fn identity_failure() -> Fault {
    reads::note(Some(Reason::Identity));
    ACCOUNT
}

impl Client {
    fn usable(&self) -> bool {
        !self.changed.load(Ordering::Acquire) && !self.rpc.closed.is_cancelled()
    }

    async fn verify(
        &self,
        method: Method,
        reused: bool,
        primary: &Rpc,
        expected: &Account,
        verify_primary: impl Future<Output = Api<()>>,
    ) -> Api<()> {
        if method.protected()
            && (primary
                .codex_home
                .as_deref()
                .is_none_or(|v| v.trim().is_empty())
                || self.rpc.codex_home != primary.codex_home
                || self.rpc.server_version != primary.server_version)
        {
            return Err(identity_failure());
        }
        if !reused || method.protected() {
            verify_primary.await?;
            if self.rpc.identity().await? != *expected || self.changed.load(Ordering::Acquire) {
                return Err(identity_failure());
            }
        }
        Ok(())
    }

    async fn dispatch(
        &self,
        request: HistoryRead,
        current: impl FnOnce() -> Api<()> + Send + 'static,
    ) -> Api<Value> {
        let changed = self.changed.clone();
        let guard = Guard::checked(
            async move {
                if let Some(check) = request.check {
                    check.await?;
                }
                Ok(())
            },
            move || {
                if changed.load(Ordering::Acquire) {
                    return Err(ACCOUNT);
                }
                current()
            },
        );
        let result = self
            .rpc
            .guarded(request.name, request.params, Some(guard))
            .await;
        if self.changed.load(Ordering::Acquire) {
            return Err(identity_failure());
        }
        if result.is_ok() && !self.usable() {
            return Err(LOST);
        }
        result
    }
}

#[derive(Default)]
struct Slot {
    client: Option<Client>,
    retiring: Option<CancellationToken>,
}

pub(crate) struct History {
    tasks: TaskTracker,
    shutdown: CancellationToken,
    slot: tokio::sync::Mutex<Slot>,
}

impl History {
    pub(crate) fn new(tasks: &TaskTracker, shutdown: &CancellationToken) -> Self {
        Self {
            tasks: tasks.clone(),
            shutdown: shutdown.clone(),
            slot: Default::default(),
        }
    }

    async fn open(&self, live: &Live, slot: &mut Slot) -> Api<Client> {
        let wait = Duration::from_secs(5);
        if let Some(prior) = &slot.retiring {
            timeout(wait, prior.cancelled()).await.map_err(|_| {
                reads::note(Some(Reason::Retiring));
                LOST
            })?;
        }
        if !live.usable() {
            return Err(STALE);
        }
        let ssh = live.ssh.clone();
        let binding = live.target.binding.clone();
        let retired = CancellationToken::new();
        slot.retiring = Some(retired.clone());
        let release = retired.drop_guard();
        let closed = live.rpc.closed.clone();
        // Await the SSH confirmation in its own task. Cancelling the caller
        // or timing out its join marks a late channel for immediate discard.
        let abandoned = CancellationToken::new();
        let _abandon = abandoned.clone().drop_guard();
        let opening = self.tasks.spawn(async move {
            let stream = tokio::select! {
                biased;
                _ = closed.cancelled() => return Err(STALE),
                result = ssh.history_websocket(&binding, abandoned) => result?,
            };
            Ok((stream, release))
        });
        let (stream, release) = timeout(wait, opening)
            .await
            .map_err(|_| ssh::HANDSHAKE)?
            .map_err(|_| LOST)??;
        if !live.usable() {
            return Err(STALE);
        }
        let changed = Arc::new(AtomicBool::new(false));
        let observed = changed.clone();
        let rpc = Rpc::initialize(
            stream,
            &self.tasks,
            &live.rpc.closed,
            &self.shutdown,
            true,
            release.disarm(),
            move |frame, _| {
                if account_changed(&frame) {
                    observed.store(true, Ordering::Release);
                }
            },
        )
        .await?;
        // Initialization may itself announce the current account. The first
        // request verifies both identities before reading any content.
        changed.store(false, Ordering::Release);
        Ok(Client { rpc, changed })
    }

    pub(crate) async fn read(
        &self,
        live: &Live,
        request: HistoryRead,
        removals: u64,
    ) -> Api<Value> {
        // Display-name changes keep this Live and its SSH binding. A
        // transcript waiter revalidates that exact object before returning.
        // Protected reads additionally require the original configuration.
        let revision = request.method.protected().then(|| live.revision());
        let thread = match request.method {
            Method::Config => None,
            _ => {
                let id = crate::sessions::thread_id(&request.params["threadId"])?;
                live.thread_scope.require(id)?;
                Some(id.to_owned())
            }
        };
        let attempt = request.attempt;
        let removed = move |book: &crate::sessions::Book, id: Option<&str>| {
            id.is_some_and(|id| {
                book.removed_after(id, removals)
                    || attempt.is_some_and(|expected| {
                        !book
                            .threads
                            .get(id)
                            .is_some_and(|thread| thread.owns_attachment(expected))
                    })
            })
        };
        let current = || {
            if !live.usable()
                || revision.is_some_and(|v| live.revision() != v)
                || removed(&*live.book()?, thread.as_deref())
            {
                return Err(STALE);
            }
            Ok(())
        };
        let read = async {
            let mut slot = self.slot.lock().await;
            current()?;
            let (client, reused) = match slot.client.take().filter(Client::usable) {
                Some(client) => (client, true),
                None => (self.open(live, &mut slot).await?, false),
            };
            client
                .verify(
                    request.method,
                    reused,
                    &live.rpc,
                    &live.account,
                    live.identity(),
                )
                .await?;
            current()?;
            let book = live.data.clone();
            let invalid = live.invalid.clone();
            let selected = thread.clone();
            let response = client
                .dispatch(request, move || {
                    if invalid.load(Ordering::Acquire)
                        || removed(&*book.lock().map_err(|_| LOST)?, selected.as_deref())
                    {
                        return Err(STALE);
                    }
                    Ok(())
                })
                .await;
            current()?;
            // A cancelled reader drops its borrowed client along with the
            // future. Only a clean response or native RPC rejection may reuse it.
            if client.usable() && matches!(response, Ok(_) | Err(NATIVE)) {
                slot.client = Some(client);
            }
            response
        };
        tokio::select! {
            biased;
            _ = live.rpc.closed.cancelled() => Err(STALE),
            result = timeout(DEFAULT_TIMEOUT, read) => result.unwrap_or_else(|_| {
                reads::note(Some(Reason::Timeout));
                Err(LOST)
            }),
        }
    }
}

#[cfg(test)]
mod tests;
