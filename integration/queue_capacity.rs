//! Standalone tests for read-only source excerpts. Never linked into the server.
use std::collections::VecDeque;
use std::sync::{Arc, Mutex, Weak};
use std::time::{Duration, Instant};
use tokio::sync::Notify;
use tokio::task::JoinHandle;
use tokio_util::sync::CancellationToken;

include!("source/history.rs");

struct Plan {
    steps: Vec<()>,
    confirmed: u64,
}
fn record(stamp: u64) -> Record {
    Arc::new(Plan {
        steps: vec![()],
        confirmed: stamp,
    })
}
struct Live(bool);
impl Live {
    fn usable(&self) -> bool {
        self.0
    }
}

#[derive(Default)]
struct Jobs(Mutex<Vec<JoinHandle<()>>>);
impl Jobs {
    fn spawn(&self, task: impl Future<Output = ()> + Send + 'static) {
        self.0.lock().unwrap().push(tokio::spawn(task));
    }
}
#[derive(Default)]
struct Tasks {
    plans: Jobs,
}
#[derive(Default)]
struct Core {
    plans: Writer,
    tasks: Tasks,
    store: Storage,
    stop: CancellationToken,
}
#[derive(Default)]
struct Storage {
    personal: Recorder,
    keys: Inputs,
}
#[derive(Default)]
struct Inputs;
struct Context;
impl Inputs {
    fn plan_key(&self) -> Context {
        Context
    }
}
#[derive(Default)]
struct Recorder {
    seen: Mutex<Vec<(String, u64)>>,
    first: Notify,
}
async fn save(db: &Recorder, _: &Context, key: &Key, row: &Record) -> Result<(), ()> {
    db.seen
        .lock()
        .unwrap()
        .push((key.thread.clone(), row.confirmed));
    if key.thread == "busy" && row.confirmed == 1 {
        db.first.notify_one();
        Err(())
    } else {
        Ok(())
    }
}
fn id(thread: &str) -> Key {
    Key {
        thread: thread.into(),
        scope: "owner".into(),
        target: "test".into(),
        binding: "local".into(),
    }
}
async fn drain_one(app: &Core) {
    let mut workers = std::mem::take(&mut *app.tasks.plans.0.lock().unwrap());
    assert_eq!(workers.len(), 1);
    tokio::time::timeout(Duration::from_secs(5), workers.remove(0))
        .await
        .unwrap()
        .unwrap();
    let state = app.plans.0.lock().unwrap();
    assert!(!state.running && state.pending.is_empty());
}

#[test]
fn rc_integration_queue_memory() {
    let mut cache = Memory::default();
    assert!(cache.live.upgrade().is_none() && cache.app.upgrade().is_none());
    for n in 0..32 {
        cache
            .remember("a", &n.to_string(), Some(record(1)))
            .unwrap();
    }
    assert_eq!(cache.rows.len(), 32);
    cache.remember("a", "0", Some(record(2))).unwrap();
    cache.remember("b", "0", Some(record(3))).unwrap();
    assert_eq!(cache.rows.len(), 32);
    assert!(cache.cached("a", "1").is_none());
    assert!(cache.remember("a", "0", None).is_none());
    assert!(cache.remember("a", "0", Some(record(0))).is_none());
    assert_eq!(cache.cached("a", "0").unwrap().unwrap().confirmed, 2);
    assert_eq!(cache.cached("b", "0").unwrap().unwrap().confirmed, 3);
    cache.delete("0");
    assert!(cache.remember("a", "0", Some(record(4))).is_none());
    assert!(matches!(cache.cached("b", "0"), Some(None)));
    assert_eq!(cache.rows.len(), 30);
}

#[tokio::test(flavor = "current_thread")]
async fn rc_integration_queue_overflow() {
    let app = Arc::new(Core::default());
    let live = Live(true);
    Writer::push(app.clone(), &Live(false), id("ignored"), record(1));
    for n in 0..129 {
        Writer::push(app.clone(), &live, id(&n.to_string()), record(1));
    }
    Writer::push(app.clone(), &live, id("0"), record(2));
    Writer::push(app.clone(), &live, id("0"), record(3));
    assert_eq!(app.plans.0.lock().unwrap().pending.len(), 128);
    assert!(app.store.personal.seen.lock().unwrap().is_empty());
    drain_one(&app).await;
    let expected: Vec<_> = (0..128)
        .map(|i| (i.to_string(), if i == 0 { 3 } else { 1 }))
        .collect();
    assert_eq!(*app.store.personal.seen.lock().unwrap(), expected);
    app.stop.cancel();
    Writer::push(app.clone(), &live, id("stopped"), record(4));
    assert!(app.tasks.plans.0.lock().unwrap().is_empty());
    assert!(app.plans.0.lock().unwrap().pending.is_empty());
}

#[tokio::test(flavor = "current_thread")]
async fn rc_integration_queue_scope() {
    let app = Arc::new(Core::default());
    let mut other = id("thread");
    other.scope = "other".into();
    Writer::push(app.clone(), &Live(true), id("thread"), record(1));
    Writer::push(app.clone(), &Live(true), other, record(2));
    Writer::push(app.clone(), &Live(true), id("thread"), record(3));
    drain_one(&app).await;
    assert_eq!(
        *app.store.personal.seen.lock().unwrap(),
        [("thread".into(), 3), ("thread".into(), 2)]
    );
}

#[tokio::test(flavor = "current_thread")]
async fn rc_integration_queue_retry() {
    let app = Arc::new(Core::default());
    let start = Instant::now();
    Writer::push(app.clone(), &Live(true), id("busy"), record(1));
    Writer::push(app.clone(), &Live(true), id("next"), record(2));
    drain_one(&app).await;
    assert!(start.elapsed() >= Duration::from_millis(700));
    assert_eq!(
        *app.store.personal.seen.lock().unwrap(),
        [
            ("busy".into(), 1),
            ("busy".into(), 1),
            ("busy".into(), 1),
            ("next".into(), 2)
        ]
    );
}

#[tokio::test(flavor = "current_thread")]
async fn rc_integration_queue_newer() {
    let app = Arc::new(Core::default());
    Writer::push(app.clone(), &Live(true), id("busy"), record(1));
    tokio::time::timeout(Duration::from_secs(5), app.store.personal.first.notified())
        .await
        .unwrap();
    Writer::push(app.clone(), &Live(true), id("busy"), record(2));
    drain_one(&app).await;
    assert_eq!(
        *app.store.personal.seen.lock().unwrap(),
        [("busy".into(), 1), ("busy".into(), 2)]
    );
}
