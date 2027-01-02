//! Retry only a verified, loaded descendant that is still awaiting approval.
//! The lease is also a cancellation fence for events arriving during the read.
use super::*;
use std::{sync::Arc, time::Duration};
use tokio::time::{Instant, timeout_at};

#[derive(Clone)]
struct Attempt {
    path: Vec<String>,
    instance: uuid::Uuid,
    retry: Instant,
}

impl Attempt {
    fn current(&self, book: &Book) -> bool {
        book.replay_after.get(&self.path[0]) == Some(&self.retry)
            && book.missing_child(&self.path)
            && book.threads[self.path.last().unwrap()].instance == self.instance
    }

    fn valid_row(&self, row: &Value) -> bool {
        row["id"] == self.path[0]
            && sessions::metadata(row)
            && parent(row) == Some(self.path[1].as_str())
    }

    async fn probe(
        &self,
        app: &App,
        user: &User,
        l: &Arc<Live>,
        source: ScanSource,
    ) -> Api<Status> {
        let id = &self.path[0];
        source.verify(app, user, l).await?;
        let data = l
            .rpc
            .call("thread/read", json!({"threadId":id,"includeTurns":false}))
            .await?;
        if !self.valid_row(&data["thread"]) {
            return Ok(Status::Lost);
        }
        if !waiting(&data["thread"]) {
            return Ok(Status::Ended);
        }
        if !self.current(&*l.book()?) {
            return Err(STALE);
        }
        let (app, user, entry) = (app.clone(), user.clone(), l.clone());
        let (state, live, attempt) = (app.clone(), l.clone(), self.clone());
        let guard = Guard::checked(
            async move { source.verify(&app, &user, &entry).await },
            move || {
                source.check(&state, &live)?;
                if !attempt.current(&*live.book()?) {
                    return Err(STALE);
                }
                Ok(())
            },
        );
        let data = l
            .rpc
            .guarded(
                "thread/resume",
                json!({"threadId":id,"excludeTurns":true}),
                Some(guard),
            )
            .await?;
        Ok(if self.valid_row(&data["thread"]) {
            Status::Waiting
        } else {
            Status::Lost
        })
    }
}

enum Status {
    Waiting,
    Ended,
    Lost,
}

impl Spawns {
    pub(in crate::catalog) async fn replay(
        &self,
        app: &App,
        user: &User,
        l: &Arc<Live>,
        source: ScanSource,
    ) -> Api<()> {
        let deadline = Instant::now() + Duration::from_secs(3);
        let mut queue = {
            let mut b = l.book()?;
            let mut queue = Vec::new();
            for id in self.parents.keys() {
                if !b.paths.contains_key(id) {
                    continue;
                }
                if self.waiting.contains(id) {
                    queue.push((b.replay_after.get(id).copied(), id));
                } else if b.child_hint(id, false) {
                    l.wake();
                }
            }
            queue
        };
        queue.sort_unstable();
        for (_, id) in queue {
            let now = Instant::now();
            if now >= deadline {
                break;
            }
            let attempt = {
                let mut b = l.book()?;
                let Some(path) = b.paths.get(id) else {
                    continue;
                };
                if !b.missing_child(path)
                    || b.replay_after.get(id).is_some_and(|retry| *retry > now)
                {
                    continue;
                }
                let instance = b.threads[path.last().unwrap()].instance;
                let attempt = Attempt {
                    path: path.clone(),
                    instance,
                    retry: now + Duration::from_secs(5),
                };
                b.replay_after.insert(id.clone(), attempt.retry);
                attempt
            };
            let status = timeout_at(
                deadline.min(now + Duration::from_secs(2)),
                attempt.probe(app, user, l, source),
            )
            .await;
            source.check(app, l)?;
            let mut b = l.book()?;
            let changed = match status {
                // Replayed requests can arrive before the resume response
                // and remove the retry lease. A contradictory response still
                // invalidates this precise parent chain.
                Ok(Ok(Status::Lost)) => {
                    b.current_path(&attempt.path)
                        && b.threads[attempt.path.last().unwrap()].instance == attempt.instance
                        && b.forget_children(id)
                }
                _ if !attempt.current(&b) => continue,
                Ok(Ok(Status::Ended)) => b.child_hint(id, false),
                _ => b.child_hint(id, true),
            };
            if changed {
                l.wake();
            }
        }
        Ok(())
    }
}
