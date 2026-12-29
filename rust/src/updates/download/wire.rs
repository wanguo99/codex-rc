//! One HTTPS exchange at a time. Never follow a redirect at the transport
//! layer. Only interrupted transfers are eligible for the metadata fallback.
use super::routes::Request;
use crate::http_wire::line;
use anyhow::{Context, Result, ensure};
use rustls::{
    ClientConfig, RootCertStore,
    pki_types::{CertificateDer, ServerName, pem::PemObject},
};
use std::{fmt, io, sync::Arc, time::Duration};
use tokio::{
    io::{AsyncRead, AsyncReadExt, AsyncWriteExt, BufReader},
    net::TcpStream,
    sync::OnceCell,
    time::timeout,
};
use tokio_rustls::{TlsConnector, client::TlsStream};

const HEADER: usize = 32 * 1024;
const BLOCK: usize = 64 * 1024;
const IDLE: Duration = Duration::from_secs(20);

#[derive(Debug)]
pub(super) struct Incomplete;

impl fmt::Display for Incomplete {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str("Release transport interrupted")
    }
}
impl std::error::Error for Incomplete {}

fn transport(e: io::Error) -> anyhow::Error {
    match e.kind() {
        io::ErrorKind::UnexpectedEof
        | io::ErrorKind::TimedOut
        | io::ErrorKind::ConnectionReset
        | io::ErrorKind::ConnectionAborted
        | io::ErrorKind::BrokenPipe => Incomplete.into(),
        _ => anyhow::anyhow!("Invalid release transport"),
    }
}

pub(super) trait Transport {
    type Socket: AsyncRead + Unpin;
    async fn open(&mut self, request: &Request) -> Result<Self::Socket>;
}

pub(super) struct Github;

fn tls(roots: RootCertStore) -> Result<TlsConnector> {
    ensure!(!roots.is_empty(), "Missing system trust anchors");
    #[allow(deprecated)]
    let provider = rustls::crypto::ring::default_provider();
    let client = ClientConfig::builder_with_provider(Arc::new(provider))
        .with_safe_default_protocol_versions()?
        .with_root_certificates(roots)
        .with_no_client_auth();
    Ok(TlsConnector::from(Arc::new(client)))
}

fn system_tls() -> Result<TlsConnector> {
    let mut roots = RootCertStore::empty();
    for path in [
        "/etc/ssl/certs/ca-certificates.crt",
        "/etc/pki/tls/certs/ca-bundle.crt",
        "/etc/ssl/cert.pem",
        "/etc/ssl/ca-bundle.pem",
    ] {
        if let Ok(pem) = std::fs::read(path) {
            roots.add_parsable_certificates(CertificateDer::pem_slice_iter(&pem).flatten());
            if !roots.is_empty() {
                break;
            }
        }
    }
    tls(roots)
}

impl Transport for Github {
    type Socket = TlsStream<TcpStream>;

    async fn open(&mut self, request: &Request) -> Result<Self::Socket> {
        static TLS: OnceCell<TlsConnector> = OnceCell::const_new();
        let tls = TLS
            .get_or_try_init(|| async { tokio::task::spawn_blocking(system_tls).await? })
            .await?;
        let host = request.host();
        let tcp = TcpStream::connect((host, 443)).await.map_err(transport)?;
        let mut socket = tls
            .connect(ServerName::try_from(host)?, tcp)
            .await
            .map_err(|_| anyhow::anyhow!("Release TLS failed"))?;
        socket
            .write_all(request.wire().as_bytes())
            .await
            .map_err(transport)?;
        socket.flush().await.map_err(transport)?;
        Ok(socket)
    }
}

pub(super) enum Reply<S> {
    Redirect(String),
    Body(Body<S>),
}

impl<S> Reply<S> {
    pub(super) fn body(self) -> Result<Body<S>> {
        match self {
            Self::Body(body) => Ok(body),
            Self::Redirect(_) => anyhow::bail!("Unexpected release redirect"),
        }
    }
}

