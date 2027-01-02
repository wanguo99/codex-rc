//! One connection owns one freshness clock. Keep wall times for diagnostics
//! separate from monotonic observation and continuity deadlines.
use super::Book;
use crate::store::now;
use serde_json::{Value, json};
use std::time::Duration;
use tokio::time::Instant;

const BACKOFF: [u64; 5] = [1, 2, 5, 10, 20];

#[derive(Default)]
pub(crate) struct Scan {
    last_success: Option<f64>,
    stale_since: Option<f64>,
    failures: u64,
    error: Option<&'static str>,
    expires: Option<Instant>,
    retry: Option<Instant>,
}

impl Scan {
    pub(crate) fn stale(&self) -> bool {
        self.stale_since.is_some() || self.last_success.is_none()
    }

    pub(crate) fn degraded(&self) -> bool {
        self.failures > BACKOFF.len() as u64
    }

    pub(crate) fn retry(&self) -> Option<Instant> {
        self.retry
    }

    pub(crate) fn view(&self, epoch: &str, listening: bool) -> Value {
        let retry = self
            .retry
            .filter(|at| listening && *at > Instant::now())
            .map(|at| now() + at.saturating_duration_since(Instant::now()).as_secs_f64());
        json!({"epoch":epoch, "lastSuccessAt":self.last_success, "stale":self.stale(),
               "staleSince":self.stale_since, "consecutiveFailures":self.failures,
               "errorCode": self.error, "nextRetryAt": retry, "degraded":self.degraded()})
    }

    fn failed(&mut self, code: &'static str) {
        self.stale_since.get_or_insert_with(now);
        self.error = Some(code);
        self.retry = BACKOFF
            .get(self.failures as usize)
            .map(|&delay| Instant::now() + Duration::from_secs(delay));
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
            if self.scan.failures != 0 {
                self.metrics.scan_recoveries.inc();
            }
            self.scan.last_success = Some(now());
            self.scan.stale_since = None;
            self.scan.error = None;
            self.scan.failures = 0;
            self.scan.retry = None;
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
            .filter(|(_, thread)| thread.discovered())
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

    pub(crate) fn next_expiry(&self) -> Option<Instant> {
        self.scan
            .expires
            .into_iter()
            .chain(self.held.values().map(|(deadline, _)| *deadline))
            .min()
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
            // Expired hints must not leave a path or cooldown that a new
            // attachment with the same opaque root ID could inherit.
            let mut retained = self.paths.clone();
            retained.retain(|_, path| {
                path.last()
                    .is_some_and(|id| self.threads.contains_key(id) || self.held.contains_key(id))
            });
            self.replace_paths(retained);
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
    fn partial_and_failed_scans_share_one_retry_budget_until_manual_success() {
        let mut book = Book::default();
        for (n, delay) in BACKOFF.iter().enumerate() {
            let before = Instant::now();
            if n % 2 == 0 {
                book.scanned(Some("partial"));
            } else {
                book.scan_failed("timeout");
            }
            let deadline = book.scan.retry().unwrap();
            assert!(deadline >= before + Duration::from_secs(*delay));
            assert!(deadline <= Instant::now() + Duration::from_secs(*delay));
            assert!(!book.scan.degraded());
            assert!(book.scan.view("test", false)["nextRetryAt"].is_null());
            assert!(book.scan.view("test", true)["nextRetryAt"].is_number());
        }
        book.scan_failed("timeout");
        assert!(book.scan.degraded());
        assert_eq!(book.scan.retry(), None);
        book.scanned(None);
        assert!(!book.scan.degraded());
        assert!(!book.scan.stale());
        assert_eq!(book.scan.retry(), None);
    }

    #[test]
    fn quarantine_blocks_child_replies_then_releases_the_entire_path() {
        let mut b = Book::default();
        let mut t = Thread::new(&json!({"id":"root","source":"cli","status":{"type":"idle"}}));
        t.attached = true;
        b.threads.insert("root".into(), t);
        let path: Vec<String> = vec!["child".into(), "root".into()];
        b.paths.insert("child".into(), path.clone());
        b.replay_after.insert("child".into(), Instant::now());
        b.wait_ended.insert("child".into(), 1);
        b.child_hint("child", true);
        assert!(b.current_path(&path));
        b.scan_failed("timeout");
        assert!(!b.current_path(&path));
        assert!(b.held["root"].1.has_attention());
        b.held.get_mut("root").unwrap().0 = Instant::now();
        assert!(b.expire());
        assert!(
            b.held.is_empty()
                && b.paths.is_empty()
                && b.wait_ended.is_empty()
                && b.replay_after.is_empty()
        );
    }
    #[test]
    fn earliest_expiry_wakes_before_later_hints_and_scan() {
        let mut book = Book::default();
        book.scanned(None);
        let scan = book.next_expiry().unwrap();
        for (id, seconds) in [("soon", 2), ("later", 1)] {
            book.held.insert(
                id.into(),
                (
                    scan - Duration::from_secs(seconds),
                    Thread::new(&json!({"id":id})),
                ),
            );
        }
        assert_eq!(book.next_expiry(), Some(scan - Duration::from_secs(2)));
        book.held.remove("soon");
        assert_eq!(book.next_expiry(), Some(scan - Duration::from_secs(1)));
        book.held.clear();
        assert_eq!(book.next_expiry(), Some(scan));
    }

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
