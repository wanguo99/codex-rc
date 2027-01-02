//! axum-server cancels pending accepts on graceful shutdown, before Hyper
//! starts draining HTTP. Pin both behaviours to the actual listener stack.
use super::*;
use axum::{Router, routing::get};
use axum_server::{
    Control, Handle,
    tls_rustls::{RustlsAcceptor, RustlsConfig},
};
use std::time::Duration;
use tokio::{
    io::{AsyncReadExt, AsyncWriteExt},
    sync::Notify,
    task::JoinSet,
    time::{Instant, timeout},
};

const SECOND: Duration = Duration::from_secs(1);

async fn wait_for_slots(capacity: &Capacity, count: usize) {
    timeout(SECOND, async {
        while capacity.0.available_permits() != count {
            tokio::task::yield_now().await;
        }
    })
    .await
    .expect("listener did not update its shared connection count");
}

#[tokio::test]
async fn pending_handshakes_share_capacity_and_retire_before_deadline() -> anyhow::Result<()> {
    let _ports = super::TEST_PORTS.lock().await;
    let (cert, key) = crate::tls::generate_loopback()?;
    let tls = RustlsConfig::from_pem(cert.into_bytes(), key.as_bytes().to_vec()).await?;
    let capacity = Capacity::new();
    assert_eq!(capacity.0.available_permits(), 128);
    // Reserve 126 slots without requiring a high process descriptor limit.
    let _busy = capacity.0.clone().acquire_many_owned(126).await?;
    let acceptor = RustlsAcceptor::new(tls).acceptor(capacity.clone());
    let control = Control::new();
    let mut servers = JoinSet::new();
    let mut clients = Vec::new();
    for _ in 0..2 {
        let socket = bind(Ipv4Addr::LOCALHOST, 0)?;
        let addr = socket.local_addr()?;
        let server = axum_server::from_tcp(socket)?
            .handle(Handle::with_control(control.clone()))
            .acceptor(acceptor.clone());
        servers.spawn(server.serve(Router::new().into_make_service()));
        let mut stream = TcpStream::connect(addr).await?;
        stream.write_all(&[0x16, 0x03]).await?;
        clients.push(stream);
    }
    wait_for_slots(&capacity, 0).await;
    let addr = clients[0].peer_addr()?;
    let mut excess = TcpStream::connect(addr).await?;
    assert_eq!(timeout(SECOND, excess.read(&mut [0])).await??, 0);
    drop(clients.pop());
    wait_for_slots(&capacity, 1).await;
    let mut replacement = TcpStream::connect(addr).await?;
    replacement.write_all(&[0x16, 0x03]).await?;
    wait_for_slots(&capacity, 0).await;

    control.graceful_shutdown(Some(SECOND * 3));
    timeout(SECOND, async {
        while let Some(result) = servers.join_next().await {
            result??;
        }
        anyhow::Ok(())
    })
    .await??;
    assert_eq!(control.connection_count(), 0);
    assert_eq!(capacity.0.available_permits(), 2);
    assert_eq!(timeout(SECOND, replacement.read(&mut [0])).await??, 0);
    Ok(())
}

#[tokio::test]
async fn active_http_finishes_while_stuck_request_is_bounded() -> anyhow::Result<()> {
    let _ports = super::TEST_PORTS.lock().await;
    let socket = bind(Ipv4Addr::LOCALHOST, 0)?;
    let addr = socket.local_addr()?;
    let control = Control::new();
    let capacity = Capacity::new();
    let server = axum_server::from_tcp(socket)?
        .handle(Handle::with_control(control.clone()))
        .acceptor(capacity.clone());
    let started = Arc::new(Notify::new());
    let release = Arc::new(Notify::new());
    let app = Router::new().route(
        "/",
        get({
            let started = started.clone();
            let release = release.clone();
            async move || {
                started.notify_one();
                release.notified().await;
                "done"
            }
        }),
    );
    let task = tokio::spawn(server.serve(app.into_make_service()));
    let mut clients = Vec::new();
    for _ in 0..2 {
        let mut stream = TcpStream::connect(addr).await?;
        stream
            .write_all(b"GET / HTTP/1.1\r\nHost: localhost\r\n\r\n")
            .await?;
        timeout(SECOND, started.notified()).await?;
        clients.push(stream);
    }
    let begin = Instant::now();
    control.graceful_shutdown(Some(SECOND));
    tokio::time::sleep(Duration::from_millis(820)).await;
    assert!(!task.is_finished());
    release.notify_one();
    let mut response = Vec::new();
    timeout(SECOND, clients[0].read_to_end(&mut response)).await??;
    assert!(response.ends_with(b"done"));
    timeout(SECOND, task).await???;
    assert!(begin.elapsed() >= SECOND);
    assert_eq!(timeout(SECOND, clients[1].read(&mut [0])).await??, 0);
    wait_for_slots(&capacity, CONNECTIONS).await;
    Ok(())
}
