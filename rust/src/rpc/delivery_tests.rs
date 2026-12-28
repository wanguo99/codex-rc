//! In-memory WebSocket peer. A final sentinel proves no denied frame was
//! delivered and that cancellation released the reader for the next request.
mod identity;
use super::*;
use std::{
    future::pending,
    sync::atomic::{AtomicBool, Ordering},
};
use tokio::io::DuplexStream;
use tokio_tungstenite::tungstenite::protocol::Role;

const LIMIT: Duration = Duration::from_secs(3);
type Peer = WebSocketStream<DuplexStream>;

async fn link() -> (Rpc, Peer, tokio::task::JoinHandle<()>) {
    let (client, peer) = tokio::io::duplex(8192);
    let client = WebSocketStream::from_raw_socket(client, Role::Client, None).await;
    let peer = WebSocketStream::from_raw_socket(peer, Role::Server, None).await;
    let (sender, rx) = mpsc::channel(8);
    let closed = CancellationToken::new();
    let abandoned = Arc::new(Notify::new());
    let task = tokio::spawn(reader(
        client,
        rx,
        closed.clone(),
        closed.clone(),
        abandoned.clone(),
        false,
        |_, _| panic!("unexpected event"),
    ));
    (
        Rpc {
            history: false,
            sender,
            closed,
            abandoned,
            codex_home: None,
            server_version: None,
        },
        peer,
        task,
    )
}

async fn next(peer: &mut Peer) -> Value {
    let msg = timeout(LIMIT, peer.next()).await.unwrap().unwrap().unwrap();
    serde_json::from_str(msg.to_text().unwrap()).unwrap()
}

#[tokio::test]
async fn initialization_is_local_to_each_client_and_events_share_reply_order() {
    use tokio_util::task::TaskTracker;
    let tasks = TaskTracker::new();
    let stop = CancellationToken::new();
    for (history, init) in [
        (
            false,
            json!({"codexHome":"/fixture/home","userAgent":"fixture/1.2.3 synthetic-host"}),
        ),
        (
            true,
            json!({"codexHome":false,"userAgent":"fixture/1.2.3-dev"}),
        ),
        (false, json!({})),
    ] {
        let (client, peer) = tokio::io::duplex(8192);
        let client = WebSocketStream::from_raw_socket(client, Role::Client, None).await;
        let mut peer = WebSocketStream::from_raw_socket(peer, Role::Server, None).await;
        let (notify, mut events) = mpsc::unbounded_channel();
        let connect = Rpc::initialize(
            client,
            &tasks,
            &stop,
            &stop,
            history,
            CancellationToken::new(),
            move |frame, seq| {
                notify.send((frame, seq)).unwrap();
            },
        );
        let (rpc, ()) = tokio::join!(connect, async {
            let hello = next(&mut peer).await;
            assert_eq!(hello["method"], "initialize");
            let capabilities = &hello["params"]["capabilities"];
            assert_eq!(capabilities["experimentalApi"], true);
            assert_eq!(
                capabilities.get("requiredHumanApproval"),
                (!history).then_some(&Value::Bool(true))
            );
            let reply = json!({"id":hello["id"],"result":init});
            peer.send(Message::Text(reply.to_string().into()))
                .await
                .unwrap();
            assert_eq!(next(&mut peer).await, json!({"method":"initialized"}));
        });
        let rpc = rpc.unwrap();
        if !init["codexHome"].is_string() {
            assert!(rpc.codex_home.is_none() && rpc.server_version.is_none());
            continue;
        }
        assert_eq!(rpc.codex_home.as_deref(), Some("/fixture/home"));
        assert_eq!(rpc.server_version, Some((1, 2, 3)));
        let (reply, ()) = tokio::join!(rpc.request("fixture/test", json!({}), None), async {
            let request = next(&mut peer).await;
            let id = &request["id"];
            for malformed in [
                json!([]),
                json!({"id":{}}),
                json!({"method":null}),
                json!({"method":"account/updated","params":[]}),
            ] {
                peer.send(Message::Text(malformed.to_string().into()))
                    .await
                    .unwrap();
            }
            for frame in [
                json!({"method":"notice"}),
                json!({"method":"request","id":id,"params":{}}),
                json!({"id":"expired","result":{}}),
                json!({"id":id,"result":{"ok":true}}),
            ] {
                peer.send(Message::Binary(serde_json::to_vec(&frame).unwrap().into()))
                    .await
                    .unwrap();
            }
        });
        assert_eq!(reply.unwrap(), (json!({"ok":true}), 5));
        let (notice, seq) = events.try_recv().unwrap();
        assert_eq!((notice["method"].as_str(), seq), (Some("notice"), 2));
        let (request, seq) = events.try_recv().unwrap();
        assert_eq!((request["method"].as_str(), seq), (Some("request"), 3));
        assert!(events.try_recv().is_err());
    }
    stop.cancel();
    tasks.close();
    timeout(LIMIT, tasks.wait()).await.unwrap();
}

