//! One FIFO gate for short operation-journal transactions. Closures must only
//! use the supplied connection, never call a native transport or commit it.
use crate::web::{Api, Fault};
use axum::http::StatusCode;
use futures_util::{FutureExt, future::BoxFuture};
use sqlx::{Connection, SqliteConnection, SqlitePool, sqlite::SqliteConnectOptions};
use std::{
    collections::VecDeque,
    panic::AssertUnwindSafe,
    sync::{Arc, Mutex},
    time::Duration,
};
use tokio::{
    sync::{Mutex as Gate, Semaphore},
    time::{Instant, timeout_at},
};
use tokio_util::sync::CancellationToken;

const MAX_PENDING: usize = 16;
const SAMPLE_LIMIT: usize = 64;
const QUEUE_TIMEOUT: Duration = Duration::from_millis(1500);
const LOCK_TIMEOUT: Duration = Duration::from_millis(1500);
const UNAVAILABLE: Fault = Fault(
    StatusCode::SERVICE_UNAVAILABLE,
    "HTTP_503",
    "Codex RC 数据服务暂不可用。",
);

#[derive(Default)]
struct Timing {
    queue: Duration,
    lock: Duration,
    transaction: Duration,
    wakeup: Duration,
}

// Return only the timing record with the worker result. The caller records
// its own wakeup delay, or Tokio drops the result for an abandoned caller.
// Neither the queue permit nor the database gate waits for the caller to poll.
struct Sample {
    channel: Arc<Channel>,
    requested: Instant,
    timing: Timing,
}

impl Drop for Sample {
    fn drop(&mut self) {
        let mut timing = std::mem::take(&mut self.timing);
        timing.wakeup = self
            .requested
            .elapsed()
            .saturating_sub(timing.queue + timing.lock + timing.transaction);
        let mut samples = self
            .channel
            .timings
            .lock()
            .unwrap_or_else(|e| e.into_inner());
        if samples.len() == SAMPLE_LIMIT {
            samples.pop_front();
        }
        samples.push_back(timing);
    }
}

struct Channel {
    options: SqliteConnectOptions,
    closing: CancellationToken,
    slots: Arc<Semaphore>,
    gate: Arc<Gate<()>>,
    timings: Mutex<VecDeque<Timing>>,
}

#[derive(Clone)]
pub(crate) struct Writer(Arc<Channel>);

// A terminal write must close admission before the queue moves on, even if
// its caller is cancelled or hasn't yet been polled after the worker exits.
struct OnFailure<F: FnOnce()>(Option<F>);
impl<F: FnOnce()> Drop for OnFailure<F> {
    fn drop(&mut self) {
        if let Some(report) = self.0.take() {
            report();
        }
    }
}

impl Writer {
    pub(crate) fn new(pool: &SqlitePool, stop: CancellationToken) -> Self {
        let options = pool
            .connect_options()
            .as_ref()
            .clone()
            .read_only(false)
            .create_if_missing(false)
            .foreign_keys(true)
            .busy_timeout(Duration::from_millis(25));
        Self(Arc::new(Channel {
            options,
            closing: stop.child_token(),
            slots: Arc::new(Semaphore::new(MAX_PENDING)),
            gate: Arc::new(Gate::new(())),
            timings: Mutex::new(VecDeque::with_capacity(SAMPLE_LIMIT)),
        }))
    }

