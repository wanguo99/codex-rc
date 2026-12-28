//! One connection owns one freshness clock. Keep wall times for diagnostics
//! separate from monotonic observation and continuity deadlines.
use super::Book;
use crate::store::now;
use serde_json::{Value, json};
use std::time::Duration;
use tokio::time::Instant;

#[derive(Default)]
pub(crate) struct Scan {
    last_success: Option<f64>,
    stale_since: Option<f64>,
    failures: u64,
    error: Option<&'static str>,
    expires: Option<Instant>,
}

impl Scan {
    pub(crate) fn stale(&self) -> bool {
        self.stale_since.is_some() || self.last_success.is_none()
    }

    pub(crate) fn view(&self, epoch: &str) -> Value {
        json!({"epoch":epoch, "lastSuccessAt":self.last_success, "stale":self.stale(),
               "staleSince":self.stale_since, "consecutiveFailures":self.failures,
               "errorCode": self.error, "nextRetryAt": null, "degraded":false})
    }

    fn failed(&mut self, code: &'static str) {
        self.stale_since.get_or_insert_with(now);
        self.error = Some(code);
        self.failures = self.failures.saturating_add(1);
    }
}

impl Book {
    pub(crate) fn scanned(&mut self, partial: Option<&'static str>) -> bool {
        self.scan.expires = Some(Instant::now() + Duration::from_secs(30));
        let changed = self.scan.stale() || partial.is_some();
        if let Some(code) = partial {
            self.scan.failed(code);
        } else {
            self.scan.last_success = Some(now());
            self.scan.stale_since = None;
            self.scan.error = None;
            self.scan.failures = 0;
        }
        if changed {
            self.changed();
        }
        changed
    }

    fn quarantine(&mut self) {
        // A pending resume does not grant access. It owns its buffer until
        // the independently checked attachment succeeds or is abandoned.
        let ids = self
            .threads
            .iter()
            .filter(|(_, thread)| thread.attached)
            .map(|(id, _)| id.clone())
            .collect::<Vec<_>>();
        for id in ids {
            self.hide(&id);
        }
        self.changed();
    }

    pub(crate) fn scan_failed(&mut self, code: &'static str) {
        self.scan.failed(code);
        self.quarantine();
    }

    pub(crate) fn expire(&mut self) -> bool {
        let instant = Instant::now();
        let held = self.held.len();
        self.held.retain(|_, (deadline, _)| *deadline > instant);
        if self
            .scan
            .expires
            .is_some_and(|deadline| deadline <= instant)
        {
            self.scan.expires = None;
            if !self.scan.stale() {
                self.scan.stale_since = Some(now());
                self.scan.error = Some("expired");
            }
            self.quarantine();
            return true;
        }
        if self.held.len() != held {
            self.changed();
            return true;
        }
        false
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::sessions::Thread;

    #[test]
    fn expiration_is_not_an_rpc_failure_and_does_not_extend_old_hints() {
        let mut book = Book::default();
        let mut thread = Thread::new(&json!({"id":"current","status":{"type":"idle"}}));
        thread.attached = true;
        book.threads.insert("current".into(), thread);
        assert!(book.scanned(None));
        book.scan.expires = Some(Instant::now());
        assert!(book.expire());
        assert_eq!(book.scan.failures, 0);
        assert_eq!(book.scan.error, Some("expired"));
        assert!(book.threads.is_empty());
        assert_eq!(book.held.len(), 1);
        let since = book.scan.stale_since;
        let deadline = book.held["current"].0;
        book.scan_failed("timeout");
        assert_eq!(book.scan.failures, 1);
        assert_eq!(book.scan.stale_since, since);
        assert_eq!(book.held["current"].0, deadline);
        book.held.get_mut("current").unwrap().0 = Instant::now();
        assert!(book.expire());
        assert!(book.held.is_empty());
        assert!(book.scanned(None));
        assert!(!book.scan.stale());
        assert_eq!(book.scan.failures, 0);
        assert!(!book.expire());
    }
}