async fn finish(rpc: Rpc, mut peer: Peer, task: tokio::task::JoinHandle<()>) {
    timeout(
        LIMIT,
        rpc.reply(json!(7), json!("end"), guard_active(rpc.closed.clone())),
    )
    .await
    .unwrap()
    .unwrap();
    assert_eq!(next(&mut peer).await, json!({"id":7,"result":"end"}));
    rpc.closed.cancel();
    timeout(LIMIT, task).await.unwrap().unwrap();
}

fn blocked() -> (Guard, oneshot::Receiver<()>) {
    let (started, ready) = oneshot::channel();
    let guard = Guard::checked(
        async move {
            started.send(()).unwrap();
            pending().await
        },
        || panic!("blocked guard was marked"),
    );
    (guard, ready)
}

#[tokio::test]
async fn caller_drop_cancels_local_check_and_skips_queued_requests() {
    let (rpc, peer, task) = link().await;
    let (guard, ready) = blocked();
    let mut first = Box::pin(rpc.reply(json!(1), Value::Null, guard));
    assert!(futures_util::poll!(&mut first).is_pending());
    timeout(LIMIT, ready).await.unwrap().unwrap();
    let guard = Guard::checked(async { panic!("cancelled request checked") }, || panic!());
    let mut queued = Box::pin(rpc.reply(json!(2), Value::Null, guard));
    assert!(futures_util::poll!(&mut queued).is_pending());
    drop(queued);
    drop(first);
    finish(rpc, peer, task).await;
}

#[tokio::test]
async fn sender_timeout_cancels_check_before_dispatch() {
    let (rpc, peer, task) = link().await;
    let (guard, ready) = blocked();
    let mut request = Box::pin(rpc.send_until(
        json!({"id":3}),
        Some(guard),
        Instant::now() + Duration::from_millis(100),
    ));
    assert!(futures_util::poll!(&mut request).is_pending());
    timeout(LIMIT, ready).await.unwrap().unwrap();
    assert_eq!(request.await, Err(LOST));
    finish(rpc, peer, task).await;
}

#[tokio::test]
async fn stop_interrupts_check_without_a_delivery() {
    let (rpc, mut peer, task) = link().await;
    let (guard, ready) = blocked();
    let mut request = Box::pin(rpc.reply(json!(1), Value::Null, guard));
    assert!(futures_util::poll!(&mut request).is_pending());
    timeout(LIMIT, ready).await.unwrap().unwrap();
    rpc.closed.cancel();
    assert_eq!(timeout(LIMIT, request).await.unwrap(), Err(LOST));
    timeout(LIMIT, task).await.unwrap().unwrap();
    assert!(matches!(peer.next().await, Some(Ok(Message::Close(_)))));
}

#[tokio::test]
async fn queued_check_observes_terminal_state_and_rejects_before_mark() {
    let (rpc, peer, task) = link().await;
    let db = sqlx::SqlitePool::connect("sqlite::memory:").await.unwrap();
    sqlx::raw_sql("CREATE TABLE journal(state TEXT); INSERT INTO journal VALUES('submitting')")
        .execute(&db)
        .await
        .unwrap();
    let (guard, ready) = blocked();
    let mut first = Box::pin(rpc.reply(json!(1), Value::Null, guard));
    assert!(futures_util::poll!(&mut first).is_pending());
    timeout(LIMIT, ready).await.unwrap().unwrap();
    let read = db.clone();
    let guard = Guard::checked(
        async move {
            let state: String = sqlx::query_scalar("SELECT state FROM journal")
                .fetch_one(&read)
                .await
                .unwrap();
            if state != "submitting" {
                return Err(STALE);
            }
            Ok(())
        },
        || panic!("terminal operation marked"),
    );
    let mut queued = Box::pin(rpc.guarded("fixture", Value::Null, Some(guard)));
    assert!(futures_util::poll!(&mut queued).is_pending());
    sqlx::query("UPDATE journal SET state='confirmed'")
        .execute(&db)
        .await
        .unwrap();
    drop(first);
    assert_eq!(timeout(LIMIT, queued).await.unwrap(), Err(STALE));
    db.close().await;
    finish(rpc, peer, task).await;
}

#[tokio::test]
async fn checks_deadline_stop_and_final_mark_even_after_async_success() {
    let (rpc, peer, task) = link().await;
    let guard = Guard::checked(async { Ok(()) }, || Err(STALE));
    assert_eq!(rpc.reply(json!(4), Value::Null, guard).await, Err(STALE));
    let cancelled = CancellationToken::new();
    cancelled.cancel();
    assert_eq!(
        rpc.reply(json!(5), Value::Null, guard_active(cancelled))
            .await,
        Err(STALE)
    );
    // Simulate the sender's deadline passing while its timer has not yet been polled.
    let (mut reply, _done) = oneshot::channel();
    let guard = Guard::checked(async { Ok(()) }, || panic!("expired request marked"));
    assert_eq!(
        guard.prepare(&mut reply, &rpc.closed, Instant::now()).await,
        Err(LOST)
    );
    let stop = CancellationToken::new();
    let cancel = stop.clone();
    let guard = Guard::checked(
        async move {
            cancel.cancel();
            Ok(())
        },
        || panic!("stopped request marked"),
    );
    assert_eq!(
        guard
            .prepare(&mut reply, &stop, Instant::now() + LIMIT)
            .await,
        Err(LOST)
    );
    finish(rpc, peer, task).await;
}