pub(super) struct Body<S> {
    input: BufReader<S>,
    length: Option<u64>,
    chunked: bool,
}

pub(super) async fn request<T: Transport>(conn: &mut T, req: &Request) -> Result<Reply<T::Socket>> {
    timeout(IDLE, async {
        let socket = conn.open(req).await?;
        let mut input = BufReader::new(socket);
        let mut raw = Vec::new();
        while !raw.ends_with(b"\r\n\r\n") {
            line(&mut input, &mut raw, HEADER)
                .await
                .map_err(transport)?;
        }
        let mut headers = [httparse::EMPTY_HEADER; 96];
        let mut response = httparse::Response::new(&mut headers);
        ensure!(
            response.parse(&raw) == Ok(httparse::Status::Complete(raw.len())),
            "Invalid release response"
        );
        let field = |name: &str| -> Result<Option<&str>> {
            let mut fields = response
                .headers
                .iter()
                .filter(|h| h.name.eq_ignore_ascii_case(name));
            let Some(h) = fields.next() else {
                return Ok(None);
            };
            ensure!(fields.next().is_none(), "Duplicate release header");
            Ok(Some(std::str::from_utf8(h.value)?))
        };
        let length = field("Content-Length")?
            .map(|value| {
                ensure!(
                    !value.is_empty() && value.bytes().all(|b| b.is_ascii_digit()),
                    "Invalid content length"
                );
                Ok::<u64, anyhow::Error>(value.parse()?)
            })
            .transpose()?;
        let transfer = field("Transfer-Encoding")?;
        ensure!(
            transfer.is_none_or(|v| v.eq_ignore_ascii_case("chunked") && length.is_none())
                && field("Content-Encoding")?.is_none_or(|v| v.eq_ignore_ascii_case("identity"))
                && field("Trailer")?.is_none()
                && field("Content-Range")?.is_none(),
            "Unexpected release encoding"
        );
        match (response.code, field("Location")?) {
            (Some(302), Some(location)) => Ok(Reply::Redirect(location.to_owned())),
            (Some(200), None) => Ok(Reply::Body(Body {
                input,
                length,
                chunked: transfer.is_some(),
            })),
            _ => anyhow::bail!("Unexpected release response status"),
        }
    })
    .await
    .map_err(|_| Incomplete)?
}

pub(super) trait Sink {
    async fn write(&mut self, bytes: &[u8]) -> Result<()>;
}

impl Sink for Vec<u8> {
    async fn write(&mut self, bytes: &[u8]) -> Result<()> {
        self.extend_from_slice(bytes);
        Ok(())
    }
}

async fn read(input: &mut (impl AsyncRead + Unpin), buf: &mut [u8]) -> Result<usize> {
    timeout(IDLE, input.read(buf))
        .await
        .map_err(|_| Incomplete)?
        .map_err(transport)
}

impl<S: AsyncRead + Unpin> Body<S> {
    pub(super) async fn bytes(self, limit: u64, exact: bool) -> Result<Vec<u8>> {
        let mut bytes = Vec::new();
        self.stream(limit, exact, &mut bytes).await?;
        Ok(bytes)
    }

