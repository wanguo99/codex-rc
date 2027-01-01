//! Small, process-local operational snapshots. Never serialize a book, target, or user.
pub(crate) mod report;
use crate::{platform, store::now, web::App};
use serde::Serialize;
use std::{
    sync::atomic::{AtomicU64, Ordering},
    time::{Duration, Instant},
};

#[derive(Default, Serialize)]
#[serde(transparent)]
pub(crate) struct Count(AtomicU64);

impl Count {
    pub(crate) fn inc(&self) {
        self.0.fetch_add(1, Ordering::Relaxed);
    }
}

#[derive(Default, Serialize)]
#[serde(rename_all = "camelCase")]
pub(crate) struct Counters {
    pub event_send_failures: Count,
    pub scan_recoveries: Count,
    pub native_attachments: Count,
    pub pending_during_attach: Count,
    pub resolved_requests: Count,
    pub transcript_resets: Count,
    pub thread_cleanup_retries: Count,
    pub thread_cleanup_failed: Count,
}

#[derive(Default, Serialize)]
#[serde(rename_all = "camelCase")]
pub(crate) struct Targets {
    pub online_targets: usize,
    pub connecting_targets: usize,
    pub degraded_targets: usize,
    pub stale_scans: usize,
    pub degraded_scans: usize,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub(crate) struct Streams {
    pub event_streams: usize,
    pub stalled_streams: usize,
    pub stalled_feeds: usize,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct Observation<'a> {
    version: u8,
    pid: u32,
    observed_at: f64,
    in_flight_reads: usize,
    #[serde(flatten)]
    streams: Streams,
    #[serde(flatten)]
    targets: Targets,
    #[serde(flatten)]
    counters: &'a Counters,
}

fn publish(app: &App) -> Option<()> {
    let observation = Observation {
        version: 1,
        pid: std::process::id(),
        observed_at: now(),
        in_flight_reads: app.reads.total(),
        streams: app.hub.watchers.observations(Instant::now()).ok()?,
        targets: app.hub.observations().ok()?,
        counters: &app.hub.metrics,
    };
    let data = serde_json::to_vec(&observation).ok()?;
    platform::replace_private(&app.cfg.dir.join("operational-central.json"), &data).ok()
}

/// Drain in-flight file publication before releasing the instance lock.
pub(crate) async fn observe(app: App) {
    while !app.draining.is_cancelled() {
        let current = app.clone();
        if !matches!(
            tokio::task::spawn_blocking(move || publish(&current)).await,
            Ok(Some(()))
        ) {
            eprintln!("Private operational observation unavailable.");
        }
        tokio::select! {
            _ = app.draining.cancelled()=>break,
            _ = tokio::time::sleep(Duration::from_secs(15))=>{}
        }
    }
}
