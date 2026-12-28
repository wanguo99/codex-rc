//! Serialize only versioned messages opting into followCurrent. The submitted
//! intent remains immutable for journal lookups. A temporary dispatch version
//! may follow a confirmed predecessor of this exact connection and thread.
use super::*;
use std::{
    collections::{HashMap, VecDeque},
    sync::{Mutex, Weak},
    time::Duration,
};
use tokio::sync::Notify;

const LIMIT: usize = 4;
const WAIT: Duration = Duration::from_secs(10);

pub(super) fn model(t: &Thread) -> Value {
    let summary = t.summary();
    json!([summary["model"], summary["modelProvider"]])
}

impl Message {
    pub(super) async fn inputs(&self, l: &Live, id: &str) -> Api<(Vec<Value>, Option<Value>)> {
        let mut inputs = Vec::new();
        if !self.text.is_empty() {
            inputs.push(json!({"type":"text","text":self.text}));
        }
        for f in &self.files {
            inputs.push(json!({"type":"text","text":format!("文件附件 {}\n{}",f.name,f.content)}));
        }
        if self.images.is_empty() {
            return Ok((inputs, None));
        }
        let expected = {
            let book = l.book()?;
            model(book.attached_root(id).ok_or(STALE)?)
        };
        let name = expected[0].as_str().ok_or(STALE)?;
        let mut params = json!({"includeHidden":false,"limit":100});
        if let Some(provider) = expected[1].as_str().filter(|s| !s.is_empty()) {
            params["modelProvider"] = json!(provider);
        }
        let mut cursors = std::collections::HashSet::new();
        let mut count = 0;
        let mut supported = None;
        loop {
            let page = l.rpc.call("model/list", params.clone()).await?;
            let (rows, next) = catalog::page(&page)?;
            count += rows.len();
            if rows.len() > 100 || count > 500 {
                return Err(STALE);
            }
            for row in rows {
                if row["hidden"] != true && row["model"] == name && supported.is_none() {
                    supported = Some(
                        row["inputModalities"]
                            .as_array()
                            .is_some_and(|a| a.iter().any(|v| v == "image")),
                    );
                }
            }
            let Some(next) = next else {
                break;
            };
            if count >= 500 || cursors.len() >= 100 || !cursors.insert(next.clone()) {
                return Err(STALE);
            }
            params["cursor"] = json!(next);
        }
        if supported != Some(true) {
            return Err(STALE);
        }
        let urls = self.images.iter().cloned().map(Some).collect();
        for url in crate::raster::images(urls, false).await? {
            inputs.push(json!({"type":"image","url":url.ok_or(STALE)?}));
        }
        Ok((inputs, Some(expected)))
    }
}

fn busy(message: &'static str) -> WriteFault {
    WriteFault::refused(Fault(StatusCode::TOO_MANY_REQUESTS, "WRITE_BUSY", message))
}

#[derive(Hash, Eq, PartialEq, Clone)]
struct Key {
    workspace: String,
    owner: String,
    target: String,
    epoch: String,
    thread: String,
}

#[derive(Default)]
struct Lane {
    waiting: VecDeque<Arc<Notify>>,
    accepted: Option<String>,
}

#[derive(Clone, Default)]
pub(super) struct Lanes(Arc<Mutex<HashMap<Key, Lane>>>);

struct Arrival {
    live: Weak<Live>,
    instance: uuid::Uuid,
    mode: Option<String>,
}

pub(super) struct Ticket {
    lanes: Lanes,
    key: Key,
    signal: Arc<Notify>,
    arrival: Option<Arrival>,
}

pub(super) struct Input {
    pub turn: Option<String>,
    pub version: String,
}

impl Lanes {
    pub(super) fn join(
        &self,
        app: &App,
        user: &User,
        target: &str,
        intent: &Intent,
    ) -> Result<Option<Ticket>, WriteFault> {
        let Write::Message(form) = &intent.write else {
            return Ok(None);
        };
        if !form.follow_current {
            return Ok(None);
        }
        let key = Key {
            workspace: user.workspace.clone(),
            owner: user.id.clone(),
            target: target.into(),
            epoch: intent.epoch.clone(),
            thread: intent.thread.clone(),
        };
        // Ordering is established before the first await or task handoff.
        // This snapshot can only narrow the right to follow an earlier turn.
        // It never replaces any of the authorization checks in Intent::run.
        self.reserve(key, || {
            let Some(live) = app
                .hub
                .owner_lives(&user.id, &user.workspace)?
                .into_iter()
                .find(|l| l.target.id == target && l.epoch == intent.epoch)
            else {
                return Ok(None);
            };
            let book = live.book()?;
            Ok(book
                .threads
                .get(&intent.thread)
                .filter(|t| {
                    t.accepts_input()
                        && t.active == form.expected_turn_id
                        && form.input_version.as_ref().is_some_and(|v| {
                            *v == crate::tokens::input_version(app, user, &live, t)
                        })
                })
                .map(|t| Arrival {
                    live: Arc::downgrade(&live),
                    instance: t.instance,
                    mode: t.input_mode().map(str::to_owned),
                }))
        })
        .map(Some)
    }

