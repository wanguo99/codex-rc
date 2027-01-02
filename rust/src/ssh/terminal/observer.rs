//! A pane owns one foreground observer. No probe can block PTY input or output.
//! Coalesce taps while probing. Start the cooldown after delivery, not admission.
use super::*;
use serde_json::Value;
use std::collections::BTreeMap;
use tokio::sync::{mpsc, oneshot};

pub(super) struct Observer<'a> {
    pub app: &'a App,
    pub live: &'a connections::Live,
    pub revision: i64,
    pub thread: &'a str,
    pub ssh: &'a Ssh,
    pub space: &'a str,
    pub pane: &'a inventory::Managed,
    pub initial: (BTreeMap<u8, String>, i64),
    pub requests: mpsc::Receiver<()>,
    pub events: mpsc::Sender<(Value, oneshot::Sender<()>)>,
}

fn interval(state: &str) -> Duration {
    Duration::from_secs(if state == "unknown" { 8 } else { 4 })
}
fn due(last: &str, next: &str, elapsed: i64) -> bool {
    last != next || (next != "unknown" && elapsed >= 60_000)
}

impl Observer<'_> {
    pub(super) async fn run<C, F>(
        mut self,
        check: impl Fn() -> C,
        refresh: impl Fn() -> F,
    ) -> R<Exit>
    where
        C: Future<Output = R<()>>,
        F: Future<Output = R<Option<Vec<Value>>>>,
    {
        let m = self.pane;
        let current = |rows: &[Value]| {
            rows.iter()
                .find(|s| {
                    s["slot"] == m.slot && s["instance"] == m.instance && s["state"] != "ended"
                })
                .and_then(|s| Some((s["state"].as_str()?.to_owned(), s["confirmedAt"].as_i64()?)))
        };
        let events = self.events;
        let send = async |msg: Value| -> R<()> {
            let (tx, ack) = oneshot::channel();
            events.send((msg, tx)).await.map_err(|_| "connection")?;
            ack.await.map_err(|_| "connection")
        };
        let (slots, at) = self.initial;
        let rows = inventory::scan(self.ssh, self.space, slots, at).await;
        check().await?;
        let rows =
            persistence::reconcile(self.app, self.live, self.revision, self.thread, at, rows)
                .await?;
        let (mut last, mut saved) = current(&rows).ok_or("slot")?;
        send(json!({"type":"status","state":last,"slots":rows})).await?;
        loop {
            match timeout(interval(&last), self.requests.recv()).await {
                Ok(None) => return Ok(Exit::Detach),
                Ok(Some(())) => {
                    let rows = match refresh().await {
                        Err("probe") => None,
                        v => v?,
                    };
                    let _ = self.requests.try_recv();
                    if let Some(next) = rows.as_deref().and_then(current) {
                        (last, saved) = next;
                    }
                    send(json!({"type":"inventory","slots":rows})).await?;
                    tokio::time::sleep(Duration::from_secs(1)).await;
                    continue;
                }
                Err(_) => {}
            }
            check().await?;
            let at = (crate::store::now() * 1000.0) as i64;
            let next = inventory::foreground(self.ssh, &m.space, m.slot, &m.instance).await;
            check().await?;
            if !due(&last, next, at - saved) {
                continue;
            }
            if next != "unknown" {
                if !persistence::record(
                    self.app,
                    self.live,
                    self.revision,
                    self.thread,
                    m,
                    next,
                    at,
                )
                .await?
                {
                    continue;
                }
                saved = at;
            }
            send(json!({"type":"status","state":next,"confirmedAt":saved})).await?;
            last = next.to_owned();
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn report_changes_and_known_heartbeats_only() {
        assert_eq!(interval("idle"), Duration::from_secs(4));
        assert_eq!(interval("active"), Duration::from_secs(4));
        assert_eq!(interval("unknown"), Duration::from_secs(8));
        assert!(!due("idle", "idle", 59_999));
        assert!(due("active", "active", 60_000));
        assert!(!due("unknown", "unknown", 70_000));
        assert!(due("active", "idle", 1));
        assert!(due("unknown", "idle", 1));
        assert!(due("active", "unknown", 1));
    }
}