    pub(crate) async fn run<T, F>(&self, f: F) -> Api<T>
    where
        T: Send + 'static,
        F: for<'a> FnOnce(&'a mut SqliteConnection) -> BoxFuture<'a, Api<T>> + Send + 'static,
    {
        self.guarded(f, || {}).await
    }

    pub(super) async fn guarded<T, F>(&self, f: F, report: impl FnOnce() + Send + 'static) -> Api<T>
    where
        T: Send + 'static,
        F: for<'a> FnOnce(&'a mut SqliteConnection) -> BoxFuture<'a, Api<T>> + Send + 'static,
    {
        let on_failure = OnFailure(Some(report));
        let requested = Instant::now();
        let channel = self.0.clone();
        if channel.closing.is_cancelled() {
            return Err(UNAVAILABLE);
        }
        let slot = channel
            .slots
            .clone()
            .try_acquire_owned()
            .map_err(|_| UNAVAILABLE)?;
        let gate = tokio::select! {
            biased;
            _ = channel.closing.cancelled() => return Err(UNAVAILABLE),
            guard = timeout_at(requested + QUEUE_TIMEOUT, channel.gate.clone().lock_owned()) => {
                guard.map_err(|_| UNAVAILABLE)?
            }
        };
        // Dropping the HTTP future only signals cancellation. It cannot abort a
        // SQLite command already on the worker thread or release either permit.
        let cancelled = channel.closing.child_token();
        let _cancel_on_drop = cancelled.clone().drop_guard();
        tokio::spawn(async move {
            let (_slot, _gate) = (slot, gate);
            let mut on_failure = on_failure;
            let started = Instant::now();
            let mut timing = Timing {
                queue: started - requested,
                ..Default::default()
            };
            let result = if timing.queue >= QUEUE_TIMEOUT || cancelled.is_cancelled() {
                Err(UNAVAILABLE)
            } else {
                write(&channel.options, &cancelled, started, &mut timing, f).await
            };
            if result.is_ok() {
                on_failure.0 = None;
            }
            drop(on_failure);
            (
                result,
                Sample {
                    channel,
                    requested,
                    timing,
                },
            )
        })
        .await
        .map_or(Err(UNAVAILABLE), |(result, _sample)| result)
    }

    pub(crate) async fn close(&self) {
        self.0.closing.cancel();
        // Every queued caller or detached worker holds exactly one slot.
        // Acquiring them all is a cancellation-safe, repeatable drain barrier.
        let _drained = self.0.slots.acquire_many(MAX_PENDING as u32).await;
    }
}

fn contended(error: &sqlx::Error) -> bool {
    // SQLx exposes SQLite extended result codes. The low byte is the primary
    // code, SQLITE_BUSY (5) or SQLITE_LOCKED (6). Never retry the closure.
    error
        .as_database_error()
        .and_then(|e| e.code())
        .and_then(|code| code.parse::<u32>().ok())
        .is_some_and(|code| matches!(code & 255, 5 | 6))
}

async fn write<T, F>(
    options: &SqliteConnectOptions,
    cancelled: &CancellationToken,
    started: Instant,
    timing: &mut Timing,
    f: F,
) -> Api<T>
where
    F: for<'a> FnOnce(&'a mut SqliteConnection) -> BoxFuture<'a, Api<T>>,
{
    let mut db = SqliteConnection::connect_with(options).await.map_err(|_| {
        timing.lock = started.elapsed();
        UNAVAILABLE
    })?;
    let result = async {
        // COMMIT runs on the SQLite thread. Recheck cancellation there as well,
        // including a cancellation after submitting COMMIT to the worker.
        let token = cancelled.clone();
        db.lock_handle()
            .await
            .map_err(|_| UNAVAILABLE)?
            .set_commit_hook(move || !token.is_cancelled());
        let mut tx = loop {
            if cancelled.is_cancelled() || started.elapsed() >= LOCK_TIMEOUT {
                return Err(UNAVAILABLE);
            }
            match db.begin_with("BEGIN IMMEDIATE").await {
                Ok(tx) => break tx,
                Err(e) if contended(&e) => tokio::task::yield_now().await,
                Err(_) => return Err(UNAVAILABLE),
            }
        };
        let acquired = Instant::now();
        timing.lock = acquired - started;
        let value = if cancelled.is_cancelled() || timing.lock >= LOCK_TIMEOUT {
            Err(UNAVAILABLE)
        } else {
            // Finish the short closure even if its caller goes away. This
            // prevents an in-progress query from racing rollback or close.
            AssertUnwindSafe(async { f(&mut tx).await })
                .catch_unwind()
                .await
                .unwrap_or(Err(UNAVAILABLE))
        };
        let result = match value {
            Ok(value) if !cancelled.is_cancelled() => {
                tx.commit().await.map(|()| value).map_err(|_| UNAVAILABLE)
            }
            other => {
                let error = other.err().unwrap_or(UNAVAILABLE);
                match tx.rollback().await {
                    Ok(()) => Err(error),
                    Err(_) => Err(UNAVAILABLE),
                }
            }
        };
        timing.transaction = acquired.elapsed();
        result
    }
    .await;
    if timing.lock.is_zero() && timing.transaction.is_zero() {
        timing.lock = started.elapsed();
    }
    // SQLx close waits for the dedicated SQLite worker's shutdown acknowledgement.
    db.close().await.map_err(|_| UNAVAILABLE)?;
    result
}