    fn reserve(
        &self,
        key: Key,
        snapshot: impl FnOnce() -> Api<Option<Arrival>>,
    ) -> Result<Ticket, WriteFault> {
        let mut lanes = self.0.lock().map_err(|_| INTERNAL)?;
        let lane = lanes.entry(key.clone()).or_default();
        if lane.waiting.len() >= LIMIT {
            return Err(busy("此会话等待发送的消息过多，请稍后再试。"));
        }
        let signal = Arc::new(Notify::new());
        let arrival = if lane.waiting.is_empty() {
            signal.notify_one();
            None
        } else {
            snapshot()?
        };
        lane.waiting.push_back(signal.clone());
        Ok(Ticket {
            lanes: self.clone(),
            key,
            signal,
            arrival,
        })
    }
}

impl Ticket {
    async fn predecessor(&self, wait: Duration) -> Result<Option<String>, WriteFault> {
        tokio::time::timeout(wait, self.signal.notified())
            .await
            .map_err(|_| busy("前一条消息仍在提交，请核对后再发送。"))?;
        let lanes = self.lanes.0.lock().map_err(|_| INTERNAL)?;
        let lane = lanes.get(&self.key).ok_or(INTERNAL)?;
        Ok(lane.accepted.clone())
    }

    pub(super) async fn queued(&self, app: &App, user: &User) -> Result<Option<Input>, WriteFault> {
        let (Some(previous), Some(entry)) = (self.predecessor(WAIT).await?, &self.arrival) else {
            return Ok(None);
        };
        let Some(live) = entry.live.upgrade().filter(|l| l.usable()) else {
            return Ok(None);
        };
        let book = live.book()?;
        Ok(book
            .threads
            .get(&self.key.thread)
            .filter(|t| {
                t.instance == entry.instance
                    && t.can_input()
                    && t.input_mode() == entry.mode.as_deref()
                    && t.last_turn() == Some(previous.as_str())
                    && t.active.as_ref().is_none_or(|id| id == &previous)
            })
            .map(|t| Input {
                turn: t.active.clone(),
                version: crate::tokens::input_version(app, user, &live, t),
            }))
    }

    pub(super) fn accepted(&self, turn: String) -> Api<()> {
        let mut lanes = self.lanes.0.lock().map_err(|_| INTERNAL)?;
        lanes.get_mut(&self.key).ok_or(INTERNAL)?.accepted = Some(turn);
        Ok(())
    }
}

impl Drop for Ticket {
    fn drop(&mut self) {
        // Remove timed-out and cancelled reservations as well as the head.
        let mut lanes = self.lanes.0.lock().unwrap_or_else(|p| p.into_inner());
        if let Some(lane) = lanes.get_mut(&self.key) {
            let head = lane
                .waiting
                .front()
                .is_some_and(|s| Arc::ptr_eq(s, &self.signal));
            lane.waiting.retain(|s| !Arc::ptr_eq(s, &self.signal));
            if let Some(next) = lane.waiting.front() {
                if head {
                    next.notify_one();
                }
            } else {
                lanes.remove(&self.key);
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[tokio::test]
    async fn order_capacity_timeout_and_independent_epochs() {
        let lanes = Lanes::default();
        let enter = |epoch: &str| {
            lanes.reserve(
                Key {
                    owner: "u".into(),
                    workspace: "w".into(),
                    target: "t".into(),
                    epoch: epoch.into(),
                    thread: "s".into(),
                },
                || Ok(None),
            )
        };
        let head = enter("1").ok().unwrap();
        let second = enter("1").ok().unwrap();
        let timeout = enter("1").ok().unwrap();
        let fourth = enter("1").ok().unwrap();
        assert!(enter("1").is_err());
        let separate = enter("2").ok().unwrap();
        assert!(matches!(separate.predecessor(WAIT).await, Ok(None)));
        drop(separate);
        assert!(matches!(head.predecessor(WAIT).await, Ok(None)));
        assert!(timeout.predecessor(Duration::from_millis(1)).await.is_err());
        drop(timeout);
        head.accepted("one".into()).unwrap();
        drop(head);
        assert!(matches!(second.predecessor(WAIT).await, Ok(Some(id)) if id=="one"));
        second.accepted("two".into()).unwrap();
        drop(second);
        assert!(matches!(fourth.predecessor(WAIT).await, Ok(Some(id)) if id=="two"));
        drop(fourth);
        assert!(lanes.0.lock().unwrap().is_empty());
    }
}
