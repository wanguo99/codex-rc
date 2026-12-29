//! Per-request catalog admission. No application or network work under a budget lock.
mod budget;
mod diagnostics;
mod pages;
pub(crate) use pages::{Key as PageKey, Page, Pages};

use crate::{
    auth::User,
    connections::Live,
    rpc,
    web::{Api, App, Fault, STALE},
};
use axum::{
    Json,
    http::{HeaderValue, StatusCode, header},
    response::{IntoResponse, Response},
};
use budget::{Budget, Limit};
pub(crate) use budget::{OWNER as OWNER_LIMIT, TARGET as TARGET_LIMIT};
use diagnostics::{Log, Tag};
pub use diagnostics::{RequestId, view};
use serde_json::Value;
use std::{cell::Cell, sync::Arc, time::Duration};

pub struct Reads {
    preferences: Arc<Budget>,
    native: Arc<Budget>,
    snapshots: Arc<Budget>,
    pub log: Log,
}

impl Default for Reads {
    fn default() -> Self {
        Self {
            native: Default::default(),
            snapshots: Default::default(),
            log: Default::default(),
            preferences: Budget::preferences(),
        }
    }
}
impl Reads {
    pub(crate) async fn preference_slot(
        &self,
        user: &User,
        target: &str,
    ) -> Api<impl Drop + use<>> {
        self.preferences
            .acquire(&user.id, target, true)
            .await
            .map_err(|_| PREFERENCE_BUSY)
    }
    // A diagnostic probe never joins the interactive read queue.
    pub(crate) async fn try_native(&self, owner: &str, target: &str) -> Option<impl Drop> {
        self.native.acquire(owner, target, false).await.ok()
    }

    pub(crate) fn in_flight(&self, owner: &str) -> std::collections::HashMap<String, usize> {
        let mut counts = std::collections::HashMap::new();
        self.native.count_active(owner, &mut counts);
        self.snapshots.count_active(owner, &mut counts);
        counts
    }

    pub(crate) fn total(&self) -> usize {
        self.native.active_len() + self.snapshots.active_len()
    }

    pub fn validate(&self) -> anyhow::Result<()> {
        anyhow::ensure!(
            !Arc::ptr_eq(&self.native, &self.snapshots),
            "Native and snapshot reads require independent budgets"
        );
        Ok(())
    }
}