#[cfg(test)]
mod tests {
    use super::*;
    use sqlx::sqlite::SqlitePoolOptions;
    use std::sync::atomic::{AtomicUsize, Ordering};
    use tempfile::TempDir;
    use tokio::{
        sync::oneshot,
        task::JoinHandle,
        time::{sleep, timeout},
    };

    async fn fixture() -> (TempDir, SqlitePool, Writer) {
        let dir = tempfile::tempdir().unwrap();
        let options = SqliteConnectOptions::new()
            .filename(dir.path().join("journal.db"))
            .create_if_missing(true)
            .foreign_keys(false)
            .busy_timeout(Duration::from_secs(3));
        let pool = SqlitePoolOptions::new()
            .max_connections(1)
            .connect_with(options)
            .await
            .unwrap();
        sqlx::query("CREATE TABLE journal (entry INTEGER NOT NULL UNIQUE)")
            .execute(&pool)
            .await
            .unwrap();
        let writer = Writer::new(&pool, CancellationToken::new());
        (dir, pool, writer)
    }

    async fn pending(writer: &Writer, count: usize) {
        timeout(Duration::from_secs(1), async {
            while MAX_PENDING - writer.0.slots.available_permits() != count {
                tokio::task::yield_now().await;
            }
        })
        .await
        .unwrap();
    }

    async fn entries(pool: &SqlitePool) -> Vec<i64> {
        sqlx::query_scalar("SELECT entry FROM journal ORDER BY rowid")
            .fetch_all(pool)
            .await
            .unwrap()
    }

    fn insert(writer: &Writer, entry: i64, calls: &Arc<AtomicUsize>) -> JoinHandle<Api<()>> {
        let writer = writer.clone();
        let calls = calls.clone();
        tokio::spawn(async move {
            writer
                .run(move |db| {
                    Box::pin(async move {
                        calls.fetch_add(1, Ordering::Relaxed);
                        sqlx::query("INSERT INTO journal VALUES (?)")
                            .bind(entry)
                            .execute(db)
                            .await?;
                        Ok(())
                    })
                })
                .await
        })
    }

    async fn pause_in_transaction(writer: &Writer) -> (JoinHandle<Api<()>>, oneshot::Sender<()>) {
        let (started, entered) = oneshot::channel();
        let (release, wait) = oneshot::channel();
        let writer = writer.clone();
        let task = tokio::spawn(async move {
            writer
                .run(move |db| {
                    Box::pin(async move {
                        sqlx::query("INSERT INTO journal VALUES (0)")
                            .execute(db)
                            .await?;
                        started.send(()).unwrap();
                        wait.await.unwrap();
                        Ok(())
                    })
                })
                .await
        });
        timeout(Duration::from_secs(1), entered)
            .await
            .unwrap()
            .unwrap();
        (task, release)
    }

    #[tokio::test(flavor = "current_thread")]
    async fn reserved_lock_allows_heartbeat_and_reader_on_the_only_pool_connection() {
        let (_dir, pool, writer) = fixture().await;
        let mut blocker = SqliteConnection::connect_with(&pool.connect_options())
            .await
            .unwrap();
        let lock = blocker.begin_with("BEGIN IMMEDIATE").await.unwrap();
        let mut reader = pool.acquire().await.unwrap();
        let calls = Arc::new(AtomicUsize::new(0));
        let started = Instant::now();
        let job = insert(&writer, 1, &calls);
        pending(&writer, 1).await;
        sleep(Duration::from_millis(50)).await;
        let count: i64 = sqlx::query_scalar("SELECT count(*) FROM journal")
            .fetch_one(&mut *reader)
            .await
            .unwrap();
        assert_eq!(count, 0);
        assert!(started.elapsed() < Duration::from_millis(400));
        sleep(Duration::from_millis(450)).await;
        assert!(!job.is_finished());
        lock.rollback().await.unwrap();
        timeout(Duration::from_secs(1), job)
            .await
            .unwrap()
            .unwrap()
            .unwrap();
        assert_eq!(calls.load(Ordering::Relaxed), 1);
        assert!(writer.0.timings.lock().unwrap()[0].lock >= Duration::from_millis(350));
        drop(reader);
        assert_eq!(entries(&pool).await, [1]);
    }

