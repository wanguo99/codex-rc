//! Direct HTTPS only. The caller chooses an operation, never an authority,
//! URL, proxy, TLS policy or arbitrary HTTP fields. Redirects are never followed.
use super::{Failure, MAX_PAGES, PER_PAGE};
use rustls::{
    ClientConfig, RootCertStore,
    pki_types::{CertificateDer, ServerName, pem::PemObject},
};
use std::{sync::Arc, time::Duration};
use tokio::{
    io::{AsyncBufRead, AsyncBufReadExt, AsyncRead, AsyncReadExt, AsyncWriteExt, BufReader},
    net::TcpStream,
    time::timeout,
};
use tokio_rustls::TlsConnector;

pub(super) const MAX_BODY: usize = 4 * 1024 * 1024;
const HEAD_LIMIT: usize = 32 * 1024;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(in crate::updates) enum Endpoint {
    Atom,
    Latest,
    Page(u8),
}

#[derive(Debug, PartialEq, Eq)]
pub(in crate::updates) enum Reply {
    Data { body: Vec<u8>, etag: Option<String> },
    NotModified,
    Location(String),
}

pub(super) fn valid_etag(value: &str) -> bool {
    !value.is_empty()
        && value.len() <= 512
        && value != "*"
        && value.bytes().all(|b| b.is_ascii_graphic() && b != b',')
}

fn request(endpoint: Endpoint, etag: Option<&str>) -> Result<(&'static str, String), Failure> {
    let (host, method, path) = match endpoint {
        Endpoint::Atom => (
            "github.com",
            "GET",
            "/wanguo99/codex-rc/releases.atom".to_owned(),
        ),
        Endpoint::Latest if etag.is_none() => (
            "github.com",
            "HEAD",
            "/wanguo99/codex-rc/releases/latest".to_owned(),
        ),
        Endpoint::Page(page @ 1..=MAX_PAGES) => (
            "api.github.com",
            "GET",
            format!("/repos/wanguo99/codex-rc/releases?per_page={PER_PAGE}&page={page}"),
        ),
        _ => return Err(Failure::Invalid),
    };
    let conditional = match etag {
        Some(tag) if valid_etag(tag) => format!("If-None-Match: {tag}\r\n"),
        Some(_) => return Err(Failure::Invalid),
        None => String::new(),
    };
    let wire = format!(
        "{method} {path} HTTP/1.1\r\nHost: {host}\r\nUser-Agent: codex-rc-update\r\nAccept-Encoding: identity\r\n{conditional}Connection: close\r\n\r\n"
    );
    Ok((host, wire))
}

fn connector(roots: RootCertStore) -> Result<TlsConnector, Failure> {
    if roots.is_empty() {
        return Err(Failure::Unavailable);
    }
    #[allow(deprecated)]
    let provider = rustls::crypto::ring::default_provider();
    let config = ClientConfig::builder_with_provider(Arc::new(provider))
        .with_safe_default_protocol_versions()
        .map_err(|_| Failure::Unavailable)?
        .with_root_certificates(roots)
        .with_no_client_auth();
    Ok(TlsConnector::from(Arc::new(config)))
}

fn system_tls() -> Result<TlsConnector, Failure> {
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
    connector(roots)
}

impl From<std::io::Error> for Failure {
    fn from(_: std::io::Error) -> Self {
        Self::Unavailable
    }
}

pub(in crate::updates) async fn fetch(
    endpoint: Endpoint,
    etag: Option<&str>,
) -> Result<Reply, Failure> {
    let (host, wire) = request(endpoint, etag)?;
    let exchange = async {
        static TLS: tokio::sync::OnceCell<TlsConnector> = tokio::sync::OnceCell::const_new();
        let tls = TLS
            .get_or_try_init(|| async {
                tokio::task::spawn_blocking(system_tls)
                    .await
                    .map_err(|_| Failure::Unavailable)?
            })
            .await?;
        let name = ServerName::try_from(host).map_err(|_| Failure::Invalid)?;
        let tcp = TcpStream::connect((host, 443)).await?;
        let mut socket = tls.connect(name, tcp).await?;
        socket.write_all(wire.as_bytes()).await?;
        socket.flush().await?;
        response(socket, endpoint, etag).await
    };
    timeout(Duration::from_secs(8), exchange)
        .await
        .map_err(|_| Failure::Unavailable)?
}

// Limit each read before buffering. A peer need not ever send a newline.
async fn line(
    input: &mut (impl AsyncBufRead + Unpin),
    dst: &mut Vec<u8>,
    limit: usize,
) -> Result<(), Failure> {
    let count = input
        .take((limit - dst.len()) as u64)
        .read_until(b'\n', dst)
        .await?;
    if count < 2 || !dst.ends_with(b"\r\n") {
        return Err(Failure::Invalid);
    }
    Ok(())
}

fn decimal(value: &str) -> Option<u64> {
    if value.bytes().all(|b| b.is_ascii_digit()) {
        value.parse().ok()
    } else {
        None
    }
}