#[derive(Debug, Clone, Copy, Eq, PartialEq)]
pub enum Kind {
    Preference,
    Native,
    Snapshot,
    Transcript,
    Child,
    Item,
    Image,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum Reason {
    Timeout,
    Rpc(rpc::Rejection),
    ItemsUnavailable,
    InvalidResponse,
    Identity,
    Transport,
    Socket,
    Proxy,
    Handshake,
    Retiring,
    TooLarge,
}

// Keep the native error type on this caller's future only. Shared RPC traffic
// never carries a browser identity; write paths keep their existing Faults.
tokio::task_local! {static RPC_FAILURE:Cell<Option<Reason>>;}

pub fn note(reason: Option<Reason>) {
    let _ = RPC_FAILURE.try_with(|slot| slot.set(reason));
}

/// Keep a background scan's native failure local to the scan. Preserve
/// the reason for a manual scan so its HTTP caller can classify it too.
pub(crate) async fn observe<T>(request: impl Future<Output = T>) -> (T, Option<Reason>) {
    let (result, reason) = RPC_FAILURE
        .scope(Cell::new(None), async {
            let result = request.await;
            (result, RPC_FAILURE.with(Cell::get))
        })
        .await;
    note(reason);
    (result, reason)
}

#[derive(Debug)]
pub struct Refusal(Fault, Tag);
pub type Read = Result<Json<Value>, Refusal>;

impl From<Fault> for Refusal {
    fn from(fault: Fault) -> Self {
        Self(fault, Tag::default())
    }
}

impl IntoResponse for Refusal {
    fn into_response(self) -> Response {
        let mut response = self.0.into_response();
        if self.1.limit.is_some() {
            response
                .headers_mut()
                .insert(header::RETRY_AFTER, HeaderValue::from_static("1"));
        }
        response.extensions_mut().insert(self.1);
        response
    }
}

const PREFERENCE_BUSY: Fault = Fault(
    StatusCode::TOO_MANY_REQUESTS,
    "HTTP_429",
    "偏好同步请求过多。",
);
impl Refusal {
    // A read that was already waiting on the native reply lost its
    // transport. Keep an obsolete request rejected before dispatch stale.
    pub(crate) fn interrupted_rpc(self) -> Self {
        if self.0 == STALE {
            Self::unavailable(Kind::Native, Reason::Transport)
        } else {
            self
        }
    }
    fn limited(limit: Limit) -> Self {
        Self(
            Fault(
                StatusCode::TOO_MANY_REQUESTS,
                "HTTP_429",
                "环境读取请求过多，请稍候。",
            ),
            Tag {
                limit: Some(limit),
                reason: None,
            },
        )
    }
    fn unavailable(kind: Kind, reason: Reason) -> Self {
        if reason == Reason::TooLarge {
            return rpc::HISTORY_TOO_LARGE.into();
        }
        // Fault text must be static and must never include native response data.
        macro_rules! message {
            ($resource:literal) => {
                match reason {
                    Reason::Timeout => concat!($resource, "读取超时，请稍后重试。"),
                    Reason::Rpc(_) => concat!($resource, "暂时无法从 Codex 获取，请稍后重试。"),
                    Reason::ItemsUnavailable => concat!($resource, "暂不支持按条分页读取，请稍后重试。"),
                    Reason::InvalidResponse => concat!($resource, "返回格式异常，请稍后重试。"),
                    Reason::Identity => concat!($resource, "读取时未能核实 Codex 账号，请稍后重试。"),
                    Reason::Transport => concat!($resource, "读取连接暂时不可用，请稍后重试。"),
                    Reason::Socket => concat!($resource, "读取通道无法打开 Codex 控制套接字，请稍后重试。"),
                    Reason::Proxy => concat!($resource, "读取通道无法打开 Codex 代理，请稍后重试。"),
                    Reason::Handshake => concat!($resource, "读取通道与 Codex 握手未完成，请稍后重试。"),
                    Reason::Retiring => concat!($resource, "读取通道仍在释放，请稍后重试。"),
                    Reason::TooLarge => unreachable!(),
                }
            };
        }
        let message = match kind {
            Kind::Transcript => message!("历史消息"),
            Kind::Child => message!("子智能体历史消息"),
            Kind::Item => message!("消息详情"),
            Kind::Image => message!("图片预览"),
            _ => "暂时无法读取此环境的 Codex 数据。",
        };
        Self(
            Fault(
                StatusCode::SERVICE_UNAVAILABLE,
                "TARGET_READ_UNAVAILABLE",
                message,
            ),
            Tag {
                limit: None,
                reason: Some(reason),
            },
        )
    }
}

pub async fn run(
    app: &App,
    user: &User,
    live: &Arc<Live>,
    kind: Kind,
    operation: impl Future<Output = Api>,
) -> Read {
    let snapshot = kind == Kind::Snapshot;
    let deadline = tokio::time::Instant::now()
        + Duration::from_secs(if kind == Kind::Preference { 20 } else { 25 });
    let budget = if kind == Kind::Preference {
        &app.reads.preferences
    } else if snapshot {
        &app.reads.snapshots
    } else {
        &app.reads.native
    };
    let permit = budget
        .acquire(&user.id, &live.target.id, !snapshot)
        .await
        .map_err(|limit| {
            let mut error = Refusal::limited(limit);
            if kind == Kind::Preference {
                error.0 = PREFERENCE_BUSY;
            }
            error
        })?;
    let read = async {
        if permit.waited {
            live.recheck(app, user).await?;
        }
        let result = operation.await?;
        live.recheck(app, user).await?;
        Ok(result)
    };
    let bounded = async {
        let result = tokio::select! {
            biased;
            result = tokio::time::timeout_at(deadline, read) => {
                result.map_err(|_| Refusal::unavailable(kind, Reason::Timeout))?
            }
            _ = live.closed.cancelled() => return Err(STALE.into()),
            _ = app.stop.cancelled() => return Err(STALE.into()),
        };
        result.map_err(|fault| {
            let reported = RPC_FAILURE.with(Cell::get);
            let reason = match fault {
                rpc::NATIVE => reported.unwrap_or(Reason::InvalidResponse),
                // Explicit disconnect can drop the RPC sender before the
                // cancellation branch is polled. Keep that a stale epoch.
                rpc::LOST
                    if live.closed.is_cancelled()
                        && matches!(reported, None | Some(Reason::Transport)) =>
                {
                    return STALE.into();
                }
                rpc::LOST => reported.unwrap_or(Reason::Transport),
                rpc::ACCOUNT if reported.is_some() => Reason::Identity,
                crate::ssh::CHANNEL if live.target.binding.pin.os == crate::trust::Os::Windows => {
                    Reason::Proxy
                }
                crate::ssh::CHANNEL | crate::ssh::SOCKET_IO => Reason::Socket,
                crate::ssh::PROXY => Reason::Proxy,
                crate::ssh::HANDSHAKE | crate::ssh::HANDSHAKE_IO => Reason::Handshake,
                crate::ssh::LINK => Reason::Transport,
                _ => return fault.into(),
            };
            Refusal::unavailable(kind, reason)
        })
    };
    RPC_FAILURE.scope(Cell::new(None), bounded).await
}

#[cfg(test)]
mod tests {
    use super::*;