    #[tokio::test]
    async fn failure_blocks_dispatch_before_the_caller_wakes_or_the_gate_reopens() {
        let (_root, _pool, writer) = fixture().await;
        let reporting = writer.clone();
        let (send, mut received) = tokio::sync::oneshot::channel();
        let mut first = Box::pin(writer.guarded(
            |_| Box::pin(async { Err::<(), _>(UNAVAILABLE) }),
            move || send.send(reporting.0.gate.try_lock().is_err()).unwrap(),
        ));
        assert!(futures_util::poll!(&mut first).is_pending());
        pending(&writer, 0).await;
        assert!(received.try_recv().unwrap());
        assert!(first.await.is_err());
        writer
            .guarded(
                |_| Box::pin(async { Ok(()) }),
                || panic!("successful write"),
            )
            .await
            .unwrap();
    }

    #[tokio::test(flavor = "current_thread")]
    async fn one_sample_separates_queue_lock_transaction_and_caller_wakeup() {
        let (_dir, pool, writer) = fixture().await;
        let gate = writer.0.gate.lock().await;
        let lock = pool.begin_with("BEGIN IMMEDIATE").await.unwrap();
        let start = Instant::now();
        let mut request = Box::pin(writer.run(|db| {
            Box::pin(async move {
                sqlx::query("INSERT INTO journal VALUES (1)")
                    .execute(db)
                    .await?;
                sleep(Duration::from_millis(60)).await;
                Ok(())
            })
        }));
        assert!(futures_util::poll!(&mut request).is_pending());
        sleep(Duration::from_millis(40)).await;
        drop(gate);
        assert!(futures_util::poll!(&mut request).is_pending());
        sleep(Duration::from_millis(120)).await;
        lock.rollback().await.unwrap();

        // Withhold the caller's next poll until the independent worker has
        // committed, closed its connection and released both permits.
        pending(&writer, 0).await;
        assert!(writer.0.gate.try_lock().is_ok());
        assert_eq!(entries(&pool).await, [1]);
        sleep(Duration::from_millis(50)).await;
        request.await.unwrap();
        let samples = writer.0.timings.lock().unwrap();
        assert_eq!(samples.len(), 1);
        let sample = &samples[0];
        assert!(sample.queue >= Duration::from_millis(40));
        assert!(sample.lock >= Duration::from_millis(90));
        assert!(sample.transaction >= Duration::from_millis(60));
        assert!(sample.wakeup >= Duration::from_millis(50));
        assert!(sample.queue + sample.lock + sample.transaction + sample.wakeup <= start.elapsed());
    }

    #[tokio::test]
    async fn queue_and_database_have_separate_deadlines_and_waiters_use_fifo_order() {
        let (_dir, pool, writer) = fixture().await;
        let gate = writer.0.gate.lock().await;
        let lock = pool.begin_with("BEGIN IMMEDIATE").await.unwrap();
        let calls = Arc::new(AtomicUsize::new(0));
        let first = insert(&writer, 1, &calls);
        pending(&writer, 1).await;
        sleep(Duration::from_millis(800)).await;
        drop(gate);
        let second = insert(&writer, 2, &calls);
        pending(&writer, 2).await;
        let third = insert(&writer, 3, &calls);
        pending(&writer, 3).await;
        sleep(Duration::from_millis(800)).await;
        assert_eq!(calls.load(Ordering::Relaxed), 0);
        lock.rollback().await.unwrap();
        for job in [first, second, third] {
            job.await.unwrap().unwrap();
        }
        assert_eq!(entries(&pool).await, [1, 2, 3]);
        let samples = writer.0.timings.lock().unwrap();
        assert!(samples[0].queue + samples[0].lock > QUEUE_TIMEOUT);
    }

    #[tokio::test]
    async fn parent_stop_drains_lock_wait_before_the_blocking_transaction_finishes() {
        let (_dir, pool, _) = fixture().await;
        let stop = CancellationToken::new();
        let writer = Writer::new(&pool, stop.clone());
        let lock = pool.begin_with("BEGIN IMMEDIATE").await.unwrap();
        let calls = Arc::new(AtomicUsize::new(0));
        let job = insert(&writer, 1, &calls);
        pending(&writer, 1).await;
        sleep(Duration::from_millis(50)).await;
        stop.cancel();
        assert_eq!(
            timeout(Duration::from_millis(500), job)
                .await
                .unwrap()
                .unwrap(),
            Err(UNAVAILABLE)
        );
        writer.close().await;
        lock.rollback().await.unwrap();
        assert_eq!(calls.load(Ordering::Relaxed), 0);
        assert!(entries(&pool).await.is_empty());
    }

