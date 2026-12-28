//! Share work only for the lifetime of an in-flight native page. A Live
//! already identifies the owner, workspace, target, native account and epoch.
//! Each HTTP waiter owns its budget, authorization, cursor and deadline.
use super::{RPC_FAILURE, Reason, note};
use crate::web::{Api, INTERNAL};
use futures_util::{
    FutureExt,
    future::{BoxFuture, Shared},
};
use serde_json::Value;
use std::{
    cell::Cell,
    collections::HashMap,
    sync::{Arc, Mutex},
};

#[derive(Clone, Debug, PartialEq, Eq, Hash)]
pub(crate) enum Key {
    Catalog {
        archived: bool,
        pins: Vec<String>,
        search: String,
        limit: usize,
        cursor: Option<String>,
    },
    Transcript {
        preferences: u64,
        thread: String,
        archived: bool,
        attached: Option<uuid::Uuid>,
        position: Option<String>,
    },
}

#[derive(Clone, PartialEq, Eq, Hash)]
struct Scope {
    config: i64,
    revision: u64,
    page: Key,
}

pub(crate) type Page = (Value, Option<String>, Option<crate::sessions::Historical>);
type Task = Shared<BoxFuture<'static, (Api<Arc<Page>>, Option<Reason>)>>;

struct Entry {
    task: Task,
    readers: usize,
}

#[derive(Default)]
pub(crate) struct Pages(Mutex<HashMap<Scope, Entry>>);

struct Waiter<'a> {
    pages: &'a Pages,
    scope: Scope,
    task: Task,
}

impl Drop for Waiter<'_> {
    fn drop(&mut self) {
        let mut pages = self.pages.0.lock().unwrap_or_else(|e| e.into_inner());
        if let Some(entry) = pages.get_mut(&self.scope)
            && entry.task.ptr_eq(&self.task)
        {
            entry.readers -= 1;
            if entry.readers == 0 {
                // The last copy drops outside the lock. This closes only
                // our RPC waiter, never the socket or a native turn.
                pages.remove(&self.scope);
            }
        }
    }
}

impl Pages {
    fn join(
        &self,
        scope: Scope,
        operation: impl Future<Output = Api<Page>> + Send + 'static,
    ) -> Api<Waiter<'_>> {
        let mut pages = self.0.lock().map_err(|_| INTERNAL)?;
        let task = if let Some(entry) = pages.get_mut(&scope)
            && entry.task.peek().is_none()
        {
            entry.readers += 1;
            entry.task.clone()
        } else {
            // The future may be polled on distinct reader tasks. Carry the
            // failure category through the result, never through the first
            // caller's request ID or task-local error alone.
            let task = RPC_FAILURE
                .scope(Cell::new(None), async move {
                    let result = operation.await;
                    (result.map(Arc::new), RPC_FAILURE.with(Cell::get))
                })
                .boxed()
                .shared();
            pages.insert(
                scope.clone(),
                Entry {
                    task: task.clone(),
                    readers: 1,
                },
            );
            task
        };
        Ok(Waiter {
            pages: self,
            scope,
            task,
        })
    }

    pub(crate) async fn read(
        &self,
        config: i64,
        revision: u64,
        page: Key,
        operation: impl Future<Output = Api<Page>> + Send + 'static,
    ) -> Api<Page> {
        let waiter = self.join(
            Scope {
                config,
                revision,
                page,
            },
            operation,
        )?;
        let (result, reason) = waiter.task.clone().await;
        note(reason);
        drop(waiter);
        result.map(Arc::unwrap_or_clone)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::rpc::NATIVE;
    use serde_json::json;

    fn key() -> Key {
        Key::Catalog {
            archived: false,
            pins: Vec::new(),
            search: String::new(),
            limit: 30,
            cursor: None,
        }
    }
    fn scope(revision: u64) -> Scope {
        Scope {
            config: 1,
            revision,
            page: key(),
        }
    }
    #[test]
    fn transcript_waiters_require_equal_positions_and_preference_revisions() {
        let pages = Pages::default();
        let key = |preferences, archived, cursor: &str| Scope {
            page: Key::Transcript {
                thread: "t".to_owned(),
                archived,
                preferences,
                attached: None,
                position: Some(cursor.to_owned()),
            },
            ..scope(1)
        };
        let join = |key| pages.join(key, async { unreachable!() }).unwrap();
        let old = join(key(2, false, "a"));
        let peer = join(key(2, false, "a"));
        assert!(old.task.ptr_eq(&peer.task));
        for next in [key(3, false, "a"), key(2, true, "a"), key(2, false, "b")] {
            assert!(!old.task.ptr_eq(&join(next).task));
        }
    }

    #[tokio::test]
    async fn finished_page_does_not_serve_an_arrival_while_old_waiter_is_leaving() {
        let pages = Pages::default();
        let done = pages
            .join(scope(1), async { Ok((json!(1), None, None)) })
            .unwrap();
        assert_eq!(done.task.clone().await.0.unwrap().0, 1);
        let next = pages
            .join(scope(1), async { Ok((json!(2), None, None)) })
            .unwrap();
        assert!(!next.task.ptr_eq(&done.task));
        drop(done);
        let other = pages.join(scope(1), async { unreachable!() }).unwrap();
        assert!(next.task.ptr_eq(&other.task));
        drop(next);
        assert_eq!(other.task.clone().await.0.unwrap().0, 2);
        drop(other);
        assert!(pages.0.lock().unwrap().is_empty());
    }

    #[tokio::test]
    async fn cancelled_last_consumer_retires_task_and_revision_is_distinct() {
        let pages = Pages::default();
        let (sender, mut dropped) = tokio::sync::oneshot::channel::<()>();
        let one = pages
            .join(scope(1), async move {
                let _sender = sender;
                std::future::pending().await
            })
            .unwrap();
        let two = pages.join(scope(1), async { unreachable!() }).unwrap();
        let other = pages
            .join(scope(2), async { Ok((Value::Null, None, None)) })
            .unwrap();
        assert!(!one.task.ptr_eq(&other.task));
        drop(one);
        assert_eq!(
            dropped.try_recv(),
            Err(tokio::sync::oneshot::error::TryRecvError::Empty)
        );
        drop(two);
        assert!(dropped.await.is_err());
        assert_eq!(pages.0.lock().unwrap().len(), 1);
        drop(other);
        assert!(pages.0.lock().unwrap().is_empty());
    }

    #[tokio::test]
    async fn failure_reason_is_reproduced_in_each_reader_without_caching() {
        let pages = Pages::default();
        let read = || {
            RPC_FAILURE.scope(Cell::new(None), async {
                let result = pages
                    .read(1, 1, key(), async {
                        note(Some(Reason::ItemsUnavailable));
                        tokio::task::yield_now().await;
                        Err(NATIVE)
                    })
                    .await;
                assert_eq!(result.unwrap_err(), NATIVE);
                assert_eq!(RPC_FAILURE.with(Cell::get), Some(Reason::ItemsUnavailable));
            })
        };
        tokio::join!(read(), read());
        assert!(pages.0.lock().unwrap().is_empty());
    }
}