async fn response(
    socket: impl AsyncRead + Unpin,
    endpoint: Endpoint,
    validator: Option<&str>,
) -> Result<Reply, Failure> {
    let mut input = BufReader::new(socket);
    let mut raw = Vec::new();
    while !raw.ends_with(b"\r\n\r\n") {
        line(&mut input, &mut raw, HEAD_LIMIT).await?;
    }
    let mut headers = [httparse::EMPTY_HEADER; 96];
    let mut head = httparse::Response::new(&mut headers);
    if head.parse(&raw) != Ok(httparse::Status::Complete(raw.len())) {
        return Err(Failure::Invalid);
    }
    let field = |key: &str| {
        let mut values = head
            .headers
            .iter()
            .filter(|h| h.name.eq_ignore_ascii_case(key));
        let Some(header) = values.next() else {
            return Ok(None);
        };
        if values.next().is_some() {
            return Err(Failure::Invalid);
        }
        std::str::from_utf8(header.value)
            .map(Some)
            .map_err(|_| Failure::Invalid)
    };
    match head.code {
        Some(403 | 429) => {
            let seconds = |key| field(key).ok().flatten().and_then(decimal);
            return Err(Failure::RateLimited {
                retry_after: seconds("Retry-After"),
                reset: seconds("X-RateLimit-Reset"),
            });
        }
        Some(302) if endpoint == Endpoint::Latest => {
            let target = field("Location")?.ok_or(Failure::Invalid)?;
            return Ok(Reply::Location(target.to_owned()));
        }
        Some(304) if validator.is_some() && endpoint != Endpoint::Latest => {
            if field("ETag")?.is_some_and(|tag| Some(tag) != validator) {
                return Err(Failure::Invalid);
            }
            return Ok(Reply::NotModified);
        }
        Some(200) if endpoint != Endpoint::Latest => {}
        _ => return Err(Failure::Unavailable),
    }
    if field("Content-Encoding")?.is_some_and(|v| !v.eq_ignore_ascii_case("identity")) {
        return Err(Failure::Invalid);
    }
    let etag = field("ETag")?.filter(|v| valid_etag(v)).map(str::to_owned);
    let len = field("Content-Length")?
        .map(|s| decimal(s).ok_or(Failure::Invalid))
        .transpose()?;
    let body = read_body(&mut input, len, field("Transfer-Encoding")?, MAX_BODY).await?;
    Ok(Reply::Data { body, etag })
}