    #[tokio::test]
    async fn lock_expiry_and_cancellation_never_start_a_late_transaction() {
        let (_dir, pool, writer) = fixture().await;
        let lock = pool.begin_with("BEGIN IMMEDIATE").await.unwrap();
        let calls = Arc::new(AtomicUsize::new(0));
        let first = insert(&writer, 1, &calls);
        pending(&writer, 1).await;
        let queued = insert(&writer, 2, &calls);
        pending(&writer, 2).await;
        sleep(Duration::from_millis(35)).await;
        queued.abort();
        first.abort();
        assert!(queued.await.unwrap_err().is_cancelled());
        assert!(first.await.unwrap_err().is_cancelled());
        pending(&writer, 0).await;
        let started = Instant::now();
        let expired = insert(&writer, 3, &calls);
        assert_eq!(
            timeout(Duration::from_secs(3), expired)
                .await
                .unwrap()
                .unwrap(),
            Err(UNAVAILABLE)
        );
        assert!(started.elapsed() >= LOCK_TIMEOUT);
        lock.rollback().await.unwrap();
        insert(&writer, 4, &calls).await.unwrap().unwrap();
        assert_eq!(calls.load(Ordering::Relaxed), 1);
        assert_eq!(entries(&pool).await, [4]);
    }

    #[tokio::test]
    async fn seventeenth_is_refused_and_expired_queue_never_runs() {
        let (_dir, pool, writer) = fixture().await;
        let (leader, release) = pause_in_transaction(&writer).await;
        let calls = Arc::new(AtomicUsize::new(0));
        let started = Instant::now();
        let waiting: Vec<_> = (1..16).map(|i| insert(&writer, i, &calls)).collect();
        pending(&writer, 16).await;
        let overflow = insert(&writer, 16, &calls);
        assert_eq!(
            timeout(Duration::from_millis(200), overflow)
                .await
                .unwrap()
                .unwrap(),
            Err(UNAVAILABLE)
        );
        for job in waiting {
            assert_eq!(
                timeout(Duration::from_secs(3), job).await.unwrap().unwrap(),
                Err(UNAVAILABLE)
            );
        }
        assert!(started.elapsed() >= QUEUE_TIMEOUT);
        release.send(()).unwrap();
        leader.await.unwrap().unwrap();
        assert_eq!(calls.load(Ordering::Relaxed), 0);
        assert_eq!(entries(&pool).await, [0]);
    }

    #[tokio::test]
    async fn cancelled_transaction_keeps_both_permits_until_rollback() {
        let (_dir, pool, writer) = fixture().await;
        let (leader, release) = pause_in_transaction(&writer).await;
        leader.abort();
        leader.abort();
        assert!(leader.await.unwrap_err().is_cancelled());
        let calls = Arc::new(AtomicUsize::new(0));
        let next = insert(&writer, 1, &calls);
        pending(&writer, 2).await;
        sleep(Duration::from_millis(40)).await;
        assert_eq!(calls.load(Ordering::Relaxed), 0);
        assert!(writer.0.gate.try_lock().is_err());
        assert!(entries(&pool).await.is_empty());
        release.send(()).unwrap();
        next.await.unwrap().unwrap();
        assert_eq!(entries(&pool).await, [1]);
        pending(&writer, 0).await;
    }

    #[tokio::test]
    async fn shutdown_cancels_queue_and_drains_started_work_even_if_close_is_retried() {
        let (_dir, pool, writer) = fixture().await;
        let (leader, release) = pause_in_transaction(&writer).await;
        let calls = Arc::new(AtomicUsize::new(0));
        let queued = insert(&writer, 1, &calls);
        pending(&writer, 2).await;
        assert!(
            timeout(Duration::from_millis(50), writer.close())
                .await
                .is_err()
        );
        assert_eq!(queued.await.unwrap(), Err(UNAVAILABLE));
        assert_eq!(insert(&writer, 2, &calls).await.unwrap(), Err(UNAVAILABLE));
        assert!(!leader.is_finished());
        release.send(()).unwrap();
        timeout(Duration::from_secs(1), writer.close())
            .await
            .unwrap();
        assert_eq!(leader.await.unwrap(), Err(UNAVAILABLE));
        assert_eq!(calls.load(Ordering::Relaxed), 0);
        assert!(entries(&pool).await.is_empty());
        pending(&writer, 0).await;
    }

