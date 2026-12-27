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

pub fn bind(ip: Ipv4Addr, port: u16) -> io::Result<TcpListener> {
    let socket = TcpSocket::new_v4()?;
    #[cfg(unix)]
    socket.set_reuseaddr(true)?;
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
