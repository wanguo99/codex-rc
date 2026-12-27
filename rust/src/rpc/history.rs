//! One lazy history reader per Live. A cancelled caller drops its client so
//! neither an unfinished call nor a late channel open can serve another page.
use super::*;
use crate::{connections::Live, ssh};
use std::sync::atomic::{AtomicBool, Ordering};
use tokio_util::task::TaskTracker;

struct Client {
    rpc: Rpc,
    changed: Arc<AtomicBool>,
}

impl Client {
    fn usable(&self) -> bool {
        !self.changed.load(Ordering::Acquire) && !self.rpc.closed.is_cancelled()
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
        if let Some(prior) = &slot.retiring {
            timeout(Duration::from_secs(5), prior.cancelled())
                .await
                .map_err(|_| {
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
        // Opening the SSH channel may finish after the HTTP reader disappears.
        // In that case only discard the stream. Never initialize it or start a daemon.
        let (stream, release) = self
            .tasks
            .spawn(async move {
                let wait = Duration::from_secs(5);
                let stream = tokio::select! {
                    biased;
                    _ = closed.cancelled() => return Err(STALE),
                    result = timeout(wait, ssh.websocket(&binding, wait)) => {
                        result.map_err(|_| ssh::HANDSHAKE)?.map_err(ssh::OpenFailure::history)?
                    }
                };
                Ok((stream, release))
            })
            .await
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
        // Initialization may itself announce the current account. Re-read
        // both identities after this point before dispatching any item read.
        changed.store(false, Ordering::Release);
        live.identity().await?;
        if rpc.identity().await? != live.account || changed.load(Ordering::Acquire) {
            reads::note(Some(Reason::Identity));
            return Err(ACCOUNT);
        }
        Ok(Client { rpc, changed })
    }

    /// Keep the child RPC private: no caller can attach, claim an approval,
    /// send a write or supply a method name through this channel.
    pub(crate) async fn items(&self, live: &Live, params: Value) -> Api<Value> {
        let read = async {
            let mut slot = self.slot.lock().await;
            let client = match slot.client.take().filter(Client::usable) {
                Some(client) => client,
                None => self.open(live, &mut slot).await?,
            };
            if !live.usable() {
                return Err(STALE);
            }
            let changed = client.changed.clone();
            let guard = Guard::checked(async { Ok(()) }, move || {
                if changed.load(Ordering::Acquire) {
                    Err(ACCOUNT)
                } else {
                    Ok(())
                }
            });
            let response = client
                .rpc
                .guarded("thread/items/list", params, Some(guard))
                .await;
            if client.changed.load(Ordering::Acquire) {
                reads::note(Some(Reason::Identity));
                return Err(ACCOUNT);
            }
            if response.is_ok() && !client.usable() {
                return Err(LOST);
            }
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