    /// Decode at most limit bytes, coalescing small chunks into bounded disk
    /// writes. Validate the end marker and connection close before the last
    /// partial block is handed to the sink.
    pub(super) async fn stream(
        mut self,
        limit: u64,
        exact: bool,
        sink: &mut impl Sink,
    ) -> Result<()> {
        if let Some(len) = self.length {
            ensure!(
                len <= limit && (!exact || len == limit),
                "Unexpected Content-Length"
            );
        }
        let close = !self.chunked && self.length.is_none();
        let mut header = Vec::new();
        let mut overhead = 0;
        let mut total = 0;
        let mut buf = vec![0; BLOCK];
        let mut used = 0;
        loop {
            let size = if self.chunked {
                header.clear();
                timeout(IDLE, line(&mut self.input, &mut header, 256))
                    .await
                    .map_err(|_| Incomplete)?
                    .map_err(transport)?;
                overhead += header.len() + 2;
                let hex = header
                    .strip_suffix(b"\r\n")
                    .context("Invalid chunk header")?;
                ensure!(
                    overhead <= 256 * 1024
                        && !hex.is_empty()
                        && hex.iter().all(u8::is_ascii_hexdigit),
                    "Invalid chunk header"
                );
                let n = u64::from_str_radix(std::str::from_utf8(hex)?, 16)?;
                ensure!(n <= limit - total, "Oversized release chunk");
                n
            } else {
                self.length.unwrap_or(limit + 1)
            };
            let mut left = size;
            while left != 0 {
                let len = left.min((BLOCK - used) as u64) as usize;
                let n = read(&mut self.input, &mut buf[used..used + len]).await?;
                if n == 0 {
                    if close {
                        break;
                    }
                    return Err(Incomplete.into());
                }
                total += n as u64;
                ensure!(total <= limit, "Oversized release response");
                used += n;
                left -= n as u64;
                if used == BLOCK {
                    sink.write(&buf).await?;
                    used = 0;
                }
            }
            if !self.chunked {
                break;
            }
            let mut tail = [0; 2];
            timeout(IDLE, self.input.read_exact(&mut tail))
                .await
                .map_err(|_| Incomplete)?
                .map_err(transport)?;
            ensure!(tail == *b"\r\n", "Unexpected chunk trailer");
            if size == 0 {
                break;
            }
        }
        if !close {
            // Connection: close is sent on every request. Reject bytes after
            // a complete response, including a second HTTP response.
            match timeout(IDLE, self.input.read(&mut [0])).await {
                Ok(Ok(0)) => (),
                Ok(Err(e)) if e.kind() == io::ErrorKind::UnexpectedEof => (),
                _ => anyhow::bail!("Trailing or unterminated release response"),
            }
        }
        if exact && total != limit {
            if close {
                return Err(Incomplete.into());
            }
            anyhow::bail!("Wrong attachment length")
        }
        if used != 0 {
            sink.write(&buf[..used]).await?;
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use rcgen::{CertificateParams, KeyPair};
    use rustls::{ServerConfig, pki_types::PrivatePkcs8KeyDer};
    use tokio_rustls::TlsAcceptor;

    #[tokio::test]
    async fn in_memory_handshake_requires_the_right_hostname_and_issuer() {
        assert!(tls(RootCertStore::empty()).is_err());
        let key = KeyPair::generate().unwrap();
        let params = CertificateParams::new(vec!["fixture.invalid".to_owned()]).unwrap();
        let cert = params.self_signed(&key).unwrap();
        let other = params.self_signed(&KeyPair::generate().unwrap()).unwrap();
        #[allow(deprecated)]
        let provider = rustls::crypto::ring::default_provider();
        let server = ServerConfig::builder_with_provider(Arc::new(provider))
            .with_safe_default_protocol_versions()
            .unwrap()
            .with_no_client_auth()
            .with_single_cert(
                vec![cert.der().clone()],
                PrivatePkcs8KeyDer::from(key.serialize_der()).into(),
            )
            .unwrap();
        let server = TlsAcceptor::from(Arc::new(server));
        for (host, issuer, allowed) in [
            ("fixture.invalid", &cert, true),
            ("another.invalid", &cert, false),
            ("fixture.invalid", &other, false),
        ] {
            let mut roots = RootCertStore::empty();
            roots.add(issuer.der().clone()).unwrap();
            let client = tls(roots).unwrap();
            let (a, b) = tokio::io::duplex(16384);
            let (result, _) = tokio::join!(
                client.connect(ServerName::try_from(host).unwrap(), a),
                server.accept(b)
            );
            assert_eq!(result.is_ok(), allowed);
        }
    }
}