    #[tokio::test]
    async fn concurrent_closers_drain_an_abandoned_transaction_and_discard_the_queue() {
        let (_dir, pool, writer) = fixture().await;
        let (leader, release) = pause_in_transaction(&writer).await;
        let calls = Arc::new(AtomicUsize::new(0));
        let queued = insert(&writer, 1, &calls);
        pending(&writer, 2).await;
        leader.abort();
        assert!(leader.await.unwrap_err().is_cancelled());
        let mut first = Box::pin(writer.close());
        let mut second = Box::pin(writer.close());
        assert!(futures_util::poll!(&mut first).is_pending());
        assert!(futures_util::poll!(&mut second).is_pending());
        assert_eq!(queued.await.unwrap(), Err(UNAVAILABLE));
        assert!(writer.0.gate.try_lock().is_err());
        release.send(()).unwrap();
        timeout(Duration::from_secs(1), async {
            tokio::join!(first, second)
        })
        .await
        .unwrap();
        assert_eq!(calls.load(Ordering::Relaxed), 0);
        assert_eq!(writer.0.slots.available_permits(), MAX_PENDING);
        assert!(writer.0.gate.try_lock().is_ok());
        let lock = pool.begin_with("BEGIN IMMEDIATE").await.unwrap();
        lock.rollback().await.unwrap();
        assert!(entries(&pool).await.is_empty());
        let samples = writer.0.timings.lock().unwrap();
        assert_eq!(samples.len(), 1);
        assert!(!samples[0].transaction.is_zero());
    }

    #[tokio::test]
    async fn errors_rollback_and_history_only_keeps_64_timings() {
        let (_dir, pool, writer) = fixture().await;
        let result: Api<()> = writer
            .run(|db| {
                Box::pin(async move {
                    let keys: i64 = sqlx::query_scalar("PRAGMA foreign_keys")
                        .fetch_one(&mut *db)
                        .await?;
                    let busy: i64 = sqlx::query_scalar("PRAGMA busy_timeout")
                        .fetch_one(&mut *db)
                        .await?;
                    assert_eq!((keys, busy), (1, 25));
                    sqlx::query("INSERT INTO journal VALUES (1)")
                        .execute(db)
                        .await?;
                    Err(crate::web::STALE)
                })
            })
            .await;
        assert_eq!(result, Err(crate::web::STALE));
        let result = writer
            .run(|db| {
                Box::pin(async move {
                    sqlx::query("INSERT INTO journal VALUES (2)")
                        .execute(&mut *db)
                        .await?;
                    sqlx::query("INSERT INTO journal VALUES (2)")
                        .execute(db)
                        .await?;
                    Ok(())
                })
            })
            .await;
        assert!(result.is_err());
        assert!(entries(&pool).await.is_empty());
        assert_eq!(writer.0.timings.lock().unwrap().len(), 2);
        for i in 0..65 {
            assert_eq!(
                writer
                    .run(move |_| Box::pin(async move {
                        if i == 64 {
                            sleep(Duration::from_millis(25)).await;
                        }
                        Ok(i)
                    }))
                    .await
                    .unwrap(),
                i
            );
        }
        let samples = writer.0.timings.lock().unwrap();
        assert_eq!(samples.len(), 64);
        assert!(samples.back().unwrap().transaction >= Duration::from_millis(25));
    }

    #[tokio::test]
    async fn missing_database_is_not_created() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("missing.db");
        let pool = SqlitePoolOptions::new().connect_lazy_with(
            SqliteConnectOptions::new()
                .filename(&path)
                .create_if_missing(true),
        );
        let writer = Writer::new(&pool, CancellationToken::new());
        assert_eq!(
            writer.run(|_| Box::pin(async { Ok(()) })).await,
            Err(UNAVAILABLE)
        );
        assert!(!path.exists());
    }
}
