//! Both HTTPS listeners share one bound on live sockets, including TLS handshakes
//! and upgraded WebSockets. An HTTP request middleware would release too early.
use axum_server::accept::Accept;
use std::{
    future::{Ready, ready},
    io,
    net::{Ipv4Addr, TcpListener},
    pin::Pin,
    sync::Arc,
    task::{Context, Poll},
};
use tokio::{
    io::{AsyncRead, AsyncWrite, ReadBuf},
    net::{TcpSocket, TcpStream},
    sync::{OwnedSemaphorePermit, Semaphore},
};

const BACKLOG: u32 = 128;
const CONNECTIONS: usize = 128;

#[cfg(test)]
mod drain;

// Two tests deliberately close and immediately rebind a port. Keep the
// kernel from handing it to another loopback fixture between these calls.
#[cfg(test)]
pub(crate) static TEST_PORTS: tokio::sync::Mutex<()> = tokio::sync::Mutex::const_new(());

/// Collecting a failed result drops all sockets bound earlier in the attempt.
pub fn bind_all(lan: Option<Ipv4Addr>, port: u16) -> io::Result<Vec<TcpListener>> {
    std::iter::once(Ipv4Addr::LOCALHOST)
        .chain(lan)
        .map(|ip| bind(ip, port))
        .collect()
}

#[cfg(windows)]
fn exclusive(socket: &TcpSocket) -> io::Result<()> {
    use std::os::windows::io::AsRawSocket;
    use windows_sys::Win32::Networking::WinSock::{
        SO_EXCLUSIVEADDRUSE, SOCKET, SOCKET_ERROR, SOL_SOCKET, WSAGetLastError, setsockopt,
    };
    let enabled = 1i32;
    // SAFETY: the socket is live and WinSock reads the BOOL only during this call.
    unsafe {
        if setsockopt(
            socket.as_raw_socket() as SOCKET,
            SOL_SOCKET,
            SO_EXCLUSIVEADDRUSE,
            std::ptr::from_ref(&enabled).cast(),
            size_of::<i32>() as i32,
        ) == SOCKET_ERROR
        {
            return Err(io::Error::from_raw_os_error(WSAGetLastError()));
        }
    }
    Ok(())
}

fn bind(ip: Ipv4Addr, port: u16) -> io::Result<TcpListener> {
    let socket = TcpSocket::new_v4()?;
    #[cfg(unix)]
    socket.set_reuseaddr(true)?;
    #[cfg(windows)]
    exclusive(&socket)?;
    socket.bind((ip, port).into())?;
    socket.listen(BACKLOG)?.into_std()
}

#[derive(Clone)]
pub struct Capacity(Arc<Semaphore>);

impl Capacity {
    pub fn new() -> Self {
        Self(Arc::new(Semaphore::new(CONNECTIONS)))
    }
}

pub struct Connection {
    inner: TcpStream,
    _permit: OwnedSemaphorePermit,
}

impl<S> Accept<TcpStream, S> for Capacity {
    type Stream = Connection;
    type Service = S;
    type Future = Ready<io::Result<(Connection, S)>>;

    fn accept(&self, inner: TcpStream, service: S) -> Self::Future {
        ready(
            self.0
                .clone()
                .try_acquire_owned()
                .map(|permit| {
                    (
                        Connection {
                            inner,
                            _permit: permit,
                        },
                        service,
                    )
                })
                .map_err(|_| io::Error::other("HTTPS connection capacity reached")),
        )
    }
}

impl AsyncRead for Connection {
    fn poll_read(
        mut self: Pin<&mut Self>,
        cx: &mut Context<'_>,
        buf: &mut ReadBuf<'_>,
    ) -> Poll<io::Result<()>> {
        Pin::new(&mut self.inner).poll_read(cx, buf)
    }
}

impl AsyncWrite for Connection {
    fn poll_write(
        mut self: Pin<&mut Self>,
        cx: &mut Context<'_>,
        bytes: &[u8],
    ) -> Poll<io::Result<usize>> {
        Pin::new(&mut self.inner).poll_write(cx, bytes)
    }

    fn poll_flush(mut self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<io::Result<()>> {
        Pin::new(&mut self.inner).poll_flush(cx)
    }

    fn poll_shutdown(mut self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<io::Result<()>> {
        Pin::new(&mut self.inner).poll_shutdown(cx)
    }
}

#[tokio::test]
async fn occupied_address_and_partial_bind_release() -> io::Result<()> {
    let _ports = TEST_PORTS.lock().await;
    let ip = Ipv4Addr::LOCALHOST;
    let opened = bind_all(None, 0)?;
    let addr = opened[0].local_addr()?;
    let contender = TcpSocket::new_v4()?;
    contender.set_reuseaddr(true)?;
    assert!(contender.bind(addr).is_err());
    drop(contender);
    drop(opened);

    // The second address collides with the first. Reopening immediately proves
    // that no listener escaped the failed attempt.
    assert!(bind_all(Some(ip), addr.port()).is_err());
    let reopened = bind_all(None, addr.port())?;
    assert_eq!(reopened[0].local_addr()?, addr);
    Ok(())
}
