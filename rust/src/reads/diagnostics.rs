use super::{Limit, Reason};
use axum::{extract::MatchedPath, http::Method, response::Response};
use std::{
    collections::HashMap,
    sync::Mutex,
    time::{Duration, Instant},
};

#[derive(Clone, Copy)]
pub struct RequestId(pub uuid::Uuid);

#[derive(Clone, Copy, Debug, Default, Hash, Eq, PartialEq)]
pub(super) struct Tag {
    pub limit: Option<Limit>,
    pub reason: Option<Reason>,
}

// Match only the router's template. Never keep the URL or any path parameters.
pub fn view(method: &Method, path: Option<&MatchedPath>) -> Option<&'static str> {
    if method != Method::GET {
        return None;
    }
    classify(path?.as_str())
}

fn classify(path: &str) -> Option<&'static str> {
    Some(match path.strip_prefix("/api/v2/targets/{target}/")? {
        "preferences" => "preferences",
        "pending" => "pending_index",
        "active-threads" => "active_threads",
        "threads" => "threads",
        "threads/{id}/transcript" => "transcript",
        "threads/{id}/children/{child_id}/transcript" => "child_transcript",
        "threads/{id}/items/{item_id}" => "item",
        "threads/{id}/reading" => "get_reading",
        "threads/{id}/delete-diagnostics" => "delete_diagnostics",
        "threads/{id}/message-time" => "message_time",
        "threads/{id}/control" => "control",
        "limits" => "limits",
        "threads/{id}/interactions" => "interactions",
        _ => return None,
    })
}

#[derive(Hash, Eq, PartialEq)]
struct Group(&'static str, u16, Tag);

#[derive(Default)]
pub struct Log(Mutex<HashMap<Group, (Instant, u64)>>);

impl Log {
    fn sample(&self, group: Group, now: Instant) -> Option<u64> {
        if !matches!(group.1, 409 | 429 | 503) {
            return None;
        }
        let max = if group.0 == "transcript" && group.1 == 503 {
            2
        } else {
            1
        };
        let mut samples = self.0.lock().ok()?;
        let (start, count) = samples.entry(group).or_insert((now, 0));
        if now.saturating_duration_since(*start) >= Duration::from_secs(30) {
            let skipped = count.saturating_sub(max);
            *start = now;
            *count = 1;
            return Some(skipped);
        }
        *count = count.saturating_add(1);
        (*count <= max).then_some(0)
    }

    pub fn record(&self, view: &'static str, response: &Response) {
        let Some(RequestId(id)) = response.extensions().get::<RequestId>() else {
            return;
        };
        let tag = response
            .extensions()
            .get::<Tag>()
            .copied()
            .unwrap_or_default();
        let status = response.status().as_u16();
        let Some(skipped) = self.sample(Group(view, status, tag), Instant::now()) else {
            return;
        };
        let limit = match tag.limit {
            Some(Limit::Target) => "target",
            Some(Limit::Owner) => "owner",
            Some(Limit::Process) => "process",
            None if status == 429 => "request_rate",
            None => "-",
        };
        let reason = match tag.reason {
            Some(Reason::Timeout) => "timeout",
            Some(Reason::Rpc(_)) => "rpc",
            Some(Reason::ItemsUnavailable) => "items_list_unavailable",
            Some(Reason::InvalidResponse) => "invalid_response",
            Some(Reason::Identity) => "history_identity",
            Some(Reason::Transport) => "transport",
            Some(Reason::Socket) => "ssh_socket_unavailable",
            Some(Reason::Proxy) => "ssh_windows_proxy_unavailable",
            Some(Reason::Handshake) => "codex_handshake",
            Some(Reason::Retiring) => "history_channel_busy",
            _ => "-",
        };
        eprintln!(
            "Workspace read failed view={view} status={status} limit={limit} request_id={id} suppressed={skipped} reason={reason}"
        );
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn allowlist_and_independent_time_windows() {
        assert_eq!(
            classify("/api/v2/targets/{target}/threads/{id}/transcript"),
            Some("transcript")
        );
        assert_eq!(
            classify("/api/v2/targets/{target}/threads/{id}/details"),
            None
        );
        assert_eq!(
            classify("/api/v2/targets/private/threads/private/transcript"),
            None
        );
        let log = Log::default();
        let now = Instant::now();
        let sample = |view, status, sec| {
            log.sample(
                Group(view, status, Tag::default()),
                now + Duration::from_secs(sec),
            )
        };
        assert_eq!(sample("transcript", 503, 0), Some(0));
        assert_eq!(sample("transcript", 503, 1), Some(0));
        assert_eq!(sample("transcript", 503, 2), None);
        assert_eq!(sample("transcript", 503, 29), None);
        assert_eq!(sample("transcript", 409, 29), Some(0));
        assert_eq!(sample("transcript", 409, 29), None);
        assert_eq!(sample("threads", 503, 29), Some(0));
        assert_eq!(sample("threads", 503, 29), None);
        assert_eq!(sample("threads", 404, 29), None);
        assert_eq!(sample("transcript", 503, 30), Some(2));
        assert_eq!(sample("threads", 503, 59), Some(1));
    }
}
