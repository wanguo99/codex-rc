//! Native-only capabilities, without introducing a Web route or forwarding
//! anything from the caller to a real App Server.
use super::*;
use tokio::io::DuplexStream;
use tokio_tungstenite::tungstenite::protocol::{CloseFrame, Role, frame::coding::CloseCode};

type Peer = WebSocketStream<DuplexStream>;
const CONFIG: &str = "config/read";
const QUEUE: &str = "thread/queue/list";
const ITEM: &str = "thread/items/read";

fn config() -> Value {
    json!({"includeLayers":true,"excludeOrigins":true})
}
fn queue() -> Value {
    json!({"threadId":"t", "limit":1})
}

async fn next(peer: &mut Peer) -> Value {
    let frame = timeout(Duration::from_secs(2), peer.next())
        .await
        .unwrap()
        .unwrap()
        .unwrap();
    serde_json::from_str(frame.to_text().unwrap()).unwrap()
}

async fn reply(peer: &mut Peer, method: &str, result: Value) {
    let request = next(peer).await;
    assert_eq!(request["method"], method);
    peer.send(Message::Text(
        json!({"id":request["id"],"result":result})
            .to_string()
            .into(),
    ))
    .await
    .unwrap();
}

async fn link(history: bool) -> (Rpc, Peer) {
    let (client, peer) = tokio::io::duplex(8192);
    let client = WebSocketStream::from_raw_socket(client, Role::Client, None).await;
    let mut peer = WebSocketStream::from_raw_socket(peer, Role::Server, None).await;
    let stop = CancellationToken::new();
    let tasks = TaskTracker::new();
    let open = Rpc::initialize(
        client,
        &tasks,
        &stop,
        &stop,
        history,
        CancellationToken::new(),
        |_, _| panic!("unexpected event"),
    );
    let (rpc, ()) = tokio::join!(open, async {
        reply(
            &mut peer,
            "initialize",
            json!({"userAgent":"fixture/0.180.0 (test)","codexHome":"/fixture"}),
        )
        .await;
        assert_eq!(next(&mut peer).await["method"], "initialized");
    });
    (rpc.unwrap(), peer)
}

async fn child() -> (Client, Peer) {
    let (rpc, peer) = link(true).await;
    (
        Client {
            rpc,
            changed: Arc::default(),
        },
        peer,
    )
}

#[tokio::test]
async fn denied_frames_cannot_precede_a_legitimate_detail_read() {
    let (client, mut peer) = child().await;
    let rpc = &client.rpc;
    for (method, params) in [
        (CONFIG, json!({})),
        (CONFIG, json!({"includeLayers":1,"excludeOrigins":true})),
        (
            CONFIG,
            json!({"includeLayers":true,"excludeOrigins":true,"cwd":"/fixture"}),
        ),
        (QUEUE, json!({"threadId":"t","limit":true})),
        (QUEUE, json!({"threadId":"t","limit":1.0})),
        (QUEUE, json!({"threadId":"t","limit":2})),
        (QUEUE, json!({"threadId":"t","cursor":null,"limit":1})),
        (QUEUE, json!({"threadId":"t ","limit":1})),
        (QUEUE, json!({"threadId":"x".repeat(129),"limit":1})),
        (QUEUE, json!({"threadId":"","limit":1})),
        ("thread/resume", json!({})),
        ("thread/unsubscribe", json!({})),
        ("turn/start", json!({})),
        ("config/value/write", json!({})),
        ("account/read", json!({"refreshToken":true})),
        (
            "accountSession/list",
            json!({"refreshWorkspaceMetadata":true}),
        ),
        (
            "initialize",
            json!({"capabilities":{"experimentalApi":true,"requiredHumanApproval":true}}),
        ),
    ] {
        assert!(matches!(
            HistoryRead::new(method, params.clone()),
            Err(DENIED)
        ));
        assert_eq!(rpc.call(method, params).await, Err(DENIED));
    }
    assert_eq!(
        rpc.reply(json!(5), json!({}), guard_active(rpc.closed.clone()))
            .await,
        Err(DENIED)
    );
    let detail =
        || HistoryRead::new(ITEM, json!({"threadId":"t","turnId":"u","itemId":"i"})).unwrap();
    assert_eq!(client.dispatch(detail(), || Err(STALE)).await, Err(STALE));
    let (result, ()) = tokio::join!(
        client.dispatch(detail(), || Ok(())),
        reply(&mut peer, ITEM, json!({"item":{}}))
    );
    assert_eq!(result, Ok(json!({"item":{}})));
}

#[tokio::test]
async fn protected_probes_compare_native_homes_and_builds_and_reverify_even_on_reuse() {
    let (primary, mut live) = link(false).await;
    let (mut client, mut peer) = child().await;
    for (method, params) in [(CONFIG, config()), (QUEUE, queue())] {
        let read = HistoryRead::new(method, params.clone()).unwrap();
        assert_eq!(primary.call(method, params).await, Err(DENIED));
        for (home, version) in [
            (None, primary.server_version),
            (Some("/other".to_string()), primary.server_version),
            (primary.codex_home.clone(), None),
            (primary.codex_home.clone(), Some((0, 180, 1))),
        ] {
            client.rpc.codex_home = home;
            client.rpc.server_version = version;
            let failure = client
                .verify(read.method, true, &primary, &Account::LoggedOut, async {
                    panic!("checked credentials before metadata")
                })
                .await;
            assert_eq!(failure, Err(ACCOUNT));
        }
        client.rpc.codex_home.clone_from(&primary.codex_home);
        client.rpc.server_version = primary.server_version;
        let check = async {
            if primary.identity().await? != Account::LoggedOut {
                return Err(ACCOUNT);
            }
            Ok(())
        };
        let (proof, ()) = tokio::join!(
            client.verify(read.method, true, &primary, &Account::LoggedOut, check),
            async {
                for socket in [&mut live, &mut peer] {
                    reply(
                        socket,
                        "account/read",
                        json!({"account":null,"requiresOpenaiAuth":false}),
                    )
                    .await;
                }
            }
        );
        proof.unwrap();
        let (result, ()) = tokio::join!(
            client.dispatch(read, || Ok(())),
            reply(&mut peer, method, json!({"ok":true}))
        );
        assert_eq!(result, Ok(json!({"ok":true})));
    }
}

async fn too_large(peer: &mut Peer, method: &str) {
    assert_eq!(next(peer).await["method"], method);
    peer.close(Some(CloseFrame {
        code: CloseCode::Size,
        reason: "fixture".into(),
    }))
    .await
    .unwrap();
}

#[tokio::test]
async fn only_history_turns_a_size_close_into_a_page_error() {
    let (primary, mut live) = link(false).await;
    for (method, params) in [
        (CONFIG, config()),
        (QUEUE, queue()),
        (ITEM, json!({"threadId":"t","turnId":"u","itemId":"i"})),
    ] {
        let (client, mut peer) = child().await;
        let request = HistoryRead::new(method, params).unwrap();
        let (result, ()) = tokio::join!(
            client.dispatch(request, || Ok(())),
            too_large(&mut peer, method)
        );
        assert_eq!(result, Err(HISTORY_TOO_LARGE));
        assert!(!primary.closed.is_cancelled());
    }
    let method = "thread/turns/list";
    let (result, ()) = tokio::join!(
        primary.call(method, json!({})),
        too_large(&mut live, method)
    );
    assert_eq!(result, Err(LOST));
}