#[tokio::test]
async fn successful_call_marks_once_and_receives_peer_response() {
    let (rpc, mut peer, task) = link().await;
    let marked = Arc::new(AtomicBool::new(false));
    let sent = marked.clone();
    let guard = Guard::checked(
        async {
            tokio::task::yield_now().await;
            Ok(())
        },
        move || {
            assert!(!sent.swap(true, Ordering::Release));
            Ok(())
        },
    );
    let call = rpc.guarded("fixture", json!({"id":1}), Some(guard));
    let respond = async {
        let frame = next(&mut peer).await;
        assert!(marked.load(Ordering::Acquire));
        assert_eq!(frame["method"], "fixture");
        assert_eq!(frame["params"], json!({"id":1}));
        peer.send(Message::Text(
            json!({"id":frame["id"],"result":{"done":true}})
                .to_string()
                .into(),
        ))
        .await
        .unwrap();
    };
    let (result, ()) = tokio::join!(call, respond);
    assert_eq!(result.unwrap(), json!({"done":true}));
    finish(rpc, peer, task).await;
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn cancellation_during_mark_cannot_observe_unsent() {
    let (rpc, mut peer, task) = link().await;
    let marked = Arc::new(AtomicBool::new(false));
    let sent = marked.clone();
    let (enter, entered) = oneshot::channel();
    let (begin, cancelling) = std::sync::mpsc::channel();
    let (end, cancelled) = std::sync::mpsc::channel();
    let guard = Guard::checked(async { Ok(()) }, move || {
        enter.send(()).unwrap();
        cancelling.recv_timeout(LIMIT).unwrap();
        // Simulate a caller losing its budget between the reader's final
        // reply check and the operation's synchronous sent.store().
        assert_eq!(
            cancelled.recv_timeout(Duration::from_millis(30)),
            Err(std::sync::mpsc::RecvTimeoutError::Timeout)
        );
        sent.store(true, Ordering::Release);
        Ok(())
    });
    let mut call = Box::pin(rpc.reply(json!(8), json!("committed"), guard));
    assert!(futures_util::poll!(&mut call).is_pending());
    timeout(LIMIT, entered).await.unwrap().unwrap();
    begin.send(()).unwrap();
    drop(call);
    let _ = end.send(());
    assert!(marked.load(Ordering::Acquire));
    assert_eq!(next(&mut peer).await, json!({"id":8,"result":"committed"}));
    finish(rpc, peer, task).await;
}

#[tokio::test]
async fn preflight_reads_this_same_rpc_and_revocation_at_the_send_lock_prevents_delivery() {
    let (rpc, mut peer, task) = link().await;
    let rpc = Arc::new(rpc);
    let other = rpc.clone();
    let preflight = async move {
        let account = other
            .call_timeout("account/read", json!({"refreshToken":false}), LIMIT)
            .await?;
        assert_eq!(account["userId"], "fixture");
        Ok(())
    };
    let cancelled = CancellationToken::new();
    let guard = guard_active(cancelled.clone()).with_preflight(preflight);
    let mut request = Box::pin(rpc.guarded("fixture/mutation", json!({}), Some(guard)));
    assert!(futures_util::poll!(&mut request).is_pending());
    let frame = next(&mut peer).await;
    assert_eq!(frame["method"], "account/read");
    let (guard, ready) = blocked();
    let mut first = Box::pin(rpc.reply(json!(13), Value::Null, guard));
    assert!(futures_util::poll!(&mut first).is_pending());
    timeout(LIMIT, ready).await.unwrap().unwrap();
    peer.send(Message::Text(
        json!({"id":frame["id"],"result":{"userId":"fixture"}})
            .to_string()
            .into(),
    ))
    .await
    .unwrap();
    // The response is consumed even while another local check holds the
    // outgoing queue. Wait until the protected frame is queued behind it.
    timeout(LIMIT, async {
        while rpc.sender.capacity() == rpc.sender.max_capacity() {
            assert!(futures_util::poll!(&mut request).is_pending());
            tokio::task::yield_now().await;
        }
    })
    .await
    .unwrap();
    cancelled.cancel();
    drop(first);
    assert_eq!(timeout(LIMIT, &mut request).await.unwrap(), Err(STALE));
    drop(request);
    finish(Arc::try_unwrap(rpc).ok().unwrap(), peer, task).await;
}
