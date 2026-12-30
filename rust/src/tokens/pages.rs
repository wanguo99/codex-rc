//! Bounded per-Live windows for oversized encrypted values and for
//! comparable pagination handles. A handle by itself proves nothing:
//! the original scope and expiry are still checked on every use.
use crate::web::{Api, INTERNAL, STALE};
use std::{borrow::Cow, collections::VecDeque, sync::Mutex};
use uuid::Uuid;

// One SFTP response can contain 80 children, 64 ancestors and a page
// position. Even the first breadcrumb must still work when the last is signed.
const MAX_ENTRIES: usize = 160;
const MAX_BYTES: usize = 1024 * 1024;

#[derive(Default)]
pub(crate) struct LongPages(Mutex<VecDeque<(String, String)>>);

impl LongPages {
    pub(super) fn store(&self, value: Option<String>, limit: usize) -> Api<Option<String>> {
        let Some(token) = value else {
            return Ok(None);
        };
        if token.len() <= limit {
            return Ok(Some(token));
        }
        let handle = format!("~{}", Uuid::new_v4());
        self.insert(handle.clone(), token)?;
        Ok(Some(handle))
    }

    pub(super) fn insert(&self, handle: String, token: String) -> Api<()> {
        if token.len() > MAX_BYTES {
            return Err(STALE);
        }
        let mut entries = self.0.lock().map_err(|_| INTERNAL)?;
        // Concurrent reads and repeated positions must not renew the original
        // expiry or consume another slot for the same handle.
        if entries.iter().any(|(key, _)| *key == handle) {
            return Ok(());
        }
        let mut bytes = token.len() + entries.iter().map(|(_, v)| v.len()).sum::<usize>();
        while entries.len() >= MAX_ENTRIES || bytes > MAX_BYTES {
            bytes -= entries.pop_front().ok_or(INTERNAL)?.1.len();
        }
        entries.push_back((handle, token));
        Ok(())
    }

    pub(super) fn resolve<'a>(&self, value: Option<&'a str>) -> Api<Option<Cow<'a, str>>> {
        let Some(token) = value else {
            return Ok(None);
        };
        if !token.starts_with('~') {
            return Ok(Some(Cow::Borrowed(token)));
        }
        let entries = self.0.lock().map_err(|_| INTERNAL)?;
        let (_, data) = entries.iter().find(|(k, _)| k == token).ok_or(STALE)?;
        Ok(Some(Cow::Owned(data.clone())))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn repeated_position_keeps_the_first_envelope() {
        let pages = LongPages::default();
        pages.insert("~a".into(), "first".into()).unwrap();
        pages.insert("~b".into(), "second".into()).unwrap();
        pages.insert("~a".into(), "renewed".into()).unwrap();
        assert_eq!(pages.0.lock().unwrap().len(), 2);
        assert_eq!(pages.resolve(Some("~a")).unwrap().as_deref(), Some("first"));
    }

    #[test]
    fn long_envelopes_are_bounded_by_bytes_count_and_epoch() {
        let pages = LongPages::default();
        assert_eq!(
            pages.store(Some("short".into()), 5).unwrap().as_deref(),
            Some("short")
        );
        let token = "a".repeat(MAX_BYTES / 2 + 1);
        let first = pages.store(Some(token.clone()), 4200).unwrap().unwrap();
        assert_eq!(
            pages.resolve(Some(&first)).unwrap().as_deref(),
            Some(token.as_str())
        );
        assert_eq!(LongPages::default().resolve(Some(&first)), Err(STALE));
        let second = pages.store(Some(token), 4200).unwrap().unwrap();
        assert_eq!(pages.resolve(Some(&first)), Err(STALE));
        for _ in 0..MAX_ENTRIES {
            pages.store(Some("b".repeat(4201)), 4200).unwrap();
        }
        assert_eq!(pages.resolve(Some(&second)), Err(STALE));
        assert_eq!(pages.0.lock().unwrap().len(), MAX_ENTRIES);
    }
}