async fn read_body(
    input: &mut (impl AsyncBufRead + Unpin),
    len: Option<u64>,
    transfer: Option<&str>,
    limit: usize,
) -> Result<Vec<u8>, Failure> {
    let mut body = Vec::new();
    match (len, transfer) {
        (Some(n), None) if n <= limit as u64 => {
            body.resize(n as usize, 0);
            input.read_exact(&mut body).await?;
        }
        (None, Some(enc)) if enc.eq_ignore_ascii_case("chunked") => {
            let mut size = Vec::new();
            let mut overhead = 0;
            loop {
                size.clear();
                line(input, &mut size, 256).await?;
                overhead += size.len() + 2;
                let Ok(httparse::Status::Complete((end, n))) = httparse::parse_chunk_size(&size)
                else {
                    return Err(Failure::Invalid);
                };
                let start = body.len();
                if end != size.len() || n > (limit - start) as u64 || overhead > 256 * 1024 {
                    return Err(Failure::Invalid);
                }
                body.resize(start + n as usize, 0);
                input.read_exact(&mut body[start..]).await?;
                let mut crlf = [0; 2];
                input.read_exact(&mut crlf).await?;
                if crlf != *b"\r\n" {
                    return Err(Failure::Invalid);
                }
                if n == 0 {
                    break;
                }
            }
        }
        (None, None) => {
            if input.take(limit as u64 + 1).read_to_end(&mut body).await? > limit {
                return Err(Failure::Invalid);
            }
        }
        _ => return Err(Failure::Invalid),
    }
    Ok(body)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_fixed_requests_and_one_safe_validator() {
        for (endpoint, expected) in [
            (
                Endpoint::Atom,
                "GET /wanguo99/codex-rc/releases.atom HTTP/1.1\r\nHost: github.com\r\n",
            ),
            (
                Endpoint::Latest,
                "HEAD /wanguo99/codex-rc/releases/latest HTTP/1.1\r\nHost: github.com\r\n",
            ),
            (
                Endpoint::Page(5),
                "GET /repos/wanguo99/codex-rc/releases?per_page=30&page=5 HTTP/1.1\r\nHost: api.github.com\r\n",
            ),
        ] {
            let (host, wire) = request(endpoint, None).unwrap();
            assert!(wire.starts_with(expected));
            assert!(wire.contains(&format!("Host: {host}\r\n")));
            assert!(wire.contains("Accept-Encoding: identity\r\n"));
            assert!(!wire.contains("Authorization"));
        }
        assert!(request(Endpoint::Page(0), None).is_err());
        assert!(request(Endpoint::Page(6), None).is_err());
        assert!(request(Endpoint::Latest, Some("tag")).is_err());
        for etag in ["", "*", "a,b", "bad\nX: y", "x\r\ntest", &"x".repeat(513)] {
            assert!(request(Endpoint::Atom, Some(etag)).is_err());
        }
        let (_, wire) = request(Endpoint::Atom, Some("W/\"one\"")).unwrap();
        assert!(wire.contains("\r\nIf-None-Match: W/\"one\"\r\n"));
    }

    #[tokio::test]
    async fn bounded_http_framing() {
        for body in [
            "Content-Length: 3\r\n\r\nabc",
            "Transfer-Encoding: chunked\r\n\r\n1\r\na\r\n2\r\nbc\r\n0\r\n\r\n",
            "Connection: close\r\n\r\nabc",
        ] {
            let wire = format!("HTTP/1.1 200 OK\r\nETag: \"tag\"\r\n{body}");
            assert_eq!(
                response(wire.as_bytes(), Endpoint::Atom, None).await,
                Ok(Reply::Data {
                    body: b"abc".to_vec(),
                    etag: Some("\"tag\"".to_owned())
                })
            );
        }
        for bad in [
            "Content-Length: 4194305\r\n\r\n",
            "Content-Length: 4\r\n\r\nabc",
            "Content-Length: 0\r\nContent-Length: 0\r\n\r\n",
            "Content-Length: 3\r\nTransfer-Encoding: chunked\r\n\r\nabc",
            "Transfer-Encoding: chunked\r\n\r\n400001\r\n",
            "Transfer-Encoding: chunked\r\n\r\n1\r\na\r\n0\r\n",
            "Transfer-Encoding: chunked\r\n\r\n1\r\naXX0\r\n\r\n",
            "Transfer-Encoding: gzip\r\n\r\nabc",
            "Content-Encoding: gzip\r\n\r\nabc",
            "Content-Length: +1\r\n\r\na",
            &format!("X-Test: {}", "a".repeat(HEAD_LIMIT)),
        ] {
            let wire = format!("HTTP/1.1 200 OK\r\n{bad}");
            assert!(
                response(wire.as_bytes(), Endpoint::Atom, None)
                    .await
                    .is_err(),
                "{bad}"
            );
        }
        let mut body = &b"1234"[..];
        assert!(read_body(&mut body, None, None, 3).await.is_err());
    }

    #[tokio::test]
    async fn redirects_validators_and_limits() {
        let redirect = b"HTTP/1.1 302 Found\r\nLocation: https://example.invalid/x\r\n\r\n";
        assert!(response(&redirect[..], Endpoint::Atom, None).await.is_err());
        assert!(
            response(&redirect[..], Endpoint::Page(1), None)
                .await
                .is_err()
        );
        assert_eq!(
            response(&redirect[..], Endpoint::Latest, None).await,
            Ok(Reply::Location("https://example.invalid/x".to_owned()))
        );
        let unchanged = b"HTTP/1.1 304 Not Modified\r\nETag: tag\r\n\r\n";
        for validator in [None, Some("other")] {
            assert!(
                response(&unchanged[..], Endpoint::Atom, validator)
                    .await
                    .is_err()
            );
        }
        assert_eq!(
            response(&unchanged[..], Endpoint::Atom, Some("tag")).await,
            Ok(Reply::NotModified)
        );
        for status in [403, 429] {
            let wire = format!(
                "HTTP/1.1 {status} limit\r\nRetry-After: 20\r\nX-RateLimit-Reset: 123\r\n\r\n"
            );
            assert_eq!(
                response(wire.as_bytes(), Endpoint::Latest, None).await,
                Err(Failure::RateLimited {
                    retry_after: Some(20),
                    reset: Some(123)
                })
            );
        }
    }

    #[tokio::test]
    async fn in_memory_tls_verifies_name_and_trust() {
        use rcgen::{CertificateParams, KeyPair};
        use rustls::{ServerConfig, pki_types::PrivatePkcs8KeyDer};
        use tokio_rustls::TlsAcceptor;

        assert!(connector(RootCertStore::empty()).is_err());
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
        let acceptor = TlsAcceptor::from(Arc::new(server));
        for (name, root, ok) in [
            ("fixture.invalid", &cert, true),
            ("wrong.invalid", &cert, false),
            ("fixture.invalid", &other, false),
        ] {
            let mut roots = RootCertStore::empty();
            roots.add(root.der().clone()).unwrap();
            let client = connector(roots).unwrap();
            let (a, b) = tokio::io::duplex(16384);
            let (result, _) = tokio::join!(
                client.connect(ServerName::try_from(name).unwrap(), a),
                acceptor.accept(b)
            );
            assert_eq!(result.is_ok(), ok);
        }
    }
}