    #[tokio::test]
    async fn diagnostics_count_only_active_owner_permits_from_both_budgets() {
        let reads = Reads::default();
        let native = reads.try_native("owner", "one").await.unwrap();
        let snapshot = reads
            .snapshots
            .acquire("owner", "one", false)
            .await
            .unwrap();
        let _other = reads.try_native("peer", "two").await.unwrap();
        let counts = reads.in_flight("owner");
        assert_eq!(counts.len(), 1);
        assert_eq!(counts["one"], 2);
        drop((native, snapshot));
        assert!(reads.in_flight("owner").is_empty());
    }

    #[test]
    fn preflight_rejects_shared_read_pools() {
        let mut reads = Reads::default();
        reads.validate().unwrap();
        reads.snapshots = reads.native.clone();
        assert!(reads.validate().is_err());
    }

    #[test]
    fn controlled_failure_messages_and_no_operation_receipt() {
        for (reason, detail) in [
            (Reason::Rpc(rpc::Rejection::Other), "从 Codex 获取"),
            (Reason::Timeout, "读取超时"),
            (Reason::InvalidResponse, "返回格式异常"),
            (Reason::Identity, "核实 Codex 账号"),
            (Reason::Socket, "控制套接字"),
            (Reason::Proxy, "无法打开 Codex 代理"),
            (Reason::Retiring, "读取通道仍在释放"),
            (Reason::Handshake, "握手未完成"),
            (Reason::Transport, "连接暂时不可用"),
            (Reason::ItemsUnavailable, "按条分页"),
        ] {
            let refusal = Refusal::unavailable(Kind::Transcript, reason);
            assert_eq!(refusal.0.0, StatusCode::SERVICE_UNAVAILABLE);
            assert_eq!(refusal.0.1, "TARGET_READ_UNAVAILABLE");
            assert!(refusal.0.2.starts_with("历史消息") && refusal.0.2.contains(detail));
            assert_eq!(refusal.1.reason, Some(reason));
            let child = Refusal::unavailable(Kind::Child, reason);
            assert_eq!(child.0.2, format!("子智能体{}", refusal.0.2));
            let image = Refusal::unavailable(Kind::Image, reason);
            assert_eq!(image.0.2, refusal.0.2.replacen("历史消息", "图片预览", 1));
            let item = Refusal::unavailable(Kind::Item, reason);
            assert_eq!(item.0.2, refusal.0.2.replacen("历史消息", "消息详情", 1));
        }
        let huge = Refusal::unavailable(Kind::Transcript, Reason::TooLarge);
        assert_eq!(huge.0.0, StatusCode::CONFLICT);
        assert!(huge.0.2.contains("原终端"));
    }
}
